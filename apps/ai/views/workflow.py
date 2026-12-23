from ._base import *  # noqa: F401,F403


# AI工作流视图
class WorkflowAccessMixin:
    workflow_permission = 'view'

    def get_queryset(self):
        from ..models import WorkflowPermission
        queryset = super().get_queryset()
        user = self.request.user
        if user.is_superuser:
            return queryset
        from ..services.workflow_permission_security import permission_service
        roles = [role for role, permissions in permission_service.role_permissions.items() if self.workflow_permission in permissions]
        shared = WorkflowPermission.objects.filter(user_id=user.pk, is_active=True, role__in=roles).values('workflow_id')
        visible = Q(owner=user) | Q(created_by=user) | Q(pk__in=shared)
        if self.workflow_permission == 'view':
            visible |= Q(is_public=True)
        return queryset.filter(visible)


class AIWorkflowListView(
        WorkflowAccessMixin,
        LoginRequiredMixin,
        PermissionRequiredMixin,
        ListView):
    model = AIWorkflow
    template_name = 'ai/workflow_list.html'
    context_object_name = 'workflows'
    permission_required = 'ai.view_aiworkflow'
    paginate_by = 10

    def get_queryset(self):
        return super().get_queryset().select_related(
            'owner', 'created_by').order_by('-created_at')

    def get(self, request, *args, **kwargs):
        # 检查是否为AJAX请求
        # 只通过X-Requested-With头判断，避免accepts导致的问题
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            # 处理AJAX请求，返回JSON数据
            queryset = self.get_queryset()
            paginator = Paginator(queryset, self.paginate_by)

            page = request.GET.get('page')
            objects = paginator.get_page(page)

            # 构造Layui表格需要的数据格式
            data = {
                "code": 0,
                "msg": "",
                "count": paginator.count,
                "data": [
                    {
                        "id": obj.id,
                        "name": obj.name,
                        "status": obj.status,
                        "created_by__name": obj.created_by.name if obj.created_by and hasattr(
                            obj.created_by,
                            'name') else '',
                        "created_at": obj.created_at.strftime('%Y-%m-%d %H:%M:%S')} for obj in objects]}

            return JsonResponse(data)
        else:
            # 处理HTML请求，返回完整页面
            return super().get(request, *args, **kwargs)


class AIWorkflowCreateView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        CreateView):
    model = AIWorkflow
    form_class = AIWorkflowForm
    template_name = 'ai/workflow_form.html'
    permission_required = 'ai.add_aiworkflow'
    success_url = reverse_lazy('ai:workflow_list')

    def form_valid(self, form):
        self.object = WorkflowService().create_workflow(
            name=form.cleaned_data['name'], description=form.cleaned_data.get('description', ''),
            owner=self.request.user, workflow_data={'is_public': form.cleaned_data.get('is_public', False)})
        messages.success(self.request, 'AI工作流创建成功')
        return redirect(self.get_success_url())


class AIWorkflowUpdateView(
        WorkflowAccessMixin,
        LoginRequiredMixin,
        PermissionRequiredMixin,
        UpdateView):
    model = AIWorkflow
    form_class = AIWorkflowForm
    template_name = 'ai/workflow_form.html'
    permission_required = 'ai.change_aiworkflow'
    workflow_permission = 'edit'
    success_url = reverse_lazy('ai:workflow_list')

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, 'AI工作流更新成功')
        return response

    def post(self, request, *args, **kwargs):
        """处理AJAX请求保存工作流节点数据"""
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            try:
                workflow = self.get_object()
                data = json.loads(request.body)

                nodes_data = data.get('nodes', [])
                connections_data = data.get('connections', [])

                service = WorkflowService()
                service.update_workflow_nodes(
                    workflow.id, nodes_data, connections_data)

                return JsonResponse({
                    'status': 'success',
                    'message': '工作流保存成功',
                    'node_count': len(nodes_data),
                    'connection_count': len(connections_data)
                })
            except json.JSONDecodeError:
                return JsonResponse({
                    'status': 'error',
                    'message': '无效的JSON数据'
                }, status=400)
            except (ValueError, ValidationError) as exc:
                return JsonResponse({'status': 'error', 'message': str(exc)}, status=400)
            except Exception as e:
                logger.error(f'保存工作流失败: {e}', exc_info=True)
                return JsonResponse({
                    'status': 'error',
                    'message': '工作流保存失败，请稍后重试'
                }, status=500)

        return super().post(request, *args, **kwargs)


