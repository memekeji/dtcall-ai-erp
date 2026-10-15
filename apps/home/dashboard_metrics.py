from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.core.exceptions import PermissionDenied
from django.db.models import Avg, Count, Q, Sum
from django.utils import timezone

from apps.customer.access import visible_customer_queryset


COMPLETED_ORDER_STATUSES = (
    "confirmed",
    "processing",
    "shipped",
    "delivered",
    "completed",
)


@dataclass(frozen=True)
class DashboardFilters:
    start: datetime
    end: datetime
    department_id: int | None

    @property
    def start_timestamp(self):
        return int(self.start.timestamp())

    @property
    def end_timestamp(self):
        return int(self.end.timestamp())

    @property
    def start_date(self):
        return self.start.date()

    @property
    def end_date(self):
        return (self.end - timedelta(microseconds=1)).date()


def _aware_midnight(value: date):
    rendered = datetime.combine(value, time.min)
    if timezone.is_aware(timezone.now()):
        return timezone.make_aware(rendered, timezone.get_current_timezone())
    return rendered


def _parse_date(value, fallback):
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError):
        return fallback


def visible_department_ids(user):
    if getattr(user, "is_superuser", False):
        return None
    result = set()
    for value in (
        getattr(user, "did", 0),
        getattr(user, "auth_did", 0),
    ):
        if value:
            result.add(int(value))
    for attribute in ("auth_dids", "son_dids"):
        for value in str(getattr(user, attribute, "") or "").split(","):
            if value.strip().isdigit():
                result.add(int(value.strip()))
    return result


def resolve_dashboard_filters(request):
    today = timezone.now().date()
    default_start = (today.replace(day=1) - timedelta(days=330)).replace(day=1)
    start_date = _parse_date(request.GET.get("start_date"), default_start)
    end_date = _parse_date(request.GET.get("end_date"), today)
    if end_date < start_date:
        raise PermissionDenied("结束日期不能早于开始日期")
    if (end_date - start_date).days > 1095:
        raise PermissionDenied("大屏查询区间不能超过三年")

    department_id = request.GET.get("department")
    if department_id in (None, "", "all"):
        department_id = None
    elif str(department_id).isdigit():
        department_id = int(department_id)
    else:
        raise PermissionDenied("部门筛选无效")

    visible_ids = visible_department_ids(request.user)
    if department_id is not None and visible_ids is not None:
        if department_id not in visible_ids:
            raise PermissionDenied("无权查看该部门数据")
    return DashboardFilters(
        start=_aware_midnight(start_date),
        end=_aware_midnight(end_date + timedelta(days=1)),
        department_id=department_id,
    )


def dashboard_filter_context(user, filters):
    from apps.department.models import Department

    departments = Department.objects.filter(status=1).order_by("sort", "id")
    visible_ids = visible_department_ids(user)
    if visible_ids is not None:
        departments = departments.filter(pk__in=visible_ids)
    return {
        "dashboard_filters": filters,
        "dashboard_departments": departments,
        "selected_department": filters.department_id,
    }


def _growth(current, previous):
    current = float(current or 0)
    previous = float(previous or 0)
    if previous == 0:
        return None if current else 0.0
    return round((current - previous) / abs(previous) * 100, 1)


def _previous_filters(filters):
    duration = filters.end - filters.start
    return DashboardFilters(
        start=filters.start - duration,
        end=filters.start,
        department_id=filters.department_id,
    )


def _month_buckets(filters):
    cursor = filters.start.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    result = []
    while cursor < filters.end:
        month_index = cursor.year * 12 + cursor.month
        next_month = cursor.replace(
            year=month_index // 12,
            month=month_index % 12 + 1,
            day=1,
        )
        result.append((cursor, min(next_month, filters.end)))
        cursor = next_month
    return result


