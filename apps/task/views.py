from django.shortcuts import render, get_object_or_404
from django.views import View
from django.http import JsonResponse
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Q, Sum
from django.db import models
from django.utils import timezone
from apps.project.models import Task, WorkHour, Project
from django.contrib.auth import get_user_model
from apps.user.department_scope import filter_employees_by_department
from apps.customer.crm.permissions import authorized_department_ids

User = get_user_model()
DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100


def visible_tasks(user):
    tasks = Task.objects.filter(delete_time__isnull=True)
    if user.is_superuser:
        return tasks
    department_ids = authorized_department_ids(user)
    return tasks.filter(Q(creator=user) | Q(assignee=user) | Q(participants=user)
                        | Q(project__creator=user) | Q(project__manager=user)
                        | Q(project__members=user) | Q(project__department_id__in=department_ids)).distinct()


def assignable_projects(user):
    projects = Project.objects.filter(delete_time__isnull=True)
    if user.is_superuser:
        return projects
    department_ids = authorized_department_ids(user)
    return projects.filter(
        Q(creator=user) | Q(manager=user) | Q(members=user) |
        Q(department_id__in=department_ids),
    ).distinct()


def visible_employees(user):
    employees = User.objects.filter(is_active=True, status=1)
    return filter_employees_by_department(employees, user) | employees.filter(pk=user.pk)


def get_pagination_params(request, default_limit=DEFAULT_PAGE_SIZE):
    def parse_positive_int(value, default, maximum=None):
        try:
            value = int(value)
        except (TypeError, ValueError):
            return default
        if value < 1:
            return default
        return min(value, maximum) if maximum else value

    return (
        parse_positive_int(request.GET.get('page'), 1),
        parse_positive_int(request.GET.get('limit'), default_limit, MAX_PAGE_SIZE),
    )


class TaskListView(LoginRequiredMixin, View):
    login_url = '/user/login/'

    def get(self, request):
        # 检查是否是Ajax请求数据
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return self.get_data_list(request)

        try:
            projects = assignable_projects(request.user)
            users = visible_employees(request.user)
            return render(request, 'project/list.html', {
                'projects': projects,
                'users': users
            })
        except Exception as e:
            return render(request, 'project/list.html', {
                'projects': [],
                'users': []
            })

    def get_data_list(self, request):
        try:
            # 获取查询参数
            page, limit = get_pagination_params(request)
            status = request.GET.get('status', '')
            priority = request.GET.get('priority', '')
            project_id = request.GET.get('project_id', '')
            assignee_id = request.GET.get('assignee_id', '')
            keywords = request.GET.get('keywords', '')
            tab = request.GET.get('tab', '0')  # 选项卡筛选

            # 构建查询条件
            queryset = Task.objects.filter(delete_time__isnull=True)

            # 根据选项卡筛选
            if tab == '1':  # 我创建的
                queryset = queryset.filter(creator=request.user)
            elif tab == '2':  # 分配给我的
                queryset = queryset.filter(assignee=request.user)
            elif tab == '3':  # 我参与的
                queryset = queryset.filter(participants=request.user)
            elif tab == '4':  # 已逾期的
                queryset = queryset.filter(
                    end_date__lt=timezone.now().date(),
                    status__in=[1, 2]  # 未开始或进行中
                )

            # 状态筛选
            if status:
                queryset = queryset.filter(status=status)

            # 优先级筛选
            if priority:
                queryset = queryset.filter(priority=priority)

            # 项目筛选
            if project_id:
                queryset = queryset.filter(project_id=project_id)

            # 负责人筛选
            if assignee_id:
                queryset = queryset.filter(assignee_id=assignee_id)

            # 关键词搜索
            if keywords:
                queryset = queryset.filter(
                    Q(title__icontains=keywords) |
                    Q(description__icontains=keywords)
                )

            # 权限过滤 - 只显示用户相关的任务
            if not request.user.is_superuser:
                queryset = queryset.filter(
                    Q(creator=request.user) |
                    Q(assignee=request.user) |
                    Q(participants=request.user) |
                    Q(project__creator=request.user) |
                    Q(project__manager=request.user) |
                    Q(project__members=request.user)
                ).distinct()

            # 分页
            total = queryset.count()
            start = (page - 1) * limit
            end = start + limit
            tasks = queryset.select_related(
                'project', 'assignee', 'creator')[start:end]

            # 构建返回数据
            data_list = []
            for task in tasks:
                data_list.append({
                    'id': task.id,
                    'title': task.title,
                    'description': task.description[:100] + '...' if len(task.description) > 100 else task.description,
                    'status': task.status,
                    'status_display': task.status_display,
                    'priority': task.priority,
                    'priority_display': task.priority_display,
                    'progress': task.progress,
                    'project_name': task.project.name if task.project else '无项目',
                    'assignee_name': task.assignee.username if task.assignee else '未分配',
                    'creator_name': task.creator.username if task.creator else '',
                    'start_date': task.start_date.strftime('%Y-%m-%d') if task.start_date else '',
                    'end_date': task.end_date.strftime('%Y-%m-%d') if task.end_date else '',
                    'estimated_hours': task.estimated_hours,
                    'actual_hours': task.actual_hours,
                    'is_overdue': task.is_overdue,
                    'create_time': task.create_time.strftime('%Y-%m-%d %H:%M')
                })

            return JsonResponse({
                'code': 0,
                'msg': 'success',
                'count': total,
                'data': data_list
            })
        except Exception as e:
            return JsonResponse({
                'code': 1,
                'msg': f'获取数据失败: {str(e)}',
                'count': 0,
                'data': []
            })