class AIWorkflowDeleteView(
        WorkflowAccessMixin,
        LoginRequiredMixin,
        PermissionRequiredMixin,
        DeleteView):
    model = AIWorkflow
    permission_required = 'ai.delete_aiworkflow'
    workflow_permission = 'delete'

    def delete(self, request, *args, **kwargs):
        workflow = self.get_object()
        workflow_name = workflow.name

        try:
            workflow.delete()
            return JsonResponse({
                'success': True,
                'message': f'工作流 "{workflow_name}" 删除成功'
            })
        except Exception as e:
            logger.error(f'删除工作流失败: {str(e)}')
            return JsonResponse({
                'success': False,
                'message': '删除失败，请稍后重试'
            }, status=500)

    def post(self, request, *args, **kwargs):
        return self.delete(request, *args, **kwargs)


class AIWorkflowDesignerView(
        WorkflowAccessMixin,
        LoginRequiredMixin,
        PermissionRequiredMixin,
        DetailView):
    model = AIWorkflow
    template_name = 'ai/workflow_designer.html'
    permission_required = 'ai.change_aiworkflow'
    workflow_permission = 'edit'
    context_object_name = 'workflow'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['nodes'] = self.object.nodes.all()
        context['connections'] = self.object.connections.all()
        return context


class AIWorkflowPublishView(
        WorkflowAccessMixin,
        LoginRequiredMixin,
        PermissionRequiredMixin,
        UpdateView):
    model = AIWorkflow
    fields = ['status']
    permission_required = 'ai.change_aiworkflow'
    workflow_permission = 'edit'

    def post(self, request, *args, **kwargs):
        workflow = self.get_object()
        from ..services.enhanced_workflow_engine import workflow_engine
        try:
            workflow_engine.validate_workflow(workflow)
        except ValueError as exc:
            return JsonResponse({'status': 'error', 'message': str(exc)}, status=400)

        workflow.status = 'published'
        workflow.save()

        return JsonResponse({
            'status': 'success',
            'message': '发布成功'
        })


class AIWorkflowDetailView(
        WorkflowAccessMixin,
        LoginRequiredMixin,
        PermissionRequiredMixin,
        DetailView):
    model = AIWorkflow
    template_name = 'ai/workflow_detail.html'
    permission_required = 'ai.view_aiworkflow'
    context_object_name = 'workflow'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['nodes'] = self.object.nodes.all()
        context['connections'] = self.object.connections.all()
        return context


class AIWorkflowJsonDetailView(LoginRequiredMixin, WorkflowAccessMixin, DetailView):
    """工作流JSON详情API，用于工作流设计器数据加载"""
    model = AIWorkflow

    def get(self, request, *args, **kwargs):
        try:
            workflow = self.get_object()

            if not workflow.is_public:
                if not request.user.is_authenticated:
                    return JsonResponse({
                        'status': 'error',
                        'message': '请先登录'
                    }, status=401)

            nodes = workflow.nodes.all()
            connections = workflow.connections.all()

            def parse_config(config):
                if config is None:
                    return {}
                if isinstance(config, str):
                    try:
                        return json.loads(config)
                    except BaseException:
                        return {}
                return config if isinstance(config, dict) else {}

            nodes_data = []
            for node in nodes:
                node_data = {
                    'id': str(node.id),
                    'name': node.name,
                    'type': node.node_type or 'basic',
                    'x': int(node.position_x) if node.position_x else 100,
                    'y': int(node.position_y) if node.position_y else 200,
                    'config': parse_config(node.config)
                }
                nodes_data.append(node_data)

            connections_data = []
            for conn in connections:
                conn_data = {
                    'id': str(
                        conn.id),
                    'source': str(
                        conn.source_node_id) if conn.source_node_id else None,
                    'target': str(
                        conn.target_node_id) if conn.target_node_id else None,
                    'source_handle': conn.source_handle or 'output',
                    'target_handle': conn.target_handle or 'input',
                    'config': parse_config(
                        conn.config)}
                connections_data.append(conn_data)

            return JsonResponse({
                'status': 'success',
                'workflow': {
                    'id': str(workflow.id),
                    'name': workflow.name,
                    'description': workflow.description or '',
                    'status': workflow.status or 'draft',
                    'nodes': nodes_data,
                    'connections': connections_data
                }
            })
        except Exception as e:
            logger.error(f'获取工作流详情失败: {str(e)}')
            return JsonResponse({
                'status': 'error',
                'message': '获取工作流详情失败，请稍后重试'
            }, status=500)


