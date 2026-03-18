#!/usr/bin/env python
# """Django's command-line utility for administrative tasks."""
# import os
# import sys


# def main():
#     """Run administrative tasks."""
#     os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'aio_backend.settings')
#     try:
#         from django.core.management import execute_from_command_line
#     except ImportError as exc:
#         raise ImportError(
#             "Couldn't import Django. Are you sure it's installed and "
#             "available on your PYTHONPATH environment variable? Did you "
#             "forget to activate a virtual environment?"
#         ) from exc
#     execute_from_command_line(sys.argv)


# if __name__ == '__main__':
#     main()


#!/usr/bin/env python
"""Django's command-line utility for administrative tasks."""
import os
import sys


def main():
    """Run administrative tasks."""
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'aio_backend.settings')

    try:
        import django
        django.setup()

        from django.contrib.auth import get_user_model

        User = get_user_model()

        ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME")
        ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD")
        ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "")

        if ADMIN_USERNAME and ADMIN_PASSWORD:
            if not User.objects.filter(username=ADMIN_USERNAME).exists():
                User.objects.create_superuser(
                    username=ADMIN_USERNAME,
                    password=ADMIN_PASSWORD,
                    email=ADMIN_EMAIL,
                )
                print("INFO: Superuser created successfully")
            else:
                print("INFO: Superuser already exists")

        from django.core.management import execute_from_command_line

    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc

    execute_from_command_line(sys.argv)


if __name__ == '__main__':
    main()