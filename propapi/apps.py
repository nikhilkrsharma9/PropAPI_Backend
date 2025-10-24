from django.apps import AppConfig
import os

class MyAppConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'propapi'

    def ready(self):
        # Only start the scheduler once (avoid duplicate runs in runserver autoreload)
        if os.environ.get('RUN_MAIN') == 'true':
            from .utils import scheduler
            print("✅ Scheduler imported and running.")
