"""
This script runs independently to notify users of updates.
It bootstraps the Django environment so you can run it directly:
   python notify_update_script.py

Usage:
1. Ensure you are in the directory with `manage.py`
2. Run: python notify_update_script.py
"""

import os
import sys
import django
import json

# ==========================================
# 1. SETUP DJANGO ENVIRONMENT
# ==========================================
# Set the settings module (same as in manage.py)
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'aio_backend.settings')

# Initialize Django
try:
    django.setup()
    print("✅ Django environment loaded successfully.")
except Exception as e:
    print(f"❌ Failed to load Django environment: {e}")
    sys.exit(1)

# ==========================================
# 2. IMPORTS (Now safe after setup)
# ==========================================
import firebase_admin
from firebase_admin import credentials, messaging
from django.core.mail import send_mail
from django.contrib.auth import get_user_model
from django.conf import settings
from payments.models import InAppNotification, DeviceToken

# Initialize Firebase for Production (Render)
try:
    if not firebase_admin._apps:
        # 1. Try environment variable (Production best practice)
        firebase_creds_json = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS_JSON")
        
        if firebase_creds_json:
            # Load credentials from JSON string in Env Var
            cred_dict = json.loads(firebase_creds_json)
            cred = credentials.Certificate(cred_dict)
            firebase_admin.initialize_app(cred)
            print("✅ Firebase Admin SDK initialized using Environment Variable.")
        
        else:
            # 2. Try Check for common key file names (Local/Dev)
            key_files = ["firebase-service-account.json", "serviceAccountKey.json", "google-services.json"]
            found_key = None
            for k in key_files:
                if os.path.exists(k):
                    found_key = k
                    break
            
            if found_key:
                cred = credentials.Certificate(found_key)
                firebase_admin.initialize_app(cred)
                print(f"✅ Firebase Admin SDK initialized using '{found_key}'.")
            else:
                print("⚠️ Firebase Warning: No service account key found.")
                print("   If on Render: Add 'GOOGLE_APPLICATION_CREDENTIALS_JSON' env var with the content of your json key.")
except Exception as e:
    print(f"⚠️ Firebase init error: {e}")

User = get_user_model()

def send_update_notification(version_name, new_features):
    """
    Sends notifications for a new app update.
    """
    subject = f"Update Available: Version {version_name}"
    message = f"Hello,\n\nA new version ({version_name}) of the AIO app is now available!\n\nNew Features:\n{new_features}\n\nPlease update via the Google Play Store."
    
    users = User.objects.all() 
    # Use this to test on specific user first:
    # users = User.objects.filter(email='test@example.com')
    
    print(f"🚀 Starting notification blast to {users.count()} users...")
    
    success_email = 0
    success_push = 0
    success_inapp = 0
    failed_email = 0

    # check if email config exists (Env var handles this in production)
    has_email_key = bool(os.getenv('RESEND_API_KEY')) or bool(getattr(settings, 'RESEND_API_KEY', None))
    
    if not has_email_key:
        print("⚠️ Email Warning: RESEND_API_KEY is missing in .env. Emails will fail.")

    for user in users:
        # 1. Send Email
        if user.email:
            try:
                # Only attempt if key exists to avoid timeouts/errors
                if has_email_key:
                    send_mail(
                        subject,
                        message,
                        settings.DEFAULT_FROM_EMAIL,
                        [user.email],
                        fail_silently=False,
                    )
                    print(f"📧 Email sent to {user.email}")
                    success_email += 1
                else:
                    failed_email += 1
            except Exception as e:
                print(f"❌ Email failed for {user.email}: {e}")
                failed_email += 1

        # 2. Create In-App Notification
        try:
            InAppNotification.objects.create(
                user=user,
                title=f"New Update: {version_name}",
                body=f"Update now to enjoy new features: {new_features}",
                is_read=False
            )
            print(f"🔔 DB Notification created for {user.username}")
            success_inapp += 1
        except Exception as e:
            print(f"❌ DB Notification failed for {user.username}: {e}")

        # 3. Send Push Notification (FCM)
        if firebase_admin._apps:
            devices = DeviceToken.objects.filter(user=user)
            if not devices.exists():
                pass # Silent skip to reduce log noise
                
            for device in devices:
                if device.token:
                    try:
                        notification = messaging.Notification(
                            title=f"Update {version_name} Available!",
                            body="Tap to update now and see what's new."
                        )
                        # Data payload for app navigation
                        msg = messaging.Message(
                            notification=notification,
                            token=device.token,
                            data={'type': 'update', 'version': version_name}
                        )
                        response = messaging.send(msg)
                        print(f"📲 Push sent to device ending in ...{device.token[-6:]}")
                        success_push += 1
                    except Exception as e:
                        print(f"❌ Push failed for {user.username}: {e}")
        else:
            # Only warn once at top
            pass

    print("\n" + "="*40)
    print(f"✅ COMPLETED SUMMARY")
    print(f"   Version: {version_name}")
    print(f"📧 Emails Sent: {success_email} (Skipped/Failed: {failed_email})")
    print(f"🔔 In-App Notifications: {success_inapp}")
    print(f"📲 Push Notifications: {success_push}")
    print("="*40)

# ==========================================
# 3. EXECUTION
# ==========================================
if __name__ == "__main__":
    # Define your update details here
    VERSION = "1.0.3"
    FEATURES = "- Faster Analysis\n- New Dark Mode\n- Bug Fixes"
    
    send_update_notification(VERSION, FEATURES)
