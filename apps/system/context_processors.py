import logging
from urllib.parse import urlsplit

from django.urls import Resolver404, resolve
from apps.user.models import SystemConfiguration as SystemConfig, Menu
from django.contrib.auth import get_user_model
from django.core.cache import cache
from apps.common.cache_service import SystemCache

logger = logging.getLogger('django')

User = get_user_model()

SYSTEM_CONFIG_CACHE_TIMEOUT = 30 * 60
MENU_CACHE_TIMEOUT = 10 * 60
PERMISSION_CACHE_TIMEOUT = 5 * 60


def system_config(request):
    """系统配置上下文处理器"""
    from apps.system.views import STATIC_SYSTEM_CONFIGS

    configs = SystemCache.get_configs()

    if configs is None:
        config_items = SystemConfig.objects.filter(is_active=True)
        db_configs = {item.key: item for item in config_items}
        SystemCache.set_configs(db_configs)
        configs = db_configs

    config_dict = {}
    for static_config in STATIC_SYSTEM_CONFIGS:
        key = static_config['key']
        if key in configs:
            config_dict[key] = configs[key]
        else:
            config_obj = SystemConfig(
                key=key, value=static_config['value'], is_active=True)
            config_dict[key] = config_obj

    return {'configs': config_dict}


MENU_URL_TO_PERMISSION_MAP = {
    '/dashboard/': 'view_workbench',
    '/home/main/': 'view_workbench',
    '/system/config/': 'view_config',
    '/system/storage/': 'view_storage_config',
    '/system/department/': 'view_department',
    '/system/module/': 'view_module',
    '/system/menu/': 'view_menu',
    '/system/log/': 'view_operation_log',
    '/system/attachment/': 'view_attachment',
    '/system/backup/': 'view_backup',
    '/system/backup/policy/': 'view_backup_policy',
    '/system/restore/': 'restore_backup',
    '/system/permission/role/': 'view_role',
    '/system/position/': 'view_position',
    '/system/employee/': 'view_employee',
    '/system/reward_punishment/': 'view_reward_punishment',
    '/system/employee_care/': 'view_employee_care',
    '/oa/assets/': 'view_asset',
    '/oa/assets/list/': 'view_asset',
    '/oa/assets/return/': 'view_asset_return',
    '/oa/assets/repair/': 'view_asset_repair',
    '/oa/assets/scrap/': 'view_asset_scrap',
    '/oa/vehicle/info/': 'view_vehicle_info',
    '/oa/vehicle/apply/': 'view_vehicle_apply',
    '/oa/vehicle/maintenance/': 'view_vehicle_maintenance',
    '/oa/vehicle/dispatch/': 'view_vehicle_dispatch',
    '/oa/vehicle/upkeep/': 'view_vehicle_upkeep',
    '/oa/vehicle/fee/': 'view_vehicle_fee',
    '/oa/vehicle/oil/': 'view_vehicle_oil',
    '/oa/meeting/': 'view_meeting_room',
    '/oa/meeting/room/': 'view_meeting_room',
    '/oa/meeting/record/': 'view_meeting_record',
    '/oa/meeting/minutes/': 'view_meeting_minutes',
    '/oa/document/draft/': 'view_document_draft',
    '/oa/document/approve/': 'view_document_approve',
    '/oa/document/publish/': 'view_document_publish',
    '/oa/document/view/': 'view_document_view',
    '/oa/document/category/': 'view_document_category',
    '/oa/seal/management/': 'view_seal_management',
    '/oa/seal/application/': 'view_seal_application',
    '/oa/seal/record/': 'view_seal_record',
    '/notice/': 'view_notice',
    '/notice/list/': 'view_notice',
    '/notice/type/': 'view_notice_type',
    '/news/': 'view_company_news',
    '/calendar/': 'view_work_calendar',
    '/report/': 'view_report',
    '/finance/': 'view_finance',
    '/adm/finance/reimbursement/': 'view_reimbursement',
    '/adm/finance/invoice/': 'view_invoice',
    '/adm/finance/receive_invoice/': 'view_receive_invoice',
    '/adm/finance/payment_receive/': 'view_payment_receive',
    '/adm/finance/payment/': 'view_payment',
    '/finance/reimbursement/': 'view_reimbursement',
    '/finance/invoice/': 'view_invoice',
    '/finance/receiveinvoice/': 'view_receive_invoice',
    '/finance/payment/': 'view_payment',
    '/finance/invoice-request/': 'view_invoicerequest',
    '/finance/income/': 'view_payment_receive',
    '/finance/advanced/account/': 'view_finance',
    '/finance/advanced/receivable/': 'view_finance',
    '/finance/advanced/payable/': 'view_finance',
    '/finance/advanced/cash-flow-plan/': 'view_finance',
    '/finance/advanced/bank-transaction/': 'view_finance',
    '/finance/advanced/bank-reconciliation/': 'view_finance',
    '/finance/advanced/chart-account/': 'view_finance',
    '/finance/advanced/ledger-voucher/': 'view_finance',
    '/finance/advanced/voucher-line/': 'view_finance',
    '/finance/advanced/period-close/': 'view_finance',
    '/finance/advanced/budget/': 'view_finance',
    '/finance/advanced/cost-allocation/': 'view_finance',
    '/finance/order-finance/': 'view_orderfinancerecord',
    '/finance/advanced/fixed-asset/': 'view_finance',
    '/finance/advanced/tax/': 'view_finance',
    '/finance/advanced/financial-report/': 'view_finance',
    '/finance/advanced/financial-ratio/': 'view_finance',
    '/contract/sales/': 'view_contract',
    '/contract/purchase/': 'view_contract',
    '/contract/terminate/': 'view_contract',
    '/contract/cancel/': 'view_contract',
    '/contract/category/': 'view_contract_category',
    '/contract/archive/': 'view_contract_archive',
    '/contract/productcategory/': 'view_product',
    '/contract/product/': 'view_product',
    '/contract/servicecategory/': 'view_service',
    '/contract/service/': 'view_service',
    '/contract/supplier/': 'view_supplier',
    '/contract/purchasecategory/': 'view_purchase_category',
    '/contract/purchaseitem/': 'view_purchase_item',
    '/customer/': 'view_customer',
    '/customer/list/': 'view_customer',
    '/customer/public/': 'view_public_customer',
    '/customer/spider/': 'view_spider_task',
    '/customer/robot/': 'view_ai_robot',
    '/customer/abandoned/': 'view_abandoned_customer',
    '/customer/discard/': 'view_abandoned_customer',
    '/customer/followup/': 'view_follow_record',
    '/customer/callrecord/': 'view_call_record',
    '/customer/field/list/': 'view_customer_field',
    '/customer/source/list/': 'view_customer_source',
    '/customer/grade/list/': 'view_customer_grade',
    '/customer/intent/list/': 'view_customer_intent',
    '/customer/follow/field/list/': 'view_follow_field',
    '/customer/order/field/list/': 'view_order_field',
    '/customer/field-management/': (
        'view_customer_field',
        'view_customer_source',
        'view_customer_grade',
        'view_customer_intent',
        'view_follow_field',
        'view_order_field',
    ),
    '/customer/public/list/': 'view_public_customer',
    '/customer/public/ai-robot/': 'view_ai_robot',
    '/customer/spider_task/': 'view_spider_task',
    '/customer/crm/workbench/': 'view_customer',
    '/customer/crm/leads/': 'view_customer',
    '/customer/crm/opportunities/': 'view_customer',
    '/customer/crm/activities-tasks/': 'view_follow_record',
    '/customer/crm/quotes/': 'view_customer_order',
    '/customer/crm/dashboard/': 'view_customer',
    '/customer/crm/forecast/': 'view_customer',
    '/project/': 'view_project',
    '/project/list/': 'view_project',
    '/project/category/': 'view_project_category',
    '/project/stage/': 'view_project_stage',
    '/project/document/': 'view_project_document',
    '/project/task/': 'view_task',
    '/project/workhour/': 'view_workhour',
    '/project/risk_prediction/': 'view_risk_prediction',
    '/project/ai/risk-prediction': 'view_risk_prediction',
    '/project/ai/risk-prediction/': 'view_risk_prediction',
    '/production/': 'view_production_plan',
    '/production/plan/': 'view_production_plan',
    '/production/task/': 'view_production_task',
    '/production/baseinfo/': 'view_production_baseinfo',
    '/production/procedure/': 'view_procedure',
    '/production/procedureset/': 'view_procedureset',
    '/production/bom/': 'view_bom',
    '/production/quality/': 'view_quality_check',
    '/production/data/': 'view_datacollection',
    '/production/data/source/': 'view_datacollection',
    '/production/data/mapping/': 'view_datacollection',
    '/production/data/record/': 'view_datacollection',
    '/production/data/task/': 'view_datacollection',
    '/production/equipment/': 'view_equipment',
    '/production/monitor/': 'view_equipment_monitor',
    '/production/process/': 'view_process',
    '/production/product/': 'view_production_product',
    '/production/sop/': 'view_sop',
    '/production/analysis/': 'view_performance_analysis',
    '/production/resource_dispatch/': 'view_resource_dispatch',
    '/production/technology/': 'view_resource_dispatch',
    '/production/task/plan/': 'view_production_plan',
    '/production/task/execution/': 'view_production_task',
    '/production/equipment/monitor/': 'view_equipment_monitor',
    '/production/material/': 'view_production',
    '/production/material/request/': 'view_production',
    '/production/material/issue/': 'view_production',
    '/production/material/return/': 'view_production',
    '/production/material/scrap/': 'view_production',
    '/production/line/dayplan/': 'view_production',
    '/production/order/change/': 'view_production',
    '/production/completion/report/': 'view_production',
    '/production/completion/red-flush/': 'view_production',
    '/production/product/receipt/': 'view_production',
    '/production/order/confirmation/': 'view_production',
    '/production/resource/consumption/': 'view_production',
    '/supply-chain/': 'view_supply_chain_dashboard',
    '/supply-chain/inventory-analysis/': 'view_supply_chain_inventory_analysis',
    '/supply-chain/forecast/': 'view_supply_chain_forecast',
    '/supply-chain/outsource/': 'view_supply_chain_outsource',
    '/supply-chain/pr-review/': 'view_supply_chain_pr_review',
    '/supply-chain/price-review/': 'view_supply_chain_price_review',
    '/supply-chain/sample/': 'view_supply_chain_sample',
    '/inventory/': 'view_inventory_dashboard',
    '/inventory/warehouse/': 'view_warehouse',
    '/inventory/location/': 'view_warehouse_location',
    '/inventory/category/': 'view_inventory_category',
    '/inventory/item/': 'view_inventory_item',
    '/inventory/inventory/': 'view_inventory',
    '/inventory/transaction/': 'view_stock_transaction',
    '/inventory/stockin/': 'view_stock_in',
    '/inventory/stockout/': 'view_stock_out',
    '/inventory/transfer/': 'view_stock_transfer',
    '/inventory/check/': 'view_stock_check',
    '/inventory/purchase/': 'view_purchase_order',
    '/inventory/sales/': 'view_sales_order',
    '/inventory/alert/': 'view_inventory_alert',
    '/inventory/report/summary/': 'view_inventory_report',
    '/inventory/cost-adjustment/': 'view_inventory_cost_adjustment',
    '/inventory/accounting-profile/': 'view_inventory_accounting_profile',
    '/ai/': 'view_ai_task',
    '/ai/robot/': 'view_ai_robot',
    '/ai/model/': 'view_model_config',
    '/ai/workflow/': 'view_ai_workflow',
    '/ai/task/': 'view_ai_task',
    '/ai/knowledge/': 'view_knowledge_base',
    '/ai/knowledge-base/': 'view_knowledge_base',
    '/ai/config/models/': 'view_model_config',
    '/ai/tasks/': 'view_ai_task',
    '/ai/model-config/': 'view_model_config',
    '/disk/': 'view_disk',
    '/disk/home/': 'view_disk',
    '/disk/file/': 'view_disk',
    '/disk/folder/': 'view_disk',
    '/disk/share/': 'view_share_management',
    '/disk/collection/': 'view_disk',
    '/disk/starred/': 'view_starred_file',
    '/disk/personal/': 'view_personal_file',
    '/disk/recycle/': 'view_recycle',
    '/approval/': 'view_approval_type',
    '/approval/type/': 'view_approval_type',
    '/approval/flow/': 'view_approval_flow',
    '/approval/my/': 'view_approval_request',
    '/approval/apply/': 'view_approval_request',
    '/approval/record/': 'view_approval_record',
    '/approval/pending/': 'view_approval_request',
    '/approval/approval_type/': 'view_approval_type',
    '/approval/approvalflow/': 'view_approval_flow',
    '/user/group/': 'view_role',
    '/user/login/': 'view_user',
    '/user/login-submit/': 'view_user',
    '/user/logout/': 'view_user',
    '/user/admin/': 'view_employee',
    '/user/admin/list/': 'view_employee',
    '/user/employee/': 'view_employee',
    '/user/employee/list/': 'view_employee',
    '/user/employee_care/': 'view_employee_care',
    '/user/employee-care/': 'view_employee_care',
    '/user/reward_punishment/': 'view_reward_punishment',
    '/user/reward-punishment/': 'view_reward_punishment',
    '/user/menu/': 'view_menu',
    '/user/menu/list/': 'view_menu',
    '/user/department_role/': 'view_department_role',
    '/user/employee_transfer/': 'view_employee_transfer',
    '/user/employee_dimission/': 'view_employee_dimission',
    '/user/employee_contract/': 'view_employee_contract',
    '/user/group/list/': 'view_role',
    '/user/group/2/permission/': 'config_role_permission',
    '/user/menu/1095/permissions/': 'view_menu_permission',
    '/user/menu/1237/permissions/': 'view_menu_permission',
    '/user/menu/1238/permissions/': 'view_menu_permission',
    '/position/': 'view_position',
    '/position/list/': 'view_position',
    '/adm/customer/spider_task/': 'view_spider_task',
    '/adm/customer/followup/': 'view_follow_record',
    '/adm/customer/callrecord/': 'view_call_record',
    '/adm/production/baseinfo/': 'view_production_baseinfo',
    '/adm/production/procedure/': 'view_procedure',
    '/adm/production/procedureset/': 'view_procedureset',
    '/adm/production/bom/': 'view_bom',
    '/adm/production/equipment/': 'view_equipment',
    '/adm/production/data/': 'view_datacollection',
    '/adm/production/analysis/': 'view_performance_analysis',
    '/adm/production/sop/': 'view_sop',
    '/adm/production/task/': 'view_production_task',
    '/adm/production/task/plan/': 'view_production_plan',
    '/adm/production/task/execution/': 'view_production_task',
    '/adm/production/technology/': 'view_resource_dispatch',
    '/adm/production/quality/': 'view_quality_check',
    '/adm/production/equipment/monitor/': 'view_equipment_monitor',
    '/adm/finance/statistics/reimbursement/': 'view_reimbursement_record',
    '/adm/finance/statistics/invoice/': 'view_invoice_record',
    '/adm/finance/statistics/receiveinvoice/': 'view_receive_invoice_record',
    '/adm/finance/statistics/paymentreceive/': 'view_payment_receive_record',
    '/adm/finance/statistics/payment/': 'view_payment_record',
    '/adm/project/category/datalist/': 'view_project_category',
    '/adm/task/datalist/': 'view_task',
    '/project/datalist/': 'view_project',
    '/system/admin_office/asset/': 'view_asset',
    '/system/admin_office/notice/': 'view_notice',
    '/system/admin_office/asset/brand/': 'view_asset',
    '/system/admin_office/asset/category/': 'view_asset',
    '/system/admin_office/notice/news/': 'view_company_news',
    '/system/permission/': 'view_permission',
    '/data_screen/': 'view_data_screen',
    '/finance_screen/': 'view_finance_screen',
    '/home/dashboard/finance/': 'view_finance_screen',
    '/home/dashboard/business/': 'view_business_screen',
    '/home/dashboard/production/': 'view_production_screen',
    '/business_screen/': 'view_business_screen',
    '/production_screen/': 'view_production_screen',
    '/personal/workcalendar/': 'view_work_calendar',
    '/personal/daily/': 'view_daily',
    '/personal/worklog/': 'view_worklog',
    '/personal/portrait/': 'view_portrait',
    '/personal/notice/': 'view_notice',
    '/personal/email/': 'view_email',
    '/personal/file/': 'view_diskfile',
    '/message/conversations/page/': 'view_conversation_center',
    '/message/conversations/': 'view_conversation_center',
    '/message/contacts/': 'view_conversation_center',
    '/message/collaboration/': 'view_conversation_center',
    '/message/share/content/': 'view_conversation_center',
    '/message/card/action/': 'view_conversation_center',
    '/message/unread-count/': ('view_message', 'view_conversation_center'),
    '/message/messages/': 'view_message',
    '/message/categories/': 'view_message_center',
    '/message/preferences/': 'view_message_preference',
    '/message/mark-read/': 'mark_message_read',
    '/message/stats/': 'view_message_stats',
    '/message/page/': 'view_message_center',
    '/message/preference/': 'view_message_preference',
    '/message/stats/page/': 'view_message_stats',
    '/finance/': 'view_finance',
    '/customer/order/': 'view_customer_order',
    '/customer/follow/': 'view_follow_record',
    '/customer/call/': 'view_call_record',
    '/customer/field/': 'view_customer_field',
    '/customer/source/': 'view_customer_source',
    '/customer/grade/': 'view_customer_grade',
    '/customer/intent/': 'view_customer_intent',
    '/customer/follow_field/': 'view_follow_field',
    '/customer/order_field/': 'view_order_field',
    '/customer/abandoned/': 'view_abandoned_customer',
    '/customer/public/': 'view_public_customer',
    '/disk/starred/': 'view_starred_file',
    '/disk/personal/': 'view_personal_file',
    '/disk/share/': 'view_shared_file',
    '/disk/recycle/': 'view_recycle',
}

