from django.db import transaction

from apps.inventory.models import PurchaseOrderItem
from apps.production.models import MaterialRequest, ProductionPlan
from apps.supply_chain.models import (
    DemandForecastPlan,
    OutsourceIssueOrder,
    OutsourceIssueStatusLog,
    PRReviewRule,
    PRReviewTask,
    PriceReviewOrder,
)
from apps.supply_chain.services.event_service import log_supply_chain_event
from apps.supply_chain.services.sequence_service import generate_business_code


DEFAULT_PR_RULES = (
    ('PR-FILTER-INTERCO-TAIL', '公司间尾数订单', 'intercompany_tail_order', {'intercompany_tail_order': True}, PRReviewRule.ACTION_FILTER, 10),
    ('PR-FILTER-OUTSOURCE-TAIL', '委外尾数订单', 'outsource_tail_order', {'outsource_tail_order': True}, PRReviewRule.ACTION_FILTER, 20),
    ('PR-FILTER-REWORK', '异常工单 / 返工单', 'rework_order', {'rework_order': True}, PRReviewRule.ACTION_FILTER, 30),
    ('PR-URGENT-SHORTAGE', '紧急缺料订单', 'urgent_shortage', {'is_urgent': True, 'lt_shortage': True}, PRReviewRule.ACTION_URGENT, 40),
    ('PR-NPI-TRIAL', 'NPI试产工单', 'npi_trial', {'npi_trial': True}, PRReviewRule.ACTION_URGENT, 50),
    ('PR-APPROVE-STANDARD', '常规需求审批', 'normal', {'is_urgent': False, 'lt_shortage': False, 'tail_order': False, 'intercompany_tail_order': False, 'outsource_tail_order': False, 'rework_order': False, 'npi_trial': False}, PRReviewRule.ACTION_APPROVE, 90),
)

SOURCE_SYNC_TYPES = ('forecast', 'outsource', 'pr', 'price_review')


def source_sync_types(user):
    return {kind for kind in SOURCE_SYNC_TYPES if user.has_perms([
        f"user.{action}_supply_chain_{'pr_review' if kind == 'pr' else kind}"
        for action in ('view', 'add')
    ])}


def eligible_production_plans(user):
    plans = ProductionPlan.objects.filter(status__in=[1, 2, 3], product__isnull=False, quantity__gt=0)
    from apps.production.access import production_plan_scope

    return production_plan_scope(user, queryset=plans)


def plan_snapshot(plan):
    return {
        'plan_code': plan.code, 'plan_quantity': str(plan.quantity),
        'plan_start_date': str(plan.plan_start_date), 'plan_end_date': str(plan.plan_end_date),
        'product_code': plan.product.code, 'bom_code': plan.bom.code if plan.bom_id else '',
    }


def has_usable_plan_bom(plan):
    return bool(plan.bom_id and plan.bom.status and plan.bom.product_id in (None, plan.product_id)
                and plan.bom.items.exists() and not plan.bom.items.filter(quantity__lte=0).exists())


def create_outsource_from_plan(plan, user, *, supplier=None, quantity=None):
    # Callers hold the production-plan row lock so both entry points serialize on the same source.
    existing = OutsourceIssueOrder.objects.filter(production_plan=plan).order_by('pk').first()
    if existing:
        return existing, False
    order, created = _get_or_create_source(
        OutsourceIssueOrder, prefix='OIO', source_type='production_plan', source_id=plan.pk,
        defaults={'source_code': plan.code, 'source_snapshot': plan_snapshot(plan), 'product_id': plan.product_id,
                  'production_plan': plan, 'quantity': quantity if quantity is not None else plan.quantity,
                  'supplier': supplier, 'created_by': user},
    )
    if created:
        OutsourceIssueStatusLog.objects.create(issue_order=order, from_status='', to_status=order.status,
                                              message=f'从生产计划 {plan.code} 创建', operator=user)
    return order, created


def _get_or_create_source(model, *, prefix, source_type, source_id, defaults):
    existing = model.objects.select_for_update().filter(
        source_type=source_type,
        source_id=source_id,
    ).first()
    if existing is not None:
        return existing, False
    return model.objects.create(
        source_type=source_type,
        source_id=source_id,
        code=generate_business_code(prefix),
        **defaults,
    ), True


