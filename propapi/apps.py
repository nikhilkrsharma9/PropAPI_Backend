from django.apps import AppConfig

class MyAppConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'propapi'

    def ready(self):
        # Import scheduler to start it
        from .utils import scheduler
 