MENU_URL_TO_PERMISSION_MAP_NORMALIZED = {
    key.rstrip('/'): value for key, value in MENU_URL_TO_PERMISSION_MAP.items()
}
MENU_URL_TO_PERMISSION_MAP_NORMALIZED.update({
    '/hrbp/positions': 'view_hrbp_positions',
    '/hrbp/dashboard': 'view_hrbp_dashboard',
    '/hrbp/screening': 'view_hrbp_screening',
    '/hrbp/interviews': 'view_hrbp_interviews',
    '/hrbp/exams': 'view_hrbp_exams',
    '/hrbp/onboarding': 'view_hrbp_onboarding',
    '/hrbp/config': 'view_hrbp_config',
    '/oa/attendance': 'view_attendance',
    '/oa/attendance/manage': 'manage_attendance',
    '/oa/visits': 'view_field_visits',
    '/oa/visits/manage': 'manage_field_visits',
    '/oa/visitors': 'view_visitors',
    '/oa/visitors/desk': 'operate_visitors',
    '/oa/visitors/manage': 'manage_visitors',
    '/payroll/mine': 'view_own_payslip',
    '/payroll': 'view_payroll',
    '/contract/ai/review/list': 'view_contract_ai_review',
    '/approval/my': 'view_approval_request',
    '/approval/pending': 'view_approval_request',
    '/approval/apply': 'add_approval_request',
    '/approval/approval_type': 'view_approval_type',
    '/approval/approvalflow': 'view_approval_flow',
    **{f'/system/admin_office/{path}': permission for path, permission in {
        'asset_repair': 'view_asset_repair', 'vehicle': 'view_vehicle_info',
        'vehicle_maintenance': 'view_vehicle_maintenance', 'vehicle_fee': 'view_vehicle_fee',
        'vehicle_oil': 'view_vehicle_oil', 'meeting_room': 'view_meeting_room',
        'document/create': 'add_document', 'document': 'view_document_view',
        'document_category': 'view_document_category', 'seal': 'view_seal_management',
        'seal_application/create': 'add_seal_application', 'seal_application': 'view_seal_record',
    }.items()},
})


