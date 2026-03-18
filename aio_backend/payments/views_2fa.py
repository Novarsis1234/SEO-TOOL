"""
✅ COMPLETE & SAFE 2FA IMPLEMENTATION (RENDER + GUNICORN FRIENDLY)

Fixes included:
- Async email sending (no worker blocking)
- Defensive try/except to prevent 500 crashes
- Clear logging for Render logs
- Same API behavior for Flutter
"""

import threading
import traceback

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from django.core.mail import send_mail
from django.contrib.auth import get_user_model

from payments.models import UserTwoFactor
from aio_backend.middleware.firebase_auth import save_login_history

User = get_user_model()

# ======================================================
# EMAIL CONFIG
# ======================================================
from django.conf import settings

EMAIL_FROM = settings.DEFAULT_FROM_EMAIL

EMAIL_SUBJECT_ENABLE = "Enable Two-Factor Authentication"
EMAIL_SUBJECT_LOGIN = "Your Login Verification Code"


# ======================================================
# HELPERS
# ======================================================
def _get_twofa_profile(user):
    """Get or create 2FA profile safely."""
    profile, _ = UserTwoFactor.objects.get_or_create(user=user)
    return profile


def _send_otp_email_sync(recipient_email: str, code: str, email_type: str):
    try:
        if email_type == "enable":
            subject = EMAIL_SUBJECT_ENABLE
            message = (
                f"Your verification code to enable Two-Factor Authentication is:\n\n"
                f"{code}\n\n"
                f"This code expires in 5 minutes."
            )
        else:
            subject = EMAIL_SUBJECT_LOGIN
            message = (
                f"Your login verification code is:\n\n"
                f"{code}\n\n"
                f"This code expires in 5 minutes."
            )

        send_mail(
            subject=subject,
            message=message,
            from_email=EMAIL_FROM,
            recipient_list=[recipient_email],
            fail_silently=False,
        )

    except Exception as e:
        print("❌ OTP email failed:", recipient_email)
        traceback.print_exc()



def send_otp_email_async(email: str, code: str, email_type: str):
    """
    🔥 CRITICAL FIX
    Email is sent in a background thread so request never blocks.
    """
    threading.Thread(
        target=_send_otp_email_sync,
        args=(email, code, email_type),
        daemon=True,
    ).start()


# ======================================================
# 1️⃣ SEND OTP TO ENABLE 2FA
# ======================================================
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def send_enable_code(request):
    try:
        user = request.user
        profile = _get_twofa_profile(user)

        code = profile.generate_code()

        send_otp_email_async(user.email, code, "enable")

        return Response(
            {"message": "Enable 2FA code sent to your email."},
            status=200,
        )

    except Exception as e:
        print("❌ send_enable_code failed:", str(e))
        traceback.print_exc()
        return Response(
            {"error": "Failed to send enable code"},
            status=500,
        )


# ======================================================
# 2️⃣ VERIFY OTP TO ENABLE 2FA
# ======================================================
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def verify_enable_code(request):
    try:
        user = request.user
        profile = _get_twofa_profile(user)

        code = request.data.get("code", "").strip()
        if not code:
            return Response({"error": "Code is required"}, status=400)

        if not profile.verify_code(code):
            return Response({"error": "Invalid or expired code"}, status=400)

        profile.two_factor_enabled = True
        profile.is_verified = False
        profile.last_verified = None
        profile.save()

        return Response(
            {"message": "Two-factor authentication enabled."},
            status=200,
        )

    except Exception as e:
        print("❌ verify_enable_code failed:", str(e))
        traceback.print_exc()
        return Response(
            {"error": "Failed to verify enable code"},
            status=500,
        )


# ======================================================
# 3️⃣ SEND LOGIN OTP
# ======================================================
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def send_2fa_code(request):
    try:
        user = request.user
        profile = _get_twofa_profile(user)

        if not profile.two_factor_enabled:
            return Response(
                {"error": "Two-factor authentication is not enabled"},
                status=400,
            )

        # Reset verification for this session
        profile.is_verified = False
        profile.last_verified = None
        profile.save(update_fields=["is_verified", "last_verified"])

        code = profile.generate_code()

        send_otp_email_async(user.email, code, "login")

        return Response(
            {"message": "Login verification code sent to your email."},
            status=200,
        )

    except Exception as e:
        print("❌ send_2fa_code failed:", str(e))
        traceback.print_exc()
        return Response(
            {"error": "Failed to send login verification code"},
            status=500,
        )


# ======================================================
# 4️⃣ VERIFY LOGIN OTP
# ======================================================
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def verify_2fa_code(request):
    try:
        user = request.user
        profile = _get_twofa_profile(user)

        code = request.data.get("code", "").strip()
        if not code:
            return Response({"error": "Code is required"}, status=400)

        if not profile.verify_code(code):
            return Response(
                {"error": "Invalid or expired verification code"},
                status=400,
            )

        # ✅ Login verified
        save_login_history(request, user, status="success")

        return Response(
            {"message": "Login verified successfully."},
            status=200,
        )

    except Exception as e:
        print("❌ verify_2fa_code failed:", str(e))
        traceback.print_exc()
        return Response(
            {"error": "Failed to verify login code"},
            status=500,
        )


# ======================================================
# 5️⃣ RECORD LOGIN (NO 2FA USERS)
# ======================================================
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def record_login(request):
    try:
        user = request.user
        profile = _get_twofa_profile(user)

        if profile.two_factor_enabled:
            return Response(
                {"error": "Two-factor authentication enabled. Verify OTP first."},
                status=400,
            )

        save_login_history(request, user, status="success")

        return Response(
            {"message": "Login recorded successfully."},
            status=200,
        )

    except Exception as e:
        print("❌ record_login failed:", str(e))
        traceback.print_exc()
        return Response(
            {"error": "Failed to record login"},
            status=500,
        )


# ======================================================
# 6️⃣ DISABLE 2FA
# ======================================================
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def disable_2fa(request):
    try:
        user = request.user
        profile = _get_twofa_profile(user)

        profile.two_factor_enabled = False
        profile.two_factor_code = None
        profile.two_factor_expiry = None
        profile.is_verified = False
        profile.last_verified = None
        profile.save()

        return Response(
            {"message": "Two-factor authentication disabled."},
            status=200,
        )

    except Exception as e:
        print("❌ disable_2fa failed:", str(e))
        traceback.print_exc()
        return Response(
            {"error": "Failed to disable 2FA"},
            status=500,
        )


# ======================================================
# 7️⃣ GET 2FA STATUS
# ======================================================
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_2fa_status(request):
    try:
        profile = _get_twofa_profile(request.user)

        return Response(
            {
                "two_factor_enabled": profile.two_factor_enabled,
                "is_verified": profile.is_verified,
            },
            status=200,
        )

    except Exception as e:
        print("❌ get_2fa_status failed:", str(e))
        traceback.print_exc()
        return Response(
            {"error": "Failed to fetch 2FA status"},
            status=500,
        )


# ======================================================
# 8️⃣ RESEND OTP
# ======================================================
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def resend_code(request):
    try:
        user = request.user
        profile = _get_twofa_profile(user)

        if not profile.two_factor_code:
            return Response(
                {"error": "No pending verification code"},
                status=400,
            )

        code = profile.generate_code()

        send_otp_email_async(user.email, code, "login")

        return Response(
            {"message": "Verification code resent to your email."},
            status=200,
        )

    except Exception as e:
        print("❌ resend_code failed:", str(e))
        traceback.print_exc()
        return Response(
            {"error": "Failed to resend verification code"},
            status=500,
        )