def _contract_queryset(user, filters):
    from apps.contract.models import Contract

    queryset = Contract.objects.filter(
        delete_time=0,
        create_time__gte=filters.start,
        create_time__lt=filters.end,
    )
    if filters.department_id is not None:
        queryset = queryset.filter(did=filters.department_id)
    if not getattr(user, "is_superuser", False):
        user_id = user.pk
        queryset = queryset.filter(
            Q(admin_id=user_id)
            | Q(prepared_uid=user_id)
            | Q(sign_uid=user_id)
            | Q(keeper_uid=user_id)
            | Q(did__in=visible_department_ids(user))
        ).distinct()
    return queryset


def _expense_queryset(user, filters):
    from apps.finance.models import Expense

    queryset = Expense.objects.filter(
        create_time__gte=filters.start_timestamp,
        create_time__lt=filters.end_timestamp,
    )
    if filters.department_id is not None:
        queryset = queryset.filter(did=filters.department_id)
    if not getattr(user, "is_superuser", False):
        queryset = queryset.filter(
            Q(admin_id=user.pk) | Q(did__in=visible_department_ids(user))
        )
    return queryset


def _invoice_queryset(user, filters):
    from apps.finance.models import Invoice

    queryset = Invoice.objects.filter(
        create_time__gte=filters.start_timestamp,
        create_time__lt=filters.end_timestamp,
    )
    if filters.department_id is not None:
        queryset = queryset.filter(did=filters.department_id)
    if not getattr(user, "is_superuser", False):
        queryset = queryset.filter(
            Q(admin_id=user.pk) | Q(did__in=visible_department_ids(user))
        )
    return queryset


def _income_total(user, filters):
    from apps.finance.models import Income

    queryset = Income.objects.filter(
        create_time__gte=filters.start_timestamp,
        create_time__lt=filters.end_timestamp,
    )
    if getattr(user, "is_superuser", False) and filters.department_id is None:
        return queryset.aggregate(total=Sum("amount"))["total"] or Decimal("0")
    invoice_ids = _invoice_queryset(user, filters).values_list("pk", flat=True)
    return queryset.filter(invoice_id__in=invoice_ids).aggregate(
        total=Sum("amount")
    )["total"] or Decimal("0")