def _normalize_permission(permission_code):
    """标准化权限代码"""
    if not permission_code:
        return None
    if '.' in permission_code:
        return permission_code
    return f'user.{permission_code}'


def get_permission_from_src(src):
    """从菜单src URL推断权限codename"""
    if not src or not src.startswith('/') or src == 'javascript:;':
        return None

    normalized_src = src.rstrip('/') or '/'
    if normalized_src.startswith('/system/backup/policy/'):
        return 'view_backup_policy'
    if normalized_src.startswith('/approval/apply/'):
        return 'add_approval_request'

    if normalized_src.startswith('/finance/advanced/'):
        from apps.user.config.permission_nodes import ADVANCED_FINANCE_MENUS
        feature = ADVANCED_FINANCE_MENUS.get(normalized_src.split('/')[3])
        if feature:
            return f'view_{feature[0]}'

    if normalized_src in MENU_URL_TO_PERMISSION_MAP_NORMALIZED:
        return MENU_URL_TO_PERMISSION_MAP_NORMALIZED[normalized_src]

    parts = normalized_src.strip('/').split('/')

    if len(parts) >= 2:
        app = parts[0]
        module = parts[1]

        url_key = f'/{app}/{module}'
        if url_key in MENU_URL_TO_PERMISSION_MAP_NORMALIZED:
            return MENU_URL_TO_PERMISSION_MAP_NORMALIZED[url_key]

        if module == 'statistics':
            if len(parts) >= 3:
                feature = parts[2]
                return {
                    'reimbursement': 'view_reimbursement_record',
                    'invoice': 'view_invoice_record',
                    'receive_invoice': 'view_receive_invoice_record',
                    'receiveinvoice': 'view_receive_invoice_record',
                    'payment_receive': 'view_payment_receive_record',
                    'paymentreceive': 'view_payment_receive_record',
                    'payment': 'view_payment_record',
                }.get(feature)

        if module == 'admin_office':
            if len(parts) >= 3:
                feature = parts[2]
                if feature in ['asset', 'asset_brand', 'asset_category']:
                    return 'view_asset'
                elif feature in ['notice', 'news']:
                    return 'view_notice' if feature == 'notice' else 'view_company_news'

        if module == 'datalist':
            if len(parts) >= 3:
                feature = parts[2]
                if feature == 'category':
                    return 'view_project_category'
                return f'view_{feature}'

        if app == 'adm':
            if module in ['project', 'task',
                          'customer', 'production', 'finance']:
                if module == 'project' and len(parts) >= 3:
                    sub_module = parts[2]
                    if sub_module == 'category':
                        return 'view_project_category'
                    return f'view_{sub_module}'
                return f'view_{module}'

    if len(parts) >= 1:
        app = parts[0]
        url_key = f'/{app}'
        if url_key in MENU_URL_TO_PERMISSION_MAP_NORMALIZED:
            return MENU_URL_TO_PERMISSION_MAP_NORMALIZED[url_key]

        if len(parts) >= 2:
            module = parts[1]
            return f'view_{module}'
        return f'view_{app}'

    return None


