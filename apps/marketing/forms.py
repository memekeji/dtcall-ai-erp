from django import forms

from apps.marketing.channels.registry import channel_registry
from apps.marketing.models import MarketingCampaign, MarketingJourneyStep


class ChannelCredentialForm(forms.Form):
    name = forms.CharField(max_length=120)
    channel = forms.ChoiceField(choices=MarketingJourneyStep.Channel.choices)
    provider = forms.CharField(max_length=80)
    payload = forms.JSONField()

    def clean(self):
        cleaned = super().clean()
        provider = cleaned.get("provider")
        channel = cleaned.get("channel")
        if not provider or not channel:
            return cleaned
        try:
            adapter_class = channel_registry.get(provider)
        except LookupError as exc:
            raise forms.ValidationError("渠道服务商未注册。") from exc
        if adapter_class.channel != channel:
            raise forms.ValidationError("渠道类型与服务商适配器不匹配。")
        return cleaned


class MarketingCampaignForm(forms.ModelForm):
    class Meta:
        model = MarketingCampaign
        fields = (
            "name",
            "objective",
            "target_definition",
            "budget_amount",
            "daily_frequency_limit",
            "total_frequency_limit",
            "quiet_hours_start",
            "quiet_hours_end",
            "timezone_name",
            "policy",
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["budget_amount"].required = False
        self.fields["timezone_name"].required = False

    def clean_budget_amount(self):
        return self.cleaned_data.get("budget_amount") or 0

    def clean_timezone_name(self):
        return self.cleaned_data.get("timezone_name") or "Asia/Shanghai"


class JourneyStepForm(forms.ModelForm):
    class Meta:
        model = MarketingJourneyStep
        fields = (
            "key",
            "position",
            "channel",
            "delay_minutes",
            "template_subject",
            "template_body",
            "entry_conditions",
            "exit_conditions",
            "failure_policy",
            "max_attempts",
            "is_active",
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["delay_minutes"].required = False
        self.fields["failure_policy"].required = False

    def clean_delay_minutes(self):
        return self.cleaned_data.get("delay_minutes") or 0

    def clean_entry_conditions(self):
        return self.cleaned_data.get("entry_conditions") or {}

    def clean_exit_conditions(self):
        return self.cleaned_data.get("exit_conditions") or {}

    def clean_failure_policy(self):
        return (
            self.cleaned_data.get("failure_policy")
            or MarketingJourneyStep.FailurePolicy.RETRY
        )
