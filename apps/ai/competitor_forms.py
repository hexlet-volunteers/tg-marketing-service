from typing import Any

from django import forms

from apps.parser.utils import normalize_channel_username


class CompetitorChannelForm(forms.Form):
    channel_id = forms.IntegerField(min_value=1, max_value=2**63 - 1)


class CompetitorAddForm(CompetitorChannelForm):
    competitor_id = forms.IntegerField(
        min_value=1, max_value=2**63 - 1, required=False
    )
    channel_identifier = forms.CharField(max_length=255, required=False)

    def clean_channel_identifier(self) -> str:
        value = self.cleaned_data["channel_identifier"]
        if not value:
            return ""
        try:
            username = normalize_channel_username(value)
        except ValueError:
            username = ""
        if not username:
            raise forms.ValidationError("Некорректный адрес Telegram-канала")
        return username

    def clean(self) -> dict[str, Any]:
        data = super().clean() or {}
        if not self.errors and bool(data.get("competitor_id")) == bool(
            data.get("channel_identifier")
        ):
            raise forms.ValidationError(
                "Укажите либо competitor_id, либо channel_identifier"
            )
        return data


class CompetitorRemoveForm(CompetitorChannelForm):
    competitor_id = forms.IntegerField(min_value=1, max_value=2**63 - 1)
