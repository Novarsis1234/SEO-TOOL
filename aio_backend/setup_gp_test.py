import os
import django
from django.utils import timezone

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'aio_backend.settings')
django.setup()

from django.contrib.auth import get_user_model
from payments.models import GooglePlaySubscription

User = get_user_model()

def setup():
    username = "testuser"
    user = User.objects.filter(username=username).first()
    
    if not user:
        print("Attempting to create user with explicit last_login...")
        try:
            # Create user and explicitly provide last_login in the creation call
            user = User.objects.create(
                username=username,
                email="test@example.com",
                last_login=timezone.now(),
                is_active=True,
                is_staff=False,
                is_superuser=False,
                date_joined=timezone.now()
            )
            user.set_password("password123")
            user.save()
            print(f"✅ Created user: {user.username}")
        except Exception as e:
            print(f"❌ Failed again: {e}")
            # Try to grab ANY user
            user = User.objects.first()
            if not user:
                print("CRITICAL: No users exist in the system at all.")
                return
            print(f"⚠️ Using first available user: {user.username}")
    else:
        print(f"✅ Using existing user: {user.username}")

    # 2. Create the test subscription record
    token = "TEST_TOKEN_123"
    sub = GooglePlaySubscription.objects.filter(purchase_token=token).first()
    
    if not sub:
        sub = GooglePlaySubscription.objects.create(
            user=user,
            subscription_id="premium_monthly",
            purchase_token=token,
            status="INACTIVE"
        )
        print(f"✅ Created test subscription with token: {token}")
    else:
        # sub.status = "INACTIVE" # Reset for test
        sub.save()
        print(f"✅ Existing subscription with token found: {token}")

    # 3. Test Google Play API Connection
    print("\n--- Testing Google Play API Connection ---")
    from payments.google_play_service import GooglePlayService
    try:
        service = GooglePlayService.get_publisher_service()
        if service:
            print("✅ Google Play Service initialized successfully!")
            print("   (Credentials loaded and service built)")
        else:
            print("❌ Google Play Service failed to initialize.")
            print("   Make sure GOOGLE_PLAY_SERVICE_ACCOUNT_PATH is set in your .env file")
            print("   OR GOOGLE_PLAY_SERVICE_ACCOUNT_JSON is set with the content.")
    except Exception as e:
        print(f"❌ Error initializing service: {e}")

if __name__ == "__main__":
    setup()
