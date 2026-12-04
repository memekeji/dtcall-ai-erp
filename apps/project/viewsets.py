from rest_framework import viewsets, permissions, filters
from django_filters.rest_framework import DjangoFilterBackend
from django.utils import timezone
from django.core.cache import cache
from rest_framework.exceptions import ValidationError
from .models import Project, ProjectStep, Task, WorkHour, ProjectDocument, ProjectCategory, ProjectStage, WorkType, Comment
from .serializers import (
    ProjectSerializer, ProjectStepSerializer, TaskSerializer,
    WorkHourSerializer, ProjectDocumentSerializer, ProjectCategorySerializer,
    ProjectStageSerializer, WorkTypeSerializer, CommentSerializer
)
from apps.user.api_permissions import RoleActionPermission
from apps.task.views import visible_tasks, assignable_projects, visible_employees
from rest_framework.decorators import action
from rest_framework.response import Response
from django.db.models import Avg, Count, Q, Sum
from django.contrib.contenttypes.models import ContentType
import json
from apps.message.models import MessageUserRelation

from .comment_mentions import get_project_comment_candidate_users
from .ai_views import _get_accessible_projects
from .views import _project_uploaded_file_allowed

class ProjectRoleViewSet(viewsets.ModelViewSet):
    permission_classes = [RoleActionPermission]

    def get_serializer(self, *args, **kwargs):
        serializer = super().get_serializer(*args, **kwargs)
        if 'data' not in kwargs:
            return serializer
        user = self.request.user
        instance = serializer.instance
        projects = assignable_projects(user)
        employees = visible_employees(user)
        for field, queryset in {
            'project_id': projects,
            'step_id': ProjectStep.objects.filter(project__in=projects.values('pk')),
            'task_id': visible_tasks(user),
            'manager_id': employees, 'members_ids': employees,
            'assignee_id': employees, 'participants_ids': employees, 'user_id': employees,
        }.items():
            relation = serializer.fields.get(field)
            if relation is None:
                continue
            relation = getattr(relation, 'child_relation', relation)
            if instance is not None:
                current = getattr(instance, serializer.fields[field].source or field, None)
                if hasattr(current, 'all'):
                    queryset = queryset.model.objects.filter(Q(pk__in=queryset.values('pk')) | Q(pk__in=current.values('pk')))
                elif current is not None:
                    queryset = queryset.model.objects.filter(Q(pk__in=queryset.values('pk')) | Q(pk=current.pk))
            relation.queryset = queryset
        for field in ('project_id', 'step_id', 'task_id', 'user_id'):
            if field in serializer.fields:
                serializer.fields[field].required = instance is None and serializer.fields[field].required
        return serializer

    def perform_destroy(self, instance):
        if hasattr(instance, 'delete_time'):
            instance.delete_time = timezone.now()
            instance.save(update_fields=['delete_time'])
        else:
            super().perform_destroy(instance)