class WorkHourListView(LoginRequiredMixin, View):
    login_url = '/user/login/'

    def get(self, request):
        # 检查是否是Ajax请求数据
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return self.get_data_list(request)

        try:
            tasks = visible_tasks(request.user)
            users = visible_employees(request.user)
            return render(request, 'project/workhour.html', {
                'tasks': tasks,
                'users': users
            })
        except Exception as e:
            return render(request, 'project/workhour.html', {
                'tasks': [],
                'users': []
            })

    def get_data_list(self, request):
        try:
            # 获取查询参数
            page, limit = get_pagination_params(request)
            user_id = request.GET.get('user_id', '')
            task_id = request.GET.get('task_id', '')
            start_date = request.GET.get('start_date', '')
            end_date = request.GET.get('end_date', '')

            # 构建查询条件
            queryset = WorkHour.objects.all()

            # 用户筛选
            if user_id:
                queryset = queryset.filter(user_id=user_id)

            # 任务筛选
            if task_id:
                queryset = queryset.filter(task_id=task_id)

            # 日期范围筛选
            if start_date:
                queryset = queryset.filter(work_date__gte=start_date)
            if end_date:
                queryset = queryset.filter(work_date__lte=end_date)

            # 权限过滤 - 只显示用户相关的工时记录
            if not request.user.is_superuser:
                queryset = queryset.filter(
                    Q(user=request.user) |
                    Q(task__assignee=request.user) |
                    Q(task__creator=request.user) |
                    Q(task__project__manager=request.user)
                ).distinct()

            # 分页
            total = queryset.count()
            start = (page - 1) * limit
            end = start + limit
            work_hours = queryset.select_related(
                'user', 'task__project')[start:end]

            # 构建返回数据
            data_list = []
            for wh in work_hours:
                data_list.append({
                    'id': wh.id,
                    'user_name': wh.user.username,
                    'task_title': wh.task.title,
                    'project_name': wh.task.project.name if wh.task.project else '无项目',
                    'work_date': wh.work_date.strftime('%Y-%m-%d'),
                    'hours': str(wh.hours),
                    'description': wh.description,
                    'create_time': wh.create_time.strftime('%Y-%m-%d %H:%M')
                })

            return JsonResponse({
                'code': 0,
                'msg': 'success',
                'count': total,
                'data': data_list
            })
        except Exception as e:
            return JsonResponse({
                'code': 1,
                'msg': f'获取数据失败: {str(e)}',
                'count': 0,
                'data': []
            })


