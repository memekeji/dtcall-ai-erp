"""
双轨收敛：CustomerInvoice 新增 finance_invoice 可空外键，
并以确定性规则（发票号码相等 AND 金额相等）回填已存在的关联关系。
"""
import logging

from django.db import migrations, models
import django.db.models.deletion

logger = logging.getLogger(__name__)


def backfill_finance_invoice(apps, schema_editor):
    CustomerInvoice = apps.get_model('customer', 'CustomerInvoice')
    Invoice = apps.get_model('finance', 'Invoice')

    matched = 0
    skipped = 0

    for ci in CustomerInvoice.objects.filter(
        finance_invoice__isnull=True,
        invoice_number__gt='',
    ).iterator():
        # 确定性匹配：发票号码相等 AND 金额相等，且仅有唯一候选
        candidates = Invoice.objects.filter(
            code=ci.invoice_number,
            amount=ci.amount,
        )
        count = candidates.count()
        if count == 1:
            ci.finance_invoice_id = candidates.values_list('pk', flat=True).get()
            ci.save(update_fields=['finance_invoice_id'])
            matched += 1
        else:
            skipped += 1

    logger.info(
        '发票双轨回填完成: matched=%d skipped=%d', matched, skipped,
    )


class Migration(migrations.Migration):
    dependencies = [
        ('customer', '0014_repair_legacy_contact_channel'),
        ('finance', '0015_invoice_id_indexes'),
    ]

    operations = [
        migrations.AddField(
            model_name='customerinvoice',
            name='finance_invoice',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='crm_invoices',
                to='finance.invoice',
                verbose_name='财务发票关联',
            ),
        ),
        migrations.RunPython(backfill_finance_invoice, migrations.RunPython.noop),
    ]
