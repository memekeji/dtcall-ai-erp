import logging

from django.core.management.base import BaseCommand

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = '扫描 AIModelConfig 中明文存储的 API 密钥并记录警告日志'

    def handle(self, *args, **options):
        from apps.ai.models import AIModelConfig
        plaintext_count = AIModelConfig.objects.filter(
            api_key__isnull=False,
        ).exclude(api_key='').exclude(api_key__startswith='enc_').count()

        if plaintext_count:
            logger.warning(
                f"audit_api_keys: 发现 {plaintext_count} 条 AIModelConfig 记录的 api_key 为明文存储（不以 enc_ 开头），请尽快迁移至加密存储。"
            )
            self.stdout.write(
                self.style.WARNING(
                    f"发现 {plaintext_count} 条明文 API 密钥记录，已记录 warning 日志。"
                )
            )
        else:
            self.stdout.write(self.style.SUCCESS("未发现明文 API 密钥记录。"))
