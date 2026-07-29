from .channels import SIPChannel, SMTPChannel, SignedHTTPChannel


CHANNEL_TYPES = {
    'email': SMTPChannel,
    'sms': SignedHTTPChannel,
    'wecom': SignedHTTPChannel,
    'webhook': SignedHTTPChannel,
    'calendar': SignedHTTPChannel,
    'sip': SIPChannel,
}


def build_channel(channel_type, config):
    try:
        adapter = CHANNEL_TYPES[channel_type]
    except KeyError as exc:
        raise ValueError(f'未知渠道类型: {channel_type}') from exc
    return adapter(config)


def channel_readiness(configurations):
    return {
        name: build_channel(name, config).readiness()
        for name, config in configurations.items()
        if name in CHANNEL_TYPES
    }