class TaskAddView(LoginRequiredMixin, View):
    """新增任务视图"""
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request):
        projects = assignable_projects(request.user)
        current_project = projects.filter(pk=request.GET.get('project_id')).first()
        users = visible_employees(request.user)

        return render(request, 'project/task_form.html', {
            'projects': projects,
            'users': users,
            'is_edit': False,
            'current_project': current_project,
        })

    def dispatch(self, request, *args, **kwargs):
        """重写dispatch方法，确保next参数包含完整的URL（包括query_string）"""
        if not request.user.is_authenticated:
            login_url = self.get_login_url()
            next_url = request.get_full_path()  # 获取完整的URL，包括query_string
            return self.redirect_to_login(
                next_url, login_url, self.redirect_field_name)
        return super().dispatch(request, *args, **kwargs)

    def post(self, request):
        try:
            # 获取表单数据
            title = request.POST.get('title')
            description = request.POST.get('description', '')
            project_id = request.POST.get('project_id')
            assignee_id = request.POST.get('assignee_id')
            start_date = request.POST.get('start_date')
            end_date = request.POST.get('end_date')
            estimated_hours = request.POST.get('estimated_hours', 0)
            priority = request.POST.get('priority', 2)

            project = None
            if project_id:
                project = assignable_projects(request.user).filter(pk=project_id).first()
                if project is None:
                    return JsonResponse({'code': 1, 'msg': '所选项目不存在或已停用'})

            assignee = None
            if assignee_id:
                assignee = visible_employees(request.user).filter(pk=assignee_id).first()
                if assignee is None:
                    return JsonResponse({'code': 1, 'msg': '所选负责人不存在或已停用'})

            participant_ids = [
                value.strip() for value in request.POST.get('participant_ids', '').split(',')
                if value.strip()
            ]
            if participant_ids and visible_employees(request.user).filter(
                    pk__in=participant_ids).count() != len(set(participant_ids)):
                return JsonResponse({'code': 1, 'msg': '参与人员中包含不存在或已停用的员工'})

            # 验证必填字段
            if not all([title, start_date, end_date]):
                return JsonResponse({'code': 1, 'msg': '请填写标题、开始日期和结束日期'})

            # 创建任务
            task = Task.objects.create(
                title=title,
                description=description,
                project=project,
                assignee=assignee,
                start_date=start_date,
                end_date=end_date,
                estimated_hours=estimated_hours,
                priority=priority,
                creator=request.user
            )

            # 添加参与人员
            task.participants.set(participant_ids)

            return JsonResponse(
                {'code': 0, 'msg': '任务创建成功', 'data': {'id': task.id}})

        except Exception as e:
            return JsonResponse({'code': 1, 'msg': f'创建失败: {str(e)}'})


