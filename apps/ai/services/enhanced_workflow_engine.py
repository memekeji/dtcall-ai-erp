"""
增强型工作流引擎
整合Dify和扣子平台的核心优势
"""

import asyncio
import logging
from datetime import datetime
from typing import Dict, Any, List, Optional, Callable, Set
from dataclasses import dataclass, field
from enum import Enum
from django.db import transaction
from django.utils import timezone
from asgiref.sync import sync_to_async

from apps.ai.models import (
    AIWorkflow, WorkflowNode, WorkflowConnection,
    AIWorkflowExecution, NodeExecution
)
from apps.ai.processors import get_processor_for_node_type

logger = logging.getLogger(__name__)


class ExecutionMode(Enum):
    """执行模式"""
    SYNC = "sync"
    ASYNC = "async"
    PARALLEL = "parallel"


class NodeStatus(Enum):
    """节点执行状态"""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"
    CANCELLED = "cancelled"


class WorkflowStatus(Enum):
    """工作流执行状态"""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    TIMEOUT = "timeout"


@dataclass
class ExecutionContext:
    """执行上下文"""
    execution_id: str
    workflow_id: str
    input_data: Dict[str, Any]
    output_data: Dict[str, Any] = field(default_factory=dict)
    variables: Dict[str, Any] = field(default_factory=dict)
    node_results: Dict[str, Any] = field(default_factory=dict)
    error_info: Optional[Dict[str, Any]] = None
    started_at: datetime = field(default_factory=datetime.now)
    metadata: Dict[str, Any] = field(default_factory=dict)
    has_node_failures: bool = False
    failed_nodes: List[str] = field(default_factory=list)


@dataclass
class NodeExecutionState:
    """节点执行状态"""
    node_id: str
    status: NodeStatus = NodeStatus.PENDING
    input_data: Optional[Dict[str, Any]] = None
    output_data: Optional[Dict[str, Any]] = None
    error_message: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    retry_count: int = 0
    execution_time: float = 0.0


