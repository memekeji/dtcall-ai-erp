# -*- coding: utf-8 -*-
"""integration 节点配置构建器（自 apps/ai/services/complete_node_config.py 原样搬移）。"""

from apps.ai.services.node_configs.base import FieldConfig, NodeConfig


def build_integration_configs(configs):
    configs['http_request'] = NodeConfig(
        name="HTTP请求",
        node_type="http_request",
        description="发送HTTP请求调用外部API",
        category="外部集成",
        config_fields={
            'api_url': FieldConfig(
                type="string",
                label="API地址",
                description="请求的目标API地址",
                required=True,
                placeholder="https://api.example.com/endpoint"
            ),
            'method': FieldConfig(
                type="select",
                label="请求方法",
                description="HTTP请求方法",
                required=True,
                default="GET",
                options=[
                    {"value": "GET", "label": "GET"},
                    {"value": "POST", "label": "POST"},
                    {"value": "PUT", "label": "PUT"},
                    {"value": "PATCH", "label": "PATCH"},
                    {"value": "DELETE", "label": "DELETE"},
                ]
            ),
            'headers': FieldConfig(
                type="object",
                label="请求头",
                description="HTTP请求头",
                required=False,
                default={}
            ),
            'request_body': FieldConfig(
                type="text",
                label="请求体",
                description="POST/PUT/PATCH请求的请求体",
                required=False,
                multiline=True,
                rows=6,
                depends_on={"method": ["POST", "PUT", "PATCH"]}
            ),
            'content_type': FieldConfig(
                type="select",
                label="内容类型",
                description="请求体的Content-Type",
                required=False,
                default="application/json",
                options=[
                    {"value": "application/json", "label": "JSON"},
                    {"value": "application/x-www-form-urlencoded", "label": "表单"},
                    {"value": "multipart/form-data",
                        "label": "multipart/form-data"},
                    {"value": "text/plain", "label": "纯文本"},
                    {"value": "text/xml", "label": "XML"},
                ]
            ),
            'auth_type': FieldConfig(
                type="select",
                label="认证方式",
                description="API认证方式",
                required=False,
                default="none",
                options=[
                    {"value": "none", "label": "无认证"},
                    {"value": "bearer", "label": "Bearer Token"},
                    {"value": "basic", "label": "基础认证"},
                    {"value": "api_key", "label": "API Key"},
                    {"value": "oauth2", "label": "OAuth 2.0"},
                ]
            ),
            'auth_config': FieldConfig(
                type="object",
                label="认证配置",
                description="认证相关信息",
                required=False,
                properties={
                    "username": {"type": "string", "label": "用户名"},
                    "password": {"type": "string", "label": "密码"},
                    "token": {"type": "string", "label": "访问令牌"},
                    "api_key": {"type": "string", "label": "API密钥"},
                    "client_id": {"type": "string", "label": "客户端ID", "default": ""},
                }
            ),
            'timeout': FieldConfig(
                type="number",
                label="超时时间(秒)",
                description="请求超时时间",
                required=False,
                default=30,
                min_value=1,
                max_value=300
            ),
            'retry_count': FieldConfig(
                type="number",
                label="重试次数",
                description="请求失败时的重试次数",
                required=False,
                default=3,
                min_value=0,
                max_value=10
            ),
            'output_variable': FieldConfig(
                type="string",
                label="输出变量名",
                description="存储响应结果的变量名",
                required=True,
                default="http_response"
            ),
            'response_format': FieldConfig(
                type="select",
                label="响应格式",
                description="期望的响应数据格式",
                required=False,
                default="json",
                options=[
                    {"value": "json", "label": "JSON"},
                    {"value": "xml", "label": "XML"},
                    {"value": "text", "label": "纯文本"},
                    {"value": "binary", "label": "二进制"},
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
                "status_code": {"type": "number", "description": "HTTP状态码"},
                "headers": {"type": "object", "description": "响应头"},
                "body": {"description": "响应体"},
                "ok": {"type": "boolean", "description": "是否成功"},
                "elapsed": {"type": "number", "description": "响应时间(秒)"},
            }
        },
        examples=[
            {
                "api_url": "https://api.example.com/users",
                "method": "GET",
                "auth_type": "bearer",
                "auth_config": {"token": "${token}"}
            },
            {
                "api_url": "https://api.example.com/orders",
                "method": "POST",
                "request_body": "{\"user_id\": \"${user_id}\", \"items\": ${items}}"
            }
        ]
    )

    # 27. Webhook节点
    configs['webhook'] = NodeConfig(
        name="Webhook",
        node_type="webhook",
        description="发送Webhook回调",
        category="外部集成",
        config_fields={
            'webhook_url': FieldConfig(
                type="string",
                label="Webhook URL",
                description="接收回调的目标URL",
                required=True,
                placeholder="https://example.com/webhook"
            ),
            'method': FieldConfig(
                type="select",
                label="请求方法",
                description="Webhook请求方法",
                required=False,
                default="POST",
                options=[
                    {"value": "POST", "label": "POST"},
                    {"value": "PUT", "label": "PUT"},
                ]
            ),
            'payload': FieldConfig(
                type="text",
                label="负载内容",
                description="要发送的数据负载",
                required=False,
                multiline=True,
                rows=6,
                default="{}"
            ),
            'headers': FieldConfig(
                type="object",
                label="请求头",
                description="额外的请求头",
                required=False,
                default={}
            ),
            'timeout': FieldConfig(
                type="number",
                label="超时时间(秒)",
                required=False,
                default=10
            ),
            'output_variable': FieldConfig(
                type="string",
                label="输出变量名",
                required=True,
                default="webhook_result"
            ),
        },
        input_schema={
            "type": "object",
            "properties": {}
        },
        output_schema={
            "type": "object",
            "properties": {
                "sent": {"type": "boolean", "description": "是否发送成功"},
                "status_code": {"type": "number"},
                "response": {"description": "响应内容"},
            }
        },
        examples=[
            {
                "webhook_url": "https://hooks.example.com/notify",
                "payload": "{\"event\": \"task_completed\", \"data\": ${task_data}}"
            }
        ]
    )

    # 28. 数据库查询节点 (Database Query)
    configs['database_query'] = NodeConfig(
        name="数据库查询",
        node_type="database_query",
        description="执行数据库查询操作",
        category="外部集成",
        config_fields={
            'connection_type': FieldConfig(
                type="select",
                label="连接方式",
                description="数据库连接方式",
                required=True,
                default="project",
                options=[
                    {"value": "project", "label": "使用项目数据库"},
                    {"value": "custom", "label": "自定义连接"},
                ]
            ),
            'connection_string': FieldConfig(
                type="string",
                label="连接字符串",
                description="自定义数据库连接字符串",
                required=False,
                placeholder="mysql://user:pass@host:port/dbname",
                depends_on={"connection_type": ["custom"]}
            ),
            'query_type': FieldConfig(
                type="select",
                label="查询模式",
                description="查询方式",
                required=True,
                default="wizard",
                options=[
                    {"value": "wizard", "label": "向导模式"},
                    {"value": "sql", "label": "SQL模式"},
                ]
            ),
            'table_name': FieldConfig(
                type="string",
                label="数据表",
                description="要查询的数据表名",
                required=False,
                depends_on={"query_type": ["wizard"]}
            ),
            'wizard_config': FieldConfig(
                type="object",
                label="向导配置",
                description="向导模式下的查询配置",
                required=False,
                properties={
                    "fields": {"type": "array", "label": "查询字段", "default": ["*"]},
                    "filters": {"type": "object", "label": "筛选条件"},
                    "order_by": {"type": "array", "label": "排序字段"},
                    "limit": {"type": "number", "label": "限制", "default": 100},
                    "offset": {"type": "number", "label": "偏移量", "default": 0},
                }
            ),
            'sql_query': FieldConfig(
                type="text",
                label="SQL语句",
                description="完整的SQL查询语句",
                required=False,
                multiline=True,
                rows=6,
                placeholder="SELECT * FROM table WHERE condition",
                depends_on={"query_type": ["sql"]}
            ),
            'parameters': FieldConfig(
                type="object",
                label="查询参数",
                description="SQL参数化查询的参数",
                required=False,
                default={}
            ),
            'output_variable': FieldConfig(
                type="string",
                label="输出变量名",
                required=True,
                default="query_result"
            ),
            'timeout': FieldConfig(
                type="number",
                label="超时时间(秒)",
                required=False,
                default=30
            ),
        },
        input_schema={
            "type": "object",
            "properties": {}
        },
        output_schema={
            "type": "object",
            "properties": {
                "data": {"type": "array", "description": "查询结果"},
                "count": {"type": "number", "description": "结果数量"},
                "fields": {"type": "array", "description": "字段列表"},
            }
        },
        examples=[
            {
                "query_type": "wizard",
                "table_name": "users",
                "wizard_config": {
                    "fields": ["id", "name", "email"],
                    "limit": 10
                }
            },
            {
                "query_type": "sql",
                "sql_query": "SELECT * FROM orders WHERE user_id = :user_id",
                "parameters": {"user_id": "${user_id}"}
            }
        ]
    )

    # 29. 消息队列节点 (Message Queue)
    configs['message_queue'] = NodeConfig(
        name="消息队列",
        node_type="message_queue",
        description="发送消息到消息队列",
        category="外部集成",
        config_fields={
            'queue_type': FieldConfig(
                type="select",
                label="队列类型",
                description="使用的消息队列类型",
                required=True,
                default="rabbitmq",
                options=[
                    {"value": "rabbitmq", "label": "RabbitMQ"},
                    {"value": "kafka", "label": "Kafka"},
                    {"value": "redis", "label": "Redis队列"},
                    {"value": "activemq", "label": "ActiveMQ"},
                ]
            ),
            'queue_name': FieldConfig(
                type="string",
                label="队列名称",
                description="消息队列名称",
                required=True,
                placeholder="task_queue"
            ),
            'message': FieldConfig(
                type="text",
                label="消息内容",
                description="要发送的消息内容",
                required=True,
                multiline=True,
                rows=4,
                default="{}"
            ),
            'priority': FieldConfig(
                type="select",
                label="消息优先级",
                description="消息的优先级",
                required=False,
                default="normal",
                options=[
                    {"value": "low", "label": "低"},
                    {"value": "normal", "label": "普通"},
                    {"value": "high", "label": "高"},
                ]
            ),
            'delay': FieldConfig(
                type="number",
                label="延迟时间(秒)",
                description="消息延迟发送时间",
                required=False,
                default=0
            ),
            'output_variable': FieldConfig(
                type="string",
                label="输出变量名",
                required=True,
                default="queue_result"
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
                "message_id": {"type": "string"},
                "queue": {"type": "string"},
            }
        },
        examples=[
            {
                "queue_type": "redis",
                "queue_name": "notifications",
                "message": "{\"type\": \"alert\", \"data\": ${alert_data}}"
            }
        ]
    )
