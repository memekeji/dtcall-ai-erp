# -*- coding: utf-8 -*-
"""ai_nodes 节点配置构建器（自 apps/ai/services/complete_node_config.py 原样搬移）。"""

from apps.ai.services.node_configs.base import FieldConfig, NodeConfig


def build_ai_nodes_configs(configs):
    configs['ai_generation'] = NodeConfig(
        name="AI生成",
        node_type="ai_generation",
        description="使用大语言模型生成内容，支持多种模型",
        category="AI处理",
        config_fields={
            'model_id': FieldConfig(
                type="select",
                label="AI模型",
                description="选择用于生成的AI模型",
                required=True,
                default="gpt-4",
                options=[
                    {"value": "gpt-4", "label": "GPT-4",
                        "description": "OpenAI GPT-4, 强大的推理能力"},
                    {"value": "gpt-4-turbo", "label": "GPT-4 Turbo",
                        "description": "GPT-4 Turbo, 更快的速度"},
                    {"value": "gpt-3.5-turbo",
                     "label": "GPT-3.5 Turbo",
                     "description": "性价比之选"},
                    {"value": "claude-3-opus", "label": "Claude 3 Opus",
                        "description": "Anthropic Claude 3 Opus"},
                    {"value": "claude-3-sonnet",
                     "label": "Claude 3 Sonnet",
                     "description": "Claude 3 Sonnet"},
                    {"value": "claude-3-haiku", "label": "Claude 3 Haiku",
                        "description": "Claude 3 Haiku, 快速响应"},
                    {"value": "ernie-4", "label": "文心一言4.0",
                        "description": "百度文心一言4.0"},
                    {"value": "qianwen-max", "label": "通义千问Max",
                        "description": "阿里通义千问Max"},
                ]
            ),
            'prompt': FieldConfig(
                type="text",
                label="提示词",
                description="AI生成使用的提示词模板，支持变量引用${var}",
                required=True,
                multiline=True,
                rows=10,
                placeholder="请根据以下信息生成内容：\n\n输入数据：${input_data}\n\n要求：..."
            ),
            'prompt_type': FieldConfig(
                type="select",
                label="提示词类型",
                description="提示词的格式类型",
                required=False,
                default="free",
                options=[
                    {"value": "free", "label": "自由格式", "description": "不限制输出格式"},
                    {"value": "structured", "label": "结构化输出",
                        "description": "按指定格式输出JSON"},
                    {"value": "conversation", "label": "对话模式",
                        "description": "模拟对话交互"},
                    {"value": "few_shot", "label": "Few-shot",
                        "description": "提供示例的生成"},
                ]
            ),
            'output_schema': FieldConfig(
                type="text",
                label="输出Schema",
                description="期望输出数据的JSON Schema",
                required=False,
                multiline=True,
                rows=6,
                placeholder='{"type": "object", "properties": {"answer": {"type": "string"}}}',
                depends_on={"prompt_type": ["structured"]}
            ),
            'temperature': FieldConfig(
                type="number",
                label="Temperature",
                description="控制输出的随机性，0-2之间，值越高越随机",
                required=False,
                default=0.7,
                min_value=0,
                max_value=2
            ),
            'max_tokens': FieldConfig(
                type="number",
                label="最大输出token",
                description="生成内容的最大长度",
                required=False,
                default=2000,
                min_value=100,
                max_value=32000
            ),
            'top_p': FieldConfig(
                type="number",
                label="Top P",
                description="核采样参数，0-1之间",
                required=False,
                default=1.0,
                min_value=0,
                max_value=1
            ),
            'frequency_penalty': FieldConfig(
                type="number",
                label="频率惩罚",
                description="降低重复token的权重，-2到2之间",
                required=False,
                default=0,
                min_value=-2,
                max_value=2
            ),
            'presence_penalty': FieldConfig(
                type="number",
                label="存在惩罚",
                description="降低已出现token的权重，-2到2之间",
                required=False,
                default=0,
                min_value=-2,
                max_value=2
            ),
            'stop_sequences': FieldConfig(
                type="array",
                label="停止序列",
                description="生成到这些序列时停止",
                required=False,
                default=[]
            ),
            'output_variable': FieldConfig(
                type="string",
                label="输出变量名",
                description="存储AI生成结果的变量名",
                required=True,
                default="ai_output"
            ),
            'input_variables': FieldConfig(
                type="array",
                label="输入变量列表",
                description="提示词中使用的变量列表",
                required=False,
                default=[],
                placeholder="在提示词中使用${变量名}引用"
            ),
            'system_prompt': FieldConfig(
                type="text",
                label="系统提示词",
                description="设置AI的角色和行为规则",
                required=False,
                multiline=True,
                rows=4,
                placeholder="你是一个专业的助手..."
            ),
            'stream_output': FieldConfig(
                type="boolean",
                label="流式输出",
                description="是否启用流式输出（实时返回生成内容）",
                required=False,
                default=False
            ),
            'error_handling': FieldConfig(
                type="select",
                label="错误处理",
                description="AI调用失败时的处理方式",
                required=False,
                default="retry",
                options=[
                    {"value": "retry", "label": "重试", "description": "自动重试指定次数"},
                    {"value": "fallback", "label": "降级", "description": "使用备用模型"},
                    {"value": "error", "label": "报错", "description": "直接抛出错误"},
                    {"value": "default", "label": "使用默认值",
                        "description": "使用预设的默认值"},
                ]
            ),
            'max_retries': FieldConfig(
                type="number",
                label="最大重试次数",
                description="失败时的最大重试次数",
                required=False,
                default=3,
                min_value=0,
                max_value=10
            ),
        },
        input_schema={
            "type": "object",
            "properties": {
                "input_data": {"description": "输入数据"},
                "context": {"type": "object", "description": "上下文信息"},
            }
        },
        output_schema={
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "生成的文本"},
                "usage": {"type": "object", "description": "Token使用统计"},
                "model": {"type": "string", "description": "使用的模型"},
            }
        },
        examples=[
            {
                "model_id": "gpt-4",
                "prompt": "请总结以下内容：\n\n${content}\n\n总结：",
                "temperature": 0.5,
                "output_variable": "summary"
            },
            {
                "model_id": "claude-3-sonnet",
                "prompt_type": "structured",
                "output_schema": '{"type": "object", "properties": {"sentiment": {"type": "string"}, "score": {"type": "number"}}}',
            }
        ]
    )

    # 9. AI分类节点 (AI Classification)
    configs['ai_classification'] = NodeConfig(
        name="AI分类",
        node_type="ai_classification",
        description="使用AI对输入内容进行分类，支持单标签、多标签和二分类",
        category="AI处理",
        config_fields={
            'model_id': FieldConfig(
                type="select",
                label="AI模型",
                description="选择用于分类的AI模型",
                required=False,
                default="gpt-4",
                options=[
                    {"value": "gpt-4", "label": "GPT-4"},
                    {"value": "gpt-3.5-turbo", "label": "GPT-3.5 Turbo"},
                    {"value": "claude-3-sonnet", "label": "Claude 3 Sonnet"},
                ]
            ),
            'classification_type': FieldConfig(
                type="select",
                label="分类类型",
                description="选择分类的类型",
                required=True,
                default="single",
                options=[
                    {"value": "single", "label": "单标签分类",
                        "description": "只返回一个最匹配的类别"},
                    {"value": "multi", "label": "多标签分类",
                        "description": "可以返回多个匹配的类别"},
                    {"value": "binary", "label": "二分类", "description": "是/否类型的分类"},
                ]
            ),
            'categories': FieldConfig(
                type="array",
                label="分类选项",
                description="所有可能的分类类别",
                required=True,
                properties={
                    "value": {"type": "string", "label": "分类值"},
                    "label": {"type": "string", "label": "分类名称"},
                    "description": {"type": "string", "label": "分类说明"},
                }
            ),
            'input_variable': FieldConfig(
                type="string",
                label="输入变量名",
                description="要分类的文本来源变量",
                required=True,
                default="input_text"
            ),
            'output_variable': FieldConfig(
                type="string",
                label="输出变量名",
                description="存储分类结果的变量名",
                required=True,
                default="classification_result"
            ),
            'temperature': FieldConfig(
                type="number",
                label="Temperature",
                description="控制分类的确定性，值越低越确定",
                required=False,
                default=0.3,
                min_value=0,
                max_value=1
            ),
            'return_scores': FieldConfig(
                type="boolean",
                label="返回分数",
                description="是否返回每个类别的置信度分数",
                required=False,
                default=True
            ),
            'allow_none': FieldConfig(
                type="boolean",
                label="允许无匹配",
                description="当没有合适类别时是否返回none",
                required=False,
                default=False
            ),
        },
        input_schema={
            "type": "object",
            "properties": {
                "input_text": {"type": "string", "description": "待分类的文本"}
            }
        },
        output_schema={
            "type": "object",
            "properties": {
                "categories": {"type": "array", "description": "匹配的类别列表"},
                "scores": {"type": "object", "description": "各类别的置信度"},
                "predicted": {"type": "string", "description": "预测的类别"},
            }
        },
        examples=[
            {
                "classification_type": "single",
                "categories": [
                    {"value": "positive", "label": "正面"},
                    {"value": "negative", "label": "负面"},
                    {"value": "neutral", "label": "中性"}
                ],
                "input_variable": "review_text"
            }
        ]
    )

    # 10. AI信息提取节点 (AI Extraction)
    configs['ai_extraction'] = NodeConfig(
        name="AI信息提取",
        node_type="ai_extraction",
        description="使用AI从文本中提取结构化信息",
        category="AI处理",
        config_fields={
            'model_id': FieldConfig(
                type="select",
                label="AI模型",
                required=False,
                default="gpt-4",
                options=[
                    {"value": "gpt-4", "label": "GPT-4"},
                    {"value": "gpt-3.5-turbo", "label": "GPT-3.5 Turbo"},
                    {"value": "claude-3-sonnet", "label": "Claude 3 Sonnet"},
                ]
            ),
            'extraction_type': FieldConfig(
                type="select",
                label="提取类型",
                description="选择提取的方式",
                required=True,
                default="schema",
                options=[
                    {"value": "schema", "label": "Schema定义提取",
                        "description": "按定义的Schema提取"},
                    {"value": "entity", "label": "实体识别",
                        "description": "识别人名、地名等实体"},
                    {"value": "relation", "label": "关系抽取",
                        "description": "抽取实体间的关系"},
                    {"value": "freeform", "label": "自由提取",
                        "description": "自由形式的结构化提取"},
                ]
            ),
            'extraction_schema': FieldConfig(
                type="text",
                label="提取Schema",
                description="JSON格式的提取定义，指定要提取的字段和类型",
                required=True,
                multiline=True,
                rows=8,
                placeholder='''{
    "type": "object",
    "properties": {
        "name": {
            "type": "string",
            "description": "姓名"
        },
        "age": {
            "type": "number",
            "description": "年龄"
        },
        "email": {
            "type": "string",
            "description": "邮箱地址"
        }
    }
}'''
            ),
            'input_variable': FieldConfig(
                type="string",
                label="输入变量名",
                description="包含要提取内容的文本变量",
                required=True,
                default="input_text"
            ),
            'output_variable': FieldConfig(
                type="string",
                label="输出变量名",
                description="存储提取结果的变量名",
                required=True,
                default="extraction_result"
            ),
            'temperature': FieldConfig(
                type="number",
                label="Temperature",
                description="控制提取的精确度，值越低越精确",
                required=False,
                default=0.1,
                min_value=0,
                max_value=1
            ),
            'strict_mode': FieldConfig(
                type="boolean",
                label="严格模式",
                description="是否严格按照Schema格式输出",
                required=False,
                default=True
            ),
            'multiple': FieldConfig(
                type="boolean",
                label="提取多条",
                description="是否提取多条记录(如多个实体)",
                required=False,
                default=False
            ),
        },
        input_schema={
            "type": "object",
            "properties": {
                "input_text": {"type": "string", "description": "待提取的文本"}
            }
        },
        output_schema={
            "type": "object",
            "properties": {
                "data": {"description": "提取的数据"},
                "fields": {"type": "array", "description": "提取的字段列表"},
                "confidence": {"type": "number", "description": "提取置信度"},
            }
        },
        examples=[
            {
                "extraction_type": "schema",
                "extraction_schema": '{"type": "object", "properties": {"name": {"type": "string"}, "phone": {"type": "string"}}}',
                "input_variable": "contract_text"
            }
        ]
    )

    # 11. 意图识别节点 (Intent Recognition)
    configs['intent_recognition'] = NodeConfig(
        name="意图识别",
        node_type="intent_recognition",
        description="识别用户输入的意图，适用于客服、对话等场景",
        category="AI处理",
        config_fields={
            'model': FieldConfig(
                type="select",
                label="识别模型",
                description="选择意图识别模型",
                required=True,
                default="general",
                options=[
                    {"value": "general", "label": "通用意图", "description": "通用的意图识别"},
                    {"value": "customer_service", "label": "客服意图",
                        "description": "客服场景专用意图"},
                    {"value": "e_commerce", "label": "电商意图",
                        "description": "电商场景专用意图"},
                    {"value": "faq", "label": "FAQ意图", "description": "问答匹配意图"},
                ]
            ),
            'intents': FieldConfig(
                type="array",
                label="意图定义",
                description="需要识别的意图列表",
                required=True,
                properties={
                    "name": {"type": "string", "label": "意图名称"},
                    "examples": {"type": "array", "label": "示例表达"},
                    "description": {"type": "string", "label": "意图说明"},
                    "response": {"type": "string", "label": "建议回复"},
                }
            ),
            'input_variable': FieldConfig(
                type="string",
                label="输入变量名",
                description="用户输入文本的变量名",
                required=True,
                default="user_message"
            ),
            'output_variable': FieldConfig(
                type="string",
                label="输出变量名",
                description="存储识别结果的变量名",
                required=True,
                default="intent_result"
            ),
            'return_confidence': FieldConfig(
                type="boolean",
                label="返回置信度",
                description="是否返回意图识别的置信度",
                required=False,
                default=True
            ),
            'threshold': FieldConfig(
                type="number",
                label="置信度阈值",
                description="低于此阈值的意图将返回none",
                required=False,
                default=0.5,
                min_value=0,
                max_value=1
            ),
            'enable_fallback': FieldConfig(
                type="boolean",
                label="启用兜底意图",
                description="置信度低时是否返回兜底意图",
                required=False,
                default=True
            ),
            'fallback_intent': FieldConfig(
                type="string",
                label="兜底意图",
                description="置信度低时的默认意图",
                required=False,
                default="unknown"
            ),
        },
        input_schema={
            "type": "object",
            "properties": {
                "user_message": {"type": "string", "description": "用户输入"}
            }
        },
        output_schema={
            "type": "object",
            "properties": {
                "intent": {"type": "string", "description": "识别出的意图"},
                "confidence": {"type": "number", "description": "置信度"},
                "all_scores": {"type": "object", "description": "所有意图的分数"},
            }
        },
        examples=[
            {
                "model": "customer_service",
                "intents": [
                    {"value": "query", "label": "查询",
                        "examples": ["查询订单", "订单状态"]},
                    {"value": "complaint", "label": "投诉",
                        "examples": ["我要投诉", "服务太差"]},
                    {"value": "suggestion", "label": "建议",
                        "examples": ["建议改进", "希望能"]},
                ]
            }
        ]
    )

    # 12. 情感分析节点 (Sentiment Analysis)
    configs['sentiment_analysis'] = NodeConfig(
        name="情感分析",
        node_type="sentiment_analysis",
        description="分析文本的情感倾向和情绪",
        category="AI处理",
        config_fields={
            'analysis_type': FieldConfig(
                type="select",
                label="分析类型",
                description="选择情感分析的类型",
                required=False,
                default="fine",
                options=[
                    {"value": "basic", "label": "基础情感",
                        "description": "正面/负面/中性三分类"},
                    {"value": "fine", "label": "细粒度情感",
                        "description": "更细粒度的情感分类"},
                    {"value": "batch", "label": "批量分析",
                        "description": "对批量文本进行分析"},
                    {"value": "emotion", "label": "情绪识别",
                        "description": "识别具体情绪如开心、愤怒等"},
                ]
            ),
            'input_variable': FieldConfig(
                type="string",
                label="输入变量名",
                description="待分析文本的变量名",
                required=True,
                default="input_text"
            ),
            'output_variable': FieldConfig(
                type="string",
                label="输出变量名",
                description="存储分析结果的变量名",
                required=True,
                default="sentiment_result"
            ),
            'return_scores': FieldConfig(
                type="boolean",
                label="返回分数",
                description="是否返回各情感的置信度分数",
                required=False,
                default=True
            ),
            'return_aspects': FieldConfig(
                type="boolean",
                label="方面情感",
                description="是否进行方面级情感分析",
                required=False,
                default=False
            ),
            'supported_languages': FieldConfig(
                type="select",
                label="支持语言",
                description="输入文本的语言",
                required=False,
                default="auto",
                options=[
                    {"value": "auto", "label": "自动检测"},
                    {"value": "zh", "label": "中文"},
                    {"value": "en", "label": "英文"},
                    {"value": "multilingual", "label": "多语言"},
                ]
            ),
        },
        input_schema={
            "type": "object",
            "properties": {
                "input_text": {"type": "string", "description": "待分析文本"}
            }
        },
        output_schema={
            "type": "object",
            "properties": {
                "sentiment": {"type": "string", "description": "情感标签"},
                "score": {"type": "number", "description": "情感分数(-1到1)"},
                "scores": {"type": "object", "description": "各情感分数"},
                "emotion": {"type": "string", "description": "情绪(当analysis_type=emotion时)"},
            }
        },
        examples=[
            {
                "analysis_type": "fine",
                "input_variable": "customer_feedback"
            },
            {
                "analysis_type": "batch",
                "input_variable": "reviews_list"
            }
        ]
    )
