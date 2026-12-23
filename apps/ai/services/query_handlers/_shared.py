# -*- coding: utf-8 -*-
"""query_handlers 共享层（保持原模块级名字与日志通道名不变）。"""

"""
通用查询服务
负责处理用户查询，包括意图识别、查询生成、权限检查和结果处理
"""

import logging
import json
import re
from datetime import timedelta
from typing import Dict, Any
from django.db import models
from django.db.models import Q
from django.contrib.auth import get_user_model
from django.contrib.auth.models import User
from django.core.serializers.json import DjangoJSONEncoder
from django.utils import timezone

from apps.ai.services.permission_guard import build_csv_membership_q


logger = logging.getLogger('apps.ai.services.query_service')


def get_default_page_size():
    """获取系统配置的默认分页大小"""
    try:
        from apps.system.config_service import config_service
        return config_service.get_int_config('default_page_size', 20)
    except Exception:
        return 20
