from apps.marketing.channels.http_provider import ConfigurableHTTPChannel
from apps.marketing.channels.registry import channel_registry
from apps.marketing.models import MarketingJourneyStep


@channel_registry.register
class WeComChannel(ConfigurableHTTPChannel):
    adapter_key = "wecom"
    channel = MarketingJourneyStep.Channel.WECOM
