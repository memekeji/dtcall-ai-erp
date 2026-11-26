import re
from urllib.parse import urlsplit

from django.db import migrations, models
from django.db.migrations.operations.fields import AddField


_COMPANY_PUNCTUATION = re.compile(r"[\s\-—_·•,，.。()（）\[\]【】]+")


def column_exists(schema_editor, table_name, column_name):
    with schema_editor.connection.cursor() as cursor:
        columns = schema_editor.connection.introspection.get_table_description(
            cursor, table_name
        )
    converter = schema_editor.connection.introspection.identifier_converter
    target = converter(column_name)
    return any(converter(column.name) == target for column in columns)


class AddFieldIfMissing(AddField):
    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        model = to_state.apps.get_model(app_label, self.model_name)
        field = model._meta.get_field(self.name)
        if column_exists(schema_editor, model._meta.db_table, field.column):
            return
        super().database_forwards(app_label, schema_editor, from_state, to_state)

    def database_backwards(self, app_label, schema_editor, from_state, to_state):
        model = from_state.apps.get_model(app_label, self.model_name)
        field = model._meta.get_field(self.name)
        if not column_exists(schema_editor, model._meta.db_table, field.column):
            return
        super().database_backwards(app_label, schema_editor, from_state, to_state)


def _normalize_name(value):
    return _COMPANY_PUNCTUATION.sub("", str(value or "")).casefold()


def _normalize_credit_code(value):
    return re.sub(r"[^0-9A-Za-z]", "", str(value or "")).upper()


def _normalize_domain(value):
    rendered = str(value or "").strip()
    if not rendered:
        return ""
    parsed = urlsplit(rendered if "://" in rendered else f"//{rendered}")
    hostname = (parsed.hostname or parsed.path.split("/", 1)[0]).rstrip(".")
    hostname = hostname.casefold()
    return hostname[4:] if hostname.startswith("www.") else hostname


def backfill_stable_identities(apps, schema_editor):
    enterprise_profile = apps.get_model("spider", "EnterpriseProfile")
    last_pk = 0
    while True:
        batch = list(
            enterprise_profile.objects.filter(
                pk__gt=last_pk,
            ).order_by(
                "pk"
            )[:500]
        )
        if not batch:
            break
        for profile in batch:
            profile.normalized_name = _normalize_name(profile.name)
            profile.normalized_credit_code = _normalize_credit_code(
                profile.unified_credit_code
            )
            profile.filing_domain = _normalize_domain(profile.filing_domain)
        enterprise_profile.objects.bulk_update(
            batch,
            ["normalized_name", "normalized_credit_code", "filing_domain"],
        )
        last_pk = batch[-1].pk


class Migration(migrations.Migration):
    dependencies = [
        (
            "spider",
            "0003_remove_fieldevidence_spider_evidence_field_uniq_and_more",
        ),
    ]

    operations = [
        AddFieldIfMissing(
            model_name="enterpriseprofile",
            name="normalized_credit_code",
            field=models.CharField(
                blank=True,
                db_index=True,
                editable=False,
                max_length=32,
                verbose_name="规范化统一社会信用代码",
            ),
        ),
        migrations.RunPython(
            backfill_stable_identities,
            migrations.RunPython.noop,
        ),
    ]