class AIWorkflowExecuteView(
        WorkflowAccessMixin,
        LoginRequiredMixin,
        PermissionRequiredMixin,
        DetailView):
    model = AIWorkflow
    permission_required = 'ai.change_aiworkflow'
    workflow_permission = 'execute'

    def post(self, request, *args, **kwargs):
        import json

        workflow = self.get_object()

        try:
            # 尝试从JSON body获取输入数据
            if request.content_type == 'application/json':
                body_data = json.loads(request.body)
                input_data = body_data.get('input_data', {})
            else:
                input_data = request.POST.dict()

            service = WorkflowService()
            execution = service.execute_workflow(
                workflow_id=str(workflow.id),
                user=request.user,
                input_data=input_data
            )
            return JsonResponse({
                'status': 'success' if execution.status == 'completed' else 'error',
                'execution_id': str(execution.id),
                'execution_status': execution.status,
                'output_data': execution.output_data,
                'message': execution.error_message or execution.get_status_display()
            }, status=200 if execution.status == 'completed' else 400)
        except Exception as e:
            logger.error(f'执行工作流失败: {str(e)}')
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=400)


class AIWorkflowParametersView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        DetailView):
    model = AIWorkflow
    permission_required = 'ai.change_aiworkflow'

    def get(self, request, *args, **kwargs):
        workflow = self.get_object()

        try:
            # 从WorkflowVariable获取定义的参数
            pass

            variables = workflow.variables.all()
            parameters = []

            for var in variables:
                parameters.append({
                    'name': var.name,
                    'data_type': var.data_type,
                    'default_value': var.default_value,
                    'description': var.description,
                    'is_required': var.is_required
                })

            # 如果没有定义变量，返回空数组
            return JsonResponse({
                'status': 'success',
                'parameters': parameters,
                'workflow_name': workflow.name
            })

        except Exception as e:
            logger.error(f'获取工作流参数失败: {str(e)}')
            return JsonResponse({
                'status': 'error',
                'message': '获取工作流参数失败，请稍后重试'
            }, status=400)
# ============================================================================
# 节点配置Schema API视图
# ============================================================================

class NodeConfigSchemaView(View):
    """
    获取节点配置Schema的API视图
    支持获取单个节点配置或所有节点配置列表
    """

    def get(self, request, node_type=None):
        """处理GET请求"""
        if node_type:
            # 获取单个节点的配置Schema
            config = get_node_full_config(node_type)
            if not config:
                return JsonResponse({
                    'success': False,
                    'error': f'未找到节点类型: {node_type}'
                }, status=404)
            return JsonResponse({
                'success': True,
                'data': config
            })
        else:
            # 获取所有节点配置列表
            all_nodes = get_all_node_configs()
            nodes_list = []
            for node_type_key, config in all_nodes.items():
                nodes_list.append({
                    'node_type': node_type_key,
                    'name': config.name,
                    'description': config.description,
                    'category': config.category,
                })
            return JsonResponse({
                'success': True,
                'data': {
                    'nodes': nodes_list,
                    'categories': list(get_nodes_by_category().keys())
                }
            })


class NodeConfigFieldsView(LoginRequiredMixin, View):
    """
    获取节点配置字段详情（用于前端动态表单生成）
    """

    def get(self, request, node_type):
        """获取指定节点的配置字段详情"""
        from ..processors import get_processor_for_node_type
        processor = get_processor_for_node_type(node_type)
        if not processor:
            return JsonResponse({'success': False, 'error': f'未找到节点类型: {node_type}'}, status=404)
        schema = processor.config_schema

        return JsonResponse({
            'success': True,
            'data': schema
        })