def build_finance_metrics(user, filters):
    approved_contracts = _contract_queryset(user, filters).filter(check_status=2)
    contract_revenue = approved_contracts.aggregate(total=Sum("cost"))["total"] or 0
    other_revenue = _income_total(user, filters)
    expense = _expense_queryset(user, filters).aggregate(total=Sum("cost"))["total"] or 0
    revenue = float(contract_revenue) + float(other_revenue)
    expense_value = float(expense)

    previous = _previous_filters(filters)
    previous_revenue = float(
        _contract_queryset(user, previous)
        .filter(check_status=2)
        .aggregate(total=Sum("cost"))["total"]
        or 0
    ) + float(_income_total(user, previous))
    previous_expense = float(
        _expense_queryset(user, previous).aggregate(total=Sum("cost"))["total"] or 0
    )

    labels = []
    income_trend = []
    expense_trend = []
    cash_flow_trend = []
    for start, end in _month_buckets(filters):
        bucket = DashboardFilters(start, end, filters.department_id)
        bucket_income = float(
            _contract_queryset(user, bucket)
            .filter(check_status=2)
            .aggregate(total=Sum("cost"))["total"]
            or 0
        ) + float(_income_total(user, bucket))
        bucket_expense = float(
            _expense_queryset(user, bucket).aggregate(total=Sum("cost"))["total"] or 0
        )
        labels.append(start.strftime("%Y-%m"))
        income_trend.append(bucket_income)
        expense_trend.append(bucket_expense)
        cash_flow_trend.append(bucket_income - bucket_expense)

    invoices = _invoice_queryset(user, filters)
    invoice_summary = invoices.aggregate(amount=Sum("amount"), entered=Sum("enter_amount"))
    total_receivable = float(invoice_summary["amount"] or 0)
    received_amount = float(invoice_summary["entered"] or 0)
    pending_amount = max(total_receivable - received_amount, 0)
    overdue_cutoff = int((timezone.now() - timedelta(days=30)).timestamp())
    overdue = invoices.filter(
        enter_status__in=[0, 1], create_time__lt=overdue_cutoff
    ).aggregate(amount=Sum("amount"), entered=Sum("enter_amount"))
    overdue_amount = max(float(overdue["amount"] or 0) - float(overdue["entered"] or 0), 0)
    collection_rate = round(received_amount / total_receivable * 100, 1) if total_receivable else None

    type_names = {1: "普通合同", 2: "商品合同", 3: "服务合同"}
    revenue_rows = approved_contracts.values("types").annotate(total=Sum("cost"))
    revenue_category = {
        "labels": json.dumps([type_names.get(row["types"], "其他") for row in revenue_rows], ensure_ascii=False),
        "data": json.dumps([float(row["total"] or 0) for row in revenue_rows]),
    }
    expense_category = {
        "labels": json.dumps(["报销支出"], ensure_ascii=False),
        "data": json.dumps([expense_value]),
    }
    accounts_receivable = [
        {"customer_name": row.invoice_title or f"客户{row.customer_id}", "amount": max(float(row.amount) - float(row.enter_amount), 0)}
        for row in invoices.filter(enter_status__in=[0, 1]).order_by("-amount")[:5]
    ]
    finance_warnings = []
    if overdue_amount:
        finance_warnings.append({"level": "danger", "title": "逾期账款", "description": f"逾期未回款金额 {overdue_amount:,.2f} 元"})
    if collection_rate is not None and collection_rate < 50:
        finance_warnings.append({"level": "warning", "title": "回款率预警", "description": f"所选区间回款率为 {collection_rate}%"})

    return {
        "revenue": round(revenue, 2),
        "gross_profit": None,
        "expense": round(expense_value, 2),
        "net_profit": None,
        "net_cash_flow": round(revenue - expense_value, 2),
        "revenue_growth": _growth(revenue, previous_revenue),
        "gross_profit_growth": None,
        "expense_growth": _growth(expense_value, previous_expense),
        "net_profit_growth": None,
        "income_expense_trend": {
            "labels": json.dumps(labels, ensure_ascii=False),
            "income": json.dumps(income_trend),
            "expense": json.dumps(expense_trend),
        },
        "profit_trend": {
            "labels": json.dumps(labels, ensure_ascii=False),
            "net_profit": json.dumps(cash_flow_trend),
        },
        "revenue_category": revenue_category,
        "expense_category": expense_category,
        "expense_analysis": expense_category,
        "received_amount": round(received_amount, 2),
        "pending_amount": round(pending_amount, 2),
        "overdue_amount": round(overdue_amount, 2),
        "collection_rate": collection_rate,
        "accounts_receivable": accounts_receivable,
        "finance_warnings": finance_warnings,
        "has_data": bool(revenue or expense_value or total_receivable),
    }


def _customer_queryset(user, filters):
    from apps.customer.models import Customer

    queryset = visible_customer_queryset(user, Customer.objects.filter(delete_time=0))
    queryset = queryset.filter(create_time__gte=filters.start, create_time__lt=filters.end)
    if filters.department_id is not None:
        queryset = queryset.filter(belong_did=filters.department_id)
    return queryset


def _order_queryset(user, filters):
    from apps.customer.models import CustomerOrder

    customers = visible_customer_queryset(user).filter(delete_time=0)
    if filters.department_id is not None:
        customers = customers.filter(belong_did=filters.department_id)
    return CustomerOrder.objects.filter(
        customer__in=customers,
        delete_time=0,
        create_time__gte=filters.start,
        create_time__lt=filters.end,
    )


