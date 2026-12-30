"""One-time schema + demo data bootstrap on Vercel (supports Postgres and SQLite)."""

import os
import sys
import threading
from pathlib import Path

_LOCK = threading.Lock()
_DONE = False


def bootstrap_vercel_demo():
    """Ensure migrations and initial demo data exist once per serverless instance."""
    global _DONE
    if _DONE or not os.environ.get('VERCEL'):
        return

    with _LOCK:
        if _DONE:
            return
        db_url = os.environ.get('DATABASE_URL', '').strip()
        try:
            Path('/tmp/media').mkdir(parents=True, exist_ok=True)
            Path('/tmp/vector_store').mkdir(parents=True, exist_ok=True)

            if db_url.startswith(('postgres://', 'postgresql://')):
                from django.db import connection
                needs_seed = False
                needs_migrate = False
                try:
                    # Single fast probe replaces two slow introspection queries.
                    with connection.cursor() as cur:
                        cur.execute('SELECT transaction_pin_hash FROM users_registereduser LIMIT 1')
                    _DONE = True
                    return
                except Exception:
                    connection.rollback()
                    tables = set(connection.introspection.table_names())
                    needs_seed = 'users_registereduser' not in tables
                    needs_migrate = True

                from django.core.management import call_command
                call_command('migrate', '--noinput', verbosity=0)
                if needs_seed:
                    call_command('seed_demo', '--create-admin', verbosity=0)
                    print('[sai] Persistent PostgreSQL database initialized and seeded', file=sys.stderr)
                else:
                    print('[sai] Persistent PostgreSQL migrations applied', file=sys.stderr)
                _DONE = True
                return

            # Ephemeral SQLite fallback when DATABASE_URL is unset
            marker = Path('/tmp/.sai_demo_bootstrapped')
            db_file = Path('/tmp/db.sqlite3')
            if marker.exists() and db_file.exists():
                _DONE = True
                return
            from django.core.management import call_command
            call_command('migrate', '--noinput', verbosity=0)
            call_command('seed_demo', '--create-admin', verbosity=0)
            marker.touch()
            _DONE = True
            print('[sai] Demo SQLite database initialized at /tmp/db.sqlite3', file=sys.stderr)
        except Exception as exc:
            print(f'[sai] DB bootstrap failed: {exc!r}', file=sys.stderr)
