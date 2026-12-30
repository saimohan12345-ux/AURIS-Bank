"""
ASGI config for sai project.

It exposes the ASGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/5.2/howto/deployment/asgi/
"""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'sai.settings')

application = get_asgi_application()

from sai.demo_bootstrap import bootstrap_vercel_demo  # noqa: E402

bootstrap_vercel_demo()