def route_permission_requirement(match):
    if match.view_name == 'contract:basic_data_delete':
        resource = match.kwargs['model_name']
        resource = {'product_category': 'product', 'service_category': 'service'}.get(resource, resource)
        return f'user.delete_{resource}'
    view = match.func
    return (getattr(view, 'permission_required', None)
            or getattr(getattr(view, 'view_class', None), 'permission_required', None))


def menu_permission_requirement(menu):
    src = menu.src or ''
    if not src.startswith('/') or src.startswith('//'):
        return None
    try:
        path = urlsplit(src).path
        match = resolve(path)
    except (Resolver404, ValueError):
        return None
    return route_permission_requirement(match) or get_permission_from_src(path)


def get_menus(request):
    """获取当前用户可访问的菜单列表"""
    if request.GET.get('embedded') == '1':
        return {'menus': []}

    user = request.user

    if not user.is_authenticated:
        return {'menus': []}

    menu_cache_version = cache.get('menu_cache_version', 1)
    cache_key = f'menus_user_{user.id}_v{menu_cache_version}'
    cached_menus = cache.get(cache_key)
    if cached_menus is not None:
        return {'menus': cached_menus}

    all_menus = Menu.objects.filter(
        status=1).select_related(
        'module',
        'pid').order_by('sort')

    available_menus = [menu for menu in all_menus if menu.is_available()]

    if getattr(user, 'is_superuser', False):
        logger.debug(f"用户 {user.username} 是超级管理员，显示所有菜单")
        cache.set(cache_key, available_menus, MENU_CACHE_TIMEOUT)
        return {'menus': available_menus}

    user_permissions = set(user.get_all_permissions())

    logger.debug(f"用户 {user.username} 权限数: {len(user_permissions)}")

    menu_dict = {menu.id: menu for menu in available_menus}

    for menu in available_menus:
        menu.children = []

    menu_tree = {}
    for menu in available_menus:
        if menu.pid_id:
            parent = menu_dict.get(menu.pid_id)
            if parent:
                parent.children.append(menu)
        else:
            menu_tree[menu.id] = menu

    def check_menu_permission(menu):
        """检查用户是否有权限访问菜单"""
        perm_codename = menu_permission_requirement(menu)

        if not perm_codename:
            return None

        permission_codenames = (
            perm_codename
            if isinstance(perm_codename, (list, tuple, set))
            else (perm_codename,)
        )
        for permission_codename in permission_codenames:
            normalized_perm = _normalize_permission(permission_codename)
            if normalized_perm in user_permissions:
                return True
            if permission_codename in user_permissions:
                return True

        return False

    def check_child_permissions(menu):
        """递归检查子菜单权限"""
        if not hasattr(menu, 'children') or not menu.children:
            result = check_menu_permission(menu)
            return result if result is not None else False

        for child in menu.children:
            if check_child_permissions(child):
                return True

        return None

    def filter_menu(menu):
        """递归过滤用户有权访问的菜单"""
        has_access = check_child_permissions(menu)

        if has_access is False:
            return None

        if hasattr(menu, 'children') and menu.children:
            filtered_children = []
            for child in menu.children:
                filtered_child = filter_menu(child)
                if filtered_child:
                    filtered_children.append(filtered_child)

            if not filtered_children:
                return None

            menu.children = filtered_children
            menu.children.sort(
                key=lambda x: x.sort if hasattr(
                    x, 'sort') else 0)

        return menu

    authorized_menus = []
    for menu_id, menu in menu_tree.items():
        filtered_menu = filter_menu(menu)
        if filtered_menu:
            authorized_menus.append(filtered_menu)

    authorized_menus.sort(key=lambda x: x.sort if hasattr(x, 'sort') else 0)

    logger.debug(f"用户 {user.username} 显示 {len(authorized_menus)} 个一级菜单")

    cache.set(cache_key, authorized_menus, MENU_CACHE_TIMEOUT)

    return {'menus': authorized_menus}


