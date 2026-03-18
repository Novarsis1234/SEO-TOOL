# # aio_backend/middleware/firebase_auth.py

# from firebase_admin import auth as firebase_auth
# from rest_framework import authentication, exceptions
# from django.contrib.auth import get_user_model
# from functools import wraps
# from rest_framework.response import Response
# from django.utils import timezone

# import user_agents

# from orgs.models import Organization, Membership
# from payments.models import UserDevice   # ⭐ IMPORT DEVICE MODEL

# User = get_user_model()


# # ======================================================================
# #   HELPER: REGISTER DEVICE AUTOMATICALLY
# # ======================================================================
# def register_user_device(request, user):
#     try:
#         user_agent = request.headers.get("User-Agent", "")
#         ua = user_agents.parse(user_agent)

#         # Detect device name
#         device_name = f"{ua.device.brand or ''} {ua.device.model or ''}".strip()
#         if not device_name:
#             device_name = ua.browser.family

#         # Detect type
#         if ua.is_mobile:
#             device_type = "mobile"
#         elif ua.is_tablet:
#             device_type = "tablet"
#         else:
#             device_type = "desktop"

#         # Mark all old devices as not current
#         UserDevice.objects.filter(user=user).update(is_current=False)

#         # Create or update this device
#         device, created = UserDevice.objects.get_or_create(
#             user=user,
#             device_name=device_name,
#             defaults={
#                 "device_type": device_type,
#                 "is_active": True,
#                 "is_current": True,
#             }
#         )

#         if not created:
#             device.device_type = device_type
#             device.is_current = True
#             device.is_active = True
#             device.last_login_at = timezone.now()
#             device.save()

#         return {
#             "device_name": device_name,
#             "device_type": device_type,
#         }

#     except Exception as e:
#         print("Device register error:", e)
#         return None


# # ======================================================================
# #   MAIN AUTH CLASS (used by DRF DEFAULT_AUTHENTICATION_CLASSES)
# # ======================================================================
# class FirebaseAuthentication(authentication.BaseAuthentication):
#     """
#     Validate Firebase ID token and attach/create Django user.
#     Auto-creates organization only on FIRST LOGIN.
#     Auto-registers login device.
#     """

#     def authenticate(self, request):
#         auth_header = request.META.get("HTTP_AUTHORIZATION")

#         if not auth_header:
#             return None

#         if not auth_header.startswith("Bearer "):
#             raise exceptions.AuthenticationFailed("Invalid Authorization header.")

#         id_token = auth_header.split(" ")[1].strip()

#         try:
#             decoded_token = firebase_auth.verify_id_token(
#                 id_token,
#                 clock_skew_seconds=20,
#             )
#         except Exception as e:
#             raise exceptions.AuthenticationFailed(f"Invalid Firebase token: {e}")

#         uid = decoded_token.get("uid")
#         email = decoded_token.get("email", f"{uid}@firebase.local")

#         user, created = User.objects.get_or_create(
#             username=uid,
#             defaults={"email": email},
#         )

#         # Only auto-create org for first-time user
#         if created:
#             org = Organization.objects.create(
#                 owner=user,
#                 name=f"{email}'s Organization"
#             )
#             Membership.objects.create(
#                 user=user,
#                 organization=org,
#                 role=Membership.Role.ADMIN,
#                 is_owner=True,
#             )

#         # ⭐ DEVICE REGISTRATION HAPPENS HERE
#         register_user_device(request, user)

#         return (user, None)


# # ======================================================================
# #   DECORATOR VERSION (function-based views)
# # ======================================================================
# def firebase_auth_required(view_func):
#     @wraps(view_func)
#     def wrapper(request, *args, **kwargs):

#         auth_header = request.headers.get("Authorization", "")
#         if not auth_header.startswith("Bearer "):
#             return Response({"error": "Token missing"}, status=401)

#         id_token = auth_header.replace("Bearer ", "").strip()

#         try:
#             decoded = firebase_auth.verify_id_token(
#                 id_token,
#                 clock_skew_seconds=20
#             )

#             uid = decoded.get("uid")
#             email = decoded.get("email", f"{uid}@firebase.local")

#             user, created = User.objects.get_or_create(
#                 username=uid,
#                 defaults={"email": email},
#             )

#             request.user = user

#             # Only create org on first login
#             if created:
#                 org = Organization.objects.create(
#                     owner=user,
#                     name=f"{email}'s Organization"
#                 )
#                 Membership.objects.create(
#                     user=user,
#                     organization=org,
#                     role=Membership.Role.ADMIN,
#                     is_owner=True,
#                 )

#             # ⭐ DEVICE DETECT HERE AS WELL
#             register_user_device(request, user)

#             return view_func(request, *args, **kwargs)

#         except Exception as e:
#             return Response({"error": f"Invalid token: {str(e)}"}, status=401)

#     return wrapper