class ProjectViewSet(ProjectRoleViewSet):
    """项目视图集"""
    queryset = Project.objects.filter(delete_time__isnull=True)
    serializer_class = ProjectSerializer
    role_resource = 'project'
    filter_backends = [
        DjangoFilterBackend,
        filters.SearchFilter,
        filters.OrderingFilter]
    filterset_fields = [
        'status',
        'category',
        'manager',
        'customer',
        'department']
    search_fields = ['name', 'code', 'description']
    ordering_fields = ['create_time', 'update_time', 'priority', 'progress']

    def check_permissions(self, request):
        super().check_permissions(request)
        if self.action in {'retrieve', 'stats', 'member_hours'} and not request.user.has_perm('user.view_project_detail'):
            self.permission_denied(request)
        if self.action in {'stats', 'member_hours'} and not request.user.has_perm('user.view_workhour'):
            self.permission_denied(request)

    def get_queryset(self):
        user = self.request.user
        if self.request.method in permissions.SAFE_METHODS:
            return _get_accessible_projects(user)
        return self.queryset if user.is_superuser else self.queryset.filter(Q(creator=user) | Q(manager=user))

    def perform_create(self, serializer):
        # 设置创建人
        serializer.save(creator=self.request.user)

    @action(detail=True, methods=['get'])
    def stats(self, request, pk=None):
        """获取项目统计信息"""
        project = self.get_object()
        cache_key = f'project_stats_{project.pk}'
        cached_stats = cache.get(cache_key)

        if cached_stats:
            return Response(cached_stats)

        # 任务统计
        task_stats = project.tasks.aggregate(
            total=Count('id'),
            completed=Count('id', filter=Q(status=3)),
            in_progress=Count('id', filter=Q(status=2)),
            pending=Count('id', filter=Q(status=1)),
            overdue=Count(
                'id',
                filter=Q(
                    status__in=[
                        1,
                        2],
                    end_date__lt=timezone.now().date()))
        )

        # 工时统计
        work_hours = project.tasks.values('id').annotate(
            total_hours=Sum('work_hours__hours')
        ).aggregate(total=Sum('total_hours'))

        # 预算使用情况
        budget_used = project.actual_cost
        budget_total = project.budget
        budget_percentage = (
            budget_used /
            budget_total *
            100) if budget_total > 0 else 0

        # 项目成员工时统计
        member_stats = WorkHour.objects.filter(task__project=project, user__in=project.members.all()).values(
            'user_id', 'user__username').annotate(total_hours=Sum('hours')).order_by('-total_hours')

        # 项目阶段进度统计
        step_stats = project.steps.aggregate(
            total_steps=Count('id'),
            completed_steps=Count('id', filter=Q(progress=100)),
            avg_progress=Avg('progress'),
        )

        stats_data = {
            'task_stats': task_stats,
            'work_hours': work_hours,
            'budget_stats': {
                'total': float(budget_total),
                'used': float(budget_used),
                'percentage': round(budget_percentage, 2)
            },
            'member_stats': [dict(id=row['user_id'], username=row['user__username'], total_hours=row['total_hours'])
                             for row in member_stats],
            'step_stats': step_stats
        }

        # 缓存300秒
        cache.set(cache_key, stats_data, 300)

        return Response(stats_data)

    @action(detail=True, methods=['get'])
    def member_hours(self, request, pk=None):
        """获取项目成员工时报告"""
        project = self.get_object()
        cache_key = f'project_member_hours_{pk}'
        cached_data = cache.get(cache_key)

        if cached_data:
            return Response(cached_data)

        # 获取项目成员工时统计
        work_hours = WorkHour._meta.get_field('user').related_query_name()
        member_hours = project.members.annotate(
            total_hours=Sum(
                f'{work_hours}__hours', filter=Q(**{f'{work_hours}__task__project': project})),
            completed_tasks=Count(
                'assigned_tasks',
                filter=Q(
                    assigned_tasks__project=project,
                    assigned_tasks__status=3)),
            total_tasks=Count(
                'assigned_tasks', filter=Q(
                    assigned_tasks__project=project))
        ).values('id', 'username', 'total_hours', 'completed_tasks', 'total_tasks').order_by('-total_hours')

        data = {
            'member_hours': list(member_hours),
            'project_id': project.id,
            'project_name': project.name
        }

        cache.set(cache_key, data, 300)
        return Response(data)


class ProjectStepViewSet(ProjectRoleViewSet):
    """项目步骤视图集"""
    queryset = ProjectStep.objects.all()
    serializer_class = ProjectStepSerializer
    role_resource = 'project_stage'
    filter_backends = [
        DjangoFilterBackend,
        filters.SearchFilter,
        filters.OrderingFilter]
    filterset_fields = ['project', 'manager']
    search_fields = ['name', 'description']
    ordering_fields = ['sort', 'create_time']

    def get_queryset(self):
        projects = (_get_accessible_projects(self.request.user) if self.request.method in permissions.SAFE_METHODS
                    else assignable_projects(self.request.user))
        return self.queryset.filter(project__in=projects.values('pk'))


class TaskViewSet(ProjectRoleViewSet):
    """任务视图集"""
    queryset = Task.objects.filter(delete_time__isnull=True)
    serializer_class = TaskSerializer
    role_resource = 'task'
    filter_backends = [
        DjangoFilterBackend,
        filters.SearchFilter,
        filters.OrderingFilter]
    filterset_fields = ['project', 'step', 'assignee', 'status', 'priority']
    search_fields = ['title', 'description']
    ordering_fields = ['create_time', 'update_time', 'priority', 'end_date']

    def get_queryset(self):
        user = self.request.user
        tasks = visible_tasks(user)
        if user.is_superuser or self.request.method in permissions.SAFE_METHODS:
            return tasks
        if self.action == 'destroy':
            return tasks.filter(Q(creator=user) | Q(project__creator=user))
        return tasks.filter(Q(creator=user) | Q(assignee=user) | Q(participants=user) | Q(project__manager=user))

    def perform_create(self, serializer):
        self._check_task_links(serializer)
        serializer.save(creator=self.request.user)

    def perform_update(self, serializer):
        self._check_task_links(serializer)
        serializer.save()

    def _check_task_links(self, serializer):
        data, task = serializer.validated_data, serializer.instance
        project = data.get('project', getattr(task, 'project', None))
        step = data.get('step', getattr(task, 'step', None))
        if task is not None and project != task.project:
            raise ValidationError({'project_id': '不能更换任务所属项目'})
        if step and step.project_id != getattr(project, 'pk', None):
            raise ValidationError({'step_id': '阶段不属于所选项目'})