def build_business_metrics(user, filters):
    customers = _customer_queryset(user, filters)
    orders = _order_queryset(user, filters)
    contracts = _contract_queryset(user, filters).filter(check_status=2)
    previous = _previous_filters(filters)
    previous_customers = _customer_queryset(user, previous).count()
    signed_ids = set(contracts.exclude(customer_id=0).values_list("customer_id", flat=True))
    signed_customers = customers.filter(pk__in=signed_ids).count()
    total_customers = customers.count()
    interested = customers.filter(services_id__in=[2, 3]).count()
    opportunities = customers.filter(intent_status__gte=2).count()
    order_summary = orders.filter(status__in=COMPLETED_ORDER_STATUSES).aggregate(
        total=Sum("amount"), average=Avg("amount"), count=Count("id")
    )
    total_order_amount = float(order_summary["total"] or 0)
    order_count = int(order_summary["count"] or 0)
    aov = float(order_summary["average"] or 0)
    ltv = total_order_amount / len(signed_ids) if signed_ids else None

    distribution = customers.values("province").annotate(count=Count("id")).order_by("-count")[:8]
    industry = customers.values("industry_id").annotate(count=Count("id")).order_by("-count")[:6]
    sales_rows = (
        orders.filter(status__in=COMPLETED_ORDER_STATUSES)
        .values("customer__name")
        .annotate(total_amount=Sum("amount"))
        .order_by("-total_amount")[:5]
    )
    funnel_base = max(total_customers, 1)
    return {
        "new_customers": total_customers,
        "signed_customers": signed_customers,
        "new_customers_growth": _growth(total_customers, previous_customers),
        "signed_customers_growth": None,
        "customer_satisfaction": None,
        "satisfaction_growth": None,
        "market_share": None,
        "market_share_growth": None,
        "distribution_data": {
            "labels": json.dumps([row["province"] or "未知地区" for row in distribution], ensure_ascii=False),
            "data": json.dumps([row["count"] for row in distribution]),
        },
        "funnel_data": {"potential": total_customers, "interested": interested, "opportunity": opportunities, "signed": signed_customers},
        "funnel_rates": {
            "potential": 100 if total_customers else 0,
            "interested": round(interested / funnel_base * 100),
            "opportunity": round(opportunities / funnel_base * 100),
            "signed": round(signed_customers / funnel_base * 100),
        },
        "sales_ranking": [{"name": row["customer__name"] or "未知客户", "amount": float(row["total_amount"] or 0)} for row in sales_rows],
        "industry_data": {
            "labels": json.dumps([str(row["industry_id"] or "未分类") for row in industry], ensure_ascii=False),
            "data": json.dumps([row["count"] for row in industry]),
        },
        "cac": None,
        "ltv": round(ltv, 2) if ltv is not None else None,
        "churn_rate": None,
        "aov": round(aov, 2) if order_count else None,
        "has_data": bool(total_customers or order_count or contracts.exists()),
    }


