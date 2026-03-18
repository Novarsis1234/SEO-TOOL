from django.apps import AppConfig


class AutoImplementationConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'auto_implementation'
    verbose_name = 'Auto Implementation Tracking'
