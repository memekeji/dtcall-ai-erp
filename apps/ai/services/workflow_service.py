from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
import logging
from apps.ai.models import (
    AIWorkflow,
    WorkflowNode,
    WorkflowConnection,
    AIWorkflowExecution,
    WorkflowVariable,
    WorkflowNodeType)
from apps.ai.processors import get_processor_for_node_type, validate_node_config, get_all_node_types, generate_config_form

logger = logging.getLogger(__name__)


class WorkflowService:
    """工作流服务类，提供工作流相关的业务逻辑处理"""

    @transaction.atomic
    def create_workflow(
            self,
            name=None,
            description='',
            owner=None,
            workflow_data=None):
        """
        创建新的工作流

        Args:
            name: 工作流名称
            description: 工作流描述
            owner: 创建用户
            workflow_data: 工作流数据字典（用于兼容旧的调用方式）

        Returns:
            AIWorkflow: 创建的工作流实例
        """
        # 兼容旧的调用方式
        if workflow_data is not None and owner is None:
            owner = workflow_data.get('user')
            name = workflow_data.get('name')
            description = workflow_data.get('description', '')
        try:
            # 验证数据
            if not name:
                raise ValidationError('工作流名称不能为空')

            # 创建工作流
            workflow = AIWorkflow.objects.create(
                name=name,
                description=description,
                owner=owner,
                created_by=owner,
                is_public=(
                    workflow_data.get(
                        'is_public',
                        False) if workflow_data else False),
                created_at=timezone.now(),
                updated_at=timezone.now())

            # 添加协作者（如果有）
            if workflow_data and 'collaborators' in workflow_data:
                collaborators = workflow_data.get('collaborators', [])
                if collaborators:
                    from apps.ai.models import WorkflowPermission
                    for user_id in collaborators:
                        WorkflowPermission.objects.create(workflow_id=workflow.pk, user_id=user_id, role='editor', granted_by=owner)

            # 创建默认变量（如果有）
            if workflow_data and 'variables' in workflow_data:
                variables = workflow_data.get('variables', [])
                for var_data in variables:
                    WorkflowVariable.objects.create(
                        workflow=workflow,
                        name=var_data['name'],
                        data_type=var_data['data_type'],
                        default_value=var_data.get('default_value'),
                        description=var_data.get('description', ''),
                        is_required=var_data.get('is_required', False)
                    )

            # 创建默认节点（开始节点和结束节点）
            start_node = WorkflowNode.objects.create(
                workflow=workflow,
                node_type='start',
                name='开始',
                position_x=100,
                position_y=200,
                config={
                    'trigger_type': 'manual',
                    'input_config': {
                        'input_type': 'json',
                        'output_variable': 'input_data'
                    }
                }
            )

            end_node = WorkflowNode.objects.create(
                workflow=workflow,
                node_type='end',
                name='结束',
                position_x=500,
                position_y=200,
                config={
                    'result_type': 'success',
                    'output_data': {},
                    'save_result': True
                }
            )

            # 创建默认连接
            WorkflowConnection.objects.create(
                workflow=workflow,
                source_node=start_node,
                target_node=end_node
            )

            logger.info(f'创建工作流成功: {workflow.name}, ID: {workflow.id}')
            return workflow

        except Exception as e:
            logger.error(f'创建工作流失败: {str(e)}')
            raise

    @transaction.atomic
    def update_workflow(self, workflow_id, workflow_data):
        """
        更新工作流信息

        Args:
            workflow_id: 工作流ID
            workflow_data: 更新的工作流数据

        Returns:
            AIWorkflow: 更新后的工作流实例
        """
        try:
            workflow = AIWorkflow.objects.get(id=workflow_id)

            # 更新基本信息
            if 'name' in workflow_data:
                workflow.name = workflow_data['name']
            if 'description' in workflow_data:
                workflow.description = workflow_data['description']
            if 'status' in workflow_data:
                workflow.status = workflow_data['status']
            if 'is_public' in workflow_data:
                workflow.is_public = workflow_data['is_public']

            workflow.save()

            # 更新协作者
            if 'collaborators' in workflow_data:
                from apps.ai.models import WorkflowPermission
                WorkflowPermission.objects.filter(workflow_id=workflow.pk).delete()
                for user_id in workflow_data['collaborators']:
                    WorkflowPermission.objects.create(workflow_id=workflow.pk, user_id=user_id, role='editor', granted_by=workflow.owner)

            logger.info(f'更新工作流成功: {workflow.name}, ID: {workflow.id}')
            return workflow

        except AIWorkflow.DoesNotExist:
            logger.error(f'工作流不存在: {workflow_id}')
            raise ValidationError('工作流不存在')
        except Exception as e:
            logger.error(f'更新工作流失败: {str(e)}')
            raise

    @transaction.atomic
    def update_workflow_nodes(self, workflow_id, nodes_data, connections_data):
        if not isinstance(nodes_data, list) or not isinstance(connections_data, list):
            raise ValidationError('节点和连接必须为列表')
        workflow = AIWorkflow.objects.select_for_update().get(pk=workflow_id)
        if AIWorkflowExecution.objects.filter(workflow=workflow, status__in=['pending', 'running']).exists():
            raise ValidationError('工作流正在执行，请执行结束后再修改')
        existing = {str(node.pk): node for node in workflow.nodes.all()}
        saved = {}
        for data in nodes_data:
            if not isinstance(data, dict) or not data.get('id'):
                raise ValidationError('节点必须包含唯一 ID')
            key = str(data['id'])
            if key in saved:
                raise ValidationError('节点 ID 重复')
            node_type = data.get('type') or data.get('node_type')
            if not node_type or not get_processor_for_node_type(node_type):
                raise ValidationError('不支持的节点类型: ' + str(node_type))
            config = data.get('config', {})
            if not isinstance(config, dict):
                raise ValidationError('节点配置必须为 JSON 对象')
            node = existing.get(key) or WorkflowNode(workflow=workflow)
            node.node_type, node.config = node_type, config
            node.name = data.get('name') or node_type
            node.position_x = round(float(data.get('x', data.get('position_x', 0))))
            node.position_y = round(float(data.get('y', data.get('position_y', 0))))
            node.is_active = data.get('is_active', True)
            node.save()
            saved[key] = node
        workflow.connections.all().delete()
        seen = set()
        for data in connections_data:
            source = str(data.get('source') or data.get('source_node_id') or '')
            target = str(data.get('target') or data.get('target_node_id') or '')
            if source not in saved or target not in saved:
                raise ValidationError('连接只能引用当前工作流保存的节点')
            config = data.get('config') or {}
            if not isinstance(config, dict):
                raise ValidationError('连接配置必须为 JSON 对象')
            config = dict(config)
            if data.get('condition'):
                config['condition'] = data['condition']
            source_handle = data.get('sourcePort') or data.get('source_handle')
            target_handle = data.get('targetPort') or data.get('target_handle')
            signature = (source, target, source_handle, target_handle)
            if signature in seen:
                raise ValidationError('连接重复')
            seen.add(signature)
            WorkflowConnection.objects.create(
                workflow=workflow, source_node=saved[source], target_node=saved[target],
                source_handle=source_handle, target_handle=target_handle, config=config)
        workflow.nodes.exclude(pk__in=[node.pk for node in saved.values()]).delete()
        # 修改设计后重新发布，避免执行未经验证的新版本。
        workflow.status = 'draft'
        workflow.save(update_fields=['status', 'updated_at'])
        return workflow

    def get_workflow(self, workflow_id):
        """
        获取工作流详情

        Args:
            workflow_id: 工作流ID

        Returns:
            dict: 工作流详情字典
        """
        try:
            workflow = AIWorkflow.objects.get(id=workflow_id)

            # 获取所有相关数据
            nodes = list(workflow.nodes.all().values(
                'id', 'node_type', 'name',
                'position_x', 'position_y', 'config', 'is_active'
            ))

            connections = list(workflow.connections.all().values(
                'id', 'source_node_id', 'target_node_id', 'source_handle',
                'target_handle', 'config'
            ))

            variables = list(
                workflow.variables.all().values(
                    'id',
                    'name',
                    'data_type',
                    'default_value',
                    'description',
                    'is_required'))

            data_access_configs = list(
                workflow.data_access_configs.all().values(
                    'id',
                    'access_type',
                    'resource_name',
                    'resource_identifier',
                    'operations',
                    'filters'))

            return {
                'id': str(
                    workflow.id),
                'name': workflow.name,
                'description': workflow.description,
                'owner': workflow.owner.id,
                'status': workflow.status,
                'is_public': workflow.is_public,
                'nodes': nodes,
                'connections': connections,
                'variables': variables,
                'data_access_configs': data_access_configs,
                'created_at': workflow.created_at,
                'updated_at': workflow.updated_at}

        except AIWorkflow.DoesNotExist:
            logger.error(f'工作流不存在: {workflow_id}')
            raise ValidationError('工作流不存在')
        except Exception as e:
            logger.error(f'获取工作流失败: {str(e)}')
            raise

    def execute_workflow(self, workflow_id, user, input_data=None):
        from asgiref.sync import async_to_sync
        from apps.ai.services.enhanced_workflow_engine import workflow_engine
        execution = workflow_engine.create_execution(workflow_id, user.pk, {} if input_data is None else input_data)
        return async_to_sync(workflow_engine.execute_workflow)(str(execution.pk))

    def _execute_workflow_async(self, execution_id):
        from asgiref.sync import async_to_sync
        from apps.ai.services.enhanced_workflow_engine import workflow_engine
        return async_to_sync(workflow_engine.execute_workflow)(str(execution_id))


    def get_processor_for_node_type(self, node_type_code):
        """
        获取指定节点类型的处理器

        Args:
            node_type_code: 节点类型代码

        Returns:
            BaseNodeProcessor: 节点处理器实例
        """
        return get_processor_for_node_type(node_type_code)

    def validate_node_configuration(self, node_type_code, config_data):
        """
        验证节点配置数据

        Args:
            node_type_code: 节点类型代码
            config_data: 配置数据

        Returns:
            tuple: (是否有效, 错误消息)
        """
        return validate_node_config(node_type_code, config_data)

    def get_all_supported_node_types(self):
        """
        获取所有支持的节点类型

        Returns:
            list: 节点类型列表
        """
        return get_all_node_types()

    def generate_node_config_form(self, node_type_code):
        """
        生成节点配置表单

        Args:
            node_type_code: 节点类型代码

        Returns:
            dict: 配置表单定义
        """
        return generate_config_form(node_type_code)

    def _execute_node_logic(self, node, context):
        validation = validate_node_config(node.node_type, node.config)
        if not validation['valid']:
            raise ValidationError('; '.join(validation['errors']))
        result = get_processor_for_node_type(node.node_type).execute(node.config, context)
        if not isinstance(result, dict):
            raise ValidationError('节点返回值必须为 JSON 对象')
        if (result.get('success') is False or result.get('error') or result.get('error_message')
                or result.get('status') == 'failed' or result.get('errors')
                or any(value is False for key, value in result.items() if key.endswith('_success'))):
            raise ValidationError(result.get('error') or result.get('error_message') or result.get('message') or '节点执行失败')
        return result

    def get_workflow_executions(self, workflow_id, **filters):
        """
        获取工作流执行历史

        Args:
            workflow_id: 工作流ID
            filters: 过滤条件

        Returns:
            QuerySet: 执行实例查询集
        """
        return AIWorkflowExecution.objects.filter(
            workflow_id=workflow_id, **filters).order_by('-created_at')

    def get_execution_details(self, execution_id):
        """
        获取执行详情

        Args:
            execution_id: 执行实例ID

        Returns:
            dict: 执行详情
        """
        try:
            execution = AIWorkflowExecution.objects.get(id=execution_id)

            # 获取节点执行记录
            node_executions = list(execution.node_executions.all().values(
                'id', 'node_id', 'node__name', 'status', 'input_data',
                'output_data', 'error_message', 'started_at', 'completed_at'
            ))

            return {
                'id': str(execution.id),
                'workflow_id': str(execution.workflow.id),
                'workflow_name': execution.workflow.name,
                'user_id': execution.created_by.id,
                'input_data': execution.input_data,
                'output_data': execution.output_data,
                'status': execution.status,
                'error_message': execution.error_message,
                'created_at': execution.created_at,
                'started_at': execution.started_at,
                'completed_at': execution.completed_at,
                'node_executions': node_executions
            }

        except AIWorkflowExecution.DoesNotExist:
            logger.error(f'执行实例不存在: {execution_id}')
            raise ValidationError('执行实例不存在')
        except Exception as e:
            logger.error(f'获取执行详情失败: {str(e)}')
            raise

    @transaction.atomic
    def save_workflow_design(self, workflow_id, nodes_data, connections_data):
        """
        保存工作流设计（节点和连接）

        Args:
            workflow_id: 工作流ID
            nodes_data: 节点数据列表
            connections_data: 连接数据列表

        Returns:
            AIWorkflow: 更新后的工作流实例
        """
        try:
            workflow = AIWorkflow.objects.get(id=workflow_id)

            # 更新工作流节点和连接
            workflow = self.update_workflow_nodes(
                workflow_id, nodes_data, connections_data)

            # 更新工作流更新时间
            workflow.updated_at = timezone.now()
            workflow.save()

            logger.info(f'保存工作流设计成功: {workflow.name}, ID: {workflow.id}')
            return workflow

        except AIWorkflow.DoesNotExist:
            logger.error(f'工作流不存在: {workflow_id}')
            raise ValidationError('工作流不存在')
        except Exception as e:
            logger.error(f'保存工作流设计失败: {str(e)}')
            raise

    def test_node(self, node_type, node_config, input_data, user):
        from types import SimpleNamespace
        from copy import deepcopy
        try:
            if not isinstance(input_data, dict) or any(key.startswith('_') for key in input_data):
                raise ValidationError('测试输入必须为 JSON 对象，不能包含保留变量')
            context = deepcopy(input_data)
            context['_execution_user_id'] = user.pk
            result = self._execute_node_logic(SimpleNamespace(node_type=node_type, config=node_config), context)
            from apps.ai.services.enhanced_workflow_engine import workflow_engine
            return {'success': True, 'node_type': node_type, 'input_data': input_data,
                    'output_data': workflow_engine._public_data(result), 'tested_at': timezone.now()}
        except Exception as exc:
            return {'success': False, 'node_type': node_type, 'input_data': input_data,
                    'error_message': str(exc), 'tested_at': timezone.now()}

    def get_available_node_types(self):
        """
        获取可用的节点类型列表

        Returns:
            list: 节点类型列表
        """
        try:
            node_types = WorkflowNodeType.objects.filter(is_active=True).values(
                'id', 'code', 'name', 'description', 'node_type', 'icon',
                'config_schema'
            )

            return list(node_types)

        except Exception as e:
            logger.error(f'获取节点类型失败: {str(e)}')
            return []