class EnhancedWorkflowEngine:
    """共享执行器：依赖就绪后执行节点，错误立即终止，不自动重放业务操作。"""

    def __init__(self, max_workers=10, default_timeout=300):
        self.max_workers = max_workers
        self.default_timeout = default_timeout
        self._execution_subscribers = set()

    def subscribe_execution(self, callback):
        self._execution_subscribers.add(callback)

    def unsubscribe_execution(self, callback):
        self._execution_subscribers.discard(callback)

    async def _notify_subscribers(self, event_type, data):
        for callback in self._execution_subscribers:
            if asyncio.iscoroutinefunction(callback):
                await callback(event_type, data)
            else:
                await sync_to_async(callback)(event_type, data)

    def validate_workflow(self, workflow):
        from graphlib import TopologicalSorter, CycleError
        from apps.ai.processors import validate_node_config

        nodes = {str(n.pk): n for n in workflow.nodes.filter(is_active=True)}
        edges = list(workflow.connections.all())
        if not nodes:
            raise ValueError('工作流没有启用的节点')
        incoming = {key: set() for key in nodes}
        outgoing = {key: [] for key in nodes}
        for edge in edges:
            source, target = str(edge.source_node_id), str(edge.target_node_id)
            if source not in nodes or target not in nodes:
                raise ValueError('连接引用了其他工作流或未启用的节点')
            incoming[target].add(source)
            outgoing[source].append(edge)
        try:
            order = list(TopologicalSorter(incoming).static_order())
        except CycleError as exc:
            raise ValueError('工作流存在循环，请使用循环节点配置迭代') from exc
        roots = [key for key in order if not incoming[key]]
        if len(roots) != 1 or nodes[roots[0]].node_type not in {'start', 'data_input'}:
            raise ValueError('工作流必须有且仅有一个未连接输入的开始节点，其他节点必须与其连接')
        if not any(n.node_type in {'end', 'data_output'} and not outgoing[key] for key, n in nodes.items()):
            raise ValueError('工作流缺少结束节点')
        for node in nodes.values():
            validation = validate_node_config(node.node_type, node.config)
            if not validation['valid']:
                raise ValueError(f"{node.name}: {'; '.join(validation['errors'])}")
            if node.node_type in {'condition', 'switch', 'multi_condition'}:
                for edge in outgoing[str(node.pk)]:
                    if not edge.source_handle or edge.source_handle == 'output':
                        raise ValueError(f'{node.name}: 请为分支连接指定输出端口')
        return nodes, edges, incoming, outgoing, order

    @transaction.atomic
    def create_execution(self, workflow_id, user_id, input_data):
        from apps.ai.services.workflow_permission_security import permission_service
        workflow = AIWorkflow.objects.get(pk=workflow_id)
        if not permission_service.check_permission(user_id, workflow_id, 'execute'):
            raise PermissionError('无权执行此工作流')
        if workflow.status != 'published':
            raise ValueError('只能执行已发布的工作流')
        if not isinstance(input_data, dict) or any(key.startswith('_') for key in input_data):
            raise ValueError('工作流输入必须为 JSON 对象，不能包含保留变量')
        self.validate_workflow(workflow)
        return AIWorkflowExecution.objects.create(
            workflow=workflow, created_by_id=user_id, input_data=input_data, status='pending')

    async def execute_workflow(self, execution_id, execution_mode=ExecutionMode.SYNC, timeout=None):
        from time import monotonic
        from copy import deepcopy
        execution = await sync_to_async(AIWorkflowExecution.objects.select_related('workflow').get)(pk=execution_id)
        timeout = self.default_timeout if timeout is None else timeout
        if not isinstance(timeout, int) or isinstance(timeout, bool) or not 1 <= timeout <= 3600:
            raise ValueError('执行超时必须在 1 到 3600 秒之间')
        if not isinstance(execution_mode, ExecutionMode):
            raise ValueError('未知执行模式')
        if execution.status != 'pending':
            raise ValueError('该执行记录已启动，不能重复执行')
        context = ExecutionContext(str(execution.pk), str(execution.workflow_id), execution.input_data or {})
        context.variables = deepcopy(context.input_data)
        context.variables['_execution_user_id'] = execution.created_by_id
        deadline = monotonic() + timeout
        try:
            from apps.ai.services.workflow_permission_security import permission_service
            allowed = await sync_to_async(permission_service.check_permission)(execution.created_by_id, execution.workflow_id, 'execute')
            if not allowed:
                raise PermissionError('无权执行此工作流')
            if execution.workflow.status != 'published':
                raise ValueError('只能执行已发布的工作流')
            nodes, edges, incoming, outgoing, order = await sync_to_async(self.validate_workflow)(execution.workflow)
            execution.status = 'running'
            execution.started_at = timezone.now()
            await sync_to_async(execution.save)(update_fields=['status', 'started_at', 'updated_at'])
            await self._notify_subscribers('workflow_started', {'execution_id': str(execution.pk)})
            resolved, activated = set(), {order[0]}
            while len(resolved) < len(nodes):
                await sync_to_async(execution.refresh_from_db)(fields=['cancel_requested'])
                if execution.cancel_requested:
                    execution.status = 'cancelled'
                    break
                if monotonic() >= deadline:
                    raise TimeoutError(f'工作流执行超时（{timeout}秒），已停止后续节点')
                ready = [key for key in order if key not in resolved and incoming[key] <= resolved]
                if execution_mode != ExecutionMode.PARALLEL:
                    ready = ready[:1]
                for key in list(ready):
                    if key not in activated:
                        await sync_to_async(NodeExecution.objects.create)(
                            workflow_execution=execution, node=nodes[key], status='skipped', completed_at=timezone.now())
                        resolved.add(key)
                        ready.remove(key)
                if not ready:
                    continue
                snapshot = deepcopy(context.variables)

                async def run(key):
                    local = deepcopy(snapshot)
                    state = await self._execute_node(nodes[key], context, local)
                    return key, state, local

                results = await asyncio.gather(*(run(key) for key in ready), return_exceptions=True)
                failures = [result for result in results if isinstance(result, BaseException)]
                if failures:
                    raise failures[0]
                updates = {}
                for key, state, local in results:
                    for name, value in local.items():
                        if name == '_execution_user_id':
                            continue
                        if name not in snapshot or snapshot[name] != value:
                            if name in updates and updates[name] != value:
                                raise ValueError(f'并行节点同时写入变量 {name}，请使用不同输出变量')
                            updates[name] = value
                    context.node_results[key] = state.output_data
                    resolved.add(key)
                    for edge in outgoing[key]:
                        if self._edge_selected(edge, nodes[key], state.output_data, local):
                            activated.add(str(edge.target_node_id))
                    if nodes[key].node_type in {'end', 'data_output'} and not outgoing[key]:
                        context.output_data = state.output_data.get('output_data', local).copy()
                context.variables.update(updates)
            else:
                execution.status = 'completed'
            execution.output_data = self._public_data(context.output_data)
            if execution.status == 'completed' and monotonic() >= deadline:
                raise TimeoutError(f'工作流执行超时（{timeout}秒）')
        except Exception as exc:
            logger.exception('工作流执行失败: %s', execution.pk)
            execution.status = 'failed'
            execution.error_message = str(exc)
        execution.completed_at = timezone.now()
        await sync_to_async(execution.save)(update_fields=['status', 'output_data', 'error_message', 'completed_at', 'updated_at'])
        await self._notify_subscribers('workflow_' + execution.status, {
            'execution_id': str(execution.pk), 'error': execution.error_message, 'output_data': execution.output_data})
        return execution

    @staticmethod
    def _public_data(value):
        if isinstance(value, dict):
            return {key: EnhancedWorkflowEngine._public_data(item) for key, item in value.items() if not key.startswith('_')}
        if isinstance(value, list):
            return [EnhancedWorkflowEngine._public_data(item) for item in value]
        return value

    async def _execute_node(self, node, context, variables):
        from time import monotonic
        from copy import deepcopy
        from apps.ai.processors import validate_node_config
        record = await sync_to_async(NodeExecution.objects.create)(
            workflow_execution_id=context.execution_id, node=node, status='running',
            input_data=self._public_data(deepcopy(variables)))
        started = monotonic()
        try:
            validation = await sync_to_async(validate_node_config)(node.node_type, node.config)
            if not validation['valid']:
                raise ValueError('; '.join(validation['errors']))
            processor = await sync_to_async(get_processor_for_node_type)(node.node_type)
            result = await sync_to_async(processor.execute)(node.config, variables)
            if not isinstance(result, dict):
                raise ValueError('节点返回值必须为 JSON 对象')
            if (result.get('success') is False or result.get('error') or result.get('error_message')
                    or result.get('status') == 'failed' or result.get('errors')
                    or any(value is False for key, value in result.items() if key.endswith('_success'))):
                raise ValueError(result.get('error') or result.get('error_message') or '; '.join(result.get('errors') or []) or result.get('message') or '节点执行失败')
            # 业务变量优先由处理器的 output_variable 写入，节点元数据保留在执行记录中。
            reserved = {'success', 'message', 'output_data', 'output_variable', 'input_variable', 'output_type', 'input_type'}
            variables.update({key: value for key, value in result.items() if key not in reserved and not key.startswith('_')})
            record.status = 'completed'
            record.output_data = self._public_data(result)
            state = NodeExecutionState(str(node.pk), status=NodeStatus.COMPLETED, output_data=result)
        except Exception as exc:
            record.status = 'failed'
            record.error_message = str(exc)
            raise ValueError(f'{node.name}: {exc}') from exc
        finally:
            record.completed_at = timezone.now()
            record.execution_time = monotonic() - started
            await sync_to_async(record.save)()
        await self._notify_subscribers('node_completed', {'execution_id': context.execution_id, 'node_id': str(node.pk)})
        return state

    def _edge_selected(self, edge, node, result, variables):
        from apps.ai.processors.condition_processor import SafeExpressionEvaluator
        branch = result.get('branch_selected', result.get('selected_branch'))
        if node.node_type in {'condition', 'switch', 'multi_condition'} and str(edge.source_handle) != str(branch):
            return False
        condition = (edge.config or {}).get('condition')
        return True if not condition else SafeExpressionEvaluator.safe_eval(condition, variables)

    def get_execution_status(self, execution_id):
        execution = AIWorkflowExecution.objects.get(pk=execution_id)
        records = execution.node_executions
        return {
            'execution_id': str(execution.pk), 'workflow_id': str(execution.workflow_id),
            'status': execution.status, 'started_at': execution.started_at, 'completed_at': execution.completed_at,
            'node_count': records.count(), 'completed_count': records.filter(status='completed').count(),
            'failed_count': records.filter(status='failed').count(),
        }

    def cancel_execution(self, execution_id):
        return bool(AIWorkflowExecution.objects.filter(pk=execution_id, status__in=['pending', 'running']).update(cancel_requested=True))


