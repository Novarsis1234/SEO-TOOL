from django.http import JsonResponse
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAdminUser, AllowAny  # AllowAny for easier testing (secure later)
from django.conf import settings
import os
import json
import firebase_admin
from firebase_admin import credentials, messaging
from django.core.mail import send_mail
from django.contrib.auth import get_user_model
from payments.models import InAppNotification, DeviceToken

User = get_user_model()

# --------------------------------------------------------------------------
# SUPER ADMIN UPDATE TRIGGER
# WARNING: This endpoint blasts notifications to ALL USERS.
# SECURE IT: Currently requires 'IsAdminUser' (Superuser account).
# --------------------------------------------------------------------------

@api_view(['POST'])
@permission_classes([IsAdminUser]) 
def trigger_update_notification(request):
    """
    API Endpoint to trigger update notifications.
    Payload:
    {
        "version": "1.0.3",
        "features": "- New Feature A\n- Fix B"
    }
    """
    version_name = request.data.get("version")
    new_features = request.data.get("features")
    
    if not version_name or not new_features:
        return JsonResponse({"error": "Missing 'version' or 'features' in JSON body"}, status=400)

    # 1. Initialize Firebase (if not already)
    try:
        if not firebase_admin._apps:
            # Try both common environment variable names
            firebase_creds_json = os.environ.get("FIREBASE_ADMIN_JSON") or os.environ.get("GOOGLE_APPLICATION_CREDENTIALS_JSON")
            
            if firebase_creds_json:
                cred = credentials.Certificate(json.loads(firebase_creds_json))
                firebase_admin.initialize_app(cred)
            else:
                 # Local fallback
                key_files = ["firebase-service-account.json", "serviceAccountKey.json"]
                for k in key_files:
                    if os.path.exists(k):
                        cred = credentials.Certificate(k)
                        firebase_admin.initialize_app(cred)
                        break
    except Exception as e:
        print(f"⚠️ Firebase Init Error: {e}")

    # 2. Check Email Configuration
    has_email_key = bool(os.getenv('RESEND_API_KEY')) or bool(getattr(settings, 'RESEND_API_KEY', None))
    
    users = User.objects.all()
    count = users.count()
    
    success_email = 0
    success_inapp = 0
    success_push = 0
    
    subject = f"Update Available: Version {version_name}"
    message = f"Hello,\n\nA new version ({version_name}) of the AIO app is now available!\n\nNew Features:\n{new_features}\n\nPlease update via the Google Play Store."

    print(f"🚀 Triggering Update Notification for {count} users...")

    for user in users:
        # A. Send Email
        if user.email and has_email_key:
            try:
                send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, [user.email], fail_silently=False)
                success_email += 1
            except Exception as e:
                print(f"❌ Email error for {user.email}: {e}")

        # B. In-App Notification
        try:
            InAppNotification.objects.create(
                user=user,
                title=f"New Update: {version_name}",
                body=f"Update now to enjoy new features: {new_features}",
                is_read=False
            )
            success_inapp += 1
        except Exception as e:
            print(f"❌ DB Notification error: {e}")

        # C. Push Notification
        try:
             # Check if firebase initialized
            if firebase_admin._apps:
                devices = DeviceToken.objects.filter(user=user)
                for device in devices:
                    if device.token:
                        notification = messaging.Notification(
                            title=f"Update {version_name} Available!",
                            body="Tap to update now and see what's new."
                        )
                        msg = messaging.Message(
                            notification=notification,
                            token=device.token,
                            data={'type': 'update', 'version': version_name}
                        )
                        messaging.send(msg)
                        success_push += 1
        except Exception as e:
            print(f"❌ Push error: {e}")

    return JsonResponse({
        "status": "success",
        "message": "Notification blast completed",
        "details": {
            "total_users": count,
            "emails_sent": success_email,
            "in_app_notifications": success_inapp,
            "push_sent": success_push
        }
    })