class WorkHourViewSet(ProjectRoleViewSet):
    """工时记录视图集"""
    queryset = WorkHour.objects.all()
    serializer_class = WorkHourSerializer
    role_resource = 'workhour'
    filter_backends = [
        DjangoFilterBackend,
        filters.SearchFilter,
        filters.OrderingFilter]
    filterset_fields = ['task', 'user', 'work_date']
    search_fields = ['description']
    ordering_fields = ['work_date', 'create_time']

    def get_queryset(self):
        user = self.request.user
        if user.is_superuser:
            return self.queryset
        scope = Q(user=user) | Q(task__creator=user)
        if self.action == 'destroy':
            scope |= Q(task__project__creator=user)
        else:
            scope |= Q(task__assignee=user) | Q(task__project__manager=user)
        return self.queryset.filter(scope, task__delete_time__isnull=True)


class ProjectDocumentViewSet(ProjectRoleViewSet):
    """项目文档视图集"""
    queryset = ProjectDocument.objects.filter(delete_time__isnull=True)
    serializer_class = ProjectDocumentSerializer
    role_resource = 'project_document'
    filter_backends = [
        DjangoFilterBackend,
        filters.SearchFilter,
        filters.OrderingFilter]
    filterset_fields = ['project', 'creator']
    search_fields = ['title', 'content']
    ordering_fields = ['create_time', 'update_time']

    def get_queryset(self):
        user = self.request.user
        documents = self.queryset.filter(project__delete_time__isnull=True)
        if user.is_superuser:
            return documents
        return documents.filter(Q(creator=user) | Q(project__creator=user)
                                | Q(project__manager=user) | Q(project__members=user)).distinct()

    def perform_create(self, serializer):
        self._check_file(serializer)
        serializer.save(creator=self.request.user)

    def perform_update(self, serializer):
        self._check_file(serializer)
        serializer.save()

    def _check_file(self, serializer):
        path = serializer.validated_data.get('file_path')
        if path and path != getattr(serializer.instance, 'file_path', None):
            if not _project_uploaded_file_allowed(self.request, path):
                raise ValidationError({'file_path': '请选择当前会话上传的文档'})


class ProjectCategoryViewSet(ProjectRoleViewSet):
    """项目分类视图集"""
    queryset = ProjectCategory.objects.all()
    serializer_class = ProjectCategorySerializer
    role_resource = 'project_category'
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['name', 'description']
    ordering_fields = ['sort_order', 'create_time']

class ProjectStageViewSet(ProjectRoleViewSet):
    """项目阶段视图集"""
    queryset = ProjectStage.objects.all()
    serializer_class = ProjectStageSerializer
    role_resource = 'project_stage'
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['name', 'description']
    ordering_fields = ['sort_order', 'create_time']

class WorkTypeViewSet(ProjectRoleViewSet):
    """工作类型视图集"""
    queryset = WorkType.objects.all()
    serializer_class = WorkTypeSerializer
    role_resource = 'work_type'
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['name', 'description']
    ordering_fields = ['sort_order', 'create_time']

class CommentPermission(permissions.BasePermission):
    """评论权限控制"""

    def has_object_permission(self, request, view, obj):
        # 超级用户可以管理所有评论
        if request.method in permissions.SAFE_METHODS or request.user.is_superuser:
            return True
        # 评论作者可以修改和删除自己的评论
        return obj.user == request.user