def ensure_default_pr_rules():
    for code, name, scenario, conditions, action, priority in DEFAULT_PR_RULES:
        PRReviewRule.objects.get_or_create(
            code=code,
            defaults={
                'name': name,
                'scenario': scenario,
                'condition_json': conditions,
                'recommended_action': action,
                'priority': priority,
                'is_active': True,
            },
        )


@transaction.atomic
def sync_supply_chain_sources(*, user, kinds):
    result = {
        'forecast_created': 0,
        'outsource_created': 0,
        'pr_created': 0,
        'price_review_created': 0,
        'skipped': [],
    }
    kinds = set(kinds) & source_sync_types(user)
    if 'pr' in kinds:
        ensure_default_pr_rules()

    plans = eligible_production_plans(user).select_for_update().order_by('pk') if kinds & {'forecast', 'outsource'} else ()
    for plan in plans:
        if 'forecast' in kinds:
            _, created = _get_or_create_source(
                DemandForecastPlan, prefix='DFP', source_type='production_plan', source_id=plan.pk,
                defaults={'name': f'{plan.name}需求预测', 'source_code': plan.code, 'source_snapshot': plan_snapshot(plan),
                          'product_id': plan.product_id, 'period_start': plan.plan_start_date, 'period_end': plan.plan_end_date,
                          'summary': '由生产计划同步，待基于实时业务数据运行预测', 'created_by': user},
            )
            result['forecast_created'] += int(created)
        if 'outsource' in kinds:
            if not has_usable_plan_bom(plan):
                result['skipped'].append(f'生产计划 {plan.code} 未绑定可用BOM，未生成委外发料单')
            else:
                _, created = create_outsource_from_plan(plan, user)
                result['outsource_created'] += int(created)

    if 'pr' in kinds:
        from apps.production.access import production_record_scope

        requests = production_record_scope(
            user, MaterialRequest, MaterialRequest.objects.filter(status=1),
        ).select_for_update().prefetch_related('items').order_by('pk')
    else:
        requests = ()
    for material_request in requests:
        evidence = {
            'request_date': str(material_request.request_date),
            'production_plan': material_request.production_plan.code,
            'total_amount': str(material_request.total_amount),
            'items': [
                {
                    'material_code': item.material_code,
                    'material_name': item.material_name,
                    'request_quantity': str(item.request_quantity),
                    'issued_quantity': str(item.issued_quantity),
                }
                for item in material_request.items.all()
            ],
        }
        _, created = _get_or_create_source(
            PRReviewTask,
            prefix='PRR',
            source_type='material_request',
            source_id=material_request.id,
            defaults={
                'title': f'领料申请审核 - {material_request.code}',
                'source_code': material_request.code,
                'source_snapshot': evidence,
                'evidence': evidence,
                'created_by': user,
            },
        )
        result['pr_created'] += int(created)

    purchase_items = PurchaseOrderItem.objects.filter(
        purchase_order__status__in=[1, 2, 3, 4],
    ).select_for_update().order_by('pk') if 'price_review' in kinds else ()
    for purchase_item in purchase_items:
        purchase_order = purchase_item.purchase_order
        snapshot = {
            'purchase_order_code': purchase_order.code,
            'item_code': purchase_item.item.code,
            'quantity': str(purchase_item.quantity),
            'unit_price': str(purchase_item.unit_price),
            'supplier_code': purchase_order.supplier.code,
            'order_date': str(purchase_order.order_date),
        }
        _, created = _get_or_create_source(
            PriceReviewOrder,
            prefix='PRC',
            source_type='purchase_order_item',
            source_id=purchase_item.id,
            defaults={
                'source_code': f'{purchase_order.code}/{purchase_item.item.code}',
                'source_snapshot': snapshot,
                'purchase_order': purchase_order,
                'inventory_item': purchase_item.item,
                'supplier': purchase_order.supplier,
                'quoted_price': purchase_item.unit_price,
                'created_by': user,
            },
        )
        result['price_review_created'] += int(created)

    log_supply_chain_event(
        event_type='source_sync_completed',
        title='供应链真实来源同步完成',
        object_type='supply_chain_source_sync',
        payload=result,
        operator=user,
    )
    return result