class TaskEditView(LoginRequiredMixin, View):
    """编辑任务视图"""
    login_url = '/user/login/'

    def get(self, request, task_id):
        task = get_object_or_404(Task, id=task_id, delete_time__isnull=True)

        # 检查权限
        if not self.has_permission(request.user, task):
            return JsonResponse({'code': 1, 'msg': '没有权限编辑此任务'})

        projects = Project.objects.filter(pk=task.project_id)
        users = visible_employees(request.user) | User.objects.filter(
            Q(pk=task.assignee_id) | Q(pk__in=task.participants.values('pk')))
        return render(request, 'project/task_form.html', {
            'task': task,
            'projects': projects,
            'users': users,
            'is_edit': True,
            'selected_users': task.participants.all(),
        })

    def post(self, request, task_id):
        task = get_object_or_404(Task, id=task_id, delete_time__isnull=True)

        # 检查权限
        if not self.has_permission(request.user, task):
            return JsonResponse({'code': 1, 'msg': '没有权限编辑此任务'})

        try:
            # 获取表单数据
            title = request.POST.get('title')
            description = request.POST.get('description', '')
            project_id = request.POST.get('project_id')
            assignee_id = request.POST.get('assignee_id')
            start_date = request.POST.get('start_date')
            end_date = request.POST.get('end_date')
            estimated_hours = request.POST.get('estimated_hours', 0)
            priority = request.POST.get('priority', 2)
            status = request.POST.get('status', task.status)
            progress = request.POST.get('progress', task.progress)

            if project_id and str(project_id) != str(task.project_id):
                return JsonResponse({'code': 1, 'msg': '编辑任务时不能更换所属项目'})
            if project_id:
                project = Project.objects.filter(
                    pk=project_id, delete_time__isnull=True).first()
                if project is None and str(project_id) == str(task.project_id):
                    project = task.project
                if project is None:
                    return JsonResponse({'code': 1, 'msg': '所选项目不存在或已停用'})
            else:
                project = task.project

            assignee = None
            if assignee_id:
                assignee = visible_employees(request.user).filter(pk=assignee_id).first()
                if assignee is None and str(assignee_id) == str(task.assignee_id):
                    assignee = task.assignee
                if assignee is None:
                    return JsonResponse({'code': 1, 'msg': '所选负责人不存在或已停用'})

            participant_ids = [
                value.strip() for value in request.POST.get('participant_ids', '').split(',')
                if value.strip()
            ]
            eligible = visible_employees(request.user) | User.objects.filter(pk__in=task.participants.values('pk'))
            if participant_ids and eligible.filter(pk__in=participant_ids).distinct().count() != len(set(participant_ids)):
                return JsonResponse({'code': 1, 'msg': '参与人员中包含不存在或已停用的员工'})

            # 验证必填字段
            if not all([title, start_date, end_date]):
                return JsonResponse({'code': 1, 'msg': '请填写标题、开始日期和结束日期'})

            # 更新任务
            task.title = title
            task.description = description
            task.project = project
            task.assignee = assignee
            task.start_date = start_date
            task.end_date = end_date
            task.estimated_hours = estimated_hours
            task.priority = priority
            task.status = status
            task.progress = progress
            task.save()

            # 更新参与人员
            task.participants.set(participant_ids)

            return JsonResponse({'code': 0, 'msg': '任务更新成功'})

        except Exception as e:
            return JsonResponse({'code': 1, 'msg': f'更新失败: {str(e)}'})

    def has_permission(self, user, task):
        """检查用户是否有权限编辑任务"""
        if user.is_superuser:
            return True
        return (
            task.creator == user or
            task.assignee == user or
            user in task.participants.all() or
            (task.project and task.project.manager == user)
        )


class TaskDeleteView(LoginRequiredMixin, View):
    """删除任务视图"""
    login_url = '/user/login/'

    def post(self, request, task_id):
        task = get_object_or_404(Task, id=task_id, delete_time__isnull=True)

        # 检查权限
        if not self.has_permission(request.user, task):
            return JsonResponse({'code': 1, 'msg': '没有权限删除此任务'})

        try:
            # 软删除
            task.delete_time = timezone.now()
            task.save()

            return JsonResponse({'code': 0, 'msg': '任务删除成功'})

        except Exception as e:
            return JsonResponse({'code': 1, 'msg': f'删除失败: {str(e)}'})

    def has_permission(self, user, task):
        """检查用户是否有权限删除任务"""
        if user.is_superuser:
            return True
        return (
            task.creator == user or
            (task.project and task.project.creator == user)
        )


