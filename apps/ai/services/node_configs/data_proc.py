# -*- coding: utf-8 -*-
"""data_proc 节点配置构建器（自 apps/ai/services/complete_node_config.py 原样搬移）。"""

from apps.ai.services.node_configs.base import FieldConfig, NodeConfig


def build_data_proc_configs(configs):
    configs['data_transformation'] = NodeConfig(
        name="数据转换",
        node_type="data_transformation",
        description="对数据进行各种转换操作",
        category="数据处理",
        config_fields={
            'transformation_type': FieldConfig(
                type="select",
                label="转换类型",
                description="选择转换操作",
                required=True,
                default="map",
                options=[
                    {"value": "map", "label": "数据映射", "description": "字段映射转换"},
                    {"value": "filter", "label": "数据过滤", "description": "按条件过滤数据"},
                    {"value": "sort", "label": "数据排序", "description": "对数据进行排序"},
                    {"value": "aggregate", "label": "数据聚合", "description": "分组统计"},
                    {"value": "flatten", "label": "扁平化", "description": "嵌套结构扁平化"},
                    {"value": "nest", "label": "嵌套化", "description": "扁平结构嵌套化"},
                    {"value": "pivot", "label": "数据透视", "description": "行列转换"},
                    {"value": "unpivot", "label": "逆透视", "description": "列转行"},
                    {"value": "deduplicate", "label": "去重", "description": "去除重复数据"},
                ]
            ),
            'input_variable': FieldConfig(
                type="string",
                label="输入变量名",
                description="源数据变量名",
                required=True,
                default="input_data"
            ),
            'output_variable': FieldConfig(
                type="string",
                label="输出变量名",
                description="结果存储变量名",
                required=True,
                default="output_data"
            ),
            # 映射配置
            'field_mapping': FieldConfig(
                type="object",
                label="字段映射",
                description="源字段到目标字段的映射",
                required=False,
                depends_on={"transformation_type": ["map"]},
                properties={
                    "source": {"type": "string", "label": "源字段"},
                    "target": {"type": "string", "label": "目标字段"},
                    "default": {"type": "string", "label": "默认值"},
                }
            ),
            # 过滤配置
            'filter_condition': FieldConfig(
                type="string",
                label="过滤条件",
                description="数据过滤的条件表达式",
                required=False,
                placeholder="data.status == 'active'",
                depends_on={"transformation_type": ["filter"]}
            ),
            # 排序配置
            'sort_fields': FieldConfig(
                type="array",
                label="排序字段",
                description="排序的字段和方向",
                required=False,
                depends_on={"transformation_type": ["sort"]},
                properties={
                    "field": {"type": "string", "label": "排序字段"},
                    "order": {"type": "select", "label": "方向", "options": [
                        {"value": "asc"}, {"value": "desc"}
                    ]},
                }
            ),
            # 分组配置
            'group_by': FieldConfig(
                type="array",
                label="分组字段",
                description="分组的字段列表",
                required=False,
                depends_on={"transformation_type": ["aggregate", "pivot"]}
            ),
        },
        input_schema={
            "type": "object",
            "properties": {
                "input_data": {"description": "输入数据"}
            }
        },
        output_schema={
            "type": "object",
            "properties": {
                "output_data": {"description": "转换后的数据"},
                "metadata": {"type": "object", "description": "转换元信息"},
            }
        },
        examples=[
            {
                "transformation_type": "map",
                "field_mapping": {
                    "source_field": "user_name",
                    "target_field": "name",
                    "transform": "uppercase"
                }
            },
            {
                "transformation_type": "filter",
                "filter_condition": "data.age >= 18"
            }
        ]
    )

    # 21. 数据过滤节点 (Data Filter)
    configs['data_filter'] = NodeConfig(
        name="数据过滤",
        node_type="data_filter",
        description="按条件过滤数据数组",
        category="数据处理",
        config_fields={
            'filter_type': FieldConfig(
                type="select",
                label="过滤类型",
                description="选择过滤方式",
                required=True,
                default="condition",
                options=[
                    {"value": "condition", "label": "条件过滤", "description": "按条件过滤"},
                    {"value": "range", "label": "范围过滤", "description": "按数值范围过滤"},
                    {"value": "unique", "label": "去重", "description": "去除重复项"},
                    {"value": "null", "label": "空值过滤", "description": "过滤空值"},
                    {"value": "regex", "label": "正则过滤", "description": "按正则表达式过滤"},
                ]
            ),
            'input_variable': FieldConfig(
                type="string",
                label="输入变量名",
                required=True,
                default="data"
            ),
            'output_variable': FieldConfig(
                type="string",
                label="输出变量名",
                required=True,
                default="filtered"
            ),
            'filter_condition': FieldConfig(
                type="string",
                label="过滤条件",
                description="过滤条件表达式",
                required=False,
                placeholder="item.status == 'active'",
                depends_on={"filter_type": ["condition", "regex"]}
            ),
            'range_min': FieldConfig(
                type="number",
                label="最小值",
                description="范围过滤的最小值",
                required=False,
                depends_on={"filter_type": ["range"]}
            ),
            'range_max': FieldConfig(
                type="number",
                label="最大值",
                description="范围过滤的最大值",
                required=False,
                depends_on={"filter_type": ["range"]}
            ),
            'unique_by': FieldConfig(
                type="string",
                label="去重字段",
                description="按此字段去重",
                required=False,
                depends_on={"filter_type": ["unique"]}
            ),
        },
        input_schema={
            "type": "object",
            "properties": {
                "data": {"type": "array", "description": "数据数组"}
            }
        },
        output_schema={
            "type": "object",
            "properties": {
                "filtered": {"type": "array", "description": "过滤后的数据"},
                "count": {"type": "number", "description": "过滤后数量"},
                "removed_count": {"type": "number", "description": "移除数量"},
            }
        },
        examples=[
            {
                "filter_type": "condition",
                "filter_condition": "item.age >= 18"
            }
        ]
    )

    # 22. 数据聚合节点 (Data Aggregation)
    configs['data_aggregation'] = NodeConfig(
        name="数据聚合",
        node_type="data_aggregation",
        description="对数据进行分组聚合统计",
        category="数据处理",
        config_fields={
            'input_variable': FieldConfig(
                type="string",
                label="输入变量名",
                required=True,
                default="data"
            ),
            'output_variable': FieldConfig(
                type="string",
                label="输出变量名",
                required=True,
                default="aggregated"
            ),
            'group_by': FieldConfig(
                type="array",
                label="分组字段",
                description="按这些字段进行分组",
                required=True,
                properties={
                    "field": {"type": "string", "label": "分组字段"},
                }
            ),
            'aggregations': FieldConfig(
                type="array",
                label="聚合操作",
                required=True,
                properties={
                    "field": {"type": "string", "label": "聚合字段"},
                    "function": FieldConfig(
                        type="select",
                        label="聚合函数",
                        options=[
                            {"value": "sum", "label": "求和"},
                            {"value": "avg", "label": "平均值"},
                            {"value": "count", "label": "计数"},
                            {"value": "min", "label": "最小值"},
                            {"value": "max", "label": "最大值"},
                            {"value": "first", "label": "第一个"},
                            {"value": "last", "label": "最后一个"},
                            {"value": "concat", "label": "连接"},
                            {"value": "stddev", "label": "标准差"},
                        ]
                    ),
                    "alias": {"type": "string", "label": "结果名称"},
                }
            ),
            'having': FieldConfig(
                type="string",
                label="过滤条件",
                description="对聚合结果进行过滤",
                required=False,
                placeholder="count > 10"
            ),
        },
        input_schema={
            "type": "object",
            "properties": {
                "data": {"type": "array", "description": "数据数组"}
            }
        },
        output_schema={
            "type": "object",
            "properties": {
                "aggregated": {"type": "array", "description": "聚合结果"},
                "groups": {"type": "number", "description": "分组数量"},
            }
        },
        examples=[
            {
                "group_by": [{"field": "category"}],
                "aggregations": [
                    {"field": "amount", "function": "sum", "alias": "total"},
                    {"field": "id", "function": "count", "alias": "count"},
                ]
            }
        ]
    )

    # 23. 数据格式化节点 (Data Format)
    configs['data_format'] = NodeConfig(
        name="数据格式化",
        node_type="data_format",
        description="对数据进行格式化处理",
        category="数据处理",
        config_fields={
            'format_type': FieldConfig(
                type="select",
                label="格式化类型",
                description="选择格式化方式",
                required=True,
                default="datetime",
                options=[
                    {"value": "datetime", "label": "日期时间格式化",
                        "description": "日期时间格式化"},
                    {"value": "number", "label": "数字格式化", "description": "数字格式化"},
                    {"value": "currency", "label": "货币格式化", "description": "货币格式化"},
                    {"value": "percentage", "label": "百分比格式化",
                        "description": "百分比格式化"},
                    {"value": "json", "label": "JSON格式化", "description": "JSON格式化"},
                    {"value": "custom", "label": "自定义格式化", "description": "自定义格式模板"},
                ]
            ),
            'input_variable': FieldConfig(
                type="string",
                label="输入变量名",
                required=True,
                default="value"
            ),
            'output_variable': FieldConfig(
                type="string",
                label="输出变量名",
                required=True,
                default="formatted"
            ),
            'datetime_format': FieldConfig(
                type="string",
                label="日期时间格式",
                description="日期时间格式化模板",
                required=False,
                default="%Y-%m-%d %H:%M:%S",
                depends_on={"format_type": ["datetime"]}
            ),
            'number_format': FieldConfig(
                type="string",
                label="数字格式",
                description="数字格式化模板(如: 0.00)",
                required=False,
                default="0.00",
                depends_on={"format_type": ["number"]}
            ),
            'currency_code': FieldConfig(
                type="string",
                label="货币代码",
                description="货币代码如 CNY, USD",
                required=False,
                default="CNY",
                depends_on={"format_type": ["currency"]}
            ),
            'custom_template': FieldConfig(
                type="string",
                label="自定义模板",
                description="自定义格式化模板，支持${value}",
                required=False,
                placeholder="Value: ${value}",
                depends_on={"format_type": ["custom"]}
            ),
        },
        input_schema={
            "type": "object",
            "properties": {
                "value": {"description": "待格式化的值"}
            }
        },
        output_schema={
            "type": "object",
            "properties": {
                "formatted": {"type": "string", "description": "格式化后的值"},
                "original": {"description": "原始值"},
            }
        },
        examples=[
            {
                "format_type": "datetime",
                "datetime_format": "%Y年%m月%d日"
            },
            {
                "format_type": "currency",
                "currency_code": "USD"
            }
        ]
    )

    # 24. 文本处理节点 (Text Processing)
    configs['text_processing'] = NodeConfig(
        name="文本处理",
        node_type="text_processing",
        description="对文本进行各种处理操作",
        category="数据处理",
        config_fields={
            'processing_type': FieldConfig(
                type="select",
                label="处理类型",
                description="选择文本处理操作",
                required=True,
                default="clean",
                options=[
                    {"value": "clean", "label": "文本清洗",
                        "description": "去除多余空白、特殊字符"},
                    {"value": "transform", "label": "文本转换",
                        "description": "大小写、编码转换"},
                    {"value": "extract", "label": "信息提取",
                        "description": "提取特定格式内容"},
                    {"value": "split", "label": "文本分割", "description": "按分隔符分割"},
                    {"value": "join", "label": "文本合并", "description": "合并多个文本"},
                    {"value": "replace", "label": "文本替换", "description": "查找替换文本"},
                    {"value": "case", "label": "大小写转换", "description": "大小写转换"},
                    {"value": "translate", "label": "翻译", "description": "文本翻译"},
                    {"value": "summarize", "label": "摘要生成", "description": "生成文本摘要"},
                ]
            ),
            'input_variable': FieldConfig(
                type="string",
                label="输入变量名",
                required=True,
                default="input_text"
            ),
            'output_variable': FieldConfig(
                type="string",
                label="输出变量名",
                required=True,
                default="output_text"
            ),
            'delimiter': FieldConfig(
                type="string",
                label="分隔符",
                description="分割或合并的分隔符",
                required=False,
                default=",",
                depends_on={"processing_type": ["split", "join"]}
            ),
            'find_text': FieldConfig(
                type="string",
                label="查找文本",
                description="要查找的文本",
                required=False,
                depends_on={"processing_type": ["replace"]}
            ),
            'replace_text': FieldConfig(
                type="string",
                label="替换文本",
                description="替换为的文本",
                required=False,
                depends_on={"processing_type": ["replace"]}
            ),
            'case_type': FieldConfig(
                type="select",
                label="大小写类型",
                description="大小写转换类型",
                required=False,
                default="lower",
                options=[
                    {"value": "lower", "label": "小写"},
                    {"value": "upper", "label": "大写"},
                    {"value": "title", "label": "首字母大写"},
                    {"value": "capitalize", "label": "每个单词首字母大写"},
                ],
                depends_on={"processing_type": ["case"]}
            ),
            'target_language': FieldConfig(
                type="select",
                label="目标语言",
                description="翻译的目标语言",
                required=False,
                default="en",
                options=[
                    {"value": "en", "label": "英语"},
                    {"value": "zh", "label": "中文"},
                    {"value": "ja", "label": "日语"},
                    {"value": "ko", "label": "韩语"},
                    {"value": "fr", "label": "法语"},
                    {"value": "de", "label": "德语"},
                ],
                depends_on={"processing_type": ["translate"]}
            ),
        },
        input_schema={
            "type": "object",
            "properties": {
                "input_text": {"type": "string", "description": "输入文本"}
            }
        },
        output_schema={
            "type": "object",
            "properties": {
                "output_text": {"type": "string", "description": "处理后的文本"}
            }
        },
        examples=[
            {
                "processing_type": "clean",
                "input_variable": "raw_text"
            },
            {
                "processing_type": "replace",
                "find_text": "旧内容",
                "replace_text": "新内容"
            }
        ]
    )

    # 25. 模板渲染节点 (Template Rendering)
    configs['template'] = NodeConfig(
        name="模板渲染",
        node_type="template",
        description="使用模板引擎渲染文本",
        category="数据处理",
        config_fields={
            'template_engine': FieldConfig(
                type="select",
                label="模板引擎",
                description="使用的模板引擎",
                required=False,
                default="jinja2",
                options=[
                    {"value": "jinja2", "label": "Jinja2",
                        "description": "Python常用的模板引擎"},
                    {"value": "mustache", "label": "Mustache",
                        "description": "无逻辑模板引擎"},
                    {"value": "custom", "label": "自定义", "description": "自定义格式"},
                ]
            ),
            'template_text': FieldConfig(
                type="text",
                label="模板内容",
                description="模板文本，支持变量引用",
                required=True,
                multiline=True,
                rows=10,
                placeholder="Hello, {{ name }}! Your score is {{ score }}."
            ),
            'input_variables': FieldConfig(
                type="object",
                label="输入变量",
                description="模板中使用的变量值",
                required=False,
                default={}
            ),
            'output_variable': FieldConfig(
                type="string",
                label="输出变量名",
                required=True,
                default="rendered"
            ),
            'escape_html': FieldConfig(
                type="boolean",
                label="HTML转义",
                description="是否对输出进行HTML转义",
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
                "rendered": {"type": "string", "description": "渲染后的文本"},
                "template": {"type": "string", "description": "使用的模板"},
            }
        },
        examples=[
            {
                "template_engine": "jinja2",
                "template_text": "用户{{ name }}的订单{{ order_id }}已{{ status }}",
                "input_variables": {
                    "name": "张三",
                    "order_id": "ORD001",
                    "status": "完成"
                }
            }
        ]
    )
