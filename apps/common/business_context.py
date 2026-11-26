"""可信业务关联上下文。

历史模块存在两套合同模型。该服务以显式来源类型返回快照，避免把不同
模型中的同名 ID 当成同一条业务记录。
"""
from decimal import Decimal

from django.core.exceptions import ObjectDoesNotExist

from apps.contract.models import Contract
from apps.customer.crm.permissions import customer_scope
from apps.customer.models import Customer, CustomerContract, CustomerOrder
from apps.project.models import Project


class BusinessContextError(ValueError):
    """来源对象无效、已删除或当前用户无权访问。"""


def _decimal_text(value) -> str:
    return format(Decimal(value or 0), '.2f')


def _date_text(value) -> str:
    return value.strftime('%Y-%m-%d') if value else ''


def _customer_data(customer: Customer) -> dict:
    contact = customer.contacts.order_by('-is_primary', 'id').first()
    return {
        'id': customer.id,
        'name': customer.name or '',
        'contact_name': contact.contact_person if contact else '',
        'contact_mobile': contact.phone if contact else (customer.tax_mobile or ''),
        'address': customer.address or '',
        'tax_number': customer.tax_num or '',
        'invoice_title': customer.name or '',
    }


def _customer_contract_data(contract: CustomerContract) -> dict:
    return {
        'model': 'customer_contract',
        'id': contract.id,
        'code': contract.contract_number or '',
        'name': contract.name or '',
        'amount': _decimal_text(contract.amount),
        'sign_date': _date_text(contract.sign_date),
        'end_date': _date_text(contract.end_date),
    }


def _sales_contract_data(contract: Contract) -> dict:
    return {
        'model': 'sales_contract',
        'id': contract.id,
        'code': contract.code or '',
        'name': contract.name or '',
        'amount': _decimal_text(contract.cost),
        'sign_date': _date_text_from_timestamp(contract.sign_time),
        'start_date': _date_text_from_timestamp(contract.start_time),
        'end_date': _date_text_from_timestamp(contract.end_time),
        'contact_name': contract.contact_name or '',
        'contact_mobile': contract.contact_mobile or '',
        'address': contract.contact_address or '',
    }


def _date_text_from_timestamp(value) -> str:
    if not value:
        return ''
    from datetime import datetime

    return datetime.fromtimestamp(int(value)).strftime('%Y-%m-%d')


def _order_data(order: CustomerOrder) -> dict:
    return {
        'id': order.id,
        'code': order.order_number or '',
        'name': order.product_name or '',
        'amount': _decimal_text(order.amount),
        'order_date': _date_text(order.order_date),
        'contract_id': order.contract_id or 0,
    }


def _project_data(project: Project) -> dict:
    return {
        'id': project.id,
        'code': project.code or '',
        'name': project.name or '',
        'budget': _decimal_text(project.budget),
        'customer_id': project.customer_id or 0,
        'contract_id': project.contract_id or 0,
        'start_date': _date_text(project.start_date),
        'end_date': _date_text(project.end_date),
    }


def _get_visible_customer(user, customer_id: int) -> Customer:
    customer = customer_scope(user).filter(id=customer_id).first()
    if not customer:
        raise BusinessContextError('关联客户不存在或无权访问')
    return customer


def _related_documents(customer: Customer) -> dict:
    customer_contracts = CustomerContract.objects.filter(
        customer_id=customer.id,
        delete_time=0,
    ).order_by('-sign_date', '-id')[:100]
    sales_contracts = Contract.objects.filter(
        customer_id=customer.id,
        delete_time=0,
    ).order_by('-create_time')[:100]
    orders = CustomerOrder.objects.filter(
        customer_id=customer.id,
        delete_time=0,
    ).select_related('contract').order_by('-order_date', '-id')[:100]
    projects = Project.objects.filter(
        customer_id=customer.id,
        delete_time__isnull=True,
    ).select_related('contract').order_by('-create_time')[:100]
    return {
        'customer_contracts': [_customer_contract_data(item) for item in customer_contracts],
        'sales_contracts': [_sales_contract_data(item) for item in sales_contracts],
        'orders': [_order_data(item) for item in orders],
        'projects': [_project_data(item) for item in projects],
    }


def _build_context(source_type: str, source: dict, customer: Customer, **extra) -> dict:
    context = {
        'source': {'type': source_type, **source},
        'customer': _customer_data(customer),
        'contract': None,
        'order': None,
        'project': None,
        'related': _related_documents(customer),
    }
    context.update(extra)
    return context


def get_business_context(user, source_type: str, source_id: int) -> dict:
    """获取一个用户可访问来源对象的关联快照。"""
    source_type = str(source_type or '').strip().lower()
    try:
        source_id = int(source_id)
    except (TypeError, ValueError) as exc:
        raise BusinessContextError('来源对象无效') from exc
    if source_id <= 0:
        raise BusinessContextError('来源对象无效')

    if source_type == 'customer':
        customer = _get_visible_customer(user, source_id)
        return _build_context('customer', {'id': customer.id, 'name': customer.name}, customer)

    if source_type == 'customer_contract':
        contract = CustomerContract.objects.select_related('customer').filter(
            id=source_id,
            delete_time=0,
        ).first()
        if not contract:
            raise BusinessContextError('客户合同不存在')
        customer = _get_visible_customer(user, contract.customer_id)
        return _build_context(
            'customer_contract',
            {'id': contract.id, 'name': contract.name},
            customer,
            contract=_customer_contract_data(contract),
        )

    if source_type == 'sales_contract':
        contract = Contract.objects.filter(id=source_id, delete_time=0).first()
        if not contract:
            raise BusinessContextError('销售合同不存在')
        customer = _get_visible_customer(user, contract.customer_id)
        return _build_context(
            'sales_contract',
            {'id': contract.id, 'name': contract.name},
            customer,
            contract=_sales_contract_data(contract),
        )

    if source_type == 'customer_order':
        order = CustomerOrder.objects.select_related('customer', 'contract').filter(
            id=source_id,
            delete_time=0,
        ).first()
        if not order:
            raise BusinessContextError('客户订单不存在')
        customer = _get_visible_customer(user, order.customer_id)
        return _build_context(
            'customer_order',
            {'id': order.id, 'name': order.order_number},
            customer,
            contract=_customer_contract_data(order.contract) if order.contract_id else None,
            order=_order_data(order),
        )

    if source_type == 'project':
        project = Project.objects.select_related('customer', 'contract').filter(
            id=source_id,
            delete_time__isnull=True,
        ).first()
        if not project or not project.customer_id:
            raise BusinessContextError('项目不存在或未关联客户')
        customer = _get_visible_customer(user, project.customer_id)
        return _build_context(
            'project',
            {'id': project.id, 'name': project.name},
            customer,
            contract=_customer_contract_data(project.contract) if project.contract_id else None,
            project=_project_data(project),
        )

    raise BusinessContextError('不支持的来源类型')

