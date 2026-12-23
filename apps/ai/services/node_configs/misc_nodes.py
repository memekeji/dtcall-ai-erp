# -*- coding: utf-8 -*-
"""misc_nodes 节点配置构建器（自 apps/ai/services/complete_node_config.py 原样搬移）。"""

from apps.ai.services.node_configs.base import FieldConfig, NodeConfig


def build_misc_nodes_configs(configs):
    configs['code_execution'] = NodeConfig(
        name="代码执行",
        node_type="code_execution",
        description="代码执行节点当前禁用，需独立隔离执行服务",
        category="其他功能",
        config_fields={
            'code': FieldConfig(
                type="code",
                label="代码",
                description="当前不会在Web进程执行代码",
                required=True,
                language="python",
                multiline=True,
                rows=15,
                placeholder="# 输入变量: input_data\n# 输出变量: result\n\nresult = {\n    'processed': True,\n    'data': input_data\n}"
            ),
            'input_variables': FieldConfig(
                type="array",
                label="输入变量",
                description="代码中可以使用的输入变量",
                required=False,
                default=[]
            ),
            'output_variable': FieldConfig(
                type="string",
                label="输出变量名",
                description="代码执行结果存储的变量名",
                required=True,
                default="result"
            ),
            'timeout': FieldConfig(
                type="number",
                label="超时时间(秒)",
                description="代码执行超时时间",
                required=False,
                default=30,
                min_value=1,
                max_value=300
            ),
            'error_handling': FieldConfig(
                type="select",
                label="错误处理",
                description="代码执行出错时的处理",
                required=False,
                default="error",
                options=[
                    {"value": "error", "label": "报错", "description": "直接抛出错误"},
                    {"value": "continue", "label": "继续",
                        "description": "继续执行并返回错误信息"},
                    {"value": "default", "label": "使用默认值", "description": "使用默认输出"},
                ]
            ),
        },
        input_schema={
            "type": "object",
            "properties": {}
        },
        output_schema={
            "type": "object",
            "properties": {
                "result": {"description": "代码执行结果"},
                "success": {"type": "boolean"},
                "error": {"type": "string"},
            }
        },
        examples=[
            {
                "code": "# 数据处理示例\ndata = input_data['items']\ntotal = sum(item['price'] for item in data)\nresult = {'total': total, 'count': len(data)}",
                "input_variables": ["input_data"]
            }
        ]
    )

    # 35. 代码块节点 (Code Block)
    configs['code_block'] = NodeConfig(
        name="代码块",
        node_type="code_block",
        description="代码块节点当前禁用，需独立隔离执行服务",
        category="其他功能",
        config_fields={
            'language': FieldConfig(
                type="select",
                label="代码语言",
                description="代码的语言类型",
                required=False,
                default="python",
                options=[
                    {"value": "python", "label": "Python"},
                    {"value": "javascript", "label": "JavaScript"},
                    {"value": "bash", "label": "Bash"},
                    {"value": "sql", "label": "SQL"},
                ]
            ),
            'code': FieldConfig(
                type="text",
                label="代码内容",
                description="代码块内容",
                required=False,
                multiline=True,
                rows=10
            ),
            'description': FieldConfig(
                type="string",
                label="描述",
                description="代码块的功能描述",
                required=False
            ),
        },
        input_schema={
            "type": "object",
            "properties": {}
        },
        output_schema={
            "type": "object",
            "properties": {}
        },
        examples=[
            {"description": "数据预处理", "language": "python"}
        ]
    )

    # 36. 工具调用节点 (Tool Calling)
    configs['tool_calling'] = NodeConfig(
        name="工具调用",
        node_type="tool_calling",
        description="调用外部工具或API",
        category="其他功能",
        config_fields={
            'tool_name': FieldConfig(
                type="string",
                label="工具名称",
                description="要调用的工具名称",
                required=True,
                placeholder="search_weather"
            ),
            'tool_type': FieldConfig(
                type="select",
                label="工具类型",
                description="工具的类型",
                required=True,
                default="function",
                options=[
                    {"value": "function", "label": "函数工具"},
                    {"value": "api", "label": "API工具"},
                    {"value": "plugin", "label": "插件工具"},
                ]
            ),
            'parameters': FieldConfig(
                type="object",
                label="工具参数",
                description="调用工具的参数",
                required=False,
                default={}
            ),
            'output_variable': FieldConfig(
                type="string",
                label="输出变量名",
                required=True,
                default="tool_result"
            ),
            'timeout': FieldConfig(
                type="number",
                label="超时时间(秒)",
                required=False,
                default=60
            ),
        },
        input_schema={
            "type": "object",
            "properties": {}
        },
        output_schema={
            "type": "object",
            "properties": {
                "result": {"description": "工具执行结果"},
                "success": {"type": "boolean"},
                "error": {"type": "string"},
            }
        },
        examples=[
            {
                "tool_name": "search_weather",
                "parameters": {"city": "${city}"}
            }
        ]
    )

    # 37. 通知节点 (Notification)
    configs['notification'] = NodeConfig(
        name="通知",
        node_type="notification",
        description="发送各类通知消息",
        category="其他功能",
        config_fields={
            'notification_type': FieldConfig(
                type="select",
                label="通知类型",
                description="选择通知发送方式",
                required=True,
                default="email",
                options=[
                    {"value": "email", "label": "邮件通知"},
                    {"value": "sms", "label": "短信通知"},
                    {"value": "webhook", "label": "Webhook回调"},
                    {"value": "in_app", "label": "站内通知"},
                    {"value": "dingtalk", "label": "钉钉通知"},
                    {"value": "wechat", "label": "企业微信"},
                    {"value": "ticket", "label": "创建工单"},
                    {"value": "log", "label": "记录日志"},
                ]
            ),
            'title': FieldConfig(
                type="string",
                label="通知标题",
                description="通知的标题",
                required=True,
                placeholder="工作流通知"
            ),
            'message': FieldConfig(
                type="text",
                label="通知内容",
                description="通知的消息内容",
                required=True,
                multiline=True,
                rows=6
            ),
            'priority': FieldConfig(
                type="select",
                label="优先级",
                description="通知优先级",
                required=False,
                default="medium",
                options=[
                    {"value": "low", "label": "低"},
                    {"value": "medium", "label": "中"},
                    {"value": "high", "label": "高"},
                    {"value": "urgent", "label": "紧急"},
                ]
            ),
            'trigger_type': FieldConfig(
                type="select",
                label="触发类型",
                description="什么情况下发送通知",
                required=False,
                default="always",
                options=[
                    {"value": "always", "label": "始终发送"},
                    {"value": "condition", "label": "满足条件时"},
                    {"value": "on_error", "label": "出错时"},
                    {"value": "on_success", "label": "成功时"},
                ]
            ),
            'condition': FieldConfig(
                type="string",
                label="触发条件",
                description="发送通知的条件表达式",
                required=False,
                placeholder="data.status == 'failed'",
                depends_on={"trigger_type": ["condition"]}
            ),
            # 邮件配置
            'recipients': FieldConfig(
                type="array",
                label="收件人",
                description="通知接收者列表",
                required=False,
                properties={
                    "users": {"type": "array", "label": "用户列表"},
                    "emails": {"type": "array", "label": "邮箱列表"},
                },
                depends_on={"notification_type": ["email", "in_app"]}
            ),
        },
        input_schema={
            "type": "object",
            "properties": {}
        },
        output_schema={
            "type": "object",
            "properties": {
                "sent": {"type": "boolean"},
                "sent_at": {"type": "string"},
                "recipient_count": {"type": "number"},
            }
        },
        examples=[
            {
                "notification_type": "email",
                "title": "工作流执行完成",
                "message": "工作流${workflow_name}已执行完成，结果：${result}",
                "priority": "medium"
            }
        ]
    )

    # 38. 问答交互节点 (QA Interaction)
    configs['qa_interaction'] = NodeConfig(
        name="问答交互",
        node_type="qa_interaction",
        description="与用户进行问答交互",
        category="其他功能",
        config_fields={
            'question': FieldConfig(
                type="string",
                label="问题",
                description="向用户展示的问题",
                required=True,
                placeholder="请确认您的选择："
            ),
            'question_type': FieldConfig(
                type="select",
                label="问题类型",
                description="问题的类型",
                required=True,
                default="text",
                options=[
                    {"value": "text", "label": "文本输入"},
                    {"value": "choice", "label": "单选"},
                    {"value": "multi_choice", "label": "多选"},
                    {"value": "confirm", "label": "确认/取消"},
                ]
            ),
            'options': FieldConfig(
                type="array",
                label="选项",
                description="选择题的选项",
                required=False,
                properties={
                    "value": {"type": "string", "label": "选项值"},
                    "label": {"type": "string", "label": "选项标签"},
                },
                depends_on={"question_type": ["choice", "multi_choice"]}
            ),
            'default_value': FieldConfig(
                type="string",
                label="默认值",
                description="用户未回答时的默认值",
                required=False
            ),
            'timeout': FieldConfig(
                type="number",
                label="等待时间(秒)",
                description="等待用户回答的超时时间",
                required=False,
                default=300
            ),
            'output_variable': FieldConfig(
                type="string",
                label="输出变量名",
                required=True,
                default="answer"
            ),
        },
        input_schema={
            "type": "object",
            "properties": {}
        },
        output_schema={
            "type": "object",
            "properties": {
                "answer": {"description": "用户的回答"},
                "answered": {"type": "boolean", "description": "是否已回答"},
                "answered_at": {"type": "string", "description": "回答时间"},
            }
        },
        examples=[
            {
                "question": "请选择处理方式：",
                "question_type": "choice",
                "options": [
                    {"value": "approve", "label": "批准"},
                    {"value": "reject", "label": "拒绝"},
                    {"value": "pending", "label": "待定"},
                ]
            }
        ]
    )
