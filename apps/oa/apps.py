from django.apps import AppConfig


class OaConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.oa'
    verbose_name = 'OA办公'

    def ready(self):
        import apps.oa.signals  # noqa: F401 — registers post_save hook for unified approval
