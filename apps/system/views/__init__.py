import json
import logging
import os
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.shortcuts import render, get_object_or_404, redirect
from django.template.loader import render_to_string
from django.http import HttpResponse
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods, require_POST
from django.contrib.auth.decorators import user_passes_test
from apps.system.update_permissions import (
    can_manage_update_center, update_center_manage_required, update_center_view_required,
)
superuser_required = user_passes_test(lambda u: u.is_superuser)
from apps.system.decorators.module_check import module_active_required
from django.core.paginator import Paginator
from django.db.models import Q

from apps.user.models import SystemConfiguration, SystemModule, SystemLog, Admin
from apps.department.models import Department
from apps.system.forms import SystemConfigForm, SystemModuleForm, SystemBackupForm, SystemTaskForm
from apps.system.config_service import config_service
from apps.system.models import StorageConfiguration, ServiceConfiguration, SystemAttachment, SystemBackup, SystemTask, BackupPolicy
from apps.system.services.module_service import (
    ModuleStateError,
    describe_module_state,
    set_module_active,
)

logger = logging.getLogger(__name__)


STATIC_SYSTEM_CONFIGS = [
    {
        'key': 'system_name',
        'name': '系统名称',
        'value': 'DTCall 企业管理系统',
        'description': '系统显示名称，将显示在页面标题和导出文件中',
        'value_type': 'text',
        'category': 'basic',
        'icon': 'layui-icon-app',
        'extra': {'placeholder': '请输入系统名称', 'maxlength': 100}
    },
    {
        'key': 'system_logo',
        'name': '系统Logo',
        'value': '',
        'description': '系统Logo图片地址，支持本地上传或外部URL',
        'value_type': 'text',
        'category': 'basic',
        'icon': 'layui-icon-picture',
        'extra': {'placeholder': 'Logo图片路径或上传', 'maxlength': 500}
    },
    {
        'key': 'watermark_enabled',
        'name': '页面水印',
        'value': 'true',
        'description': '是否在页面显示用户水印，防止截图泄露',
        'value_type': 'switch',
        'category': 'basic',
        'icon': 'layui-icon-water',
        'extra': {'on_text': '开启', 'off_text': '关闭'}
    },
    {
        'key': 'default_page_size',
        'name': '默认分页大小',
        'value': '20',
        'description': '系统默认分页条数，所有列表页面默认使用此值',
        'value_type': 'number',
        'category': 'basic',
        'icon': 'layui-icon-template-1',
        'extra': {'placeholder': '请输入分页大小', 'min': 10, 'max': 100}
    },
    {
        'key': 'customer_no_follow_days',
        'name': '客户无跟进天数',
        'value': '30',
        'description': '客户多少天无跟进记录自动转入公海池',
        'value_type': 'number',
        'category': 'business',
        'icon': 'layui-icon-user',
        'extra': {'placeholder': '请输入天数', 'min': 1, 'max': 365}
    },
    {
        'key': 'customer_no_deal_days',
        'name': '客户无成交天数',
        'value': '90',
        'description': '客户多少天无成交流转公海池',
        'value_type': 'number',
        'category': 'business',
        'icon': 'layui-icon-cart',
        'extra': {'placeholder': '请输入天数', 'min': 1, 'max': 365}
    },
    {
        'key': 'attachment_size',
        'name': '附件大小限制',
        'value': '5',
        'description': '上传附件大小限制(MB)',
        'value_type': 'number',
        'category': 'business',
        'icon': 'layui-icon-upload-drag',
        'extra': {'placeholder': '请输入大小(MB)', 'min': 1, 'max': 100}
    },
    {
        'key': 'sip_server_url',
        'name': 'SIP服务器地址',
        'value': 'http://192.168.1.200:9078',
        'description': 'SIP电话服务器地址，用于客户拨号功能',
        'value_type': 'text',
        'category': 'business',
        'icon': 'layui-icon-phone',
        'extra': {'placeholder': '例如: http://192.168.1.200:9078', 'maxlength': 500}
    },
    {
        'key': 'spider_tianyancha_cookie',
        'name': '天眼查Cookie',
        'value': '',
        'description': '客户公海爬虫访问企业公开数据源使用的授权Cookie，留空时无法访问需要登录的数据源',
        'value_type': 'textarea',
        'category': 'service',
        'icon': 'layui-icon-search',
        'extra': {'placeholder': '请输入已授权账号的Cookie'}
    },
    {
        'key': 'spider_tianyancha_auth_token',
        'name': '天眼查授权Token',
        'value': '',
        'description': '客户公海爬虫访问企业公开数据源使用的授权Token，可按数据源要求填写 Bearer Token 或完整授权值',
        'value_type': 'textarea',
        'category': 'service',
        'icon': 'layui-icon-vercode',
        'extra': {'placeholder': '请输入授权Token'}
    },
    {
        'key': 'spider_proxy_enabled',
        'name': '爬虫代理开关',
        'value': 'false',
        'description': '是否为企业公开数据爬虫启用代理IP访问',
        'value_type': 'switch',
        'category': 'service',
        'icon': 'layui-icon-engine',
        'extra': {'on_text': '开启', 'off_text': '关闭'}
    },
    {
        'key': 'spider_proxy_url',
        'name': '爬虫代理地址',
        'value': '',
        'description': '代理服务器地址，支持 http、https、socks5 等格式，建议包含账号密码认证信息',
        'value_type': 'text',
        'category': 'service',
        'icon': 'layui-icon-link',
        'extra': {'placeholder': '例如: http://127.0.0.1:7890 或 socks5://user:pass@127.0.0.1:1080', 'maxlength': 500}
    },
    {
        'key': 'sms_enabled',
        'name': '短信服务',
        'value': 'false',
        'description': '是否启用短信发送功能，用于营销通知等',
        'value_type': 'switch',
        'category': 'service',
        'icon': 'layui-icon-cellphone',
        'extra': {'on_text': '开启', 'off_text': '关闭'}
    },
    {
        'key': 'stt_enabled',
        'name': '语音转文本服务',
        'value': 'false',
        'description': '是否启用语音转文本功能，用于会议录音转写',
        'value_type': 'switch',
        'category': 'service',
        'icon': 'layui-icon-audio',
        'extra': {'on_text': '开启', 'off_text': '关闭'}
    },
    {
        'key': 'tts_enabled',
        'name': '文本转语音服务',
        'value': 'false',
        'description': '是否启用文本转语音功能，用于语音播报',
        'value_type': 'switch',
        'category': 'service',
        'icon': 'layui-icon-speaker',
        'extra': {'on_text': '开启', 'off_text': '关闭'}
    },
]


