# -*- coding: utf-8 -*-
"""core 节点配置构建器（自 apps/ai/services/complete_node_config.py 原样搬移）。"""

from apps.ai.services.node_configs.base import FieldConfig, NodeConfig


def build_core_configs(configs):
    configs['workflow_trigger'] = NodeConfig(
        name="工作流触发",
        node_type="workflow_trigger",
        description="工作流的入口节点，定义了工作流的启动方式",
        category="核心功能",
        config_fields={
            'trigger_type': FieldConfig(
                type="select",
                label="触发类型",
                description="选择工作流的触发方式",
                required=True,
                default="manual",
                options=[
                    {"value": "manual", "label": "手动触发",
                        "description": "用户手动启动工作流"},
                    {"value": "webhook", "label": "Webhook触发",
                        "description": "通过HTTP请求触发"},
                    {"value": "schedule", "label": "定时触发",
                        "description": "按设定时间自动执行"},
                    {"value": "event", "label": "事件触发", "description": "响应系统事件"},
                    {"value": "api", "label": "API调用", "description": "通过API调用触发"},
                ]
            ),
            'webhook_path': FieldConfig(
                type="string",
                label="Webhook路径",
                description="Webhook触发的URL路径",
                required=False,
                default="",
                placeholder="/webhook/workflow_id",
                depends_on={"trigger_type": ["webhook"]}
            ),
            'webhook_method': FieldConfig(
                type="select",
                label="HTTP方法",
                description="接受的HTTP请求方法",
                required=False,
                default="POST",
                options=[
                    {"value": "GET", "label": "GET"},
                    {"value": "POST", "label": "POST"},
                    {"value": "PUT", "label": "PUT"},
                    {"value": "PATCH", "label": "PATCH"},
                ],
                depends_on={"trigger_type": ["webhook"]}
            ),
            'schedule_cron': FieldConfig(
                type="string",
                label="Cron表达式",
                description="定时任务的Cron表达式",
                required=False,
                placeholder="0 0 * * * (每天零点)",
                depends_on={"trigger_type": ["schedule"]}
            ),
            'schedule_interval': FieldConfig(
                type="number",
                label="执行间隔(分钟)",
                description="定时执行的间隔时间",
                required=False,
                min_value=1,
                max_value=1440,
                depends_on={"trigger_type": ["schedule"]}
            ),
            'input_parameters': FieldConfig(
                type="array",
                label="输入参数定义",
                description="工作流接收的输入参数",
                required=False,
                default=[],
                properties={
                    "name": {"type": "string", "label": "参数名称"},
                    "type": {"type": "select", "label": "类型", "options": [
                        {"value": "string", "label": "字符串"},
                        {"value": "number", "label": "数字"},
                        {"value": "boolean", "label": "布尔值"},
                        {"value": "array", "label": "数组"},
                        {"value": "object", "label": "对象"},
                    ]},
                    "required": {"type": "boolean", "label": "必填", "default": False},
                    "default": {"type": "string", "label": "默认值"},
                    "description": {"type": "string", "label": "说明"},
                }
            ),
        },
        input_schema={
            "type": "object",
            "properties": {}
        },
        output_schema={
            "type": "object",
            "properties": {
                "triggered_at": {"type": "string", "description": "触发时间"},
                "input_data": {"type": "object", "description": "输入数据"},
                "execution_id": {"type": "string", "description": "执行ID"},
            }
        },
        examples=[
            {"trigger_type": "webhook", "webhook_path": "/api/webhook/customer"},
            {"trigger_type": "schedule", "schedule_interval": 60},
        ]
    )

    # 2. 对话历史节点 (Chat History)
    configs['chat_history'] = NodeConfig(
        name="对话历史",
        node_type="chat_history",
        description="管理对话上下文历史，支持存储和检索对话记录",
        category="核心功能",
        config_fields={
            'operation': FieldConfig(
                type="select",
                label="操作类型",
                description="对对话历史执行的操作",
                required=True,
                default="read",
                options=[
                    {"value": "read", "label": "读取历史", "description": "获取历史对话记录"},
                    {"value": "append", "label": "追加记录", "description": "添加新的对话记录"},
                    {"value": "clear", "label": "清空历史",
                        "description": "清空指定对话的历史"},
                    {"value": "search", "label": "搜索历史", "description": "搜索历史对话"},
                ]
            ),
            'conversation_id': FieldConfig(
                type="string",
                label="对话ID",
                description="对话会话的唯一标识",
                required=True,
                default="${conversation_id}",
                placeholder="对话会话ID"
            ),
            'max_messages': FieldConfig(
                type="number",
                label="最大消息数",
                description="获取的最大历史消息数量",
                required=False,
                default=20,
                min_value=1,
                max_value=100,
                depends_on={"operation": ["read"]}
            ),
            'include_system': FieldConfig(
                type="boolean",
                label="包含系统消息",
                description="是否包含系统设置的消息",
                required=False,
                default=True,
                depends_on={"operation": ["read"]}
            ),
            'message_content': FieldConfig(
                type="text",
                label="消息内容",
                description="要追加的消息内容",
                required=False,
                multiline=True,
                depends_on={"operation": ["append"]}
            ),
            'message_role': FieldConfig(
                type="select",
                label="消息角色",
                description="发送消息的角色",
                required=False,
                default="user",
                options=[
                    {"value": "user", "label": "用户"},
                    {"value": "assistant", "label": "AI助手"},
                    {"value": "system", "label": "系统"},
                ],
                depends_on={"operation": ["append"]}
            ),
            'search_query': FieldConfig(
                type="string",
                label="搜索关键词",
                description="搜索历史对话的关键词",
                required=False,
                depends_on={"operation": ["search"]}
            ),
            'search_limit': FieldConfig(
                type="number",
                label="搜索结果数",
                description="返回的最大搜索结果数",
                required=False,
                default=10,
                depends_on={"operation": ["search"]}
            ),
        },
        input_schema={
            "type": "object",
            "properties": {
                "conversation_id": {"type": "string"},
                "message": {"type": "string"},
            }
        },
        output_schema={
            "type": "object",
            "properties": {
                "messages": {"type": "array", "description": "消息列表"},
                "count": {"type": "number", "description": "消息数量"},
                "conversation_id": {"type": "string"},
            }
        },
        examples=[
            {"operation": "read", "max_messages": 10},
            {"operation": "append", "message_content": "用户输入"},
        ]
    )

    # 3. 数据输入节点 (Data Input)
    configs['data_input'] = NodeConfig(
        name="数据输入",
        node_type="data_input",
        description="工作流的数据入口，支持多种数据来源和格式",
        category="核心功能",
        config_fields={
            'input_type': FieldConfig(
                type="select",
                label="输入类型",
                description="选择数据输入的方式",
                required=True,
                default="json",
                options=[
                    {"value": "json", "label": "JSON数据",
                        "description": "接收JSON格式的输入数据"},
                    {"value": "form", "label": "表单数据", "description": "接收表单字段输入"},
                    {"value": "file", "label": "文件上传", "description": "接收文件上传"},
                    {"value": "database", "label": "数据库查询",
                        "description": "从数据库查询数据"},
                    {"value": "api", "label": "API接口",
                        "description": "调用外部API获取数据"},
                    {"value": "variable", "label": "变量引用",
                        "description": "引用上游节点的输出变量"},
                    {"value": "workflow_input", "label": "工作流输入",
                        "description": "接收工作流入口参数"},
                    {"value": "csv", "label": "CSV数据", "description": "解析CSV格式数据"},
                ]
            ),
            'output_variable': FieldConfig(
                type="string",
                label="输出变量名",
                description="存储输入数据的变量名",
                required=True,
                default="input_data",
                placeholder="变量名"
            ),
            'required_fields': FieldConfig(
                type="array",
                label="必填字段",
                description="指定哪些字段为必填项",
                required=False,
                default=[],
                placeholder="选择必填字段"
            ),
            'validation_enabled': FieldConfig(
                type="boolean",
                label="启用验证",
                description="是否启用输入数据验证",
                required=False,
                default=True
            ),
            # 数据库查询配置
            'database_config': FieldConfig(
                type="object",
                label="数据库查询配置",
                description="从数据库查询数据的配置",
                required=False,
                depends_on={"input_type": ["database"]},
                properties={
                    "query": {"type": "text", "label": "查询语句"},
                    "fields": {"type": "array", "label": "查询字段", "default": ["*"]},
                    "parameters": {"type": "object", "label": "查询参数"},
                    "timeout": {"type": "number", "label": "超时时间", "default": 30},
                    "limit": {"type": "number", "label": "限制", "default": 100},
                }
            ),
            # API配置
            'api_config': FieldConfig(
                type="object",
                label="API配置",
                description="调用外部API的配置",
                required=False,
                depends_on={"input_type": ["api"]},
                properties={
                    "api_url": {"type": "string", "label": "API地址"},
                    "method": {"type": "select", "label": "方法", "options": [
                        {"value": "GET"}, {"value": "POST"}, {"value": "PUT"}
                    ], "default": "GET"},
                    "headers": {"type": "object", "label": "请求头"},
                    "body": {"type": "text", "label": "请求内容"},
                    "auth_type": {"type": "select", "label": "认证", "options": [
                        {"value": "none"}, {"value": "bearer"}, {"value": "basic"}
                    ], "default": "none"},
                }
            ),
            # CSV配置
            'csv_config': FieldConfig(
                type="object",
                label="CSV配置",
                description="CSV数据解析配置",
                required=False,
                depends_on={"input_type": ["csv"]},
                properties={
                    "file_path": {"type": "string", "label": "文件路径"},
                    "has_header": {"type": "boolean", "label": "包含表头", "default": True},
                    "delimiter": {"type": "string", "label": "分隔符", "default": ","},
                }
            ),
        },
        input_schema={
            "type": "object",
            "properties": {}
        },
        output_schema={
            "type": "object",
            "properties": {
                "data": {"description": "输入数据"},
                "variables": {"type": "object", "description": "变量映射"},
                "metadata": {"type": "object", "description": "元数据"},
            }
        },
        examples=[
            {"input_type": "json", "output_variable": "user_data"},
            {"input_type": "database", "database_config": {
                "table_name": "users", "limit": 10}},
        ]
    )

    # 4. 数据输出节点 (Data Output)
    configs['data_output'] = NodeConfig(
        name="数据输出",
        node_type="data_output",
        description="工作流的结果输出，支持多种输出方式",
        category="核心功能",
        config_fields={
            'output_type': FieldConfig(
                type="select",
                label="输出类型",
                description="选择数据输出的方式",
                required=True,
                default="json",
                options=[
                    {"value": "json", "label": "JSON响应",
                        "description": "返回JSON格式数据"},
                    {"value": "file", "label": "文件下载", "description": "生成并下载文件"},
                    {"value": "database", "label": "数据库存储", "description": "保存到数据库"},
                    {"value": "api", "label": "API回调",
                        "description": "调用外部API发送数据"},
                    {"value": "webhook", "label": "Webhook回调",
                        "description": "触发Webhook"},
                    {"value": "variable", "label": "变量存储",
                        "description": "存储到工作流变量"},
                ]
            ),
            'input_variable': FieldConfig(
                type="string",
                label="输入变量名",
                description="要输出的数据变量名",
                required=True,
                default="output_data"
            ),
            'output_data': FieldConfig(
                type="object",
                label="输出数据映射",
                description="输出字段与输入变量的映射",
                required=False,
                default={}
            ),
            'save_result': FieldConfig(
                type="boolean",
                label="保存结果",
                description="是否保存执行结果到数据库",
                required=False,
                default=True
            ),
            'include_metadata': FieldConfig(
                type="boolean",
                label="包含元数据",
                description="是否在输出中包含执行元数据",
                required=False,
                default=True
            ),
            'status_field': FieldConfig(
                type="boolean",
                label="包含状态字段",
                description="是否包含success/status等状态字段",
                required=False,
                default=True
            ),
        },
        input_schema={
            "type": "object",
            "properties": {
                "output_data": {"type": "object"}
            }
        },
        output_schema={
            "type": "object",
            "properties": {
                "success": {"type": "boolean"},
                "data": {"description": "输出数据"},
                "message": {"type": "string"},
            }
        },
        examples=[
            {"output_type": "json", "input_variable": "result"},
            {"output_type": "file", "file_type": "csv"},
        ]
    )

    # 5. 延迟节点 (Delay)
    configs['delay'] = NodeConfig(
        name="延迟",
        node_type="delay",
        description="使工作流暂停指定时间后继续执行",
        category="流程控制",
        config_fields={
            'delay_type': FieldConfig(
                type="select",
                label="延迟类型",
                description="延迟时间的指定方式",
                required=True,
                default="fixed",
                options=[
                    {"value": "fixed", "label": "固定时间", "description": "固定延迟时间"},
                    {"value": "variable", "label": "变量时间",
                        "description": "从变量读取延迟时间"},
                    {"value": "random", "label": "随机时间",
                        "description": "指定时间范围内的随机延迟"},
                ]
            ),
            'duration': FieldConfig(
                type="number",
                label="延迟时间(秒)",
                description="延迟的秒数",
                required=False,
                default=5,
                min_value=0,
                max_value=86400,
                depends_on={"delay_type": ["fixed"]}
            ),
            'duration_variable': FieldConfig(
                type="string",
                label="时间变量名",
                description="包含延迟时间的变量名(秒)",
                required=False,
                placeholder="${delay_seconds}",
                depends_on={"delay_type": ["variable"]}
            ),
            'min_duration': FieldConfig(
                type="number",
                label="最小时间(秒)",
                description="随机延迟的最小值",
                required=False,
                default=1,
                depends_on={"delay_type": ["random"]}
            ),
            'max_duration': FieldConfig(
                type="number",
                label="最大时间(秒)",
                description="随机延迟的最大值",
                required=False,
                default=10,
                depends_on={"delay_type": ["random"]}
            ),
        },
        input_schema={
            "type": "object",
            "properties": {}
        },
        output_schema={
            "type": "object",
            "properties": {
                "delayed": {"type": "boolean"},
                "duration": {"type": "number"},
                "resumed_at": {"type": "string"},
            }
        },
        examples=[
            {"delay_type": "fixed", "duration": 10},
            {"delay_type": "variable", "duration_variable": "${wait_time}"},
        ]
    )

    # 6. 等待节点 (Wait)
    configs['wait'] = NodeConfig(
        name="等待",
        node_type="wait",
        description="等待特定条件满足后继续执行",
        category="流程控制",
        config_fields={
            'wait_type': FieldConfig(
                type="select",
                label="等待类型",
                description="等待的条件类型",
                required=True,
                default="condition",
                options=[
                    {"value": "condition", "label": "条件等待", "description": "等待条件满足"},
                    {"value": "webhook", "label": "等待Webhook",
                        "description": "等待外部回调"},
                    {"value": "time", "label": "等待时间", "description": "等待指定时间"},
                    {"value": "approval", "label": "等待审批", "description": "等待人工审批"},
                ]
            ),
            'condition': FieldConfig(
                type="text",
                label="等待条件",
                description="需要满足的条件(使用变量表达式)",
                required=False,
                multiline=True,
                placeholder="data.status == 'ready'",
                depends_on={"wait_type": ["condition"]}
            ),
            'timeout': FieldConfig(
                type="number",
                label="超时时间(秒)",
                description="等待超时时间",
                required=False,
                default=3600,
                min_value=60,
                max_value=86400
            ),
            'timeout_action': FieldConfig(
                type="select",
                label="超时处理",
                description="等待超时的处理方式",
                required=False,
                default="continue",
                options=[
                    {"value": "continue", "label": "继续执行",
                        "description": "超时后继续工作流"},
                    {"value": "fail", "label": "标记失败", "description": "超时后标记为失败"},
                    {"value": "retry", "label": "重试", "description": "超时后重新等待"},
                ]
            ),
            'webhook_path': FieldConfig(
                type="string",
                label="Webhook路径",
                description="接收回调的Webhook路径",
                required=False,
                placeholder="/webhook/wait_id",
                depends_on={"wait_type": ["webhook"]}
            ),
        },
        input_schema={
            "type": "object",
            "properties": {}
        },
        output_schema={
            "type": "object",
            "properties": {
                "completed": {"type": "boolean"},
                "condition_met": {"type": "boolean"},
                "wait_time": {"type": "number"},
            }
        },
        examples=[
            {"wait_type": "condition",
             "condition": "data.ready == true",
             "timeout": 300},
            {"wait_type": "webhook", "webhook_path": "/webhook/confirm"},
        ]
    )

    # 7. 定时任务节点 (Schedule)
    configs['schedule'] = NodeConfig(
        name="定时任务",
        node_type="schedule",
        description="按设定的时间计划执行工作流",
        category="核心功能",
        config_fields={
            'schedule_type': FieldConfig(
                type="select",
                label="定时类型",
                description="定时执行的类型",
                required=True,
                default="cron",
                options=[
                    {"value": "cron", "label": "Cron表达式",
                        "description": "使用Cron表达式定义时间"},
                    {"value": "interval", "label": "固定间隔",
                        "description": "按固定时间间隔执行"},
                    {"value": "specific", "label": "指定时间",
                        "description": "指定具体的执行时间"},
                ]
            ),
            'cron_expression': FieldConfig(
                type="string",
                label="Cron表达式",
                description="标准Cron格式: 分 时 日 月 周",
                required=False,
                default="0 0 * * *",
                placeholder="0 0 * * * (每天零点)",
                depends_on={"schedule_type": ["cron"]}
            ),
            'timezone': FieldConfig(
                type="select",
                label="时区",
                description="定时执行的时区",
                required=False,
                default="Asia/Shanghai",
                options=[
                    {"value": "Asia/Shanghai", "label": "北京时间(UTC+8)"},
                    {"value": "UTC", "label": "UTC时间"},
                    {"value": "America/New_York", "label": "纽约时间(UTC-5)"},
                    {"value": "Europe/London", "label": "伦敦时间(UTC+0)"},
                ]
            ),
            'interval_minutes': FieldConfig(
                type="number",
                label="执行间隔(分钟)",
                description="固定执行的间隔时间",
                required=False,
                default=60,
                min_value=1,
                max_value=10080,
                depends_on={"schedule_type": ["interval"]}
            ),
            'start_time': FieldConfig(
                type="datetime",
                label="开始时间",
                description="首次执行的开始时间",
                required=False,
                depends_on={"schedule_type": ["specific"]}
            ),
            'end_time': FieldConfig(
                type="datetime",
                label="结束时间",
                description="停止执行的时间(可选)",
                required=False,
                depends_on={"schedule_type": ["specific"]}
            ),
            'enabled': FieldConfig(
                type="boolean",
                label="是否启用",
                description="是否启用此定时任务",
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
                "scheduled": {"type": "boolean"},
                "next_run": {"type": "string"},
                "schedule_config": {"type": "object"},
            }
        },
        examples=[
            {"schedule_type": "cron",
             "cron_expression": "0 9 * * *",
             "timezone": "Asia/Shanghai"},
            {"schedule_type": "interval", "interval_minutes": 30},
        ]
    )