class NodeInputSchemaView(View):
    """获取节点输入Schema"""

    def get(self, request, node_type):
        """获取指定节点的输入Schema"""
        from ..services.complete_node_config import get_node_input_schema
        schema = get_node_input_schema(node_type)
        return JsonResponse({
            'success': True,
            'data': schema
        })


class NodeOutputSchemaView(View):
    """获取节点输出Schema"""

    def get(self, request, node_type):
        """获取指定节点的输出Schema"""
        from ..services.complete_node_config import get_node_output_schema
        schema = get_node_output_schema(node_type)
        return JsonResponse({
            'success': True,
            'data': schema
        })

class WorkflowModuleListAPIView(View):
    """工作流模块列表API - 获取可用的工作流"""

    def get(self, request):
        """获取工作流列表"""
        try:
            workflows = AIWorkflow.objects.filter(
                is_active=True
            ).values('id', 'name', 'description', 'category')

            wf_list = []
            for wf in workflows:
                wf_list.append({
                    'id': str(wf['id']),
                    'name': wf['name'],
                    'description': wf['description'] or '',
                    'category': wf['category'] or '未分类'
                })

            return JsonResponse({
                'success': True,
                'data': wf_list,
                'total': len(wf_list)
            })

        except Exception as e:
            logger.error(f'获取工作流列表失败: {e}', exc_info=True)
            return JsonResponse({
                'success': False,
                'error': '获取工作流列表失败，请稍后重试'
            }, status=500)
class NodeDynamicOptionsView(View):
    """节点动态选项API - 根据节点类型获取动态下拉选项"""

    def get(self, request, node_type):
        """获取指定节点的动态选项"""
        try:
            from ..models import AIKnowledgeBase, AIModelConfig, AIWorkflow
            options = {}

            if node_type in [
                'ai_generation',
                'ai_model',
                'ai_classification',
                'ai_extraction',
                'intent_recognition',
                    'sentiment_analysis']:
                model_configs = AIModelConfig.objects.filter(is_active=True)
                options['model_id'] = [
                    {'value': str(config.id),
                     'label': f"{config.name} ({config.primary_model_name()})",
                     'provider': config.provider}
                    for config in model_configs
                ]

            elif node_type in ['knowledge_retrieval', 'ai_knowledge_retrieval']:
                knowledge_bases = AIKnowledgeBase.objects.filter(
                    status='published')
                options['knowledge_base_id'] = [
                    {'value': str(kb.id), 'label': kb.name, 'knowledge_type': getattr(
                        kb, 'knowledge_type', 'generic')}
                    for kb in knowledge_bases
                ]

            elif node_type == 'workflow_trigger':
                workflows = AIWorkflow.objects.filter(is_active=True)
                options['workflow_id'] = [
                    {'value': str(wf.id), 'label': wf.name,
                     'category': getattr(wf, 'category', '未分类')}
                    for wf in workflows
                ]

            elif node_type in ['http_request', 'api_call']:
                options['method'] = [
                    {'value': 'GET', 'label': 'GET'},
                    {'value': 'POST', 'label': 'POST'},
                    {'value': 'PUT', 'label': 'PUT'},
                    {'value': 'DELETE', 'label': 'DELETE'},
                    {'value': 'PATCH', 'label': 'PATCH'}
                ]
                options['content_type'] = [
                    {'value': 'application/json', 'label': 'JSON'},
                    {'value': 'application/x-www-form-urlencoded',
                        'label': 'Form URL Encoded'},
                    {'value': 'multipart/form-data', 'label': 'Multipart Form'},
                    {'value': 'text/plain', 'label': 'Plain Text'}
                ]

            return JsonResponse({
                'success': True,
                'node_type': node_type,
                'options': options
            })

        except Exception as e:
            logger.error(f'获取节点动态选项失败: {e}', exc_info=True)
            return JsonResponse({
                'success': False,
                'error': '获取节点动态选项失败，请稍后重试'
            }, status=500)