@login_required
@module_active_required()
def config_list(request):
    """系统配置列表"""
    from apps.user.models import SystemConfiguration
    
    storage_configs = StorageConfiguration.objects.all().order_by('-is_default', 'name')
    
    storage_list = []
    for sc in storage_configs:
        storage_list.append({
            'pk': sc.pk,
            'name': sc.name,
            'storage_type': sc.storage_type,
            'storage_type_display': sc.get_storage_type_display(),
            'is_default': sc.is_default,
            'status': sc.status,
            'bucket_name': sc.bucket_name or sc.nas_share_path or sc.webdav_url or sc.local_path or '',
            'region': sc.region or sc.endpoint or '',
            'last_test_time': sc.last_test_time.strftime('%Y-%m-%d %H:%M') if sc.last_test_time else '从未测试',
            'description': sc.description or '',
            'last_error': sc.last_error or '',
            'sync_to_local': sc.sync_to_local,
        })
    
    service_configs = ServiceConfiguration.objects.all().order_by('category', 'name')
    service_list = []
    for sc in service_configs:
        service_list.append(sc.to_dict())
    
    db_configs = {config.key: config.value for config in SystemConfiguration.objects.all()}
    
    configs = []
    for config in STATIC_SYSTEM_CONFIGS:
        config_dict = config.copy()
        if config['key'] in db_configs:
            config_dict['value'] = db_configs[config['key']]
        configs.append(config_dict)
    
    context = {
        'configs': configs,
        'configs_json': json.dumps(configs, ensure_ascii=False),
        'storage_configs': storage_list,
        'storage_configs_json': json.dumps(storage_list, ensure_ascii=False),
        'service_configs': service_list,
        'service_configs_json': json.dumps(service_list, ensure_ascii=False),
    }
    return render(request, 'config/list.html', context)


@login_required
@module_active_required()
def config_form(request, pk=None):
    """系统配置表单"""
    from apps.common.cache_service import SystemCache
    
    if not pk:
        key = request.GET.get('key')
        if key:
            config = SystemConfiguration.objects.filter(key=key).first()
        else:
            config = None
    else:
        config = get_object_or_404(SystemConfiguration, pk=pk)
    
    if request.method == 'POST':
        form = SystemConfigForm(request.POST, instance=config)
        if form.is_valid():
            form.save()
            config_service.refresh_configs()
            SystemCache.invalidate_configs()
            messages.success(request, '系统配置保存成功！')
            return redirect('system:config_list')
    else:
        form = SystemConfigForm(instance=config)
    
    context = {'form': form, 'config': config}
    return render(request, 'config/form.html', context)


@login_required
@require_http_methods(['POST'])
@module_active_required()
def config_toggle(request):
    """切换配置状态"""
    from apps.user.models import SystemConfiguration
    from apps.common.cache_service import SystemCache
    
    key = request.POST.get('key')
    is_active = request.POST.get('is_active', 'true').lower() == 'true'
    
    if not key:
        return JsonResponse({'code': 1, 'msg': '配置键不能为空'})
    
    try:
        config, created = SystemConfiguration.objects.get_or_create(key=key)
        config.is_active = is_active
        config.save()
        config_service.refresh_configs()
        SystemCache.invalidate_configs()
        return JsonResponse({'code': 0, 'msg': '状态更新成功'})
    except Exception as e:
        return JsonResponse({'code': 1, 'msg': f'更新失败: {str(e)}'})


@login_required
@require_http_methods(['POST'])
@module_active_required()
def config_upload_logo(request):
    """上传系统Logo"""
    import traceback
    from django.conf import settings
    from django.http import JsonResponse
    import os
    import uuid
    from apps.user.models import SystemConfiguration
    from apps.common.cache_service import SystemCache
    
    logger.info(f'Logo上传请求开始，FILES: {list(request.FILES.keys())}')
    
    try:
        logo_file = None
        if 'logo' in request.FILES:
            logo_file = request.FILES['logo']
        elif 'file' in request.FILES:
            logo_file = request.FILES['file']
        
        if not logo_file:
            logger.warning('Logo上传失败: 未找到上传文件，FILES: %s', list(request.FILES.keys()))
            return JsonResponse({'code': 1, 'msg': '请选择要上传的图片'})
        
        logger.info(f'文件信息: name={logo_file.name}, size={logo_file.size}, content_type={logo_file.content_type}')
        
        allowed_types = ['image/jpeg', 'image/png', 'image/gif', 'image/x-icon', 'image/svg+xml']
        if logo_file.content_type not in allowed_types:
            logger.warning(f'Logo上传失败: 不支持的文件类型 {logo_file.content_type}')
            return JsonResponse({'code': 1, 'msg': '不支持的图片格式，仅支持 JPG、PNG、GIF、ICO、SVG'})
        
        max_size = 2 * 1024 * 1024
        if logo_file.size > max_size:
            logger.warning(f'Logo上传失败: 文件大小超过限制 {logo_file.size}')
            return JsonResponse({'code': 1, 'msg': '图片大小不能超过2MB'})
        
        ext = os.path.splitext(logo_file.name)[1].lower()
        if ext not in ['.jpg', '.jpeg', '.png', '.gif', '.ico', '.svg']:
            ext = '.png'
        
        upload_dir = os.path.join(str(settings.MEDIA_ROOT), 'system', 'logo')
        logger.info(f'上传目录: {upload_dir}')
        
        if not os.path.exists(upload_dir):
            os.makedirs(upload_dir, exist_ok=True)
        
        filename = f"logo_{uuid.uuid4().hex[:8]}{ext}"
        filepath = os.path.normpath(os.path.join(upload_dir, filename))
        logger.info(f'文件路径: {filepath}')
        
        with open(filepath, 'wb+') as destination:
            for chunk in logo_file.chunks():
                destination.write(chunk)
        
        logger.info(f'文件写入成功: {filepath}')
        
        logo_url = f"{settings.MEDIA_URL}system/logo/{filename}"
        logger.info(f'Logo URL: {logo_url}')
        
        config, created = SystemConfiguration.objects.get_or_create(key='system_logo')
        config.value = logo_url
        config.is_active = True
        config.save()
        logger.info(f'数据库保存成功: key=system_logo, value={logo_url}')
        
        try:
            config_service.refresh_configs()
            SystemCache.invalidate_configs()
            logger.info('缓存刷新成功')
        except Exception as cache_error:
            logger.warning(f'缓存刷新失败: {str(cache_error)}')
        
        response = JsonResponse({'code': 0, 'msg': 'Logo上传成功', 'url': logo_url})
        logger.info(f'返回响应: {response.content}')
        return response
        
    except Exception as e:
        error_msg = f'上传失败: {str(e)}'
        logger.error(f'Logo上传错误: {traceback.format_exc()}')
        return JsonResponse({'code': 1, 'msg': error_msg})


