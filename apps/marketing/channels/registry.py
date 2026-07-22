from apps.marketing.channels.base import BaseChannelAdapter


class RegistryError(LookupError):
    pass


class ChannelRegistry:
    def __init__(self):
        self._adapters = {}

    def register(self, adapter_class):
        if not isinstance(adapter_class, type) or not issubclass(
            adapter_class, BaseChannelAdapter
        ):
            raise TypeError("adapter_class must inherit BaseChannelAdapter")
        key = str(adapter_class.adapter_key or "").strip()
        if not key:
            raise RegistryError("adapter_key cannot be empty")
        if key in self._adapters:
            raise RegistryError(f"channel adapter already registered: {key}")
        self._adapters[key] = adapter_class
        return adapter_class

    def get(self, adapter_key):
        key = str(adapter_key or "").strip()
        try:
            return self._adapters[key]
        except KeyError as exc:
            raise RegistryError(f"unknown channel adapter: {key}") from exc

    def build(self, adapter_key, *, credential):
        adapter_class = self.get(adapter_key)
        adapter_class.validate_credential(credential)
        return adapter_class(credential=credential)

    def keys(self):
        return tuple(sorted(self._adapters))


channel_registry = ChannelRegistry()
