from django import forms
from django.core.exceptions import ValidationError

from apps.spider.services.spec_parser import AcquisitionSpecParser


class AcquisitionTargetForm(forms.Form):
    target_description = forms.CharField(
        min_length=2,
        max_length=2000,
        label="目标客户",
        strip=True,
        widget=forms.Textarea(
            attrs={
                "rows": 4,
                "placeholder": (
                    "例如：采集上海近三年有招标记录、员工50人以上的" "自动化设备企业"
                ),
            }
        ),
    )
    target_count = forms.IntegerField(
        min_value=1,
        max_value=1000,
        initial=100,
        label="期望数量",
    )

    def __init__(self, *args, parser=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.parser = parser or AcquisitionSpecParser()
        self.parsed_spec = None

    def clean(self):
        cleaned = super().clean()
        target = cleaned.get("target_description")
        if not target:
            return cleaned
        try:
            self.parsed_spec = self.parser.parse(target)
        except ValidationError as exc:
            self.add_error("target_description", exc)
        return cleaned