@login_required
@require_http_methods(['POST'])
@module_active_required()
def config_update(request):
    """更新配置值"""
    from apps.user.models import SystemConfiguration
    from apps.common.cache_service import SystemCache
    
    key = request.POST.get('key')
    value = request.POST.get('value')
    
    if not key:
        return JsonResponse({'code': 1, 'msg': '配置键不能为空'})
    
    try:
        config, created = SystemConfiguration.objects.get_or_create(key=key)
        config.value = value
        config.is_active = True
        config.save()
        config_service.refresh_configs()
        SystemCache.invalidate_configs()
        return JsonResponse({'code': 0, 'msg': '更新成功'})
    except Exception as e:
        return JsonResponse({'code': 1, 'msg': f'更新失败: {str(e)}'})


@login_required
@require_http_methods(['POST'])
@module_active_required()
def storage_config_toggle(request):
    """切换存储配置状态"""
    pk = request.POST.get('pk')
    status = request.POST.get('status', 'active')
    
    if not pk:
        return JsonResponse({'code': 1, 'msg': '配置ID不能为空'})
    
    if status not in ['active', 'inactive']:
        return JsonResponse({'code': 1, 'msg': '无效的状态'})
    
    try:
        config = StorageConfiguration.objects.get(pk=pk)
        config.status = status
        config.save()
        return JsonResponse({'code': 0, 'msg': '状态更新成功'})
    except StorageConfiguration.DoesNotExist:
        return JsonResponse({'code': 1, 'msg': '配置不存在'})
    except Exception as e:
        return JsonResponse({'code': 1, 'msg': f'更新失败: {str(e)}'})


@login_required
@require_http_methods(['POST'])
@module_active_required()
def storage_config_set_default(request):
    """设置默认存储配置"""
    pk = request.POST.get('pk')
    
    if not pk:
        return JsonResponse({'code': 1, 'msg': '配置ID不能为空'})
    
    try:
        StorageConfiguration.objects.filter(is_default=True).update(is_default=False)
        config = StorageConfiguration.objects.get(pk=pk)
        config.is_default = True
        config.save()
        return JsonResponse({'code': 0, 'msg': '已设置为默认存储'})
    except StorageConfiguration.DoesNotExist:
        return JsonResponse({'code': 1, 'msg': '配置不存在'})
    except Exception as e:
        return JsonResponse({'code': 1, 'msg': f'设置失败: {str(e)}'})


@login_required
@require_http_methods(['POST'])
@module_active_required()
def storage_config_delete(request):
    """删除存储配置"""
    pk = request.POST.get('pk')
    
    if not pk:
        return JsonResponse({'code': 1, 'msg': '配置ID不能为空'})
    
    try:
        config = StorageConfiguration.objects.get(pk=pk)
        config.delete()
        return JsonResponse({'code': 0, 'msg': '删除成功'})
    except StorageConfiguration.DoesNotExist:
        return JsonResponse({'code': 1, 'msg': '配置不存在'})
    except Exception as e:
        return JsonResponse({'code': 1, 'msg': f'删除失败: {str(e)}'})


@login_required
@module_active_required()
def module_list(request):
    """功能模块列表"""
    search = request.GET.get('search', '')
    
    # 获取所有顶层模块，不再过滤掉有效的功能模块
    modules = SystemModule.objects.filter(parent__isnull=True)
    
    # 只过滤掉明显是配置项、正则表达式或重复的模块
    import re
    valid_modules = []
    seen_module_names = set()
    
    for module in modules:
        # 排除明显是正则表达式的模块（以^开头或包含\的模块）
        if module.code.startswith('^') or '\\' in module.code or '-' in module.code:
            continue
        
        # 处理重复模块：只保留代码是英文的模块，排除中文代码的重复模块
        if '个人办公' in module.name:
            if module.code == 'personal':
                # 保留英文代码的个人办公模块
                # 先移除可能已添加的中文代码模块
                for existing_module in valid_modules[:]:
                    if existing_module.name == module.name and existing_module.code != 'personal':
                        valid_modules.remove(existing_module)
                valid_modules.append(module)
                seen_module_names.add(module.name)
        elif module.name not in seen_module_names:
            # 添加其他非重复模块
            valid_modules.append(module)
            seen_module_names.add(module.name)
    
    # 转换为查询集
    valid_module_ids = [module.id for module in valid_modules]
    modules = SystemModule.objects.filter(id__in=valid_module_ids)
    
    if search:
        modules = modules.filter(name__icontains=search)
    
    modules = modules.order_by('sort_order', 'id')
    
    module_cards = [
        {'module': item, 'state': describe_module_state(item)}
        for item in modules
    ]
    context = {
        'modules': modules,
        'module_cards': module_cards,
        'search': search,
    }
    return render(request, 'module/list.html', context)


@login_required
@require_http_methods(['POST'])
@module_active_required()
def module_toggle(request, pk):
    module = get_object_or_404(SystemModule, pk=pk)
    raw_state = str(request.POST.get('is_active', '')).strip().lower()
    if raw_state not in {'true', 'false', '1', '0'}:
        return JsonResponse({'code': 1, 'msg': '模块状态参数无效'}, status=400)

    try:
        updated = set_module_active(
            module,
            raw_state in {'true', '1'},
            actor=request.user,
            ip_address=request.META.get('REMOTE_ADDR', ''),
            user_agent=request.META.get('HTTP_USER_AGENT', ''),
        )
    except ModuleStateError as exc:
        return JsonResponse({'code': 1, 'msg': str(exc)}, status=409)

    return JsonResponse({
        'code': 0,
        'msg': f'{updated.name}已{"启用" if updated.is_active else "禁用"}',
        'data': {'id': updated.pk, 'is_active': updated.is_active},
    })