class TaskDetailView(LoginRequiredMixin, View):
    """任务详情视图"""
    login_url = '/user/login/'

    def get(self, request, task_id):
        task = get_object_or_404(Task, id=task_id, delete_time__isnull=True)

        # 检查权限
        if not self.has_permission(request.user, task):
            return JsonResponse({'code': 1, 'msg': '没有权限查看此任务'})

        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            # Ajax请求返回JSON数据
            return JsonResponse({
                'code': 0,
                'msg': 'success',
                'data': {
                    'id': task.id,
                    'title': task.title,
                    'description': task.description,
                    'status': task.status,
                    'status_display': task.status_display,
                    'priority': task.priority,
                    'priority_display': task.priority_display,
                    'progress': task.progress,
                    'project_name': task.project.name if task.project else '无项目',
                    'assignee_name': task.assignee.username if task.assignee else '未分配',
                    'creator_name': task.creator.username if task.creator else '',
                    'start_date': task.start_date.strftime('%Y-%m-%d') if task.start_date else '',
                    'end_date': task.end_date.strftime('%Y-%m-%d') if task.end_date else '',
                    'estimated_hours': task.estimated_hours,
                    'actual_hours': task.actual_hours,
                    'is_overdue': task.is_overdue,
                    'create_time': task.create_time.strftime('%Y-%m-%d %H:%M')
                }
            })

        # 普通请求返回HTML页面
        work_hours = task.work_hours.all()[:10]
        return render(request, 'project/task_detail.html', {
            'task': task,
            'work_hours': work_hours
        })

    def has_permission(self, user, task):
        """检查用户是否有权限查看任务"""
        if user.is_superuser:
            return True
        return (
            task.creator == user or
            task.assignee == user or
            user in task.participants.all() or
            (task.project and (
                task.project.creator == user or
                task.project.manager == user or
                user in task.project.members.all()
            ))
        )


class WorkHourAddView(LoginRequiredMixin, View):
    """新增工时记录视图"""
    login_url = '/user/login/'

    def get(self, request):
        tasks = visible_tasks(request.user)
        users = visible_employees(request.user)
        return render(request, 'project/workhour_form.html', {
            'tasks': tasks,
            'users': users,
            'is_edit': False
        })

    def post(self, request):
        try:
            # 获取表单数据
            task_id = request.POST.get('task_id')
            user_id = request.POST.get('user_id', request.user.id)
            work_date = request.POST.get('work_date')
            hours = request.POST.get('hours')
            description = request.POST.get('description', '')

            # 验证必填字段
            if not all([task_id, work_date, hours]):
                return JsonResponse({'code': 1, 'msg': '请填写任务、工作日期和工作时长'})

            if not (visible_tasks(request.user).filter(pk=task_id).exists()
                    and visible_employees(request.user).filter(pk=user_id).exists()):
                return JsonResponse({'code': 403, 'msg': '任务或员工不在可操作范围内'}, status=403)

            # 创建工时记录
            work_hour = WorkHour.objects.create(
                task_id=task_id,
                user_id=user_id,
                work_date=work_date,
                hours=hours,
                description=description
            )

            # 更新任务的实际工时
            task = work_hour.task
            task.actual_hours = task.work_hours.aggregate(
                total=models.Sum('hours')
            )['total'] or 0
            task.save()

            return JsonResponse(
                {'code': 0, 'msg': '工时记录创建成功', 'data': {'id': work_hour.id}})

        except Exception as e:
            return JsonResponse({'code': 1, 'msg': f'创建失败: {str(e)}'})


