import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("contenttypes", "0002_remove_content_type_name"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="GenericCustomFieldDefinition",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("key", models.SlugField(max_length=48, verbose_name="字段标识")),
                ("name", models.CharField(max_length=80, verbose_name="字段名称")),
                (
                    "field_type",
                    models.CharField(
                        choices=[
                            ("text", "单行文本"),
                            ("textarea", "多行文本"),
                            ("integer", "整数"),
                            ("number", "小数"),
                            ("date", "日期"),
                            ("datetime", "日期时间"),
                            ("boolean", "是/否"),
                            ("select", "单选"),
                        ],
                        default="text",
                        max_length=16,
                        verbose_name="字段类型",
                    ),
                ),
                (
                    "options",
                    models.JSONField(blank=True, default=list, verbose_name="选项"),
                ),
                (
                    "is_required",
                    models.BooleanField(default=False, verbose_name="必填"),
                ),
                ("is_active", models.BooleanField(default=True, verbose_name="启用")),
                (
                    "is_list_display",
                    models.BooleanField(default=False, verbose_name="列表显示"),
                ),
                (
                    "sort_order",
                    models.PositiveSmallIntegerField(default=0, verbose_name="排序"),
                ),
                (
                    "created_at",
                    models.DateTimeField(auto_now_add=True, verbose_name="创建时间"),
                ),
                (
                    "updated_at",
                    models.DateTimeField(auto_now=True, verbose_name="更新时间"),
                ),
                (
                    "content_type",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="dtcall_custom_field_definitions",
                        to="contenttypes.contenttype",
                        verbose_name="业务模块",
                    ),
                ),
                (
                    "created_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="created_generic_custom_fields",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="创建人",
                    ),
                ),
            ],
            options={
                "db_table": "common_custom_field_definition",
                "ordering": ["sort_order", "id"],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("content_type", "key"),
                        name="common_custom_field_model_key_uniq",
                    )
                ],
            },
        ),
        migrations.CreateModel(
            name="GenericCustomFieldRecord",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "object_id",
                    models.CharField(max_length=100, verbose_name="业务记录ID"),
                ),
                (
                    "values",
                    models.JSONField(blank=True, default=dict, verbose_name="字段值"),
                ),
                (
                    "updated_at",
                    models.DateTimeField(auto_now=True, verbose_name="更新时间"),
                ),
                (
                    "content_type",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="dtcall_custom_field_records",
                        to="contenttypes.contenttype",
                        verbose_name="业务模块",
                    ),
                ),
                (
                    "updated_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="updated_generic_custom_field_records",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="更新人",
                    ),
                ),
            ],
            options={
                "db_table": "common_custom_field_record",
                "indexes": [
                    models.Index(
                        fields=["content_type", "object_id"],
                        name="common_custom_target_idx",
                    )
                ],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("content_type", "object_id"),
                        name="common_custom_field_record_target_uniq",
                    )
                ],
            },
        ),
    ]