@login_required
@module_active_required()
def module_form(request, pk=None):
    """功能模块表单"""
    module = None
    if pk:
        module = get_object_or_404(SystemModule, pk=pk)
    
    if request.method == 'POST':
        form = SystemModuleForm(request.POST, instance=module)
        if form.is_valid():
            is_active = form.cleaned_data['is_active']
            previous_state = module.is_active if module else None
            if previous_state is not None and previous_state != is_active:
                try:
                    set_module_active(
                        module,
                        is_active,
                        actor=request.user,
                        ip_address=request.META.get('REMOTE_ADDR', ''),
                        user_agent=request.META.get('HTTP_USER_AGENT', ''),
                    )
                except ModuleStateError as exc:
                    form.add_error('is_active', str(exc))
                    context = {'form': form, 'module': module}
                    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                        return HttpResponse(render_to_string(
                            'module/form.html', context, request=request
                        ))
                    return render(request, 'module/form.html', context)
                        
            current_module = form.save()
            from apps.user.models.menu import clear_menu_cache_data
            clear_menu_cache_data()
            
            messages.success(request, '功能模块保存成功！')
            
            # 记录操作日志
            SystemLog.objects.create(
                user=request.user,
                log_type='update' if module else 'create',
                module='功能模块管理',
                action=f"{'编辑' if module else '新增'}功能模块：{form.cleaned_data['name']}",
                ip_address=request.META.get('REMOTE_ADDR'),
                user_agent=request.META.get('HTTP_USER_AGENT')
            )
            
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                # AJAX请求，返回JSON响应
                return JsonResponse({
                    'success': True,
                    'message': '功能模块保存成功！'
                })
            else:
                # 非AJAX请求，重定向
                return redirect('system:module_list')
        else:
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                # AJAX请求，返回HTML内容（包含错误信息）
                context = {'form': form, 'module': module}
                html = render_to_string('module/form.html', context, request=request)
                return HttpResponse(html)
            else:
                # 非AJAX请求，渲染表单
                context = {'form': form, 'module': module}
                return render(request, 'module/form.html', context)
    else:
        form = SystemModuleForm(instance=module)
    
    context = {'form': form, 'module': module}
    
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        # AJAX请求，返回HTML内容
        html = render_to_string('module/form.html', context, request=request)
        return HttpResponse(html)
    else:
        # 非AJAX请求，返回完整页面
        return render(request, 'module/form.html', context)






@login_required
@module_active_required()
def log_list(request):
    """操作日志列表"""
    from django.core.paginator import Paginator
    from django.db.models import Q
    from datetime import datetime
    from apps.user.models import SystemLog
    
    # 获取查询参数
    search = request.GET.get('search', '')
    date_from = request.GET.get('date_from', '')
    date_to = request.GET.get('date_to', '')
    user_filter = request.GET.get('user', '')
    log_type = request.GET.get('log_type', '')
    
    # 构建查询条件
    logs = SystemLog.objects.select_related('user').all()
    
    if search:
        logs = logs.filter(
            Q(action__icontains=search) |
            Q(module__icontains=search) |
            Q(content__icontains=search) |
            Q(user__username__icontains=search)
        )
    
    if date_from:
        try:
            date_from_obj = datetime.strptime(date_from, '%Y-%m-%d')
            logs = logs.filter(created_at__gte=date_from_obj)
        except ValueError:
            pass
    
    if date_to:
        try:
            date_to_obj = datetime.strptime(date_to, '%Y-%m-%d')
            logs = logs.filter(created_at__lte=date_to_obj)
        except ValueError:
            pass
    
    if user_filter:
        logs = logs.filter(user_id=user_filter)
    
    if log_type:
        logs = logs.filter(log_type=log_type)
    
    # 按时间倒序排列
    logs = logs.order_by('-created_at')
    
    # 分页
    paginator = Paginator(logs, 20)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    
    # 获取用户列表用于筛选
    users = Admin.objects.filter(status=1).order_by('username')
    
    context = {
        'page_obj': page_obj,
        'search': search,
        'date_from': date_from,
        'date_to': date_to,
        'user_filter': user_filter,
        'log_type': log_type,
        'log_types': SystemLog.LOG_TYPES,
        'users': users,
        'total_count': paginator.count,
    }
    return render(request, 'log/list.html', context)


@login_required
@module_active_required()
def attachment_list(request):
    """附件管理列表"""
    search = request.GET.get('search', '')
    module = request.GET.get('module', '')
    file_type = request.GET.get('file_type', '')
    start_date = request.GET.get('start_date', '')
    end_date = request.GET.get('end_date', '')
    min_size = request.GET.get('min_size', '')
    max_size = request.GET.get('max_size', '')
    sort_by = request.GET.get('sort_by', 'created_at')
    sort_order = request.GET.get('sort_order', 'desc')
    
    # 1. 获取SystemAttachment模型中的附件记录
    attachments = SystemAttachment.objects.select_related('uploader')
    
    # 2. 应用筛选条件
    # 搜索（文件名或上传者）
    if search:
        attachments = attachments.filter(
            Q(original_name__icontains=search) |
            Q(uploader__username__icontains=search)
        )
    
    # 模块筛选
    if module:
        attachments = attachments.filter(module=module)
    
    # 文件类型筛选
    if file_type:
        attachments = attachments.filter(file_type__icontains=file_type)
    
    # 上传时间筛选
    if start_date:
        try:
            start_datetime = datetime.strptime(start_date, '%Y-%m-%d')
            attachments = attachments.filter(created_at__gte=start_datetime)
        except ValueError:
            pass
    
    if end_date:
        try:
            end_datetime = datetime.strptime(end_date, '%Y-%m-%d') + timedelta(days=1)
            attachments = attachments.filter(created_at__lt=end_datetime)
        except ValueError:
            pass
    
    # 文件大小筛选（单位：KB）
    if min_size:
        try:
            min_size_bytes = int(min_size) * 1024
            attachments = attachments.filter(file_size__gte=min_size_bytes)
        except ValueError:
            pass
    
    if max_size:
        try:
            max_size_bytes = int(max_size) * 1024
            attachments = attachments.filter(file_size__lte=max_size_bytes)
        except ValueError:
            pass
    
    # 3. 应用排序
    sort_field = f"{'-' if sort_order == 'desc' else ''}{sort_by}"
    attachments = attachments.order_by(sort_field)
    
    # 4. 分页
    paginator = Paginator(attachments, 20)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    
    # 5. 获取筛选选项列表
    modules = SystemAttachment.objects.values_list('module', flat=True).distinct()
    file_types = SystemAttachment.objects.values_list('file_type', flat=True).distinct().exclude(file_type='')
    
    context = {
        'page_obj': page_obj,
        'search': search,
        'module': module,
        'file_type': file_type,
        'start_date': start_date,
        'end_date': end_date,
        'min_size': min_size,
        'max_size': max_size,
        'sort_by': sort_by,
        'sort_order': sort_order,
        'modules': modules,
        'file_types': file_types,
    }
    return render(request, 'attachment/list.html', context)


