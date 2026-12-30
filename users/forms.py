"""Customer-facing forms with server-side validation."""

from datetime import date

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError

from .models import RegisteredUser


class StyledFormMixin:
    def _style(self):
        for field in self.fields.values():
            widget = field.widget
            css = 'form-check-input' if widget.__class__.__name__ == 'CheckboxInput' else 'form-control'
            existing = widget.attrs.get('class', '')
            widget.attrs['class'] = f'{existing} {css}'.strip()
            if widget.__class__.__name__ == 'FileInput':
                widget.attrs['accept'] = 'image/*'


class RegistrationForm(StyledFormMixin, forms.Form):
    name = forms.CharField(max_length=100, label='Full name')
    email = forms.EmailField(label='Email address')
    mobile = forms.CharField(max_length=15, label='Mobile number')
    password = forms.CharField(widget=forms.PasswordInput, label='Password')
    password_confirm = forms.CharField(widget=forms.PasswordInput, label='Confirm password')
    mpin = forms.CharField(
        min_length=4, max_length=6,
        widget=forms.PasswordInput(attrs={'inputmode': 'numeric', 'maxlength': '6', 'pattern': r'\d{4,6}', 'placeholder': '4–6 digits'}),
        label='MPIN (for fast login & transfers)',
    )
    mpin_confirm = forms.CharField(
        min_length=4, max_length=6,
        widget=forms.PasswordInput(attrs={'inputmode': 'numeric', 'maxlength': '6', 'pattern': r'\d{4,6}', 'placeholder': 'Re-enter MPIN'}),
        label='Confirm MPIN',
    )
    image = forms.ImageField(label='Profile image', required=True)
    date_of_birth = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}),
                                    label='Date of birth')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style()

    def clean_name(self):
        name = ' '.join(self.cleaned_data['name'].split())
        if RegisteredUser.objects.filter(name__iexact=name).exists():
            raise forms.ValidationError('This name is already registered. Please add a surname or initial.')
        return name

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if get_user_model().objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('An account with this email already exists.')
        return email

    def clean_mobile(self):
        value = ''.join(ch for ch in self.cleaned_data['mobile'] if ch.isdigit() or ch == '+')
        if len(value.lstrip('+')) < 10:
            raise forms.ValidationError('Enter a valid mobile number.')
        return value

    def clean_image(self):
        image = self.cleaned_data['image']
        if image and image.size > 5 * 1024 * 1024:
            raise forms.ValidationError('Profile image must be smaller than 5 MB.')
        return image

    def clean_date_of_birth(self):
        dob = self.cleaned_data.get('date_of_birth')
        if dob:
            today = date.today()
            age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
            if age < 18:
                raise forms.ValidationError('Customers must be at least 18 years old.')
            if age > 120:
                raise forms.ValidationError('Please check the date of birth.')
        return dob

    def clean(self):
        cleaned = super().clean()
        password = cleaned.get('password')
        confirm = cleaned.get('password_confirm')
        if password and confirm and password != confirm:
            self.add_error('password_confirm', 'Passwords do not match.')
        if password:
            try:
                validate_password(password)
            except DjangoValidationError as exc:
                self.add_error('password', ' '.join(exc.messages))
        mpin = (cleaned.get('mpin') or '').strip()
        mpin_confirm = (cleaned.get('mpin_confirm') or '').strip()
        if mpin and not mpin.isdigit():
            self.add_error('mpin', 'MPIN must contain only digits (4 to 6 numbers).')
        if mpin and mpin_confirm and mpin != mpin_confirm:
            self.add_error('mpin_confirm', 'MPIN and confirm MPIN do not match.')
        return cleaned


class LoginForm(StyledFormMixin, forms.Form):
    identifier = forms.CharField(label='Email, username or name')
    password = forms.CharField(widget=forms.PasswordInput, label='Password')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style()


class ProfileForm(StyledFormMixin, forms.Form):
    name = forms.CharField(max_length=100)
    mobile = forms.CharField(max_length=15)
    date_of_birth = forms.DateField(required=False,
                                    widget=forms.DateInput(attrs={'type': 'date'}))
    image = forms.ImageField(required=False)

    def __init__(self, *args, profile=None, **kwargs):
        self.profile = profile
        super().__init__(*args, **kwargs)
        self._style()

    def clean_name(self):
        name = ' '.join(self.cleaned_data['name'].split())
        clash = RegisteredUser.objects.filter(name__iexact=name)
        if self.profile:
            clash = clash.exclude(pk=self.profile.pk)
        if clash.exists():
            raise forms.ValidationError('This name is already in use.')
        return name

    def clean_mobile(self):
        value = ''.join(ch for ch in self.cleaned_data['mobile'] if ch.isdigit() or ch == '+')
        if len(value.lstrip('+')) < 10:
            raise forms.ValidationError('Enter a valid mobile number.')
        return value

    def clean_image(self):
        image = self.cleaned_data.get('image')
        if image and image.size > 5 * 1024 * 1024:
            raise forms.ValidationError('Profile image must be smaller than 5 MB.')
        return image


class PasswordForm(StyledFormMixin, forms.Form):
    new_password = forms.CharField(widget=forms.PasswordInput, label='New password')
    confirm_password = forms.CharField(widget=forms.PasswordInput, label='Confirm new password')

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)
        self._style()

    def clean(self):
        cleaned = super().clean()
        password = cleaned.get('new_password')
        confirm = cleaned.get('confirm_password')
        if password and confirm and password != confirm:
            self.add_error('confirm_password', 'Passwords do not match.')
        if password:
            try:
                validate_password(password, self.user)
            except DjangoValidationError as exc:
                self.add_error('new_password', ' '.join(exc.messages))
        return cleaned


class TelegramPreferenceForm(StyledFormMixin, forms.Form):
    telegram_id = forms.CharField(max_length=30, required=False, label='Telegram chat ID')
    enabled = forms.BooleanField(required=False, label='Enable Telegram notifications')
    notify_login = forms.BooleanField(required=False, label='Login alerts')
    notify_transactions = forms.BooleanField(required=False, label='Transaction notifications')
    notify_security = forms.BooleanField(required=False, label='Security alerts')
    disclose_balance = forms.BooleanField(
        required=False,
        label='Include actual balances in Telegram messages (Telegram is not end-to-end encrypted)',
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style()

    def clean_telegram_id(self):
        value = (self.cleaned_data.get('telegram_id') or '').strip()
        if value and not value.lstrip('-').isdigit():
            raise forms.ValidationError('Telegram ID must be numeric.')
        return value

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('enabled') and not cleaned.get('telegram_id'):
            self.add_error('telegram_id', 'A Telegram chat ID is required to enable notifications.')
        return cleaned
