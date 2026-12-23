# -*- coding: utf-8 -*-
"""客户视图包：由原 apps/customer/views.py 按业务域拆分而成。

旧模块级名字在本包命名空间全部保留，任何 ``from apps.customer.views import X``
或 ``apps.customer.views.X`` 的既有引用继续有效。
"""
from ._logging import logger

from ._logging import (
    logger,
)
from .contacts import (
    _contact_from_candidate,
    _has_contact_channel,
)
from .custom_fields import (
    CUSTOMER_FORMULA_TOKEN_PATTERN,
    CUSTOMER_INDUSTRY_KEYWORDS,
    CUSTOMER_LIST_COLUMN_CONFIG_KEY_TEMPLATE,
    CUSTOMER_SAFE_FORMULA_OPERATORS,
    CUSTOMER_SAFE_UNARY_OPERATORS,
    MUNICIPALITIES,
    _FIELD_MANAGEMENT_EMBEDDED_PARAM,
    _build_customer_list_column_options,
    _build_customer_related_rows,
    _calculate_customer_formula_value,
    _calculate_customer_related_value,
    _display_customer_custom_field_value,
    _field_management_url,
    _format_customer_decimal_value,
    _get_customer_bound_child_fields,
    _get_customer_custom_field_post_value,
    _get_customer_field_options,
    _get_customer_formula_tokens,
    _get_customer_list_column_config_key,
    _get_customer_list_column_settings,
    _get_customer_request_field_value_map,
    _get_customer_request_field_values,
    _get_selected_auto_create_targets,
    _is_checked_post_flag,
    _is_embedded_field_management_request,
    _parse_customer_list_field_value,
    _parse_customer_related_field_value,
    _prepare_customer_custom_fields,
    _safe_customer_decimal_eval,
    _serialize_customer_list_field_value,
    _serialize_customer_related_field_value,
    customer_field_delete,
    customer_field_form,
    customer_field_list,
    customer_field_list_data,
    customer_field_management,
    customer_field_page,
    customer_field_toggle,
    save_customer_list_column_settings,
)
from .public_profile import (
    _get_sip_server_url,
    _infer_customer_industry_id,
    _infer_customer_region,
    _is_generated_spider_remark,
    _is_public_url,
    _normalize_public_website_url,
    _public_profile_customer_values,
    _sip_connection_error_message,
    _sip_get,
    _spider_keyword_source_configured,
    collect_public_website_customer,
)
from .share import (
    get_employee_list,
    get_shared_employees,
    set_customer_share,
)
from .exports import (
    _convert_customer_custom_field_value,
    _find_customer_grade_id,
    _find_customer_intent_id,
    _find_customer_source,
    _get_custom_field_options,
    _get_customer_import_field_definitions,
    _get_pandas,
    _normalize_import_header,
    _normalize_import_value,
    _parse_mapping_index,
    _process_import_data,
    download_template,
    import_progress,
    process_import,
    upload_import_file,
)
from .dictionaries import (
    customer_grade_delete,
    customer_grade_form,
    customer_grade_list,
    customer_grade_list_data,
    customer_grade_toggle,
    customer_intent_batch_update_sort,
    customer_intent_delete,
    customer_intent_form,
    customer_intent_list,
    customer_intent_list_data,
    customer_intent_toggle,
    customer_intent_update_sort,
    customer_source_delete,
    customer_source_form,
    customer_source_list,
    customer_source_list_data,
    customer_source_toggle,
)
from .contracts import (
    ContractAddView,
    ContractNumberCheckView,
    ContractNumberGenerateView,
    CustomerContractListView,
)
from .opportunities import (
    OpportunityListDataView,
    OpportunityListView,
)
from .orders import (
    CustomerOrderBatchDeleteView,
    CustomerOrderBatchImportView,
    CustomerOrderCreateView,
    CustomerOrderDeleteView,
    CustomerOrderDetailView,
    CustomerOrderListDataView,
    CustomerOrderListView,
    CustomerOrderPaymentView,
    CustomerOrderUpdateView,
    ORDER_REMINDER_CHANNELS,
    _order_expiry_settings,
    order_field_delete,
    order_field_form,
    order_field_list,
    order_field_list_data,
    order_field_sync,
    order_field_toggle,
)
from .follow_records import (
    FollowRecordCreateView,
    FollowRecordListDataView,
    FollowRecordListView,
    FollowRecordUpdateView,
    follow_field_delete,
    follow_field_form,
    follow_field_list,
    follow_field_list_data,
    follow_field_sync,
    follow_field_toggle,
)
from .call_records import (
    CallRecordListDataView,
    CallRecordListView,
    sip_call,
    update_call_status,
)
from .public_pool import (
    AbandonedCustomerListDataView,
    AbandonedCustomerListView,
    PublicCustomerListDataView,
    PublicCustomerListView,
    auto_move_to_public_pool,
    claim_public_customer,
    clean_abandoned_customers,
    discard_customer,
    permanently_delete_customer,
    restore_customer,
)
from .spider_tasks import (
    SpiderTaskActionView,
    SpiderTaskBatchDeleteView,
    SpiderTaskCreateView,
    SpiderTaskDeleteView,
    SpiderTaskFormContextMixin,
    SpiderTaskListDataView,
    SpiderTaskListView,
    SpiderTaskStartView,
    SpiderTaskStopView,
    SpiderTaskUpdateView,
)
from .robots import (
    AIRobotConfigView,
    AIRobotDataView,
    AIRobotExecuteView,
    AIRobotLogView,
    AIRobotTaskService,
    AIRobotValidateView,
    AIRobotView,
    MarketingRobotConfigView,
    MarketingRobotDataView,
    MarketingRobotExecuteView,
    MarketingRobotLogView,
    MarketingRobotService,
    MarketingRobotValidateView,
)
from .customer_archive import (
    CustomerBatchDeleteView,
    CustomerBatchImportView,
    CustomerCreateView,
    CustomerDeleteView,
    CustomerDetailApiView,
    CustomerDetailView,
    CustomerListDataView,
    CustomerListSimpleView,
    CustomerListView,
    CustomerSelectView,
    CustomerUpdateView,
)

# 保留原模块命名空间中被测试/外部代码引用的导入名
from apps.system.config_service import config_service
from ..models import Customer