@login_required
@module_active_required()
@require_POST
def attachment_delete(request, pk):
    """删除附件记录，并在安全范围内清理对应媒体文件。"""
    attachment = get_object_or_404(SystemAttachment, pk=pk)
    if not request.user.is_superuser and attachment.uploader_id != request.user.id:
        return JsonResponse({'success': False, 'message': '没有权限删除此附件'}, status=403)

    file_path = Path(attachment.file_path)
    media_root = Path(settings.MEDIA_ROOT).resolve()
    if not file_path.is_absolute():
        file_path = media_root / file_path
    try:
        resolved_path = file_path.resolve(strict=False)
        if resolved_path.is_relative_to(media_root) and resolved_path.is_file():
            resolved_path.unlink()
    except (OSError, RuntimeError) as exc:
        logger.warning('清理附件文件失败，保留数据库记录: %s', exc)
        return JsonResponse({'success': False, 'message': '附件文件清理失败，请稍后重试'}, status=500)

    attachment.delete()
    return JsonResponse({'success': True, 'message': '附件删除成功'})


@login_required
@module_active_required()
def attachment_download(request, file_path):
    """附件下载视图"""
    from django.http import FileResponse, Http404
    from django.conf import settings
    import os
    
    try:
        logger.info(f'附件下载请求: file_path={file_path}, 请求URL={request.get_full_path()}')
        
        # 1. 处理可能的URL编码问题
        import urllib.parse
        file_path = urllib.parse.unquote(file_path)
        logger.info(f'URL解码后file_path={file_path}')
        
        # 2. 移除可能存在的尾部斜杠
        file_path = file_path.rstrip('/')
        logger.info(f'移除尾部斜杠后file_path={file_path}')
        
        # 3. 尝试根据文件路径查询对应的SystemAttachment记录
        # 首先获取文件名，用于查询
        file_name = os.path.basename(file_path)
        logger.info(f'从路径中提取的文件名: {file_name}')
        
        # 查询SystemAttachment记录，使用file_path或file_name进行匹配
        attachment = None
        try:
            # 尝试直接匹配file_path
            attachment = SystemAttachment.objects.filter(file_path=file_path).first()
            if not attachment:
                # 尝试匹配file_path包含文件名的情况
                attachment = SystemAttachment.objects.filter(file_path__contains=file_name).first()
            logger.info(f'查询到的附件记录: {attachment}')
        except Exception as db_error:
            logger.error(f'查询附件记录失败: {str(db_error)}')
        
        # 4. 构建完整的文件路径
        # 检查是否已经是绝对路径
        if os.path.isabs(file_path):
            full_file_path = file_path
        else:
            # 尝试从MEDIA_ROOT构建路径
            full_file_path = os.path.join(settings.MEDIA_ROOT, file_path)
        
        logger.info(f'构建的文件路径: {full_file_path}')
        
        # 5. 检查文件是否存在
        if not os.path.exists(full_file_path):
            # 尝试从STATIC_ROOT构建路径
            static_file_path = os.path.join(settings.STATIC_ROOT, file_path)
            logger.info(f'检查静态文件路径: {static_file_path}')
            if os.path.exists(static_file_path):
                full_file_path = static_file_path
            else:
                # 尝试检查当前工作目录
                cwd_file_path = os.path.join(os.getcwd(), file_path)
                logger.info(f'检查当前工作目录路径: {cwd_file_path}')
                if os.path.exists(cwd_file_path):
                    full_file_path = cwd_file_path
                else:
                    # 尝试从项目根目录构建路径
                    project_root_file_path = os.path.join(settings.BASE_DIR, file_path)
                    logger.info(f'检查项目根目录路径: {project_root_file_path}')
                    if os.path.exists(project_root_file_path):
                        full_file_path = project_root_file_path
                    else:
                        # 尝试直接从file_path构建（用于知识文件）
                        full_file_path = file_path
                        if not os.path.exists(full_file_path):
                            logger.error(f'所有路径尝试均失败，无法找到文件: {file_path}')
                            raise Http404("文件不存在")
        
        logger.info(f'最终使用的文件路径: {full_file_path}')
        
        # 6. 验证文件存在且可读取
        if not os.path.exists(full_file_path):
            logger.error(f'文件不存在: {full_file_path}')
            raise Http404("文件不存在")
        
        if not os.access(full_file_path, os.R_OK):
            logger.error(f'文件不可读取: {full_file_path}')
            raise Http404("文件不存在")
        
        # 7. 确定返回的文件名
        # 优先使用数据库中的original_name
        if attachment and attachment.original_name:
            response_file_name = attachment.original_name
            logger.info(f'使用数据库中的原始文件名: {response_file_name}')
        else:
            # 否则使用路径中的文件名
            response_file_name = file_name
            logger.info(f'使用路径中的文件名: {response_file_name}')
        
        # 8. 直接返回FileResponse，Django会自动处理文件关闭
        # 创建文件响应，不使用with语句，避免文件提前关闭
        f = open(full_file_path, 'rb')
        response = FileResponse(f)
        # 设置响应头
        # 使用urllib.parse.quote对文件名进行URL编码，确保中文文件名正确
        import urllib.parse
        encoded_file_name = urllib.parse.quote(response_file_name)
        response['Content-Disposition'] = f'attachment; filename="{encoded_file_name}"; filename*=UTF-8''{encoded_file_name}'
        response['Content-Type'] = 'application/octet-stream'
        response['Content-Length'] = os.path.getsize(full_file_path)
        return response
    except Exception as e:
        logger.error(f'附件下载失败: {str(e)}')
        raise Http404("文件不存在")


@login_required
@module_active_required()
def backup_list(request):
    """数据备份列表"""
    from django.db import connection
    search = request.GET.get('search', '')
    backup_type = request.GET.get('backup_type', '')
    
    backups = SystemBackup.objects.select_related('creator')
    
    if search:
        backups = backups.filter(name__icontains=search)
    
    if backup_type:
        backups = backups.filter(backup_type=backup_type)
    
    backups = backups.order_by('-created_at')
    
    # 分页
    paginator = Paginator(backups, 20)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    
    context = {
        'page_obj': page_obj,
        'search': search,
        'backup_type': backup_type,
        'backup_types': SystemBackup.BACKUP_TYPES,
        'mysql_backup': connection.vendor == 'mysql',
    }
    return render(request, 'backup/list.html', context)


