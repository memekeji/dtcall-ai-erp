from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils import timezone

from apps.crm.models import (
    CRMEvent,
    CRMAuditLog,
    CustomerMergeRecord,
    CustomerTeamMember,
    Lead,
    Opportunity,
    Quote,
    RenewalPlan,
    SalesActivity,
    SalesTask,
)
from apps.customer.models import (
    Contact,
    Customer,
    CustomerContract,
    CustomerCustomFieldValue,
    CustomerInvoice,
    CustomerOrder,
    FollowRecord,
)


MERGEABLE_FIELDS = frozenset({
    'customer_source_id', 'grade_id', 'industry_id', 'services_id',
    'province', 'city', 'district', 'town', 'address', 'principal_id',
    'content', 'market', 'remark', 'tax_bank', 'tax_banksn', 'tax_num',
    'tax_mobile', 'tax_address', 'ai_score', 'ai_intent_tags',
    'ai_next_followup_suggestion',
})


def _apply_field_decisions(primary, merged, field_decisions):
    invalid_fields = set(field_decisions) - MERGEABLE_FIELDS
    if invalid_fields:
        raise ValidationError(
            f'不支持合并字段: {", ".join(sorted(invalid_fields))}'
        )
    updated_fields = []
    for field_name, choice in field_decisions.items():
        if choice not in ('primary', 'merged'):
            raise ValidationError(f'字段 {field_name} 的决策必须是 primary 或 merged')
        if choice == 'merged':
            setattr(primary, field_name, getattr(merged, field_name))
            updated_fields.append(field_name[:-3] if field_name.endswith('_id') else field_name)
    if updated_fields:
        primary.save(update_fields=sorted(set(updated_fields + ['update_time'])))


def _merge_custom_fields(primary, merged):
    moved = 0
    for value in CustomerCustomFieldValue.objects.filter(customer=merged).order_by('id'):
        if CustomerCustomFieldValue.objects.filter(
            customer=primary, field_id=value.field_id
        ).exists():
            continue
        value.customer = primary
        value.save(update_fields=['customer'])
        moved += 1
    return moved


def _merge_team_members(primary, merged):
    moved = 0
    for member in CustomerTeamMember.active.filter(customer=merged).order_by('id'):
        existing = CustomerTeamMember.active.filter(
            customer=primary, user_id=member.user_id
        ).first()
        if existing:
            changes = []
            if member.can_edit and not existing.can_edit:
                existing.can_edit = True
                changes.append('can_edit')
            if existing.role == 'observer' and member.role != 'observer':
                existing.role = member.role
                changes.append('role')
            if changes:
                existing.save(update_fields=changes + ['updated_at'])
            member.soft_delete()
        else:
            member.customer = primary
            member.save(update_fields=['customer', 'updated_at'])
        moved += 1
    return moved


def merge_customers(*, primary_customer, merged_customer, actor=None, field_decisions=None):
    """Merge one duplicate customer into a retained customer without deleting history."""
    if primary_customer.pk == merged_customer.pk:
        raise ValidationError('主客户与被合并客户不能相同')
    field_decisions = dict(field_decisions or {})

    existing = CustomerMergeRecord.objects.filter(merged_customer=merged_customer).first()
    if existing:
        if existing.primary_customer_id != primary_customer.pk:
            raise ValidationError('该客户已合并到其他主客户')
        return existing

    with transaction.atomic():
        locked = {
            customer.id: customer
            for customer in Customer.objects.select_for_update().filter(
                pk__in=sorted((primary_customer.pk, merged_customer.pk))
            ).order_by('pk')
        }
        primary = locked.get(primary_customer.pk)
        merged = locked.get(merged_customer.pk)
        if not primary or primary.delete_time:
            raise ValidationError('主客户不存在或已删除')
        if not merged:
            raise ValidationError('被合并客户不存在')

        existing = CustomerMergeRecord.objects.filter(merged_customer=merged).first()
        if existing:
            if existing.primary_customer_id != primary.pk:
                raise ValidationError('该客户已合并到其他主客户')
            return existing

        _apply_field_decisions(primary, merged, field_decisions)
        counts = {}

        has_primary_contact = Contact.objects.filter(
            customer=primary, is_primary=True
        ).exists()
        duplicate_contacts = Contact.objects.filter(customer=merged)
        if has_primary_contact:
            duplicate_contacts.filter(is_primary=True).update(is_primary=False)
        counts['contacts'] = duplicate_contacts.update(customer=primary)
        counts['custom_fields'] = _merge_custom_fields(primary, merged)
        counts['follow_records'] = FollowRecord.objects.filter(
            customer=merged
        ).update(customer=primary)
        counts['orders'] = CustomerOrder.objects.filter(
            customer=merged
        ).update(customer=primary)
        counts['contracts'] = CustomerContract.objects.filter(
            customer=merged
        ).update(customer=primary)
        counts['invoices'] = CustomerInvoice.objects.filter(
            customer=merged
        ).update(customer=primary)
        counts['team_members'] = _merge_team_members(primary, merged)

        opportunities = list(Opportunity.active.filter(customer=merged).order_by('id'))
        for opportunity in opportunities:
            Opportunity.objects.optimistic_update(
                opportunity.pk, opportunity.version, customer_id=primary.pk
            )
        counts['opportunities'] = len(opportunities)

        # Lead conversion identity is historical, but the active customer pointer follows the merge.
        lead_queryset = Lead.objects.filter(converted_customer=merged)
        counts['converted_leads'] = models.QuerySet.update(
            lead_queryset, converted_customer=primary
        )
        from apps.oa.models import FieldVisit

        FieldVisit.objects.filter(customer=merged).update(customer=primary)
        counts['activities'] = SalesActivity.objects.filter(
            customer=merged
        ).update(customer=primary)
        counts['tasks'] = SalesTask.objects.filter(
            customer=merged
        ).update(customer=primary)
        counts['quotes'] = Quote.objects.filter(
            customer=merged
        ).update(customer=primary)
        counts['renewal_plans'] = RenewalPlan.objects.filter(
            customer=merged
        ).update(customer=primary)

        merged.delete_time = max(1, int(timezone.now().timestamp()))
        merged.save(update_fields=['delete_time', 'update_time'])
        record = CustomerMergeRecord.objects.create(
            primary_customer=primary,
            merged_customer=merged,
            field_decisions=field_decisions,
            relation_counts=counts,
            merged_by=actor,
        )
        CRMEvent.objects.create(
            event_type='customer.merged',
            aggregate_type='crm.customer_merge_record',
            aggregate_id=str(record.id),
            idempotency_key=f'customer.merged:{merged.id}',
            payload={
                'merge_record_id': record.id,
                'primary_customer_id': primary.id,
                'merged_customer_id': merged.id,
                'relation_counts': counts,
            },
        )
        CRMAuditLog.objects.create(
            actor=actor,
            object_type='crm.customer_merge_record',
            object_id=str(record.id),
            action='customer_merged',
            before_data={'merged_customer_id': merged.id},
            after_data={
                'primary_customer_id': primary.id,
                'field_decisions': field_decisions,
                'relation_counts': counts,
            },
            source='crm.customer_merge',
        )
    return record