class WorkHourEditView(LoginRequiredMixin, View):
    """编辑工时记录视图"""
    login_url = '/user/login/'

    def get(self, request, workhour_id):
        work_hour = get_object_or_404(WorkHour, id=workhour_id)

        # 检查权限
        if not self.has_permission(request.user, work_hour):
            return JsonResponse({'code': 1, 'msg': '没有权限编辑此工时记录'})

        tasks = visible_tasks(request.user) | Task.objects.filter(pk=work_hour.task_id).distinct()
        users = visible_employees(request.user) | User.objects.filter(pk=work_hour.user_id)

        return render(request, 'project/workhour_form.html', {
            'work_hour': work_hour,
            'tasks': tasks,
            'users': users,
            'is_edit': True
        })

    def post(self, request, workhour_id):
        work_hour = get_object_or_404(WorkHour, id=workhour_id)

        # 检查权限
        if not self.has_permission(request.user, work_hour):
            return JsonResponse({'code': 1, 'msg': '没有权限编辑此工时记录'})

        try:
            # 获取表单数据
            task_id = request.POST.get('task_id')
            user_id = request.POST.get('user_id')
            work_date = request.POST.get('work_date')
            hours = request.POST.get('hours')
            description = request.POST.get('description', '')

            # 验证必填字段
            if not all([task_id, work_date, hours]):
                return JsonResponse({'code': 1, 'msg': '请填写任务、工作日期和工作时长'})

            if ((str(task_id) != str(work_hour.task_id) and not visible_tasks(request.user).filter(pk=task_id).exists())
                    or (str(user_id) != str(work_hour.user_id) and not visible_employees(request.user).filter(pk=user_id).exists())):
                return JsonResponse({'code': 403, 'msg': '任务或员工不在可操作范围内'}, status=403)
            old_task = work_hour.task

            # 更新工时记录
            work_hour.task_id = task_id
            work_hour.user_id = user_id
            work_hour.work_date = work_date
            work_hour.hours = hours
            work_hour.description = description
            work_hour.save()

            # 更新旧任务的实际工时
            if old_task:
                old_task.actual_hours = old_task.work_hours.aggregate(
                    total=models.Sum('hours')
                )['total'] or 0
                old_task.save()

            # 更新新任务的实际工时
            new_task = work_hour.task
            if new_task and new_task != old_task:
                new_task.actual_hours = new_task.work_hours.aggregate(
                    total=models.Sum('hours')
                )['total'] or 0
                new_task.save()

            return JsonResponse({'code': 0, 'msg': '工时记录更新成功'})

        except Exception as e:
            return JsonResponse({'code': 1, 'msg': f'更新失败: {str(e)}'})

    def has_permission(self, user, work_hour):
        """检查用户是否有权限编辑工时记录"""
        if user.is_superuser:
            return True
        return (
            work_hour.user == user or
            work_hour.task.assignee == user or
            work_hour.task.creator == user or
            (work_hour.task.project and work_hour.task.project.manager == user)
        )


class WorkHourDeleteView(LoginRequiredMixin, View):
    """删除工时记录视图"""
    login_url = '/user/login/'

    def post(self, request, workhour_id):
        work_hour = get_object_or_404(WorkHour, id=workhour_id)

        # 检查权限
        if not self.has_permission(request.user, work_hour):
            return JsonResponse({'code': 1, 'msg': '没有权限删除此工时记录'})

        try:
            task = work_hour.task

            # 删除工时记录
            work_hour.delete()

            # 更新任务的实际工时
            if task:
                task.actual_hours = task.work_hours.aggregate(
                    total=models.Sum('hours')
                )['total'] or 0
                task.save()

            return JsonResponse({'code': 0, 'msg': '工时记录删除成功'})

        except Exception as e:
            return JsonResponse({'code': 1, 'msg': f'删除失败: {str(e)}'})

    def has_permission(self, user, work_hour):
        """检查用户是否有权限删除工时记录"""
        if user.is_superuser:
            return True
        return (
            work_hour.user == user or
            work_hour.task.creator == user or
            (work_hour.task.project and work_hour.task.project.creator == user)
        )


