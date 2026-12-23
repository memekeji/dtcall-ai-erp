# -*- coding: utf-8 -*-
"""flow 节点配置构建器（自 apps/ai/services/complete_node_config.py 原样搬移）。"""

from apps.ai.services.node_configs.base import FieldConfig, NodeConfig


def build_flow_configs(configs):
    configs['condition'] = NodeConfig(
        name="多条件分支",
        node_type="condition",
        description="根据条件判断进行流程分支，支持多种条件类型",
        category="流程控制",
        config_fields={
            'condition_type': FieldConfig(
                type="select",
                label="条件类型",
                description="选择条件判断的类型",
                required=True,
                default="if_else",
                options=[
                    {"value": "if_else", "label": "IF-ELSE",
                        "description": "单条件二分支"},
                    {"value": "switch", "label": "SWITCH", "description": "多条件多分支"},
                    {"value": "logic", "label": "逻辑组合", "description": "组合多个条件"},
                    {"value": "expression", "label": "表达式",
                        "description": "使用自定义表达式"},
                ]
            ),
            'condition_variable': FieldConfig(
                type="string",
                label="条件变量",
                description="进行判断的变量路径，支持点分隔如 data.sentiment",
                required=True,
                default="data.value",
                placeholder="例如: data.status, result.score"
            ),
            # IF-ELSE配置
            'expressions': FieldConfig(
                type="array",
                label="条件表达式",
                description="定义条件分支的表达式列表",
                required=False,
                properties={
                    "operator": FieldConfig(
                        type="select",
                        label="运算符",
                        options=[
                            {"value": "=", "label": "等于"},
                            {"value": "!", "label": "不等于"},
                            {"value": ">", "label": "大于"},
                            {"value": ">", "label": "大于等于"},
                            {"value": "<", "label": "小于"},
                            {"value": "<", "label": "小于等于"},
                            {"value": "in", "label": "在列表中"},
                            {"value": "not_in", "label": "不在列表中"},
                            {"value": "contains", "label": "包含"},
                            {"value": "starts_with", "label": "开头是"},
                            {"value": "ends_with", "label": "结尾是"},
                            {"value": "regex", "label": "正则匹配"},
                            {"value": "is_empty", "label": "为空"},
                            {"value": "is_not_empty", "label": "不为空"},
                            {"value": "is_true", "label": "为真"},
                            {"value": "is_false", "label": "为假"},
                        ]
                    ),
                    "field": {"type": "string", "label": "字段"},
                    "value": {"type": "string", "label": "比较值"},
                },
                depends_on={"condition_type": ["if_else", "logic"]}
            ),
            # SWITCH配置
            'cases': FieldConfig(
                type="array",
                label="分支情况",
                description="SWITCH模式的各case分支",
                required=False,
                properties={
                    "value": {"type": "string", "label": "匹配值"},
                    "label": {"type": "string", "label": "分支名称"},
                    "output": {"type": "string", "label": "输出标识"},
                },
                depends_on={"condition_type": ["switch"]}
            ),
            'default_output': FieldConfig(
                type="string",
                label="默认输出",
                description="无匹配条件时的默认输出标签",
                required=False,
                default="default"
            ),
            # 表达式配置
            'expression': FieldConfig(
                type="text",
                label="自定义表达式",
                description="使用Python语法的条件表达式",
                required=False,
                multiline=True,
                placeholder="data.value > 0 and data.status == 'valid'",
                depends_on={"condition_type": ["expression"]}
            ),
        },
        input_schema={
            "type": "object",
            "properties": {}
        },
        output_schema={
            "type": "object",
            "properties": {
                "matched": {"type": "boolean", "description": "是否匹配条件"},
                "output": {"type": "string", "description": "匹配的输出标签"},
                "condition": {"type": "string", "description": "实际使用的条件"},
            }
        },
        examples=[
            {
                "condition_type": "if_else",
                "condition_variable": "sentiment.score",
                "expressions": [
                    {"operator": ">", "value": "0.5", "output": "positive"},
                    {"operator": "<", "value": "-0.5", "output": "negative"},
                ]
            },
            {
                "condition_type": "switch",
                "condition_variable": "order.status",
                "cases": [
                    {"value": "pending", "output": "wait_payment"},
                    {"value": "paid", "output": "start_processing"},
                    {"value": "shipped", "output": "notify_customer"},
                ]
            }
        ]
    )

    # 14. 循环处理节点 (Loop)
    configs['loop'] = NodeConfig(
        name="循环处理",
        node_type="loop",
        description="对数组或范围内的数据进行循环处理",
        category="流程控制",
        config_fields={
            'loop_type': FieldConfig(
                type="select",
                label="循环类型",
                description="选择循环的类型",
                required=True,
                default="foreach",
                options=[
                    {"value": "foreach", "label": "遍历循环",
                        "description": "遍历数组的每个元素"},
                    {"value": "for", "label": "计次循环", "description": "按指定次数循环"},
                    {"value": "while", "label": "条件循环",
                        "description": "满足条件时持续循环"},
                    {"value": "do_while", "label": "直到循环",
                        "description": "先执行后判断条件"},
                ]
            ),
            # 遍历循环配置
            'iterable_variable': FieldConfig(
                type="string",
                label="迭代变量名",
                description="要遍历的数组变量",
                required=False,
                placeholder="${items}",
                depends_on={"loop_type": ["foreach"]}
            ),
            'item_variable': FieldConfig(
                type="string",
                label="项变量名",
                description="循环中每个元素的变量名",
                required=False,
                default="item"
            ),
            'index_variable': FieldConfig(
                type="string",
                label="索引变量名",
                description="当前索引的变量名(可选)",
                required=False,
                default="index"
            ),
            # 计次循环配置
            'start_index': FieldConfig(
                type="number",
                label="起始值",
                description="计次循环的起始值",
                required=False,
                default=0,
                depends_on={"loop_type": ["for"]}
            ),
            'end_index': FieldConfig(
                type="number",
                label="结束值",
                description="计次循环的结束值(不包含)",
                required=False,
                default=10,
                depends_on={"loop_type": ["for"]}
            ),
            'step': FieldConfig(
                type="number",
                label="步长",
                description="每次循环的增量",
                required=False,
                default=1,
                depends_on={"loop_type": ["for"]}
            ),
            # 条件循环配置
            'while_condition': FieldConfig(
                type="string",
                label="循环条件",
                description="继续循环的条件(表达式)",
                required=False,
                placeholder="count < 10",
                depends_on={"loop_type": ["while", "do_while"]}
            ),
            'do_while_condition': FieldConfig(
                type="string",
                label="退出条件",
                description="退出循环的条件(表达式)",
                required=False,
                placeholder="count >= 10",
                depends_on={"loop_type": ["do_while"]}
            ),
            'max_iterations': FieldConfig(
                type="number",
                label="最大迭代次数",
                description="防止无限循环的最大迭代次数",
                required=False,
                default=1000,
                min_value=1,
                max_value=100000
            ),
            'continue_on_error': FieldConfig(
                type="boolean",
                label="出错继续",
                description="单次迭代出错时是否继续下一次",
                required=False,
                default=False
            ),
        },
        input_schema={
            "type": "object",
            "properties": {
                "items": {"type": "array", "description": "待遍历的数组"}
            }
        },
        output_schema={
            "type": "object",
            "properties": {
                "results": {"type": "array", "description": "每次迭代的结果"},
                "iterations": {"type": "number", "description": "迭代次数"},
                "completed": {"type": "boolean", "description": "是否完成"},
            }
        },
        examples=[
            {
                "loop_type": "foreach",
                "iterable_variable": "${orders}",
                "item_variable": "order"
            },
            {
                "loop_type": "for",
                "start_index": 0,
                "end_index": 100
            }
        ]
    )

    # 15. 迭代器节点 (Iterator)
    configs['iterator'] = NodeConfig(
        name="迭代器",
        node_type="iterator",
        description="对数据进行迭代处理，支持嵌套迭代",
        category="流程控制",
        config_fields={
            'source_variable': FieldConfig(
                type="string",
                label="源数据变量",
                description="要迭代的数据源变量",
                required=True,
                placeholder="${data_list}"
            ),
            'item_variable': FieldConfig(
                type="string",
                label="当前项变量",
                description="每次迭代当前项的变量名",
                required=True,
                default="item"
            ),
            'index_variable': FieldConfig(
                type="string",
                label="索引变量",
                description="当前索引的变量名",
                required=False,
                default="idx"
            ),
            'batch_size': FieldConfig(
                type="number",
                label="批次大小",
                description="每批处理的数据条数(0表示全部)",
                required=False,
                default=0,
                min_value=0
            ),
            'order': FieldConfig(
                type="select",
                label="处理顺序",
                description="数据处理的顺序",
                required=False,
                default="sequential",
                options=[
                    {"value": "sequential", "label": "顺序处理"},
                    {"value": "reverse", "label": "倒序处理"},
                    {"value": "shuffle", "label": "随机打乱"},
                ]
            ),
            'continue_on_error': FieldConfig(
                type="boolean",
                label="出错继续",
                description="某项处理出错时是否继续处理其他项",
                required=False,
                default=True
            ),
        },
        input_schema={
            "type": "object",
            "properties": {
                "data_list": {"type": "array", "description": "数据列表"}
            }
        },
        output_schema={
            "type": "object",
            "properties": {
                "items": {"type": "array", "description": "处理后的数据"},
                "success_items": {"type": "array", "description": "成功的项"},
                "failed_items": {"type": "array", "description": "失败的项"},
                "total": {"type": "number", "description": "总数量"},
                "success_count": {"type": "number", "description": "成功数量"},
                "failed_count": {"type": "number", "description": "失败数量"},
            }
        },
        examples=[
            {
                "source_variable": "${user_list}",
                "item_variable": "user"
            }
        ]
    )

    # 16. 并行处理节点 (Parallel)
    configs['parallel'] = NodeConfig(
        name="并行处理",
        node_type="parallel",
        description="并行执行多个分支，提高处理效率",
        category="流程控制",
        config_fields={
            'execution_mode': FieldConfig(
                type="select",
                label="执行模式",
                description="并行执行的方式",
                required=True,
                default="all",
                options=[
                    {"value": "all", "label": "全部执行", "description": "所有分支都执行"},
                    {"value": "first_success", "label": "首个成功",
                        "description": "任意一个成功即返回"},
                    {"value": "all_success", "label": "全部成功",
                        "description": "所有都成功才返回"},
                    {"value": "race", "label": "竞速模式", "description": "返回最快完成的结果"},
                ]
            ),
            'branches': FieldConfig(
                type="array",
                label="并行分支",
                description="并行执行的分支列表",
                required=True,
                properties={
                    "name": {"type": "string", "label": "分支名称"},
                    "description": {"type": "string", "label": "分支说明"},
                    "output_variable": {"type": "string", "label": "输出变量"},
                }
            ),
            'timeout': FieldConfig(
                type="number",
                label="全局超时(秒)",
                description="所有分支的全局超时时间",
                required=False,
                default=300,
                min_value=1
            ),
            'continue_on_error': FieldConfig(
                type="boolean",
                label="部分失败继续",
                description="部分分支失败时是否继续等待其他分支",
                required=False,
                default=True
            ),
        },
        input_schema={
            "type": "object",
            "properties": {}
        },
        output_schema={
            "type": "object",
            "properties": {
                "results": {"type": "object", "description": "各分支结果"},
                "completed": {"type": "array", "description": "完成的分支"},
                "failed": {"type": "array", "description": "失败的分支"},
                "execution_time": {"type": "number", "description": "执行时间(秒)"},
            }
        },
        examples=[
            {
                "execution_mode": "all",
                "branches": [
                    {"name": "发送邮件", "timeout": 30},
                    {"name": "发送短信", "timeout": 10},
                    {"name": "记录日志", "timeout": 5},
                ]
            }
        ]
    )

    # ==========================================================================
    # 第四部分：数据处理节点
    # ==========================================================================

    # 17. 变量聚合节点 (Variable Aggregation)
    configs['variable_aggregation'] = NodeConfig(
        name="变量聚合",
        node_type="variable_aggregation",
        description="将多个变量合并为一个复合变量",
        category="数据处理",
        config_fields={
            'aggregation_type': FieldConfig(
                type="select",
                label="聚合类型",
                description="选择聚合方式",
                required=True,
                default="object",
                options=[
                    {"value": "object", "label": "对象合并", "description": "合并为对象"},
                    {"value": "array", "label": "数组拼接", "description": "拼接为数组"},
                    {"value": "string", "label": "字符串拼接", "description": "拼接为字符串"},
                ]
            ),
            'source_variables': FieldConfig(
                type="array",
                label="源变量",
                description="要聚合的源变量列表",
                required=True,
                properties={
                    "name": {"type": "string", "label": "变量名称"},
                    "alias": {"type": "string", "label": "结果名称"},
                }
            ),
            'output_variable': FieldConfig(
                type="string",
                label="输出变量名",
                description="存储聚合结果的变量名",
                required=True,
                default="aggregated"
            ),
            'string_separator': FieldConfig(
                type="string",
                label="字符串分隔符",
                description="字符串拼接时的分隔符",
                required=False,
                default=","
            ),
        },
        input_schema={
            "type": "object",
            "properties": {}
        },
        output_schema={
            "type": "object",
            "properties": {
                "aggregated": {"description": "聚合后的数据"},
                "keys": {"type": "array", "description": "聚合的键列表"},
            }
        },
        examples=[
            {
                "aggregation_type": "object",
                "source_variables": [
                    {"variable": "${name}", "key": "name"},
                    {"variable": "${age}", "key": "age"},
                ]
            }
        ]
    )

    # 18. 参数聚合节点 (Parameter Aggregation)
    configs['parameter_aggregation'] = NodeConfig(
        name="参数聚合",
        node_type="parameter_aggregation",
        description="聚合函数参数，支持动态参数构建",
        category="数据处理",
        config_fields={
            'parameters': FieldConfig(
                type="array",
                label="参数列表",
                description="要聚合的参数",
                required=True,
                properties={
                    "name": {"type": "string", "label": "参数名称"},
                    "value": {"type": "string", "label": "参数值"},
                    "type": {"type": "select", "label": "类型", "options": [
                        {"value": "string"}, {"value": "number"},
                        {"value": "boolean"}, {
                            "value": "array"}, {"value": "object"}
                    ]},
                }
            ),
            'output_variable': FieldConfig(
                type="string",
                label="输出变量名",
                required=True,
                default="params"
            ),
        },
        input_schema={
            "type": "object",
            "properties": {}
        },
        output_schema={
            "type": "object",
            "properties": {
                "params": {"type": "object", "description": "聚合的参数对象"}
            }
        },
        examples=[
            {
                "parameters": [
                    {"name": "name", "value": "${user_name}", "type": "string"},
                    {"name": "age", "value": "${user_age}", "type": "number"},
                ]
            }
        ]
    )

    # 19. 变量赋值节点 (Variable Assignment)
    configs['variable_assignment'] = NodeConfig(
        name="变量赋值",
        node_type="variable_assignment",
        description="对变量进行赋值操作，支持条件赋值",
        category="数据处理",
        config_fields={
            'assignment_type': FieldConfig(
                type="select",
                label="赋值类型",
                description="选择赋值方式",
                required=True,
                default="direct",
                options=[
                    {"value": "direct", "label": "直接赋值", "description": "直接将值赋给变量"},
                    {"value": "conditional", "label": "条件赋值",
                        "description": "根据条件赋值"},
                    {"value": "computed", "label": "计算赋值", "description": "通过表达式计算"},
                    {"value": "copy", "label": "复制赋值", "description": "从另一个变量复制"},
                ]
            ),
            'variable_name': FieldConfig(
                type="string",
                label="变量名",
                description="要赋值的变量名",
                required=True,
                placeholder="new_variable"
            ),
            'variable_value': FieldConfig(
                type="string",
                label="变量值",
                description="要赋予的值或变量引用",
                required=True,
                placeholder="${source_value}"
            ),
            'value_type': FieldConfig(
                type="select",
                label="值类型",
                description="变量值的数据类型",
                required=False,
                default="auto",
                options=[
                    {"value": "auto", "label": "自动推断"},
                    {"value": "string", "label": "字符串"},
                    {"value": "number", "label": "数字"},
                    {"value": "boolean", "label": "布尔值"},
                    {"value": "array", "label": "数组"},
                    {"value": "object", "label": "对象"},
                ]
            ),
            # 条件赋值配置
            'conditions': FieldConfig(
                type="array",
                label="赋值条件",
                description="条件赋值的条件列表",
                required=False,
                depends_on={"assignment_type": ["conditional"]},
                properties={
                    "condition": {"type": "string", "label": "条件表达式"},
                    "value": {"type": "string", "label": "赋值结果"},
                }
            ),
            'default_value': FieldConfig(
                type="string",
                label="默认值",
                description="无匹配条件时的默认值",
                required=False,
                depends_on={"assignment_type": ["conditional"]}
            ),
            # 计算赋值配置
            'expression': FieldConfig(
                type="text",
                label="计算表达式",
                description="用于计算的Python表达式",
                required=False,
                multiline=True,
                placeholder="a + b * 2",
                depends_on={"assignment_type": ["computed"]}
            ),
        },
        input_schema={
            "type": "object",
            "properties": {}
        },
        output_schema={
            "type": "object",
            "properties": {
                "assigned": {"type": "boolean"},
                "variable": {"type": "string", "description": "变量名"},
                "value": {"description": "赋值结果"},
            }
        },
        examples=[
            {
                "assignment_type": "direct",
                "variable_name": "result",
                "variable_value": "${calculation}"
            },
            {
                "assignment_type": "conditional",
                "variable_name": "status",
                "conditions": [
                    {"condition": "score >= 90", "value": "excellent"},
                    {"condition": "score >= 60", "value": "pass"},
                ],
                "default_value": "fail"
            }
        ]
    )