@login_required
@module_active_required()
def backup_form(request, pk=None):
    """创建经过校验的数据库完整备份。"""
    if pk:
        messages.info(request, '备份记录为不可变审计数据，不能编辑')
        return redirect('system:backup_list')

    if request.method == 'POST':
        form = SystemBackupForm(request.POST)
        if form.is_valid():
            from apps.system.services.backup_service import BackupService
            try:
                backup = BackupService().create_backup(
                    name=form.cleaned_data['name'],
                    backup_type=form.cleaned_data['backup_type'],
                    description=form.cleaned_data['description'],
                    creator=request.user,
                )
            except Exception as exc:
                logger.exception('手工备份失败')
                if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                    return JsonResponse(
                        {'success': False, 'message': f'备份失败：{exc}'},
                        status=409,
                    )
                form.add_error(None, f'备份失败：{exc}')
            else:
                message = f'备份完成并校验通过，文件大小 {backup.file_size} 字节'
                if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                    return JsonResponse({'success': True, 'message': message})
                messages.success(request, message)
                return redirect('system:backup_list')
        elif request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({
                'success': False,
                'message': '表单验证失败',
                'errors': [
                    f'{field}: {error}'
                    for field, field_errors in form.errors.items()
                    for error in field_errors
                ],
            }, status=400)
    else:
        form = SystemBackupForm()

    return render(request, 'backup/form.html', {'form': form, 'backup': None})

@login_required
@module_active_required()
def task_list(request):
    """定时任务列表"""
    search = request.GET.get('search', '')
    status = request.GET.get('status', '')
    
    tasks = SystemTask.objects.select_related('creator')
    
    if search:
        tasks = tasks.filter(name__icontains=search)
    
    if status:
        tasks = tasks.filter(status=status)
    
    tasks = tasks.order_by('-created_at')
    
    # 分页
    paginator = Paginator(tasks, 20)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    
    context = {
        'page_obj': page_obj,
        'search': search,
        'status': status,
        'status_choices': SystemTask.TASK_STATUS,
    }
    return render(request, 'task/list.html', context)


@login_required
@module_active_required()
def task_form(request, pk=None):
    """定时任务表单"""
    task = None
    if pk:
        task = get_object_or_404(SystemTask, pk=pk)
    
    if request.method == 'POST':
        form = SystemTaskForm(request.POST, instance=task)
        if form.is_valid():
            task = form.save(commit=False)
            task.creator = request.user
            task.save()
            messages.success(request, '定时任务保存成功！')
            return redirect('system:task_list')
    else:
        form = SystemTaskForm(instance=task)
    
    context = {'form': form, 'task': task}
    return render(request, 'task/form.html', context)


@login_required
@require_http_methods(["POST"])
@module_active_required()
def task_toggle(request, pk):
    """切换任务状态"""
    task = get_object_or_404(SystemTask, pk=pk)
    
    if task.status == 'active':
        task.status = 'inactive'
        message = '任务已禁用'
    else:
        task.status = 'active'
        message = '任务已启用'
    
    task.save()
    
    return JsonResponse({
        'success': True,
        'message': message,
        'status': task.status
    }, json_dumps_params={'ensure_ascii': False})


@login_required
@module_active_required()
def restore_list(request):
    """数据还原列表"""
    backups = SystemBackup.objects.select_related('creator').order_by('-created_at')
    
    # 分页
    paginator = Paginator(backups, 20)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    
    context = {
        'page_obj': page_obj,
    }
    return render(request, 'restore/list.html', context)


@login_required
@require_http_methods(["POST"])
@module_active_required()
def restore_backup(request, pk):
    """还原备份"""
    backup = get_object_or_404(SystemBackup, pk=pk)
    if not request.user.is_superuser:
        return JsonResponse({'success': False, 'message': '仅系统管理员可以执行还原'}, status=403)

    try:
        payload = json.loads(request.body or '{}') if request.content_type == 'application/json' else request.POST
        if payload.get('confirmation', '').strip() != backup.name:
            return JsonResponse({
                'success': False,
                'message': '请输入完整备份名称进行二次确认',
            }, status=400)

        if backup.verification_status != 'verified' or backup.drill_status != 'passed':
            return JsonResponse({
                'success': False,
                'message': '备份必须先通过文件校验和恢复演练',
            }, status=409)

        from apps.system.services.backup_service import BackupService
        service = BackupService()
        service.create_backup(
            name=f'还原前安全备份_{backup.name}',
            creator=request.user,
            description=f'还原备份“{backup.name}”前自动创建',
        )
        service.restore_backup(backup)
        SystemLog.objects.create(
            user=request.user,
            log_type='update',
            module='数据备份',
            action=f'还原备份：{backup.name}',
            content=f'备份ID：{backup.pk}；SHA-256：{backup.checksum_sha256}',
            ip_address=request.META.get('REMOTE_ADDR') or '127.0.0.1',
            user_agent=request.META.get('HTTP_USER_AGENT', ''),
        )
        return JsonResponse({
            'success': True,
            'message': f'备份 {backup.name} 还原成功！'
        }, json_dumps_params={'ensure_ascii': False})
    except Exception as e:
        # 记录详细错误信息
        import traceback
        error_msg = f'还原失败：{str(e)}\n{traceback.format_exc()}'
        import logging
        logger = logging.getLogger(__name__)
        logger.error(error_msg)
        
        return JsonResponse({
            'success': False,
            'message': f'还原失败：{str(e)}'
        }, status=409, json_dumps_params={'ensure_ascii': False})


@login_required
@require_http_methods(['POST'])
@module_active_required()
def verify_backup(request, pk):
    backup = get_object_or_404(SystemBackup, pk=pk)
    from apps.system.services.backup_service import BackupService
    result = BackupService().verify_backup(backup)
    return JsonResponse(
        {'success': result.ok, 'message': result.message},
        status=200 if result.ok else 409,
    )


@login_required
@require_http_methods(['POST'])
@module_active_required()
def drill_backup(request, pk):
    backup = get_object_or_404(SystemBackup, pk=pk)
    if not request.user.is_superuser:
        return JsonResponse({'success': False, 'message': '仅系统管理员可以执行恢复演练'}, status=403)
    from apps.system.services.backup_service import BackupService
    result = BackupService().run_restore_drill(backup)
    return JsonResponse(
        {'success': result.ok, 'message': result.message},
        status=200 if result.ok else 409,
    )


@login_required
@require_http_methods(["POST"])
def delete_backup(request, pk):
    """删除备份"""
    backup = get_object_or_404(SystemBackup, pk=pk)
    
    try:
        import os
        import logging
        from django.conf import settings
        
        logger = logging.getLogger(__name__)
        logger.info(f'开始删除备份：{backup.name}')
        
        from apps.system.services.backup_service import BackupService
        full_backup_path = BackupService().resolve_path(backup)
        
        # 删除备份文件（如果存在）
        if full_backup_path.exists():
            full_backup_path.unlink()
            logger.info(f'备份文件已删除：{full_backup_path}')
        
        # 删除数据库记录
        backup_name = backup.name
        backup.delete()
        logger.info(f'备份记录已删除：{backup_name}')
        
        return JsonResponse({
            'success': True,
            'message': f'备份 {backup_name} 删除成功！'
        }, json_dumps_params={'ensure_ascii': False})
    except Exception as e:
        # 记录详细错误信息
        import traceback
        error_msg = f'删除备份失败：{str(e)}\n{traceback.format_exc()}'
        logger.error(error_msg)
        
        return JsonResponse({
            'success': False,
            'message': f'删除备份失败：{str(e)}'
        }, json_dumps_params={'ensure_ascii': False})


