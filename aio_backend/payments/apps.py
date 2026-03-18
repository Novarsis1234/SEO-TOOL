from django.apps import AppConfig
import os
import json
import firebase_admin
from firebase_admin import credentials


class PaymentsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "payments"

    def ready(self):
        # Never initialize twice
        if firebase_admin._apps:
            return

        firebase_json = os.getenv("FIREBASE_ADMIN_JSON")
        cred_dict = None

        if firebase_json:
            try:
                cred_dict = json.loads(firebase_json)
            except Exception as e:
                print(f"ERROR: Invalid FIREBASE_ADMIN_JSON env var: {e}")

        # ✅ Fallback to local file if env var is missing or invalid
        if not cred_dict:
            service_account_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "service-account.json")
            if os.path.exists(service_account_path):
                try:
                    with open(service_account_path) as f:
                        cred_dict = json.load(f)
                    print(f"INFO: Using firebase credentials from {service_account_path}")
                except Exception as e:
                    print(f"ERROR: Error reading service-account.json: {e}")

        if not cred_dict:
            print("WARNING: Firebase Admin skipped (no credentials found in env or file)")
            return

        try:
            cred = credentials.Certificate(cred_dict)
            firebase_admin.initialize_app(cred)
            project_id = cred_dict.get("project_id")
            print(f"SUCCESS: Firebase Admin initialized (payments app) with project: {project_id}")
        except Exception as e:
            # ❌ Do NOT crash Django
            print("ERROR: Firebase disabled due to invalid FIREBASE_ADMIN_JSON")
            print(e)