class WorkHourStatsView(LoginRequiredMixin, View):
    """工时统计视图"""
    login_url = '/user/login/'

    def get(self, request):
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return self.get_stats_data(request)

        try:
            tasks = visible_tasks(request.user)
            users = visible_employees(request.user)
            return render(request, 'project/workhour_stats.html', {
                'tasks': tasks,
                'users': users
            })
        except Exception as e:
            return render(request, 'project/workhour_stats.html', {
                'tasks': [],
                'users': []
            })

    def get_stats_data(self, request):
        try:
            stats_type = request.GET.get('type', 'overview')
            start_date = request.GET.get('start_date', '')
            end_date = request.GET.get('end_date', '')
            user_id = request.GET.get('user_id', '')
            project_id = request.GET.get('project_id', '')

            base_query = WorkHour.objects.all()

            if start_date:
                base_query = base_query.filter(work_date__gte=start_date)
            if end_date:
                base_query = base_query.filter(work_date__lte=end_date)
            if user_id:
                base_query = base_query.filter(user_id=user_id)
            if project_id:
                base_query = base_query.filter(task__project_id=project_id)

            if not request.user.is_superuser:
                base_query = base_query.filter(
                    models.Q(user=request.user) |
                    models.Q(task__assignee=request.user) |
                    models.Q(task__creator=request.user) |
                    models.Q(task__project__manager=request.user)
                ).distinct()

            if stats_type == 'overview':
                total_hours = base_query.aggregate(
                    total=Sum('hours'))['total'] or 0
                total_records = base_query.count()
                total_users = base_query.values('user').distinct().count()
                total_tasks = base_query.values('task').distinct().count()

                return JsonResponse({
                    'code': 0,
                    'msg': 'success',
                    'data': {
                        'total_hours': float(total_hours),
                        'total_records': total_records,
                        'total_users': total_users,
                        'total_tasks': total_tasks
                    }
                })

            elif stats_type == 'by_user':
                user_stats = base_query.values(
                    'user__id',
                    'user__username'
                ).annotate(
                    total_hours=Sum('hours'),
                    task_count=models.Count('task', distinct=True),
                    record_count=models.Count('id')
                ).order_by('-total_hours')[:20]

                data_list = []
                for item in user_stats:
                    data_list.append({
                        'user_id': item['user__id'],
                        'user_name': item['user__username'],
                        'total_hours': float(item['total_hours']),
                        'task_count': item['task_count'],
                        'record_count': item['record_count']
                    })

                return JsonResponse({
                    'code': 0,
                    'msg': 'success',
                    'data': data_list
                })

            elif stats_type == 'by_project':
                project_stats = base_query.values(
                    'task__project__id',
                    'task__project__name'
                ).annotate(
                    total_hours=Sum('hours'),
                    task_count=models.Count('task', distinct=True),
                    user_count=models.Count('user', distinct=True),
                    record_count=models.Count('id')
                ).order_by('-total_hours')[:20]

                data_list = []
                for item in project_stats:
                    if item['task__project__id']:
                        data_list.append({
                            'project_id': item['task__project__id'],
                            'project_name': item['task__project__name'] or '无项目',
                            'total_hours': float(item['total_hours']),
                            'task_count': item['task_count'],
                            'user_count': item['user_count'],
                            'record_count': item['record_count']
                        })

                return JsonResponse({
                    'code': 0,
                    'msg': 'success',
                    'data': data_list
                })

            elif stats_type == 'by_task':
                task_stats = base_query.values(
                    'task__id',
                    'task__title'
                ).annotate(
                    total_hours=Sum('hours'),
                    user_count=models.Count('user', distinct=True),
                    record_count=models.Count('id')
                ).order_by('-total_hours')[:20]

                data_list = []
                for item in task_stats:
                    data_list.append({
                        'task_id': item['task__id'],
                        'task_title': item['task__title'],
                        'total_hours': float(item['total_hours']),
                        'user_count': item['user_count'],
                        'record_count': item['record_count']
                    })

                return JsonResponse({
                    'code': 0,
                    'msg': 'success',
                    'data': data_list
                })

            elif stats_type == 'by_month':
                from django.db import functions

                monthly_stats = base_query.annotate(
                    month=functions.TruncMonth('work_date')
                ).values('month').annotate(
                    total_hours=Sum('hours'),
                    record_count=models.Count('id')
                ).order_by('month')[:12]

                data_list = []
                for item in monthly_stats:
                    data_list.append({
                        'month': item['month'].strftime('%Y-%m') if item['month'] else '',
                        'total_hours': float(item['total_hours']),
                        'record_count': item['record_count']
                    })

                return JsonResponse({
                    'code': 0,
                    'msg': 'success',
                    'data': data_list
                })

            else:
                return JsonResponse({
                    'code': 1,
                    'msg': '未知统计类型'
                })

        except Exception as e:
            return JsonResponse({
                'code': 1,
                'msg': f'获取统计数据失败: {str(e)}',
                'data': []
            })