class WorkflowDebugger:
    """工作流调试器"""

    def __init__(self, engine: EnhancedWorkflowEngine):
        self.engine = engine
        self.breakpoints: Dict[str, Set[str]] = {}
        self.execution_trace: List[Dict[str, Any]] = []

    def set_breakpoint(self, workflow_id: str, node_id: str):
        """设置断点"""
        if workflow_id not in self.breakpoints:
            self.breakpoints[workflow_id] = set()
        self.breakpoints[workflow_id].add(node_id)

    def remove_breakpoint(self, workflow_id: str, node_id: str):
        """移除断点"""
        if workflow_id in self.breakpoints:
            self.breakpoints[workflow_id].discard(node_id)

    def clear_breakpoints(self, workflow_id: str):
        """清除所有断点"""
        self.breakpoints.pop(workflow_id, None)

    def is_breakpoint(self, workflow_id: str, node_id: str) -> bool:
        """检查是否为断点"""
        return workflow_id in self.breakpoints and node_id in self.breakpoints[workflow_id]

    def record_trace(self, event: str, data: Dict[str, Any]):
        """记录执行轨迹"""
        self.execution_trace.append({
            'timestamp': datetime.now().isoformat(),
            'event': event,
            'data': data
        })

    def get_trace(self) -> List[Dict[str, Any]]:
        """获取执行轨迹"""
        return self.execution_trace.copy()

    def clear_trace(self):
        """清除执行轨迹"""
        self.execution_trace.clear()


