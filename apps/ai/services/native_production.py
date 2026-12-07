"""Stable JSON production monitoring and analysis contracts."""


def obj(properties=None, required=()):
    return {
        'type': 'object',
        'properties': properties or {},
        'required': list(required),
        'additionalProperties': False,
    }


ID = {'type': 'integer', 'minimum': 1}
DATE = {'type': 'string', 'pattern': r'^\d{4}-\d{2}-\d{2}$'}
DATETIME = {'type': 'string', 'maxLength': 40}
DATE_RANGE = {'start_date': DATE, 'end_date': DATE}


def read(route, permission, label, fields=None, *, path=None):
    return {
        'label': label,
        'route': route,
        'method': 'GET',
        'read': True,
        'encoding': 'json',
        'permission': permission,
        'input_schema': obj(fields),
        'path_schema': obj({path: ID}, (path,)) if path else obj(),
    }


OPERATIONS = {
    'production.scheduling.bottleneck': read(
        'production:scheduling_bottleneck_analysis', 'production.view_productionplan',
        '查询生产排程瓶颈', DATE_RANGE),
    'production.scheduling.simulation': read(
        'production:scheduling_simulation', 'production.view_productionplan',
        '模拟生产排程', DATE_RANGE, path='plan_id'),
    'production.gantt.data': read(
        'production:gantt_chart_data', 'production.view_productionplan',
        '查询生产甘特图', DATE_RANGE),
    'production.delivery.prediction': read(
        'production:delivery_prediction', 'production.view_productionplan',
        '查询生产交期预测', {}),
    'production.delivery.prediction_detail': read(
        'production:delivery_prediction_detail', 'production.view_productionplan',
        '查询生产计划交期预测', {}, path='plan_id'),
    'production.equipment.status': read(
        'production:equipment_status_api', 'user.view_equipment_monitor',
        '查询设备实时状态', {}, path='equipment_id'),
    'production.equipment.history': read(
        'production:equipment_data_history', 'user.view_equipment_monitor',
        '查询设备历史数据', {
            'start_time': DATETIME,
            'end_time': DATETIME,
            'metric_name': {'type': 'string', 'maxLength': 100},
            'limit': {'type': 'integer', 'minimum': 1, 'maximum': 5000},
        }, path='equipment_id'),
    'production.equipment.oee': read(
        'production:equipment_oee', 'user.view_equipment_monitor',
        '查询设备OEE', DATE_RANGE, path='equipment_id'),
    'production.progress': read(
        'production:production_progress', 'production.view_productionplan',
        '查询生产进度', {'plan_id': ID, 'task_id': ID}),
    'production.progress_detail': read(
        'production:production_progress_plan', 'production.view_productionplan',
        '查询生产计划进度', {}, path='plan_id'),
    'production.alert.list': read(
        'production:alert_api', 'user.view_equipment_monitor',
        '查询生产设备告警', {
            'equipment_id': ID,
            'severity': {'type': 'string', 'maxLength': 30},
            'time_range': {'type': 'string', 'enum': ['today', 'week', 'month']},
        }),
    'production.statistics.summary': read(
        'production:statistics_production_summary', 'user.view_performance_analysis',
        '查询生产统计概览', {**DATE_RANGE, 'department_id': ID}),
    'production.statistics.trend': read(
        'production:statistics_production_trend', 'user.view_performance_analysis',
        '查询生产趋势', {**DATE_RANGE, 'granularity': {'type': 'string', 'enum': ['day', 'week', 'month']}}),
    'production.statistics.quality': read(
        'production:statistics_quality', 'user.view_performance_analysis',
        '查询生产质量统计', DATE_RANGE),
    'production.statistics.equipment': read(
        'production:statistics_equipment_efficiency', 'user.view_performance_analysis',
        '查询设备效率统计', DATE_RANGE),
    'production.statistics.labor': read(
        'production:statistics_labor_efficiency', 'user.view_performance_analysis',
        '查询生产人员效率统计', DATE_RANGE),
    'production.statistics.cost': read(
        'production:statistics_cost', 'user.view_performance_analysis',
        '查询生产成本统计', DATE_RANGE),
    'production.statistics.delivery': read(
        'production:statistics_on_time_delivery', 'user.view_performance_analysis',
        '查询生产准时交付统计', DATE_RANGE),
    'production.statistics.report': read(
        'production:statistics_comprehensive_report', 'user.view_performance_analysis',
        '查询生产综合报表', DATE_RANGE),
}


UNSUPPORTED_OPERATIONS = {
    'production.scheduling.optimize': {
        'reason': '排程优化可能批量改变任务安排，当前接口没有逐条目标和版本预览',
    },
    'production.alert.acknowledge': {
        'reason': '告警来自运行时监控服务而非稳定持久化模型，无法生成可复核的记录快照',
    },
}


__all__ = ['OPERATIONS', 'UNSUPPORTED_OPERATIONS']