def build_overview_metrics(user, filters):
    """Build the overview sections from the same date and department scope."""
    from apps.customer.models import CustomerSource
    from apps.project.models import Project

    customers = _customer_queryset(user, filters)
    orders = _order_queryset(user, filters)
    contracts = _contract_queryset(user, filters)
    projects = Project.objects.filter(
        delete_time__isnull=True,
        create_time__gte=filters.start,
        create_time__lt=filters.end,
    )
    if filters.department_id is not None:
        projects = projects.filter(department_id=filters.department_id)
    elif not getattr(user, "is_superuser", False):
        projects = projects.filter(Q(manager=user) | Q(creator=user)).distinct()

    order_summary = orders.filter(status__in=COMPLETED_ORDER_STATUSES).aggregate(
        total=Sum("amount"),
    )
    source_rows = customers.values("customer_source").annotate(count=Count("id"))
    source_ids = [row["customer_source"] for row in source_rows if row["customer_source"]]
    source_names = {
        source.pk: source.title
        for source in CustomerSource.objects.filter(pk__in=source_ids)
    }
    pie_data = [
        {"name": source_names.get(row["customer_source"], "未知来源"), "value": row["count"]}
        for row in source_rows
        if row["customer_source"]
    ]

    months = []
    sales = []
    for start, end in _month_buckets(filters):
        amount = orders.filter(
            status__in=COMPLETED_ORDER_STATUSES,
            create_time__gte=start,
            create_time__lt=end,
        ).aggregate(total=Sum("amount"))["total"] or 0
        months.append(start.strftime("%Y-%m"))
        sales.append(float(amount))

    status_class_map = {
        "confirmed": "bg-blue-100 text-blue-800",
        "processing": "bg-yellow-100 text-yellow-800",
        "shipped": "bg-purple-100 text-purple-800",
        "delivered": "bg-green-100 text-green-800",
        "completed": "bg-green-100 text-green-800",
    }
    recent_transactions = []
    for order in orders.filter(status__in=COMPLETED_ORDER_STATUSES).select_related("customer").order_by("-create_time")[:10]:
        recent_transactions.append({
            "customer_name": order.customer.name if order.customer else "未知客户",
            "customer_avatar": "/static/img/user-avatar.png",
            "amount": f"{float(order.amount):,.0f}",
            "status_class": status_class_map.get(order.status, "bg-gray-100 text-gray-800"),
            "status_text": order.get_status_display(),
            "time": order.create_time.strftime("%Y-%m-%d %H:%M") if order.create_time else "-",
            "detail_url": f"/customer/orders/{order.id}/detail/",
        })

    colors = ["#165DFF", "#0FC6C2", "#FF7D00", "#F53F3F", "#722ED1"]
    project_status = [
        {"name": project.name, "progress": project.progress or 0, "color": colors[index % len(colors)]}
        for index, project in enumerate(projects.filter(status=2).order_by("-progress")[:5])
    ]
    total_sales = float(order_summary["total"] or 0)
    total_customers = customers.count()
    total_contracts = contracts.count()
    total_orders = orders.count()
    total_projects = projects.count()
    system_stats = {
        "total_customers": total_customers,
        "total_contracts": total_contracts,
        "new_customers_month": total_customers,
        "new_contracts_month": total_contracts,
        "total_orders": total_orders,
        "new_orders_month": total_orders,
        "pending_orders": orders.filter(status__in=["pending", "confirmed", "processing"]).count(),
        "month_sales_amount": total_sales,
        "total_contract_amount": float(contracts.aggregate(total=Sum("cost"))["total"] or 0),
        "ongoing_projects": projects.filter(status=2).count(),
    }
    return {
        "total_sales": total_sales,
        "sales_trend": {
            "labels": json.dumps(months, ensure_ascii=False),
            "data": json.dumps(sales),
            "target": json.dumps([None] * len(months)),
        },
        "customer_source": {
            "labels": json.dumps([item["name"] for item in pie_data], ensure_ascii=False),
            "data": json.dumps([item["value"] for item in pie_data]),
        },
        "project_status": project_status,
        "total_projects": total_projects,
        "recent_transactions": recent_transactions,
        "system_stats": system_stats,
        "has_data": bool(total_customers or total_contracts or total_orders or total_projects),
    }


def _production_querysets(user, filters):
    from apps.production.models import Equipment, ProductionPlan, ProductionTask

    plans = ProductionPlan.objects.filter(
        plan_start_date__gte=filters.start_date,
        plan_start_date__lte=filters.end_date,
    )
    equipment = Equipment.objects.all()
    if filters.department_id is not None:
        plans = plans.filter(department_id=filters.department_id)
        equipment = equipment.filter(department_id=filters.department_id)
    elif not getattr(user, "is_superuser", False):
        department_ids = visible_department_ids(user)
        plans = plans.filter(Q(department_id__in=department_ids) | Q(manager=user) | Q(creator=user)).distinct()
        equipment = equipment.filter(Q(department_id__in=department_ids) | Q(responsible_person=user) | Q(creator=user)).distinct()
    tasks = ProductionTask.objects.filter(plan__in=plans)
    return plans, tasks, equipment


