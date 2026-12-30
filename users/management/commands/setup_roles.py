"""Create the banking role groups and attach existing customers to Customer."""

import getpass

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand

User = get_user_model()

GROUP_PERMISSIONS = {
    settings.ROLE_CUSTOMER: [],
    settings.ROLE_SUPPORT: [
        ('users', 'view_registereduser'),
        ('security', 'view_securityevent'),
        ('security', 'view_adminauditlog'),
        ('telegram_notifications', 'view_notificationoutbox'),
        ('banking', 'view_banktransaction'),
        ('banking', 'view_transactiondispute'),
        ('banking', 'review_dispute'),
    ],
    settings.ROLE_LOAN_REVIEWER: [
        ('loans', 'review_loan'),
        ('loans', 'view_loanapplication'),
        ('loans', 'view_loandocument'),
        ('loans', 'view_loanreview'),
    ],
    settings.ROLE_LOAN_APPROVER: [
        ('loans', 'review_loan'),
        ('loans', 'approve_loan'),
        ('loans', 'disburse_loan'),
        ('loans', 'view_loanapplication'),
        ('loans', 'view_loandocument'),
        ('loans', 'view_loanreview'),
        ('loans', 'view_loandisbursement'),
    ],
}

ADMIN_APP_LABELS = ['users', 'banking', 'security', 'telegram_notifications',
                    'voice_assistant', 'rag', 'loans']


class Command(BaseCommand):
    help = 'Create banking role groups, permissions and optionally an administrator.'

    def add_arguments(self, parser):
        parser.add_argument('--create-admin', action='store_true',
                            help='Create/promote an administrator (password from DEMO_ADMIN_PASSWORD).')
        parser.add_argument('--admin-email', default='admin@sai.local')
        parser.add_argument('--admin-name', default='System Administrator')

    def handle(self, *args, **options):
        created_groups = []
        for group_name, permissions in GROUP_PERMISSIONS.items():
            group, _ = Group.objects.get_or_create(name=group_name)
            perm_objects = Permission.objects.filter(
                content_type__app_label__in=[label for label, _ in permissions],
                codename__in=[code for _, code in permissions],
            )
            group.permissions.set(perm_objects)
            created_groups.append(group_name)

        system_group, _ = Group.objects.get_or_create(name=settings.ROLE_SYSTEM_ADMIN)
        system_group.permissions.set(
            Permission.objects.filter(content_type__app_label__in=ADMIN_APP_LABELS)
        )

        customer_group = Group.objects.get(name=settings.ROLE_CUSTOMER)
        attached = 0
        for user in User.objects.filter(banking_profile__isnull=False):
            if not user.groups.exclude(name=settings.ROLE_CUSTOMER).exists():
                user.groups.add(customer_group)
                attached += 1

        self.stdout.write(self.style.SUCCESS(
            f'Roles ready: {", ".join(created_groups)}, {settings.ROLE_SYSTEM_ADMIN}. '
            f'{attached} customer(s) attached.'
        ))

        if options['create_admin']:
            self._create_admin(options)

    def _create_admin(self, options):
        username = options['admin_email'].strip().lower()
        user = User.objects.filter(username__iexact=username).first()
        import os

        password = os.environ.get('DEMO_ADMIN_PASSWORD', '').strip()
        generated = False
        if not password:
            password = getpass.getpass('Administrator password: ') or ''
            if not password:
                generated = True
                import secrets

                password = 'Adm-' + secrets.token_urlsafe(12)
        if user is None:
            user = User(username=username, email=username,
                        first_name=options['admin_name'])
        user.is_staff = True
        user.is_superuser = True
        user.is_active = True
        user.set_password(password)
        user.save()
        user.groups.add(Group.objects.get(name=settings.ROLE_SYSTEM_ADMIN))
        self.stdout.write(self.style.SUCCESS(f'Administrator ready: {username}'))
        if generated:
            self.stdout.write(self.style.WARNING(
                f'Generated password (store it now, it is shown once): {password}'
            ))
