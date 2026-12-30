from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('users', '0006_hash_existing_passwords'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='registereduser',
            name='password',
        ),
    ]