def build_production_metrics(user, filters):
    plans, tasks, equipment = _production_querysets(user, filters)
    totals = tasks.aggregate(
        planned=Sum("quantity"),
        completed=Sum("completed_quantity"),
        qualified=Sum("qualified_quantity"),
        defective=Sum("defective_quantity"),
    )
    planned = float(totals["planned"] or 0)
    completed_quantity = float(totals["completed"] or 0)
    qualified = float(totals["qualified"] or 0)
    defective = float(totals["defective"] or 0)
    total_equipment = equipment.count()
    active_equipment = equipment.filter(status=1, productiontask__in=tasks.filter(status=2)).distinct().count()
    status_rows = equipment.values("status").annotate(count=Count("id"))
    labels = {1: "正常", 2: "维修中", 3: "停用", 4: "报废"}
    production_lines = []
    for item in equipment.order_by("pk")[:10]:
        item_tasks = tasks.filter(equipment=item, status=2)
        item_totals = item_tasks.aggregate(planned=Sum("quantity"), produced=Sum("completed_quantity"), qualified=Sum("qualified_quantity"))
        item_planned = float(item_totals["planned"] or 0)
        item_produced = float(item_totals["produced"] or 0)
        item_qualified = float(item_totals["qualified"] or 0)
        production_lines.append({
            "name": item.name,
            "status": "running" if item.status == 1 and item_tasks.exists() else ("maintenance" if item.status == 2 else "stopped"),
            "planned": item_planned,
            "produced": item_produced,
            "efficiency": round(item_produced / item_planned * 100, 1) if item_planned else 0,
            "quality_rate": round(item_qualified / item_produced * 100, 1) if item_produced else None,
            "estimated_recovery": item.next_maintenance.isoformat() if item.next_maintenance else None,
        })
    production_plans = []
    for plan in plans.prefetch_related("tasks").order_by("-create_time")[:5]:
        plan_tasks = list(plan.tasks.all())
        total = sum(float(task.quantity or 0) for task in plan_tasks)
        produced = sum(float(task.completed_quantity or 0) for task in plan_tasks)
        production_plans.append({"product_name": plan.name, "total": total, "completed": produced, "progress": round(produced / total * 100, 1) if total else 0})
    warnings = []
    for item in equipment.filter(status__in=[2, 3, 4])[:5]:
        warnings.append({"level": "danger" if item.status in [3, 4] else "warning", "title": item.get_status_display(), "description": f"{item.name} 当前{item.get_status_display()}"})
    delayed = tasks.filter(status=2, plan_end_time__lt=timezone.now())[:5]
    for task in delayed:
        warnings.append({"level": "warning", "title": "交期预警", "description": f"任务 {task.name} 已超过计划结束时间"})
    return {
        "monthly_plans": plans.count(),
        "completed_tasks": tasks.filter(status=3).count(),
        "equipment_utilization": round(active_equipment / total_equipment * 100, 1) if total_equipment else None,
        "production_efficiency": round(completed_quantity / planned * 100, 1) if planned else None,
        "monthly_plans_growth": None,
        "completed_tasks_growth": None,
        "equipment_utilization_growth": None,
        "production_efficiency_growth": None,
        "equipment_data": {
            "labels": json.dumps([labels.get(row["status"], "未知") for row in status_rows], ensure_ascii=False),
            "data": json.dumps([row["count"] for row in status_rows]),
        },
        "production_lines": production_lines,
        "production_plans": production_plans,
        "pass_rate": round(qualified / completed_quantity * 100, 1) if completed_quantity else None,
        "rework_rate": None,
        "scrap_rate": round(defective / completed_quantity * 100, 1) if completed_quantity else None,
        "customer_complaints": None,
        "production_warnings": warnings,
        "has_data": bool(plans.exists() or tasks.exists() or equipment.exists()),
    }


__all__ = (
    "DashboardFilters",
    "build_business_metrics",
    "build_finance_metrics",
    "build_overview_metrics",
    "build_production_metrics",
    "dashboard_filter_context",
    "resolve_dashboard_filters",
    "visible_department_ids",
)
