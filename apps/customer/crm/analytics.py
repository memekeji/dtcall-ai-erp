"""Explainable, query-bounded CRM analytics facts."""
from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Count, Sum

from apps.crm.models import Lead, Opportunity, OpportunityStageHistory


MONEY_QUANTUM = Decimal('0.01')


def _money(value):
    return Decimal(str(value or 0)).quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)


def sales_funnel(*, lead_queryset=None, opportunity_queryset=None):
    leads = Lead.active.all() if lead_queryset is None else lead_queryset
    opportunities = Opportunity.active.all() if opportunity_queryset is None else opportunity_queryset
    lead_total = leads.count()
    converted = leads.filter(status=Lead.Status.CONVERTED).count()
    won = opportunities.filter(stage__stage_type='won').count()
    lost = opportunities.filter(stage__stage_type='lost').count()
    return {
        'leads': {
            'total': lead_total,
            'converted': converted,
            'conversion_rate': _money(Decimal(converted * 100) / lead_total) if lead_total else Decimal('0.00'),
        },
        'opportunities': {
            'total': opportunities.count(),
            'won': won,
            'lost': lost,
            'win_rate': _money(Decimal(won * 100) / (won + lost)) if won + lost else Decimal('0.00'),
        },
    }


def pipeline_summary(*, opportunity_queryset=None):
    opportunities = Opportunity.active.all() if opportunity_queryset is None else opportunity_queryset
    open_opportunities = opportunities.filter(stage__stage_type='open')
    open_amount = _money(open_opportunities.aggregate(value=Sum('amount'))['value'])
    weighted_amount = sum(
        (opportunity.amount * opportunity.probability / Decimal('100') for opportunity in open_opportunities.only('amount', 'probability')),
        Decimal('0.00'),
    )
    categories = {
        item['forecast_category']: _money(item['amount'])
        for item in opportunities.values('forecast_category').annotate(amount=Sum('amount'))
    }
    return {
        'open_amount': open_amount,
        'weighted_amount': _money(weighted_amount),
        'forecast_categories': categories,
    }


def stage_duration_report(*, history_queryset=None):
    history = OpportunityStageHistory.objects.all() if history_queryset is None else history_queryset
    rows = history.values('to_stage_id', 'to_stage__name').annotate(
        transitions=Count('id'), total_seconds=Sum('duration_seconds')
    ).order_by('to_stage_id')
    return [
        {
            'stage_id': row['to_stage_id'],
            'stage_name': row['to_stage__name'],
            'transitions': row['transitions'],
            'total_seconds': row['total_seconds'] or 0,
            'average_seconds': int((row['total_seconds'] or 0) / row['transitions']) if row['transitions'] else 0,
        }
        for row in rows
    ]