class WorkflowPerformanceMonitor:
    """工作流性能监控器"""

    def __init__(self):
        self.metrics_cache = {}

    def record_execution_time(self, workflow_id: str, execution_time: float):
        """记录执行时间"""
        if workflow_id not in self.metrics_cache:
            self.metrics_cache[workflow_id] = {
                'execution_times': [],
                'node_times': {},
                'total_executions': 0
            }

        self.metrics_cache[workflow_id]['execution_times'].append(
            execution_time)
        self.metrics_cache[workflow_id]['total_executions'] += 1

        if len(self.metrics_cache[workflow_id]['execution_times']) > 100:
            self.metrics_cache[workflow_id]['execution_times'].pop(0)

    def record_node_time(
            self,
            workflow_id: str,
            node_id: str,
            execution_time: float):
        """记录节点执行时间"""
        if workflow_id not in self.metrics_cache:
            self.metrics_cache[workflow_id] = {
                'execution_times': [],
                'node_times': {},
                'total_executions': 0
            }

        if node_id not in self.metrics_cache[workflow_id]['node_times']:
            self.metrics_cache[workflow_id]['node_times'][node_id] = []

        self.metrics_cache[workflow_id]['node_times'][node_id].append(
            execution_time)

        if len(self.metrics_cache[workflow_id]['node_times'][node_id]) > 100:
            self.metrics_cache[workflow_id]['node_times'][node_id].pop(0)

    def get_average_execution_time(self, workflow_id: str) -> float:
        """获取平均执行时间"""
        if workflow_id in self.metrics_cache:
            times = self.metrics_cache[workflow_id]['execution_times']
            return sum(times) / len(times) if times else 0
        return 0

    def get_performance_report(self, workflow_id: str) -> Dict[str, Any]:
        """获取性能报告"""
        if workflow_id not in self.metrics_cache:
            return {}

        cache = self.metrics_cache[workflow_id]
        avg_time = self.get_average_execution_time(workflow_id)

        node_reports = {}
        for node_id, times in cache['node_times'].items():
            node_reports[node_id] = {
                'average_time': sum(times) / len(times) if times else 0,
                'max_time': max(times) if times else 0,
                'min_time': min(times) if times else 0,
                'execution_count': len(times)
            }

        return {
            'workflow_id': workflow_id,
            'total_executions': cache['total_executions'],
            'average_execution_time': avg_time,
            'node_metrics': node_reports
        }


workflow_engine = EnhancedWorkflowEngine()
workflow_debugger = WorkflowDebugger(workflow_engine)
performance_monitor = WorkflowPerformanceMonitor()
