"""Idempotent demo setup: roles, loan products, synthetic customers, RAG corpus.

All accounts and money are simulated.  Running this command twice does not
duplicate customers, products, beneficiaries or knowledge chunks.
"""

import os
import secrets
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.core.management.base import BaseCommand

from banking import services as banking_services
from loans.models import LoanPolicy, LoanProduct
from rag.ingestion import ingest_directory
from users.models import RegisteredUser

User = get_user_model()

PRODUCTS = [
    {
        'code': 'BIKE', 'name': 'Bike Loan',
        'description': 'Two-wheeler financing for salaried and self-employed customers.',
        'min_amount': Decimal('50000'), 'max_amount': Decimal('500000'),
        'min_tenure_months': 12, 'max_tenure_months': 48,
        'annual_interest_rate': Decimal('12.50'),
        'policy': {
            'min_monthly_income': Decimal('20000'), 'min_employment_months': 6,
            'max_dti_ratio': Decimal('0.45'), 'min_age': 21, 'max_age': 60,
            'max_loan_multiple': Decimal('25.00'),
            'required_documents': ['Identity proof', 'Address proof', 'Income proof',
                                   'Bank statement'],
            'allowed_employment_types': ['SALARIED', 'SELF_EMPLOYED', 'BUSINESS'],
        },
    },
    {
        'code': 'CAR', 'name': 'Car Loan',
        'description': 'Four-wheeler financing with flexible tenures.',
        'min_amount': Decimal('200000'), 'max_amount': Decimal('2000000'),
        'min_tenure_months': 12, 'max_tenure_months': 84,
        'annual_interest_rate': Decimal('10.75'),
        'policy': {
            'min_monthly_income': Decimal('30000'), 'min_employment_months': 12,
            'max_dti_ratio': Decimal('0.50'), 'min_age': 21, 'max_age': 62,
            'max_loan_multiple': Decimal('40.00'),
            'required_documents': ['Identity proof', 'Address proof', 'Income proof',
                                   'Bank statement', 'Vehicle quotation'],
            'allowed_employment_types': ['SALARIED', 'SELF_EMPLOYED', 'BUSINESS'],
        },
    },
    {
        'code': 'PERSONAL', 'name': 'Personal Loan',
        'description': 'Unsecured personal financing for planned expenses.',
        'min_amount': Decimal('25000'), 'max_amount': Decimal('1000000'),
        'min_tenure_months': 6, 'max_tenure_months': 60,
        'annual_interest_rate': Decimal('14.50'),
        'policy': {
            'min_monthly_income': Decimal('15000'), 'min_employment_months': 6,
            'max_dti_ratio': Decimal('0.45'), 'min_age': 21, 'max_age': 58,
            'max_loan_multiple': Decimal('20.00'),
            'required_documents': ['Identity proof', 'Address proof', 'Income proof'],
            'allowed_employment_types': ['SALARIED', 'SELF_EMPLOYED', 'BUSINESS'],
        },
    },
    {
        'code': 'HOME', 'name': 'Home Loan',
        'description': 'Long-tenure secured financing for a home purchase.',
        'min_amount': Decimal('500000'), 'max_amount': Decimal('10000000'),
        'min_tenure_months': 60, 'max_tenure_months': 240,
        'annual_interest_rate': Decimal('8.50'),
        'policy': {
            'min_monthly_income': Decimal('40000'), 'min_employment_months': 24,
            'max_dti_ratio': Decimal('0.55'), 'min_age': 21, 'max_age': 60,
            'max_loan_multiple': Decimal('60.00'),
            'required_documents': ['Identity proof', 'Address proof', 'Income proof',
                                   'Property documents', 'Bank statement'],
            'allowed_employment_types': ['SALARIED', 'SELF_EMPLOYED', 'BUSINESS'],
        },
    },
    {
        'code': 'EDUCATION', 'name': 'Education Loan',
        'description': 'Financing for higher education fees and related expenses.',
        'min_amount': Decimal('50000'), 'max_amount': Decimal('2000000'),
        'min_tenure_months': 12, 'max_tenure_months': 120,
        'annual_interest_rate': Decimal('9.50'),
        'policy': {
            'min_monthly_income': Decimal('15000'), 'min_employment_months': 0,
            'max_dti_ratio': Decimal('0.50'), 'min_age': 18, 'max_age': 45,
            'max_loan_multiple': Decimal('30.00'),
            'required_documents': ['Identity proof', 'Address proof', 'Admission letter',
                                   'Fee structure'],
            'allowed_employment_types': ['SALARIED', 'SELF_EMPLOYED', 'BUSINESS', 'STUDENT'],
        },
    },
]


