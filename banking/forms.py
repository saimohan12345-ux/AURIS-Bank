"""Banking forms.  All amounts and beneficiaries are re-validated server-side."""

import uuid

from django import forms

from .models import Beneficiary


def _style(form):
    for name, field in form.fields.items():
        widget = field.widget
        css = 'form-check-input' if widget.__class__.__name__ == 'CheckboxInput' else 'form-control'
        existing = widget.attrs.get('class', '')
        widget.attrs['class'] = f'{existing} {css}'.strip()
    return form


class ManualTransferForm(forms.Form):
    beneficiary = forms.ModelChoiceField(
        queryset=Beneficiary.objects.none(), label='Beneficiary', empty_label='Select a beneficiary'
    )
    amount = forms.DecimalField(
        max_digits=14, decimal_places=2, min_value=0.01, label='Amount (INR)',
        widget=forms.NumberInput(attrs={'step': '0.01', 'placeholder': '500.00'}),
    )
    remarks = forms.CharField(max_length=200, required=False, label='Remarks',
                              widget=forms.TextInput(attrs={'placeholder': 'Optional note'}))
    idempotency_token = forms.CharField(widget=forms.HiddenInput, required=False)

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)
        if user is not None:
            self.fields['beneficiary'].queryset = Beneficiary.objects.filter(
                owner=user, is_active=True
            ).order_by('name')
        if not (self.initial.get('idempotency_token') or self.data.get('idempotency_token')):
            self.initial['idempotency_token'] = uuid.uuid4().hex
        _style(self)

    def clean_idempotency_token(self):
        token = (self.cleaned_data.get('idempotency_token') or '').strip()
        if not token:
            return uuid.uuid4().hex
        if len(token) > 64:
            raise forms.ValidationError('Invalid request token.')
        return token


class BeneficiaryForm(forms.Form):
    name = forms.CharField(max_length=100, label='Beneficiary name')
    account_number = forms.CharField(max_length=20, label='Account number')
    bank_name = forms.CharField(max_length=100, required=False, label='Bank name')
    nickname = forms.CharField(max_length=60, required=False, label='Nickname (optional)')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)


class StatementFilterForm(forms.Form):
    start = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}),
                            label='From')
    end = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}),
                          label='To')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)

    def clean(self):
        cleaned = super().clean()
        start, end = cleaned.get('start'), cleaned.get('end')
        if start and end and start > end:
            raise forms.ValidationError('The start date must be before the end date.')
        return cleaned