@login_required
@require_http_methods(["POST"])
def batch_delete_backups(request):
    """批量删除备份"""
    try:
        import os
        import logging
        from django.conf import settings
        
        logger = logging.getLogger(__name__)
        
        # 获取选中的备份ID列表
        backup_ids = request.POST.getlist('backup_ids[]') or request.POST.getlist('backup_ids')
        
        if not backup_ids:
            return JsonResponse({
                'success': False,
                'message': '请选择要删除的备份'
            }, json_dumps_params={'ensure_ascii': False})
        
        logger.info(f'开始批量删除备份，共 {len(backup_ids)} 个')
        
        # 获取备份对象
        backups = SystemBackup.objects.filter(id__in=backup_ids)
        deleted_count = 0
        
        for backup in backups:
            try:
                from apps.system.services.backup_service import BackupService
                full_backup_path = BackupService().resolve_path(backup)
                
                # 删除备份文件（如果存在）
                if full_backup_path.exists():
                    full_backup_path.unlink()
                    logger.info(f'备份文件已删除：{full_backup_path}')
                
                # 删除数据库记录
                backup.delete()
                deleted_count += 1
            except Exception as e:
                # 记录单个备份删除失败的错误，但继续删除其他备份
                logger.error(f'删除备份 {backup.id} 失败：{str(e)}')
        
        logger.info(f'批量删除备份完成，成功删除 {deleted_count} 个，失败 {len(backup_ids) - deleted_count} 个')
        
        return JsonResponse({
            'success': True,
            'message': f'成功删除 {deleted_count} 个备份，失败 {len(backup_ids) - deleted_count} 个'
        }, json_dumps_params={'ensure_ascii': False})
    except Exception as e:
        # 记录详细错误信息
        import traceback
        error_msg = f'批量删除备份失败：{str(e)}\n{traceback.format_exc()}'
        logger.error(error_msg)
        
        return JsonResponse({
            'success': False,
            'message': f'批量删除备份失败：{str(e)}'
        }, json_dumps_params={'ensure_ascii': False})


@login_required
def download_backup(request, pk):
    """校验通过后以流式响应下载备份文件。"""
    from django.http import FileResponse
    from apps.system.services.backup_service import BackupService

    backup = get_object_or_404(SystemBackup, pk=pk)
    service = BackupService()
    result = service.verify_backup(backup)
    if not result.ok:
        messages.error(request, f'备份校验失败：{result.message}')
        return redirect('system:backup_list')

    full_path = service.resolve_path(backup)
    response = FileResponse(
        open(full_path, 'rb'),
        as_attachment=True,
        filename=full_path.name,
        content_type='application/octet-stream',
    )
    response['Content-Length'] = full_path.stat().st_size
    return response

@login_required
def backup_policy_list(request):
    """自动备份策略列表"""
    search = request.GET.get('search', '')
    
    policies = BackupPolicy.objects.all()
    
    if search:
        policies = policies.filter(
            Q(name__icontains=search) | 
            Q(description__icontains=search)
        )
    
    policies = policies.order_by('-created_at')
    
    # 分页
    paginator = Paginator(policies, 20)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    
    context = {
        'page_obj': page_obj,
        'search': search,
    }
    return render(request, 'backup/policy_list.html', context)


@login_required
def backup_policy_form(request, pk=None):
    """自动备份策略表单"""
    policy = None
    if pk:
        policy = get_object_or_404(BackupPolicy, pk=pk)
    
    if request.method == 'POST':
        form = BackupPolicyForm(request.POST, instance=policy)
        if form.is_valid():
            policy = form.save(commit=False)
            policy.creator = request.user
            policy.save()
            messages.success(request, '自动备份策略保存成功！')
            return redirect('system:backup_policy_list')
    else:
        form = BackupPolicyForm(instance=policy)
    
    context = {'form': form, 'policy': policy}
    return render(request, 'backup/policy_form.html', context)


@login_required
@require_http_methods(["POST"])
def delete_backup_policy(request, pk):
    """删除自动备份策略"""
    policy = get_object_or_404(BackupPolicy, pk=pk)
    
    try:
        policy_name = policy.name
        policy.delete()
        
        return JsonResponse({
            'success': True,
            'message': f'自动备份策略 {policy_name} 删除成功！'
        }, json_dumps_params={'ensure_ascii': False})
    except Exception as e:
        # 记录详细错误信息
        import traceback
        error_msg = f'删除自动备份策略失败：{str(e)}\n{traceback.format_exc()}'
        import logging
        logger = logging.getLogger(__name__)
        logger.error(error_msg)
        
        return JsonResponse({
            'success': False,
            'message': f'删除自动备份策略失败：{str(e)}'
        }, json_dumps_params={'ensure_ascii': False})


@login_required
@require_http_methods(["POST"])
def backup_policy_toggle(request, pk):
    """切换自动备份策略状态"""
    policy = get_object_or_404(BackupPolicy, pk=pk)
    
    if policy.is_active:
        policy.is_active = False
        message = '自动备份策略已禁用'
    else:
        policy.is_active = True
        message = '自动备份策略已启用'
    
    policy.save()
    
    return JsonResponse({
        'success': True,
        'message': message,
        'is_active': policy.is_active
    }, json_dumps_params={'ensure_ascii': False})


@login_required
def department_page(request):
    def build_hierarchy(parents):
        result = []
        for dept in parents:
            children = Department.objects.filter(pid=dept.id).order_by('sort')
            result.append({
                'id': dept.id,
                'title': dept.name,
                'children': build_hierarchy(children)
            })
        return result
    top_departments = Department.objects.filter(pid=0).order_by('sort')
    department_tree = build_hierarchy(top_departments)
    context = {
        'department_tree_json': json.dumps(department_tree)
    }
    return render(request, 'department/list.html', context)



# ============================================================================
# Online Update API Views
# ============================================================================

