"""Deterministic CRM forecast snapshots and leakage-safe historical scoring."""
from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction

from apps.crm.models import CRMModelVersion, ForecastSnapshot, Opportunity


BASELINE_MODEL_NAME = 'crm_forecast_baseline'
BASELINE_MODEL_VERSION = 'rule-baseline-v1'
MONEY_QUANTUM = Decimal('0.01')


def _money(value):
    return Decimal(str(value or 0)).quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)


def baseline_probability(opportunity, *, as_of_date):
    """Use only fields present on the opportunity at snapshot creation time."""
    probability = Decimal(opportunity.probability)
    if opportunity.expected_close_date and opportunity.expected_close_date < as_of_date:
        probability -= Decimal('10')
    if not opportunity.primary_contact_id:
        probability -= Decimal('5')
    return max(Decimal('0'), min(Decimal('100'), probability)).quantize(Decimal('0.01'))


def create_forecast_snapshots(*, snapshot_date=None, opportunity_queryset=None):
    snapshot_date = snapshot_date or date.today()
    opportunities = Opportunity.active.all() if opportunity_queryset is None else opportunity_queryset
    created = []
    with transaction.atomic():
        for opportunity in opportunities.select_related('stage').order_by('id'):
            probability = baseline_probability(opportunity, as_of_date=snapshot_date)
            snapshot, was_created = ForecastSnapshot.objects.get_or_create(
                snapshot_date=snapshot_date,
                opportunity=opportunity,
                defaults={
                    'owner': opportunity.owner,
                    'department': opportunity.department,
                    'stage': opportunity.stage,
                    'amount': opportunity.amount,
                    'probability': probability,
                    'forecast_category': opportunity.forecast_category,
                    'expected_close_date': opportunity.expected_close_date,
                    'model_version': BASELINE_MODEL_VERSION,
                },
            )
            if was_created:
                created.append(snapshot)
    return created


def backtest_forecast(*, start_date, end_date):
    if start_date > end_date:
        raise ValueError('回测开始日期不能晚于结束日期')
    snapshots = ForecastSnapshot.objects.filter(
        snapshot_date__gte=start_date, snapshot_date__lte=end_date,
        opportunity__closed_at__isnull=False,
        opportunity__closed_at__date__gte=start_date,
        opportunity__closed_at__date__lte=end_date,
    ).select_related('opportunity__stage')
    squared_errors = []
    weighted_predictions = Decimal('0.00')
    actual_amount = Decimal('0.00')
    date_errors = []
    calibration = defaultdict(lambda: {'count': 0, 'wins': 0, 'predicted_probability': Decimal('0.00')})
    for snapshot in snapshots:
        won = snapshot.opportunity.stage.stage_type == 'won'
        target = Decimal('1') if won else Decimal('0')
        prediction = Decimal(snapshot.probability) / Decimal('100')
        squared_errors.append((prediction - target) ** 2)
        weighted_predictions += snapshot.weighted_amount
        if won:
            actual_amount += snapshot.amount
        bucket = f'{int(snapshot.probability // 10) * 10:02d}-{min(int(snapshot.probability // 10) * 10 + 9, 100):02d}'
        calibration[bucket]['count'] += 1
        calibration[bucket]['wins'] += int(won)
        calibration[bucket]['predicted_probability'] += snapshot.probability
        if snapshot.expected_close_date:
            date_errors.append(abs((snapshot.opportunity.closed_at.date() - snapshot.expected_close_date).days))
    sample_size = len(squared_errors)
    report = {
        'sample_size': sample_size,
        'brier_score': (sum(squared_errors, Decimal('0.00')) / sample_size).quantize(Decimal('0.0001')) if sample_size else None,
        'forecast_error': _money(actual_amount - weighted_predictions),
        'mean_absolute_date_error_days': _money(sum(date_errors) / len(date_errors)) if date_errors else None,
        'calibration': [
            {
                'bucket': bucket, 'count': values['count'], 'wins': values['wins'],
                'actual_win_rate': _money(Decimal(values['wins'] * 100) / values['count']),
                'average_predicted_probability': _money(values['predicted_probability'] / values['count']),
            }
            for bucket, values in sorted(calibration.items())
        ],
    }
    stored_metrics = {
        'sample_size': report['sample_size'],
        'brier_score': str(report['brier_score']) if report['brier_score'] is not None else None,
        'forecast_error': str(report['forecast_error']),
        'mean_absolute_date_error_days': (
            str(report['mean_absolute_date_error_days'])
            if report['mean_absolute_date_error_days'] is not None else None
        ),
        'calibration': [
            {
                **row,
                'actual_win_rate': str(row['actual_win_rate']),
                'average_predicted_probability': str(row['average_predicted_probability']),
            }
            for row in report['calibration']
        ],
    }
    model, _ = CRMModelVersion.objects.get_or_create(
        name=BASELINE_MODEL_NAME, version=BASELINE_MODEL_VERSION,
        defaults={
            'model_type': 'rule_baseline', 'status': 'active',
            'feature_schema': {'fields': ['stage_probability', 'expected_close_date', 'primary_contact']},
            'config': {'overdue_penalty': '10', 'missing_contact_penalty': '5'},
            'metrics': stored_metrics,
        },
    )
    report['model'] = {'name': model.name, 'version': model.version, 'model_type': model.model_type}
    return report
