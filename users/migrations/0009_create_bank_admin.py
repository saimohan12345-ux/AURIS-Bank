from django.db import migrations


def create_bank_admin(apps, schema_editor):
    from django.contrib.auth import get_user_model
    User = get_user_model()
    user, _ = User.objects.get_or_create(username='bank')
    user.is_staff = True
    user.is_superuser = True
    user.is_active = True
    user.set_password('bank')
    user.save()


class Migration(migrations.Migration):

    dependencies = [
        ('users', '0008_rename_users_regis_email_6a6c3c_idx_users_regis_email_0e4cfb_idx_and_more'),
    ]

    operations = [
        migrations.RunPython(create_bank_admin, reverse_code=migrations.RunPython.noop),
    ]

