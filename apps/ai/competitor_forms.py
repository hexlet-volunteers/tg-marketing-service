from django import forms


class CompetitorAddForm(forms.Form):
    channel_id = forms.IntegerField(min_value=1, max_value=2**63 - 1)
    competitor_id = forms.IntegerField(min_value=1, max_value=2**63 - 1)