# ---------------------------------------------------------------------------
# Version context processor - exposes current system version to all templates
# ---------------------------------------------------------------------------

def embedded_page(request):
    return {'is_embedded': request.GET.get('embedded') == '1'}

def system_version(request):
    from apps.system.version_service import get_current_version, get_current_commit
    from apps.system.update_permissions import can_view_update_center, can_manage_update_center
    identity = cache.get('system_version_identity')
    if identity is None:
        identity = {
            'version': get_current_version(),
            'commit': get_current_commit(),
        }
        cache.set('system_version_identity', identity, 600)

    ver = identity['version']
    commit = identity['commit']
    can_view_update = can_view_update_center(request.user)
    can_manage_update = can_manage_update_center(request.user)

    update_info = {'update_available': False}
    if getattr(request.user, 'is_authenticated', False) and can_view_update:
        # 更新中心仅在用户显式检查更新时访问，不能阻塞任意业务页面渲染。
        update_info = cache.get('system_version_check') or update_info
    return {
        'APP_VERSION': ver,
        'APP_COMMIT': commit,
        'APP_UPDATE_INFO': update_info,
        'APP_UPDATE_ADMIN_VISIBLE': can_view_update,
        'APP_UPDATE_ADMIN_MANAGEABLE': can_manage_update,
    }
