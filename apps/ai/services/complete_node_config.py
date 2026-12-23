"""
工作流节点完整配置系统 - 参考Dify和扣子(Coze)最佳实践

提供40+种节点类型的完整配置和处理器实现：
1. 核心功能节点：触发、输入输出、对话历史
2. AI处理节点：生成、分类、提取、意图、情感
3. 流程控制节点：条件分支、循环、并行
4. 数据处理节点：转换、过滤、聚合、格式化
5. 外部集成节点：HTTP、数据库、消息队列
6. 文档媒体节点：文档、音频、图片、文本处理
7. 其他功能节点：代码执行、工具调用、定时任务
"""

import os
import django
from typing import Dict, List, Any, Optional
from dataclasses import asdict, dataclass, field
import logging

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'dtcall.settings')
django.setup()


logger = logging.getLogger(__name__)
from apps.ai.services.node_configs.base import FieldConfig, NodeConfig
from apps.ai.services.node_configs import (
    build_core_configs,
    build_ai_nodes_configs,
    build_flow_configs,
    build_data_proc_configs,
    build_integration_configs,
    build_media_configs,
    build_misc_nodes_configs,
)


def get_all_node_configs() -> Dict[str, NodeConfig]:
    """获取所有节点配置（按原文件语句顺序聚合各分类构建器）"""
    configs = {}
    build_core_configs(configs)
    build_ai_nodes_configs(configs)
    build_flow_configs(configs)
    build_data_proc_configs(configs)
    build_integration_configs(configs)
    build_media_configs(configs)
    build_misc_nodes_configs(configs)
    return configs


def get_node_config(node_type: str) -> Optional[NodeConfig]:
    """获取指定节点类型的配置"""
    configs = get_all_node_configs()
    return configs.get(node_type)


def validate_node_config(node_type: str, config: Dict) -> tuple:
    """
    验证节点配置
    返回: (is_valid, errors, validated_config)
    """
    node_config = get_node_config(node_type)
    if not node_config:
        return False, [f"未知节点类型: {node_type}"], config

    errors = []
    validated = config.copy()

    # 检查必填字段
    for field_name, field_config in node_config.config_fields.items():
        if field_config.required and not config.get(field_name):
            # 检查是否有默认值
            if field_config.default is None:
                errors.append(f"字段 '{field_config.label}' 是必填的")

    return len(errors) == 0, errors, validated


def get_node_input_schema(node_type: str) -> Dict:
    """获取节点的输入Schema"""
    node_config = get_node_config(node_type)
    if node_config:
        return node_config.input_schema
    return {"type": "object", "properties": {}}


def get_node_output_schema(node_type: str) -> Dict:
    """获取节点的输出Schema"""
    node_config = get_node_config(node_type)
    if node_config:
        return node_config.output_schema
    return {"type": "object", "properties": {}}


def get_node_config_schema(node_type: str) -> Dict:
    """
    获取节点的完整配置Schema，用于前端动态表单生成
    返回前端可直接使用的配置字段定义
    """
    node_config = get_node_config(node_type)
    if not node_config:
        return {}

    schema = {}

    for field_name, field_config in node_config.config_fields.items():
        field_schema = {
            "type": field_config.type,
            "label": field_config.label,
            "description": field_config.description,
            "required": field_config.required,
        }

        # 添加默认值
        if field_config.default is not None:
            field_schema["default"] = field_config.default

        # 添加placeholder
        if field_config.placeholder:
            field_schema["placeholder"] = field_config.placeholder

        # 添加选项（针对select类型）
        if field_config.type == "select" and field_config.options:
            field_schema["options"] = field_config.options

        # 添加数值范围限制
        if field_config.min_value is not None:
            field_schema["min_value"] = field_config.min_value
        if field_config.max_value is not None:
            field_schema["max_value"] = field_config.max_value

        # 添加长度限制
        if field_config.min_length is not None:
            field_schema["min_length"] = field_config.min_length
        if field_config.max_length is not None:
            field_schema["max_length"] = field_config.max_length

        # 添加多行文本设置
        if field_config.multiline:
            field_schema["multiline"] = True
            field_schema["rows"] = field_config.rows

        # 添加代码语言设置
        if field_config.language:
            field_schema["language"] = field_config.language

        # 添加依赖关系
        if field_config.depends_on:
            field_schema["depends_on"] = field_config.depends_on

        # 添加验证规则
        if field_config.validation:
            field_schema["validation"] = field_config.validation

        # 添加tooltip
        if field_config.tooltip:
            field_schema["tooltip"] = field_config.tooltip

        # 添加属性定义（针对array类型）
        if field_config.properties:
            field_schema["properties"] = asdict(field_config)["properties"]

        schema[field_name] = field_schema

    return schema


def get_node_full_config(node_type: str) -> Dict:
    """
    获取节点的完整配置信息，包括所有配置字段、输入输出Schema
    """
    node_config = get_node_config(node_type)
    if not node_config:
        return {}

    return {
        "name": node_config.name,
        "node_type": node_config.node_type,
        "description": node_config.description,
        "category": node_config.category,
        "config_fields": get_node_config_schema(node_type),
        "input_schema": node_config.input_schema,
        "output_schema": node_config.output_schema,
        "examples": node_config.examples,
    }


def get_nodes_by_category() -> Dict[str, List[NodeConfig]]:
    """按分类获取所有节点"""
    configs = get_all_node_configs()
    categories = {}
    for node_type, config in configs.items():
        cat = config.category
        if cat not in categories:
            categories[cat] = []
        categories[cat].append(config)
    return categories


# 导出常用函数
__all__ = [
    'get_all_node_configs',
    'get_node_config',
    'validate_node_config',
    'get_node_input_schema',
    'get_node_output_schema',
    'get_node_config_schema',
    'get_node_full_config',
    'get_nodes_by_category',
    'NodeConfig',
    'FieldConfig',
]