class CommentViewSet(viewsets.ModelViewSet):
    """评论视图集"""
    queryset = Comment.objects.filter(delete_time__isnull=True)
    serializer_class = CommentSerializer
    permission_classes = [RoleActionPermission, CommentPermission]
    role_resource = 'project_comment'
    role_actions = {'view': 'view_project_detail'}
    filter_backends = [
        DjangoFilterBackend,
        filters.SearchFilter,
        filters.OrderingFilter]
    filterset_fields = ['content_type', 'object_id', 'user', 'parent']
    search_fields = ['content']
    ordering_fields = ['create_time', 'update_time']

    def get_queryset(self):
        """优化查询，预取相关数据"""
        queryset = super().get_queryset().filter(
            content_type=ContentType.objects.get_for_model(Project),
            object_id__in=_get_accessible_projects(self.request.user).values('pk'),
        )
        # 预取用户数据，避免N+1查询问题
        queryset = queryset.select_related('user', 'content_type', 'parent')
        return queryset

    def create(self, request, *args, **kwargs):
        """创建评论"""
        try:
            # 获取content_type_id参数
            content_type_id = request.data.get('content_type_id')
            object_id = request.data.get('object_id')
            content = request.data.get('content')
            parent_id = request.data.get('parent_id')
            mentioned_user_ids = self._parse_mentioned_user_ids(
                request.data.get('mentioned_user_ids')
            )

            if not content_type_id or not object_id or not content:
                return Response(
                    {'error': 'Missing required parameters: content_type_id, object_id and content'}, status=400)

            # 获取ContentType对象
            content_type = ContentType.objects.get_for_model(Project)
            if str(content_type_id) != str(content_type.pk):
                return Response({'error': 'Invalid content_type_id'}, status=400)
            project_id = int(object_id)
            if not _get_accessible_projects(request.user).filter(pk=project_id).exists():
                return Response({'error': 'Project not found'}, status=404)
            if parent_id and not self.get_queryset().filter(pk=parent_id, object_id=project_id).exists():
                return Response({'error': 'Parent comment does not belong to this project'}, status=400)

            # 创建评论
            comment = Comment.objects.create(
                user=request.user,
                content=content,
                content_type=content_type,
                object_id=project_id,
                parent_id=parent_id
            )

            # 如果是回复，发送通知
            if parent_id:
                self._send_reply_notification(comment)

            self._send_mention_notifications(comment, mentioned_user_ids)

            # 返回创建的评论
            serializer = self.get_serializer(comment)
            return Response(serializer.data, status=201)

        except Exception as e:
            import traceback
            import logging
            logger = logging.getLogger(__name__)
            logger.error(f'[CommentError] {str(e)}')
            logger.error(f'[CommentError] Traceback: {traceback.format_exc()}')
            return Response({'error': str(e)}, status=400)

    def _parse_mentioned_user_ids(self, raw_user_ids):
        if raw_user_ids in (None, '', []):
            return []

        if isinstance(raw_user_ids, str):
            try:
                raw_user_ids = json.loads(raw_user_ids)
            except json.JSONDecodeError:
                raw_user_ids = [raw_user_ids]

        if not isinstance(raw_user_ids, (list, tuple, set)):
            raw_user_ids = [raw_user_ids]

        parsed_ids = []
        for user_id in raw_user_ids:
            try:
                parsed_ids.append(int(user_id))
            except (TypeError, ValueError):
                continue
        return parsed_ids

    def _allowed_project_mention_user_ids(self, comment):
        if comment.content_type.model != 'project':
            return set()

        project = comment.content_object
        if not project:
            return set()

        return set(
            get_project_comment_candidate_users(project).values_list('id', flat=True)
        )

    def _send_mention_notifications(self, comment, mentioned_user_ids):
        allowed_user_ids = self._allowed_project_mention_user_ids(comment)
        target_user_ids = {
            user_id for user_id in mentioned_user_ids
            if user_id in allowed_user_ids and user_id != comment.user_id
        }
        if not target_user_ids:
            return

        from apps.message.services import MessageService

        project = comment.content_object
        snippet = comment.content[:100]
        if len(comment.content) > 100:
            snippet += '...'

        MessageService.send_notification(
            title='项目评论提及通知',
            content=f'{comment.user.username}在项目“{project.name}”的评论中提到了你：\n\n"{snippet}"',
            category_code='comment',
            user_ids=list(target_user_ids),
            sender=comment.user,
            priority=2,
            related_object_type='comment',
            related_object_id=comment.id,
            action_url=f'/project/detail/{project.id}/#comment-{comment.id}',
        )

    def _send_reply_notification(self, comment):
        """发送评论回复通知"""
        try:
            from apps.message.services import MessageService

            parent_comment = comment.parent
            if not parent_comment:
                return

            if parent_comment.user == comment.user:
                return

            snippet = parent_comment.content[:100]
            if len(parent_comment.content) > 100:
                snippet += '...'

            MessageService.send_notification(
                title='评论回复通知',
                content=f'{comment.user.username}回复了你的评论：\n\n"{snippet}"',
                category_code='comment',
                user_ids=[parent_comment.user_id],
                sender=comment.user,
                priority=2,
                related_object_type='comment',
                related_object_id=comment.id,
                action_url=f'/project/detail/{comment.object_id}/#comment-{comment.id}',
            )
        except Exception as e:
            import logging
            logger = logging.getLogger(__name__)
            logger.error(f'[CommentNotificationError] 发送评论通知失败: {str(e)}')

    def update(self, request, *args, **kwargs):
        """更新评论"""
        kwargs.pop('partial', False)
        instance = self.get_object()

        # 检查权限
        if not request.user.is_superuser and instance.user != request.user:
            return Response({'error': '您没有权限修改此评论'}, status=403)

        # 更新内容
        instance.content = request.data.get('content', instance.content)
        instance.save()

        serializer = self.get_serializer(instance)
        return Response(serializer.data)

    def destroy(self, request, *args, **kwargs):
        """删除评论（软删除）"""
        instance = self.get_object()

        # 检查权限
        if not request.user.is_superuser and instance.user != request.user:
            return Response({'error': '您没有权限删除此评论'}, status=403)

        # 软删除
        instance.delete_time = timezone.now()
        instance.save()

        return Response({'message': '评论已删除'}, status=200)

    def perform_create(self, serializer):
        # 自动设置当前用户为评论者
        serializer.save(user=self.request.user)

    @action(detail=False, methods=['get'])
    def by_object(self, request):
        """根据对象获取评论"""
        content_type_param = request.query_params.get('content_type')
        object_id = request.query_params.get('object_id')

        if not content_type_param or not object_id:
            return Response(
                {'error': 'Missing required parameters: content_type and object_id'}, status=400)

        try:
            content_type = ContentType.objects.get_for_model(Project)
            if content_type_param.lower() not in {'project', str(content_type.pk)}:
                return Response({'error': 'Invalid content_type'}, status=400)
            project_id = int(object_id)
            if not _get_accessible_projects(request.user).filter(pk=project_id).exists():
                return Response({'error': 'Project not found'}, status=404)

            # 获取根评论（没有父评论的评论）
            comments = self.get_queryset().filter(
                object_id=project_id, parent__isnull=True,
            ).order_by('-create_time')

            serializer = self.get_serializer(comments, many=True)
            return Response(serializer.data)
        except ContentType.DoesNotExist:
            return Response({'error': 'Invalid content_type'}, status=400)
        except ValueError:
            return Response({'error': 'Invalid object_id format'}, status=400)
        except Exception as e:
            return Response({'error': str(e)}, status=400)

    @action(detail=False, methods=['get'])
    def mention_candidates(self, request):
        content_type_param = request.query_params.get('content_type')
        object_id = request.query_params.get('object_id')

        if not content_type_param or not object_id:
            return Response(
                {'error': 'Missing required parameters: content_type and object_id'},
                status=400,
            )

        try:
            if content_type_param.isdigit():
                content_type = ContentType.objects.get(id=int(content_type_param))
            else:
                content_type = ContentType.objects.get(model=content_type_param.lower())

            if content_type.model != 'project':
                return Response({'error': 'Mention candidates only support project comments'}, status=400)

            project = _get_accessible_projects(request.user).get(id=int(object_id))
            users = get_project_comment_candidate_users(project)
            results = [
                {
                    'id': user.id,
                    'username': user.username,
                    'name': getattr(user, 'name', '') or '',
                    'display_name': getattr(user, 'name', '') or user.username,
                }
                for user in users
            ]
            return Response({'results': results})
        except ContentType.DoesNotExist:
            return Response({'error': 'Invalid content_type'}, status=400)
        except Project.DoesNotExist:
            return Response({'error': 'Invalid object_id'}, status=404)
        except ValueError:
            return Response({'error': 'Invalid object_id format'}, status=400)
        except Exception as exc:
            return Response({'error': str(exc)}, status=400)

    @action(detail=False, methods=['get'])
    def notification_state(self, request):
        object_id = request.query_params.get('object_id')
        if not object_id:
            return Response({'error': 'Missing required parameter: object_id'}, status=400)

        try:
            project = _get_accessible_projects(request.user).get(id=int(object_id))
            unread_relations = MessageUserRelation.objects.filter(
                user=request.user,
                is_read=False,
                message__category__code='comment',
            )
        except ValueError:
            return Response({'error': 'Invalid object_id format'}, status=400)
        except Project.DoesNotExist:
            return Response({'error': 'Invalid object_id'}, status=404)

        project_prefix = f'/project/detail/{project.id}/'
        unread_relations = unread_relations.filter(
            message__action_url__startswith=project_prefix
        ).select_related('message').order_by('-message__created_at')

        latest_relation = unread_relations.first()
        latest_payload = None
        if latest_relation:
            latest_payload = {
                'message_id': latest_relation.message_id,
                'related_object_id': latest_relation.message.related_object_id,
                'title': latest_relation.message.title,
                'action_url': latest_relation.message.action_url,
            }

        return Response({
            'has_unread': unread_relations.exists(),
            'unread_count': unread_relations.count(),
            'latest': latest_payload,
        })