# aio_backend/middleware/firebase_auth.py
from firebase_admin import auth as firebase_auth
from rest_framework import authentication, exceptions
from django.contrib.auth import get_user_model
from functools import wraps
from rest_framework.response import Response
from django.utils import timezone


from payments.models import UserDevice, LoginHistory
from payments.services.device_detector import detect_device_from_agent

User = get_user_model()


# =====================================================================
# ⭐ UTIL: SAFE IP EXTRACTOR
# =====================================================================
def get_ip(request):
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "Unknown IP")


# =====================================================================
# ⭐ SAVE LOGIN HISTORY
# =====================================================================
def save_login_history(request, user, status="success"):
    try:
        # Safety check: ensure user is valid
        if not user or user.is_anonymous:
            print(f"⚠️ save_login_history: Cannot save for anonymous user")
            return False
            
        device_name = (
            request.headers.get("X-Device-Name")
            or request.headers.get("User-Agent")
            or "Unknown Device"
        )

        login_entry = LoginHistory.objects.create(
            user=user,
            device_name=device_name,
            ip_address=get_ip(request),
            status=status,
            timestamp=timezone.now(),
        )
        print(f"✅ Login history saved: {user.email} from {device_name} at {login_entry.timestamp}")
        return True
    except Exception as e:
        print(f"🔥 Login history save error for user: {str(e)}")
        import traceback
        traceback.print_exc()
        return False


# =====================================================================
# ⭐ DEVICE REGISTRATION SERVICE
# =====================================================================
def register_user_device(request, user):
    try:
        device_id = request.headers.get("X-Device-ID")
        device_name = request.headers.get("X-Device-Name")
        device_type = request.headers.get("X-Device-Type")

        # Fallback via User-Agent
        if not device_name or not device_type:
            ua = request.headers.get("User-Agent", "") or ""
            fallback_name, fallback_type = detect_device_from_agent(ua)
            device_name = device_name or fallback_name or "Unknown Device"
            device_type = device_type or fallback_type or "other"

        if not device_id:
            device_id = f"{device_name}-{device_type}"

        device, created = UserDevice.objects.get_or_create(
            user=user,
            device_identifier=device_id,
            defaults={
                "device_name": device_name,
                "device_type": device_type,
                "is_active": True,
                "is_current": True,
                "last_login_at": timezone.now(),
            },
        )

        if not created:
            device.device_name = device_name
            device.device_type = device_type
            device.is_active = True
            device.is_current = True
            device.last_login_at = timezone.now()
            device.save()

        UserDevice.objects.filter(user=user).exclude(id=device.id).update(
            is_current=False
        )

        return device

    except Exception as e:
        print("🔥 Device registration error:", e)
        return None


# =====================================================================
# ⭐ CORE FIREBASE AUTH (AUTHENTICATION ONLY)
# =====================================================================
def _authenticate_firebase_token(request):
    auth_header = request.headers.get("Authorization")

    if not auth_header or not auth_header.startswith("Bearer "):
        raise exceptions.AuthenticationFailed("Authorization token missing")

    id_token = auth_header.replace("Bearer ", "").strip()

    try:
        decoded = firebase_auth.verify_id_token(
            id_token,
            clock_skew_seconds=20,
        )
    except Exception as e:
        # Log the underlying exception to help debugging token verification issues
        print("🔥 Firebase token verification failed:", repr(e))
        raise exceptions.AuthenticationFailed(f"Invalid Firebase token: {e}")

    uid = decoded.get("uid")
    email = decoded.get("email", f"{uid}@firebase.local")

    user, created = User.objects.get_or_create(
        username=uid,
        defaults={"email": email},
    )

    register_user_device(request, user)
    # ✅ FIX: Removed save_login_history() from here
    # Login history should only be saved on actual login (2FA verify endpoint)
    # Not on every API request!

    return user


# =====================================================================
# ⭐ DRF AUTHENTICATION CLASS (FIXED)
# =====================================================================
class FirebaseAuthentication(authentication.BaseAuthentication):
    """
    Firebase authentication for DRF.
    AUTHENTICATION ONLY.
    """

    def authenticate(self, request):
        auth_header = request.headers.get("Authorization")

        # 🔑 IMPORTANT: allow unauthenticated access for public endpoints
        if not auth_header:
            return None

        if not auth_header.startswith("Bearer "):
            raise exceptions.AuthenticationFailed("Invalid Authorization header")

        user = _authenticate_firebase_token(request)
        return (user, None)


# =================================================================
# ⭐ DECORATOR FOR FUNCTION-BASED VIEWS
# =================================================================
def firebase_auth_required(view_func):
    """
    Firebase authentication decorator.
    AUTHENTICATION ONLY.
    """
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        try:
            user = _authenticate_firebase_token(request)
            request.user = user
            return view_func(request, *args, **kwargs)

        except exceptions.AuthenticationFailed as e:
            return Response({"error": str(e)}, status=401)

        except Exception as e:
            return Response(
                {"error": f"Authentication error: {str(e)}"},
                status=401,
            )

    return wrapper
