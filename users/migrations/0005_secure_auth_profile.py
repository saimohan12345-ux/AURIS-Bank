from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('users', '0004_telegramconfig_registereduser_telegram_id'),
    ]

    operations = [
        migrations.AddField(
            model_name='registereduser',
            name='auth_user',
            field=models.OneToOneField(
                blank=True, null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='banking_profile',
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name='registereduser',
            name='created_at',
            field=models.DateTimeField(auto_now_add=True, null=True),
        ),
        migrations.AddField(
            model_name='registereduser',
            name='updated_at',
            field=models.DateTimeField(auto_now=True, null=True),
        ),
        migrations.AddField(
            model_name='registereduser',
            name='date_of_birth',
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AlterField(
            model_name='registereduser',
            name='image',
            field=models.ImageField(blank=True, null=True, upload_to='user_images/'),
        ),
        migrations.CreateModel(
            name='AIConfig',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True,
                                           serialize=False, verbose_name='ID')),
                ('nvidia_api_key', models.CharField(blank=True, default='', max_length=200)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'verbose_name': 'AI configuration',
                'verbose_name_plural': 'AI configuration',
            },
        ),
        migrations.AlterModelOptions(
            name='telegramconfig',
            options={'verbose_name': 'Telegram configuration',
                     'verbose_name_plural': 'Telegram configuration'},
        ),
        migrations.AlterModelOptions(
            name='registereduser',
            options={'ordering': ['name']},
        ),
        migrations.AddIndex(
            model_name='registereduser',
            index=models.Index(fields=['email'], name='users_regis_email_6a6c3c_idx'),
        ),
        migrations.AddIndex(
            model_name='registereduser',
            index=models.Index(fields=['telegram_id'], name='users_regis_telegra_0d5b5b_idx'),
        ),
    ]
