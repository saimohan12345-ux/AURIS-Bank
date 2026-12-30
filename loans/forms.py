"""Loan application, document upload and administrator forms."""

from django import forms

from .models import EmploymentType, LoanApplication, LoanPolicy, LoanProduct


def _style(form):
    for field in form.fields.values():
        widget = field.widget
        css = 'form-check-input' if widget.__class__.__name__ == 'CheckboxInput' else 'form-control'
        existing = widget.attrs.get('class', '')
        widget.attrs['class'] = f'{existing} {css}'.strip()
    return form


class LoanApplicationForm(forms.Form):
    requested_amount = forms.DecimalField(max_digits=12, decimal_places=2, min_value=1,
                                          label='Loan amount (INR)')
    tenure_months = forms.IntegerField(min_value=1, max_value=360, label='Tenure (months)')
    monthly_income = forms.DecimalField(max_digits=12, decimal_places=2, min_value=0,
                                        label='Monthly income (INR)')
    employment_type = forms.ChoiceField(choices=EmploymentType.choices, label='Employment type')
    employment_months = forms.IntegerField(min_value=0, max_value=720,
                                           label='Months in current employment')
    existing_monthly_obligations = forms.DecimalField(
        max_digits=12, decimal_places=2, min_value=0, initial=0,
        label='Existing monthly obligations (INR)',
    )
    purpose = forms.CharField(max_length=200, required=False, label='Purpose')
    declarations_accepted = forms.BooleanField(
        label='I declare that the information provided is true and I authorise verification.',
    )

    def __init__(self, *args, product=None, **kwargs):
        self.product = product
        super().__init__(*args, **kwargs)
        if product:
            self.fields['requested_amount'].initial = product.min_amount
            self.fields['tenure_months'].initial = product.min_tenure_months
        _style(self)

    def clean_requested_amount(self):
        amount = self.cleaned_data['requested_amount']
        if self.product and not (self.product.min_amount <= amount <= self.product.max_amount):
            raise forms.ValidationError(
                f'Amount must be between ₹{self.product.min_amount:,.2f} and '
                f'₹{self.product.max_amount:,.2f} for this product.'
            )
        return amount

    def clean_tenure_months(self):
        tenure = self.cleaned_data['tenure_months']
        if self.product and not (
            self.product.min_tenure_months <= tenure <= self.product.max_tenure_months
        ):
            raise forms.ValidationError(
                f'Tenure must be between {self.product.min_tenure_months} and '
                f'{self.product.max_tenure_months} months.'
            )
        return tenure

    def clean_declarations_accepted(self):
        accepted = self.cleaned_data['declarations_accepted']
        if not accepted:
            raise forms.ValidationError('You must accept the declaration before submitting.')
        return accepted


class LoanDocumentForm(forms.Form):
    document_type = forms.CharField(max_length=60, label='Document type')
    file = forms.FileField(label='Document')

    ALLOWED_EXTENSIONS = {'.pdf', '.jpg', '.jpeg', '.png'}

    def __init__(self, *args, document_types=None, **kwargs):
        super().__init__(*args, **kwargs)
        if document_types:
            self.fields['document_type'] = forms.ChoiceField(
                choices=[(value, value) for value in document_types],
                label='Document type',
            )
        _style(self)

    def clean_file(self):
        upload = self.cleaned_data['file']
        name = (upload.name or '').lower()
        extension = '.' + name.rsplit('.', 1)[-1] if '.' in name else ''
        if extension not in self.ALLOWED_EXTENSIONS:
            raise forms.ValidationError('Only PDF, JPG, JPEG or PNG files are accepted.')
        if upload.size > 5 * 1024 * 1024:
            raise forms.ValidationError('Documents must be smaller than 5 MB.')
        return upload


class LoanDecisionForm(forms.Form):
    ACTION_CHOICES = [
        ('approve', 'Approve'),
        ('reject', 'Reject'),
        ('request_documents', 'Request additional documents'),
        ('note', 'Add internal review note'),
    ]
    action = forms.ChoiceField(choices=ACTION_CHOICES)
    approved_amount = forms.DecimalField(max_digits=12, decimal_places=2, required=False,
                                         min_value=1, label='Approved amount (if different)')
    reason = forms.CharField(max_length=500, required=False,
                             widget=forms.Textarea(attrs={'rows': 3}))
    notes = forms.CharField(max_length=500, required=False,
                            widget=forms.Textarea(attrs={'rows': 2}))

    def __init__(self, *args, application=None, **kwargs):
        self.application = application
        super().__init__(*args, **kwargs)
        _style(self)

    def clean(self):
        cleaned = super().clean()
        action = cleaned.get('action')
        reason = (cleaned.get('reason') or '').strip()

        if action == 'approve':
            amount = cleaned.get('approved_amount') or (
                self.application.requested_amount if self.application else None
            )
            if not amount:
                self.add_error('approved_amount', 'An approved amount is required.')
            cleaned['approved_amount'] = amount
        elif action == 'reject' and not reason:
            self.add_error('reason', 'A rejection reason is required and will be shared with the customer.')
        elif action == 'request_documents' and not (reason or cleaned.get('notes')):
            self.add_error('reason', 'Describe which documents are required.')
        return cleaned


class LoanPolicyForm(forms.Form):
    annual_interest_rate = forms.DecimalField(max_digits=5, decimal_places=2, min_value=0,
                                              max_value=60, label='Annual interest rate (%)')
    min_amount = forms.DecimalField(max_digits=12, decimal_places=2, min_value=1)
    max_amount = forms.DecimalField(max_digits=12, decimal_places=2, min_value=1)
    min_tenure_months = forms.IntegerField(min_value=1, max_value=360)
    max_tenure_months = forms.IntegerField(min_value=1, max_value=360)
    min_monthly_income = forms.DecimalField(max_digits=12, decimal_places=2, min_value=0)
    min_employment_months = forms.IntegerField(min_value=0, max_value=720)
    max_dti_ratio = forms.DecimalField(max_digits=4, decimal_places=2, min_value=0, max_value=1)
    min_age = forms.IntegerField(min_value=18, max_value=100)
    max_age = forms.IntegerField(min_value=18, max_value=100)
    max_loan_multiple = forms.DecimalField(max_digits=5, decimal_places=2, min_value=1)

    def clean(self):
        cleaned = super().clean()
        if (cleaned.get('min_amount') and cleaned.get('max_amount')
                and cleaned['min_amount'] > cleaned['max_amount']):
            self.add_error('max_amount', 'Maximum amount must be greater than the minimum.')
        if (cleaned.get('min_tenure_months') and cleaned.get('max_tenure_months')
                and cleaned['min_tenure_months'] > cleaned['max_tenure_months']):
            self.add_error('max_tenure_months', 'Maximum tenure must exceed the minimum.')
        if (cleaned.get('min_age') and cleaned.get('max_age')
                and cleaned['min_age'] > cleaned['max_age']):
            self.add_error('max_age', 'Maximum age must exceed the minimum.')
        return cleaned