class Command(BaseCommand):
    help = 'Seed roles, loan products, synthetic demo customers and the RAG corpus.'

    def add_arguments(self, parser):
        parser.add_argument('--create-admin', action='store_true',
                            help='Create the administrator using DEMO_ADMIN_PASSWORD.')
        parser.add_argument('--skip-knowledge', action='store_true')
        parser.add_argument('--skip-customers', action='store_true')

    def handle(self, *args, **options):
        call_command('setup_roles')
        self._seed_products()
        if not options['skip_customers']:
            self._seed_customers()
        if not options['skip_knowledge']:
            self._seed_knowledge()
        if options['create_admin']:
            self._create_admin()

        self.stdout.write(self.style.WARNING(
            'Reminder: this project uses simulated accounts and money. '
            'Do not use these credentials or settings for real banking.'
        ))

    # ------------------------------------------------------------------
    def _seed_products(self):
        for spec in PRODUCTS:
            policy_spec = spec['policy']
            product, _ = LoanProduct.objects.update_or_create(
                code=spec['code'],
                defaults={
                    'name': spec['name'],
                    'description': spec['description'],
                    'min_amount': spec['min_amount'],
                    'max_amount': spec['max_amount'],
                    'min_tenure_months': spec['min_tenure_months'],
                    'max_tenure_months': spec['max_tenure_months'],
                    'annual_interest_rate': spec['annual_interest_rate'],
                    'is_active': True,
                },
            )
            LoanPolicy.objects.get_or_create(product=product, defaults=policy_spec)
            if getattr(product, 'policy', None) is None:
                LoanPolicy.objects.create(product=product, **policy_spec)
        self.stdout.write(self.style.SUCCESS(
            f'Loan products ready: {", ".join(spec["code"] for spec in PRODUCTS)}.'
        ))

    # ------------------------------------------------------------------
    def _ensure_customer(self, *, name, email, mobile, password, telegram_id=''):
        user = User.objects.filter(email__iexact=email).first()
        created = False
        if user is None:
            user = User.objects.create_user(
                username=email.lower(), email=email, password=password,
                first_name=name, is_active=True,
            )
            created = True
        if not user.is_active:
            user.is_active = True
            user.save(update_fields=['is_active'])

        profile, _ = RegisteredUser.objects.get_or_create(
            auth_user=user,
            defaults={'name': name, 'email': email, 'mobile': mobile,
                      'telegram_id': telegram_id, 'is_active': True},
        )
        profile.name = name
        profile.email = email
        profile.mobile = mobile
        profile.is_active = True
        if telegram_id:
            profile.telegram_id = telegram_id
        profile.save()
        user.groups.add(Group.objects.get(name=settings.ROLE_CUSTOMER))
        account = banking_services.ensure_account(user)
        return user, profile, account, created

    def _seed_customers(self):
        demo_password = os.environ.get('DEMO_CUSTOMER_PASSWORD', 'DemoPass#2026')
        demo_specs = [
            ('Ravi Kumar', 'ravi@example.com', '9000000001'),
            ('Priya Sharma', 'priya@example.com', '9000000002'),
        ]
        demo_accounts = {}
        for name, email, mobile in demo_specs:
            user, profile, account, created = self._ensure_customer(
                name=name, email=email, mobile=mobile, password=demo_password,
            )
            demo_accounts[user.pk] = account
            if created:
                self.stdout.write(f'Created demo customer {name} ({email}).')

        # Existing registered customers also get an account and demo payees.
        for profile in RegisteredUser.objects.select_related('auth_user').all():
            if profile.auth_user_id is None:
                continue
            banking_services.ensure_account(profile.auth_user)

        for user_pk, account in demo_accounts.items():
            owner = User.objects.get(pk=user_pk)
            for other_pk, other_account in demo_accounts.items():
                if other_pk == user_pk:
                    continue
                other_profile = other_account.user.banking_profile
                banking_services.Beneficiary.objects.get_or_create(
                    owner=owner, account_number=other_account.account_number,
                    defaults={
                        'name': other_profile.name,
                        'bank_name': 'AURIS Bank (Simulated)',
                        'linked_account': other_account,
                        'is_active': True,
                    },
                )

        # Give every existing customer the demo payees so voice transfers work.
        for user in User.objects.filter(banking_profile__isnull=False):
            for account in demo_accounts.values():
                if account.user_id == user.pk:
                    continue
                banking_services.Beneficiary.objects.get_or_create(
                    owner=user, account_number=account.account_number,
                    defaults={
                        'name': account.user.banking_profile.name,
                        'bank_name': 'AURIS Bank (Simulated)',
                        'linked_account': account,
                        'is_active': True,
                    },
                )

        self.stdout.write(self.style.SUCCESS(
            'Synthetic customers ready. Demo password is taken from '
            'DEMO_CUSTOMER_PASSWORD (default DemoPass#2026); change it for any shared demo.'
        ))

    # ------------------------------------------------------------------
    def _seed_knowledge(self):
        directory = settings.BASE_DIR / 'knowledge_base'
        job = ingest_directory(directory)
        if job.status == 'SUCCESS':
            self.stdout.write(self.style.SUCCESS(
                f'Knowledge base: {job.documents_processed} documents, '
                f'{job.chunks_created} chunks.'
            ))
        else:
            self.stdout.write(self.style.ERROR(f'Knowledge ingestion failed: {job.message}'))

    # ------------------------------------------------------------------
    def _create_admin(self):
        username = os.environ.get('DEMO_ADMIN_EMAIL', 'admin').lower()
        password = os.environ.get('DEMO_ADMIN_PASSWORD', 'admin').strip()
        generated = False
        if not password:
            password = 'Adm-' + secrets.token_urlsafe(12)
            generated = True
        user = User.objects.filter(username__iexact=username).first()
        if user is None:
            user = User(username=username, email=username, first_name='System Administrator')
        user.is_staff = True
        user.is_superuser = True
        user.is_active = True
        user.set_password(password)
        user.save()
        user.groups.add(Group.objects.get(name=settings.ROLE_SYSTEM_ADMIN))
        self.stdout.write(self.style.SUCCESS(f'Administrator ready: {username}'))
        if password == 'admin':
            self.stdout.write(self.style.WARNING(
                'The administrator password is the demo default "admin". '
                'Set DEMO_ADMIN_PASSWORD before seeding any shared or public deployment.'
            ))
        if generated:
            self.stdout.write(self.style.WARNING(
                f'Generated administrator password (shown once): {password}'
            ))
