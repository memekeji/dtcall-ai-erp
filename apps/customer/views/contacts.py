# 标准库导入
import json
import logging
import os
import time
import uuid
import ast
import csv
import io
import operator
import re
import requests
from decimal import Decimal, InvalidOperation
from datetime import datetime, timedelta, date
from urllib.parse import urlsplit, urlunsplit

# Django核心导入
from django.apps import apps as django_apps
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import ValidationError
from django.db import IntegrityError, models, transaction
from django.db.models.deletion import ProtectedError
from django.db.models import Prefetch, Q, Count
from django.http import JsonResponse, HttpResponseRedirect, HttpResponse
from django.shortcuts import render, get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from django.views.decorators.http import require_POST
from django.views.generic import (
    View, ListView, CreateView, DetailView, 
    UpdateView, DeleteView, TemplateView
)

# 系统日志导入
from apps.user.models import SystemLog, SystemConfiguration
from apps.common.cache_service import SystemCache
from apps.common.constants import CUSTOMER_INDUSTRY_CHOICES
from apps.common.services import CommonService
from apps.common.views_utils import get_pagination_params
from apps.system.config_service import config_service
from apps.crm.models import Quote, SalesActivity, SalesTask
from apps.customer.access import visible_customer_queryset

# 本地应用导入
from ..models import (
    Customer, CustomerGrade, CustomerSource, CustomerIntent, SpiderTask, 
    Contact, FollowRecord, CallRecord, CustomerField, CustomerCustomFieldValue,
    CustomerOrder, CustomerContract, CustomerOrderCustomFieldValue, FollowField,
    OrderField
)
# 财务模块导入
# 用户模型导入
from apps.user.models.admin import Admin
from ..forms import CustomerForm, ContactFormSet, CustomerFieldForm, FollowFieldForm, OrderFieldForm
from ..forms import CustomerSourceForm, CustomerGradeForm, CustomerIntentForm
from ..serializers import CustomerFieldSerializer
from ..crm.permissions import (
    customer_scope,
    exact_legacy_share_ids,
    get_scoped_customer,
    opportunity_scope,
)
from ..crm.services import opportunity_risk_signals



def _contact_from_candidate(candidate):
    value = dict(candidate.value)
    value['source_url'] = candidate.source_url
    value['evidence_snippet'] = candidate.evidence_snippet
    return value


def _has_contact_channel(contact):
    return bool((contact.get('phone') or '').strip() or (contact.get('email') or '').strip())


