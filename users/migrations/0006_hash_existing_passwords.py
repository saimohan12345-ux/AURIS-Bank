"""Create a Django auth user for every existing profile and hash its password.

The legacy ``password`` column held plaintext values.  We copy a *hash* into
``auth.User.password`` and then the following migration drops the plaintext
column.
"""

from django.contrib.auth.hashers import make_password
from django.db import migrations


def forwards(apps, schema_editor):
    RegisteredUser = apps.get_model('users', 'RegisteredUser')
    User = apps.get_model('auth', 'User')

    for profile in RegisteredUser.objects.all().order_by('id'):
        base = (profile.email or profile.name or f'user{profile.pk}').strip().lower()
        username = base[:150] or f'user{profile.pk}'
        suffix = 1
        while User.objects.filter(username__iexact=username).exists():
            suffix += 1
            username = f'{(base[:140] or "user")}-{suffix}'

        legacy_password = getattr(profile, 'password', '') or ''
        user = User(
            username=username,
            email=(profile.email or '')[:254],
            first_name=(profile.name or '')[:150],
            is_active=bool(profile.is_active),
            is_staff=False,
            is_superuser=False,
        )
        user.password = make_password(legacy_password) if legacy_password else make_password(None)
        user.save()

        profile.auth_user_id = user.pk
        profile.save(update_fields=['auth_user'])


def backwards(apps, schema_editor):
    """Detach auth users; plaintext passwords are not restored."""
    RegisteredUser = apps.get_model('users', 'RegisteredUser')
    RegisteredUser.objects.update(auth_user=None)


class Migration(migrations.Migration):

    dependencies = [
        ('users', '0005_secure_auth_profile'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
