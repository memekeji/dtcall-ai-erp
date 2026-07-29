from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("spider", "0004_enterpriseprofile_normalized_credit_code"),
    ]

    operations = [
        migrations.CreateModel(
            name="SourceCircuitState",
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
                    "created_at",
                    models.DateTimeField(
                        auto_now_add=True,
                        verbose_name="创建时间",
                    ),
                ),
                (
                    "updated_at",
                    models.DateTimeField(
                        auto_now=True,
                        verbose_name="更新时间",
                    ),
                ),
                (
                    "source_key",
                    models.CharField(
                        max_length=100,
                        unique=True,
                        verbose_name="来源标识",
                    ),
                ),
                (
                    "failures",
                    models.PositiveIntegerField(
                        default=0,
                        verbose_name="连续失败次数",
                    ),
                ),
                (
                    "state",
                    models.CharField(
                        choices=[("closed", "关闭"), ("open", "打开")],
                        default="closed",
                        max_length=20,
                        verbose_name="熔断状态",
                    ),
                ),
                (
                    "open_until",
                    models.DateTimeField(
                        blank=True,
                        null=True,
                        verbose_name="熔断结束时间",
                    ),
                ),
                (
                    "last_error",
                    models.TextField(blank=True, verbose_name="最近错误"),
                ),
            ],
            options={
                "verbose_name": "采集来源熔断状态",
                "verbose_name_plural": "采集来源熔断状态",
            },
        ),
    ]
