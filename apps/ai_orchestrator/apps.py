from django.apps import AppConfig


class AiOrchestratorConfig(AppConfig):
    """旧部署兼容入口：停用演示营销信号，真实营销仅由已配置活动触发。"""
    name = 'apps.ai_orchestrator'

    def ready(self):
        # Overlay updates preserve old modules; never import their signal handlers.
        pass
