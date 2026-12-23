# -*- coding: utf-8 -*-
"""media 节点配置构建器（自 apps/ai/services/complete_node_config.py 原样搬移）。"""

from apps.ai.services.node_configs.base import FieldConfig, NodeConfig


def build_media_configs(configs):
    configs['document_extractor'] = NodeConfig(
        name="文档提取",
        node_type="document_extractor",
        description="从各种文档格式中提取文本内容",
        category="文档处理",
        config_fields={
            'document_type': FieldConfig(
                type="select",
                label="文档类型",
                description="文档的类型",
                required=False,
                default="auto",
                options=[
                    {"value": "auto", "label": "自动识别"},
                    {"value": "pdf", "label": "PDF"},
                    {"value": "doc", "label": "Word (DOC/DOCX)"},
                    {"value": "txt", "label": "纯文本"},
                    {"value": "excel", "label": "Excel"},
                    {"value": "ppt", "label": "PowerPoint"},
                    {"value": "html", "label": "HTML"},
                    {"value": "markdown", "label": "Markdown"},
                ]
            ),
            'output_variable': FieldConfig(
                type="string",
                label="输出变量名",
                required=True,
                default="document_content"
            ),
            'extract_images': FieldConfig(
                type="boolean",
                label="提取图片文字",
                description="是否提取图片中的文字(OCR)",
                required=False,
                default=False
            ),
            'max_pages': FieldConfig(
                type="number",
                label="最大页数",
                description="处理的最大页数",
                required=False,
                default=100,
                min_value=1
            ),
            'encoding': FieldConfig(
                type="string",
                label="文件编码",
                description="文本文件的编码",
                required=False,
                default="utf-8"
            ),
            'include_metadata': FieldConfig(
                type="boolean",
                label="包含元数据",
                description="是否包含文档元数据",
                required=False,
                default=True
            ),
        },
        input_schema={
            "type": "object",
            "properties": {
                "file": {"description": "文件内容或路径"}
            }
        },
        output_schema={
            "type": "object",
            "properties": {
                "content": {"type": "string", "description": "提取的文本内容"},
                "metadata": {"type": "object", "description": "文档元数据"},
                "pages": {"type": "number", "description": "页数"},
            }
        },
        examples=[
            {
                "document_type": "pdf",
                "extract_images": True
            }
        ]
    )

    # 31. 文件操作节点 (File Operation)
    configs['file_operation'] = NodeConfig(
        name="文件操作",
        node_type="file_operation",
        description="对文件进行各种操作",
        category="文档处理",
        config_fields={
            'operation_type': FieldConfig(
                type="select",
                label="操作类型",
                description="文件操作类型",
                required=True,
                default="read",
                options=[
                    {"value": "read", "label": "读取文件"},
                    {"value": "write", "label": "写入文件"},
                    {"value": "append", "label": "追加内容"},
                    {"value": "delete", "label": "删除文件"},
                    {"value": "copy", "label": "复制文件"},
                    {"value": "move", "label": "移动文件"},
                    {"value": "exists", "label": "检查存在"},
                    {"value": "list", "label": "列出文件"},
                ]
            ),
            'file_path': FieldConfig(
                type="string",
                label="文件路径",
                description="操作的目标文件路径",
                required=True,
                placeholder="/path/to/file.txt"
            ),
            'content': FieldConfig(
                type="text",
                label="文件内容",
                description="写入/追加的内容",
                required=False,
                multiline=True,
                depends_on={"operation_type": ["write", "append"]}
            ),
            'target_path': FieldConfig(
                type="string",
                label="目标路径",
                description="复制/移动的目标路径",
                required=False,
                depends_on={"operation_type": ["copy", "move"]}
            ),
            'encoding': FieldConfig(
                type="string",
                label="文件编码",
                description="文件的编码格式",
                required=False,
                default="utf-8"
            ),
            'output_variable': FieldConfig(
                type="string",
                label="输出变量名",
                required=True,
                default="file_result"
            ),
        },
        input_schema={
            "type": "object",
            "properties": {}
        },
        output_schema={
            "type": "object",
            "properties": {
                "success": {"type": "boolean"},
                "content": {"type": "string", "description": "读取的内容"},
                "file_path": {"type": "string", "description": "文件路径"},
            }
        },
        examples=[
            {
                "operation_type": "read",
                "file_path": "/data/input.txt"
            },
            {
                "operation_type": "write",
                "file_path": "/data/output.txt",
                "content": "${result_text}"
            }
        ]
    )

    # 32. 图片处理节点 (Image Processing)
    configs['image_processing'] = NodeConfig(
        name="图片处理",
        node_type="image_processing",
        description="对图片进行分析和处理",
        category="文档处理",
        config_fields={
            'operation': FieldConfig(
                type="select",
                label="操作类型",
                description="图片处理操作",
                required=True,
                default="analyze",
                options=[
                    {"value": "analyze", "label": "图像分析", "description": "分析图片内容"},
                    {"value": "ocr", "label": "文字识别", "description": "提取图片中的文字"},
                    {"value": "classify", "label": "图像分类", "description": "识别图片类别"},
                    {"value": "detect", "label": "目标检测", "description": "检测图片中的目标"},
                    {"value": "describe", "label": "图片描述", "description": "生成图片描述"},
                ]
            ),
            'output_variable': FieldConfig(
                type="string",
                label="输出变量名",
                required=True,
                default="image_result"
            ),
            'return_details': FieldConfig(
                type="boolean",
                label="返回详情",
                description="是否返回详细信息",
                required=False,
                default=True
            ),
            'language': FieldConfig(
                type="select",
                label="OCR语言",
                description="OCR识别的语言",
                required=False,
                default="zh+en",
                options=[
                    {"value": "zh", "label": "中文"},
                    {"value": "en", "label": "英文"},
                    {"value": "zh+en", "label": "中英混合"},
                ],
                depends_on={"operation": ["ocr"]}
            ),
        },
        input_schema={
            "type": "object",
            "properties": {
                "image": {"description": "图片数据或路径"}
            }
        },
        output_schema={
            "type": "object",
            "properties": {
                "result": {"description": "处理结果"},
                "confidence": {"type": "number", "description": "置信度"},
            }
        },
        examples=[
            {
                "operation": "ocr",
                "language": "zh+en"
            }
        ]
    )

    # 33. 音频处理节点 (Audio Processing)
    configs['audio_processing'] = NodeConfig(
        name="音频处理",
        node_type="audio_processing",
        description="处理音频相关任务",
        category="文档处理",
        config_fields={
            'operation': FieldConfig(
                type="select",
                label="操作类型",
                description="音频处理操作",
                required=True,
                default="transcribe",
                options=[
                    {"value": "transcribe", "label": "语音转文字",
                        "description": "语音识别转文字"},
                    {"value": "translate", "label": "语音翻译",
                        "description": "语音翻译成其他语言"},
                    {"value": "tts", "label": "文字转语音", "description": "文本转语音合成"},
                    {"value": "analyze", "label": "音频分析", "description": "分析音频特征"},
                ]
            ),
            'language': FieldConfig(
                type="string",
                label="语言",
                description="语音识别的语言",
                required=False,
                default="zh-CN"
            ),
            'output_variable': FieldConfig(
                type="string",
                label="输出变量名",
                required=True,
                default="audio_result"
            ),
            'enable_srt': FieldConfig(
                type="boolean",
                label="生成字幕",
                description="是否生成SRT字幕文件",
                required=False,
                default=False
            ),
            'voice': FieldConfig(
                type="string",
                label="语音类型",
                description="TTS的语音类型",
                required=False,
                default="default",
                depends_on={"operation": ["tts"]}
            ),
            'speed': FieldConfig(
                type="number",
                label="语速",
                description="TTS的语速(0.5-2.0)",
                required=False,
                default=1.0,
                min_value=0.5,
                max_value=2.0,
                depends_on={"operation": ["tts"]}
            ),
        },
        input_schema={
            "type": "object",
            "properties": {
                "audio": {"description": "音频数据或路径"},
                "text": {"type": "string", "description": "TTS的输入文本"},
            }
        },
        output_schema={
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "识别的文字"},
                "language": {"type": "string", "description": "检测的语言"},
                "duration": {"type": "number", "description": "音频时长(秒)"},
            }
        },
        examples=[
            {
                "operation": "transcribe",
                "language": "zh-CN"
            }
        ]
    )