@login_required
@update_center_view_required
@require_http_methods(['GET'])
def version_info_api(request):
    """Return current version, commit, and latest available update info."""
    from apps.system.update_agent import uses_baota_agent
    from apps.system.version_service import (
        get_current_version, get_current_commit, get_current_branch,
        check_for_updates, get_rollback_info,
    )
    try:
        update_info = check_for_updates()
    except Exception as e:
        logger.warning('check_for_updates failed: %s', e)
        update_info = {
            'current_version': get_current_version(),
            'current_commit': get_current_commit(),
            'latest_version': None,
            'update_available': False,
            'changelog': [],
            'checked_at': datetime.now().isoformat(),
        }

    baota = uses_baota_agent()
    rollback_info = get_rollback_info() if not baota and can_manage_update_center(request.user) else None

    return JsonResponse({
        'success': True,
        'data': {
            'current_version': get_current_version(),
            'current_commit': get_current_commit(),
            'current_branch': get_current_branch(),
            'latest_version': update_info.get('latest_version'),
            'update_available': update_info.get('update_available', False),
            'changelog': update_info.get('changelog', []),
            'updates': update_info.get('updates', []),
            'update_count': update_info.get('update_count', 0),
            'history_error': update_info.get('history_error'),
            'checked_at': update_info.get('checked_at'),
            'can_rollback': rollback_info is not None,
            'baota_update': baota,
            'rollback_info': rollback_info,
            'source': update_info.get('source'),
            'release': update_info.get('release'),
            'release_notes': update_info.get('release_notes', ''),
            'channel': update_info.get('channel'),
            'platform': update_info.get('platform'),
        }
    }, json_dumps_params={'ensure_ascii': False})


@login_required
@update_center_manage_required
@require_http_methods(['POST'])
def update_backup_api(request):
    """Create a pre-update database backup."""
    from apps.system.update_agent import dispatch_update_action
    try:
        result = dispatch_update_action('backup')
        status_code = 200 if result.get('success') else (503 if result.get('error_code') == 'update_agent_unavailable' else 500)
        return JsonResponse(result, status=status_code, json_dumps_params={'ensure_ascii': False})
    except Exception as e:
        logger.error('backup_database failed: %s', e)
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@login_required
@update_center_manage_required
@require_http_methods(['POST'])
def update_execute_api(request):
    """Execute the online update to the latest (or specified) version.
    
    Body (optional JSON):
        target_version: str or null (null = latest)
    """
    import json as _json
    from apps.system.update_agent import dispatch_update_action

    target = None
    try:
        body = _json.loads(request.body.decode('utf-8'))
        target = body.get('target_version')
    except Exception:
        pass

    try:
        result = dispatch_update_action('online-update', {'target_version': target})
        status_code = (202 if result.get('pending') else 200) if result.get('success') else (
            503 if result.get('error_code') == 'update_agent_unavailable' else 500
        )
        return JsonResponse(result, status=status_code, json_dumps_params={'ensure_ascii': False})
    except Exception as e:
        logger.error('perform_update failed: %s', e)
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@login_required
@update_center_manage_required
@require_http_methods(['GET'])
def baota_update_status_api(request):
    from apps.system.update_agent import baota_job_status

    job_id = request.GET.get('job', '')
    result = baota_job_status(job_id) if len(job_id) == 32 else None
    response = JsonResponse(result or {'success': False, 'error': '更新任务不存在或已被新任务替换'},
                            status=200 if result else 404)
    response['Cache-Control'] = 'no-store'
    return response


@login_required
@update_center_manage_required
@require_http_methods(['POST'])
def update_import_package_api(request):
    """Import an offline ZIP package from a local path or uploaded file for update."""
    import json as _json

    zip_path = None
    uploaded_from = None

    try:
        from apps.system.update_agent import dispatch_update_action
        from apps.system.version_service import save_uploaded_package
    except Exception as e:
        logger.exception('offline update service import failed')
        return JsonResponse({'success': False, 'error': f'离线更新服务未正确加载，请重启服务后重试: {e}'}, status=500)

    upload_file = request.FILES.get('package')
    if upload_file is not None:
        try:
            saved = save_uploaded_package(upload_file.name, upload_file)
            zip_path = saved.get('file')
            uploaded_from = upload_file.name
        except Exception as e:
            logger.error('save_uploaded_package failed: %s', e)
            return JsonResponse({'success': False, 'error': f'保存上传文件失败: {e}'}, status=500)

    try:
        if not zip_path:
            body = _json.loads(request.body.decode('utf-8'))
            zip_path = body.get('zip_path')
    except Exception:
        pass

    if not zip_path:
        return JsonResponse({'success': False, 'error': '缺少 zip_path 参数或 package 上传文件'}, status=400)

    try:
        result = dispatch_update_action('offline-import', {'zip_path': zip_path})
        if uploaded_from:
            result['uploaded_from'] = uploaded_from
        status_code = 200 if result.get('success') else (503 if result.get('error_code') == 'update_agent_unavailable' else 500)
        return JsonResponse(result, status=status_code, json_dumps_params={'ensure_ascii': False})
    except Exception as e:
        logger.error('perform_offline_import failed: %s', e)
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@login_required
@update_center_manage_required
@require_http_methods(['POST'])
def update_rollback_api(request):
    """Rollback to the version saved before the last update."""
    from apps.system.update_agent import dispatch_update_action
    try:
        result = dispatch_update_action('rollback')
        status_code = 200 if result.get('success') else (503 if result.get('error_code') == 'update_agent_unavailable' else 500)
        return JsonResponse(result, status=status_code, json_dumps_params={'ensure_ascii': False})
    except Exception as e:
        logger.error('perform_rollback failed: %s', e)
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@require_http_methods(['GET'])
def update_health_api(request):
    """Deployment health check used only by the internal update agent."""
    from apps.system.version_service import get_system_health
    try:
        health = get_system_health()
        from django.conf import settings
        from apps.system.baota_update import baota_instance_id
        version, build = getattr(settings, 'DTCALL_WSGI_RELEASE_IDENTITY',
                                 (health.get('version', ''), health.get('commit', '')))
        # Keep this unauthenticated endpoint free of deployment and database details.
        response = {
            'status': health.get('status', 'degraded'),
            'version': version,
            'commit': build,
        }
        if request.META.get('REMOTE_ADDR') == '127.0.0.1' and request.headers.get('X-DTCall-Baota-Health') == '1':
            response['instance'] = baota_instance_id(Path(settings.BASE_DIR))
        return JsonResponse(response, json_dumps_params={'ensure_ascii': False})
    except Exception:
        return JsonResponse({'status': 'degraded', 'version': '', 'commit': ''}, status=503)

# 导入行政办公相关视图
from apps.system.views.admin_office_views import *
