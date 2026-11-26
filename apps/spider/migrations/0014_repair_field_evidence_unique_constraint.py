from django.db import migrations


CONSTRAINT_NAME = "spider_evidence_value_uniq"


def ensure_field_evidence_unique_constraint(apps, schema_editor):
    model = apps.get_model("spider", "FieldEvidence")
    with schema_editor.connection.cursor() as cursor:
        constraints = schema_editor.connection.introspection.get_constraints(
            cursor, model._meta.db_table
        )
    if CONSTRAINT_NAME in constraints:
        return

    constraint = next(
        item for item in model._meta.constraints if item.name == CONSTRAINT_NAME
    )
    schema_editor.add_constraint(model, constraint)


class Migration(migrations.Migration):
    dependencies = [("spider", "0013_merge_acquisition_and_intelligence")]

    operations = [
        migrations.RunPython(
            ensure_field_evidence_unique_constraint,
            migrations.RunPython.noop,
        ),
    ]
