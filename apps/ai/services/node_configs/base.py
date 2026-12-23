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


# =============================================================================
# 节点配置Schema定义 - 完整的配置项设计
# =============================================================================

@dataclass
class NodeConfig:
    """节点配置定义"""
    name: str
    node_type: str
    description: str
    category: str
    config_fields: Dict[str, Dict] = field(default_factory=dict)
    input_schema: Dict = field(default_factory=dict)
    output_schema: Dict = field(default_factory=dict)
    error_handlers: Dict = field(default_factory=dict)
    examples: List[Dict] = field(default_factory=list)


@dataclass
class FieldConfig:
    """字段配置"""
    type: str  # string, number, boolean, array, object, select, text, code
    label: str
    description: str = ""
    required: bool = False
    default: Any = None
    placeholder: str = ""
    options: List[Dict] = field(default_factory=list)
    min_value: Optional[float] = None
    max_value: Optional[float] = None
    min_length: Optional[int] = None
    max_length: Optional[int] = None
    multiline: bool = False
    rows: int = 3
    language: str = "python"
    depends_on: Dict = field(default_factory=dict)
    validation: Dict = field(default_factory=dict)
    tooltip: str = ""
    properties: Dict = field(default_factory=dict)


# =============================================================================
# 完整节点配置定义 - 40+种节点类型
# =============================================================================

