"""Shared finance visibility for native views and assistant operations."""

from django import forms
from django.db.models import Q

from apps.customer.crm.permissions import authorized_department_ids, customer_scope


def finance_scope(user, queryset):
    if not getattr(user, 'is_authenticated', False):
        return queryset.none()
    if getattr(user, 'is_superuser', False):
        return queryset
    model = queryset.model
    fields = {field.name for field in model._meta.fields}
    departments = authorized_department_ids(user)
    if model._meta.label_lower == 'customer.customer':
        return customer_scope(user, queryset)
    if model._meta.label_lower == 'customer.customerorder':
        return queryset.filter(Q(create_user_id=user.pk) | Q(customer_id__in=customer_scope(user).values('pk')))
    if model._meta.label_lower == 'customer.customercontract':
        return queryset.filter(Q(create_user_id=user.pk) | Q(customer_id__in=customer_scope(user).values('pk')))
    if model._meta.label_lower == 'project.project':
        return queryset.filter(Q(creator=user) | Q(manager=user) | Q(members=user)
                               | Q(department_id__in=departments)
                               | Q(customer_id__in=customer_scope(user).values('pk'))).distinct()
    if model._meta.app_label != 'finance':
        if 'customer' in fields:
            return queryset.filter(customer_id__in=customer_scope(user).values('pk'))
        if 'creator' in fields:
            return queryset.filter(creator=user)
        if 'admin_id' in fields:
            return queryset.filter(Q(admin_id=user.pk) | Q(did__in=departments)) if 'did' in fields else queryset.filter(admin_id=user.pk)
        return queryset
    name = model._meta.model_name
    if name in {'expense', 'invoice'}:
        visibility = Q(admin_id=user.pk) | Q(did__in=departments)
        if name == 'invoice':
            visibility |= Q(customer_id__in=customer_scope(user).values('pk'))
        return queryset.filter(visibility)
    if name == 'invoicerequest':
        return queryset.filter(Q(applicant_id=user.pk) | Q(reviewer_id=user.pk) | Q(department_id__in=departments))
    if name in {'income', 'payment', 'orderfinancerecord', 'accountsreceivable', 'accountspayable'}:
        from apps.finance.models import Expense, Invoice
        from apps.customer.models import CustomerOrder

        visibility = Q(pk__in=[])
        if 'customer_id' in fields:
            visibility |= Q(customer_id__in=customer_scope(user).values('pk'))
        if 'order_id' in fields:
            visibility |= Q(order_id__in=finance_scope(user, CustomerOrder.objects.all()).values('pk'))
        if 'invoice_id' in fields:
            visibility |= Q(invoice_id__in=finance_scope(user, Invoice.objects.all()).values('pk'))
        if 'expense_id' in fields:
            visibility |= Q(expense_id__in=finance_scope(user, Expense.objects.all()).values('pk'))
        if 'purchase_order_id' in fields:
            from apps.inventory.models import PurchaseOrder

            visibility |= Q(purchase_order_id__in=finance_scope(user, PurchaseOrder.objects.all()).values('pk'))
        if 'purchase_contract_id' in fields:
            from apps.contract.models import Purchase

            visibility |= Q(purchase_contract_id__in=finance_scope(user, Purchase.objects.all()).values('pk'))
        if 'project_id' in fields:
            from apps.project.models import Project

            visibility |= Q(project_id__in=finance_scope(user, Project.objects.all()).values('pk'))
        return queryset.filter(visibility)
    if 'department_id' in fields and 'project_id' in fields:
        from apps.project.models import Project

        return queryset.filter(Q(department_id=0, project_id=0) | Q(department_id__in=departments)
                               | Q(project_id__in=finance_scope(user, Project.objects.all()).values('pk')))
    # Organisation-wide accounting masters have no owner/department columns;
    # their native exact model permissions grant organisation-wide access.
    return queryset


def scope_finance_form(user, form):
    for field in form.fields.values():
        if isinstance(field, forms.ModelChoiceField):
            field.queryset = finance_scope(user, field.queryset)
    return form
