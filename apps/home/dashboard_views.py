from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.utils import timezone

from apps.home.dashboard_metrics import (
    build_business_metrics,
    build_finance_metrics,
    build_production_metrics,
    dashboard_filter_context,
    resolve_dashboard_filters,
)


def _render_dashboard(request, template_name, metric_builder):
    filters = resolve_dashboard_filters(request)
    context = metric_builder(request.user, filters)
    context.update(dashboard_filter_context(request.user, filters))
    context.update(
        embedded=request.GET.get("embedded") == "1",
        dashboard_screen=request.GET.get("screen", "overview"),
        last_updated=timezone.now(),
    )
    return render(request, template_name, context)


@login_required
def finance_dashboard(request):
    return _render_dashboard(
        request,
        "home/finance_dashboard.html",
        build_finance_metrics,
    )


@login_required
def business_dashboard(request):
    return _render_dashboard(
        request,
        "home/business_dashboard.html",
        build_business_metrics,
    )


@login_required
def production_dashboard(request):
    return _render_dashboard(
        request,
        "home/production_dashboard.html",
        build_production_metrics,
    )
