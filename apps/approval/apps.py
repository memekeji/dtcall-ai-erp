from django.apps import AppConfig


class ApprovalConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.approval'

    def ready(self):
        import apps.approval.signals  # noqa: F401 — registers post_save receiver
