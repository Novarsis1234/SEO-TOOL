# payments/permissions.py
"""
Permission classes for organization and 2FA verification.
"""

from rest_framework.permissions import BasePermission, SAFE_METHODS, IsAuthenticated
from .models import UserTwoFactor




# =====================================================================
# 2FA VERIFICATION PERMISSION (MAIN SECURITY GATE)
# =====================================================================
class TwoFAVerifiedPermission(BasePermission):
  

    # Paths that are allowed even without 2FA verification
    ALLOWED_2FA_PATHS = [
        "/api/2fa/status/",
        "/api/2fa/send-login/",
        "/api/2fa/verify-login/",
        "/api/2fa/send-enable/",
        "/api/2fa/verify-enable/",
        "/api/2fa/resend-code/",
    ]

    def has_permission(self, request, view):
        user = request.user

        # Must be authenticated
        if not user or not user.is_authenticated:
            return False

        # Get user's 2FA profile
        try:
            twofa_profile = user.twofa
        except UserTwoFactor.DoesNotExist:
            # No 2FA profile → allow access
            return True

        # ✅ 2FA NOT enabled → allow all access
        if not twofa_profile.two_factor_enabled:
            print(f"✅ 2FA disabled for {user.email} → Access allowed")
            return True

        # ✅ 2FA enabled AND verified → allow all access
        if twofa_profile.is_verified:
            print(f"✅ 2FA verified for {user.email} → Access allowed")
            return True

        # ❌ 2FA enabled but NOT verified → only allow 2FA endpoints
        is_2fa_endpoint = any(
            request.path.startswith(path) for path in self.ALLOWED_2FA_PATHS
        )

        if not is_2fa_endpoint:
            print(
                f"❌ 2FA not verified for {user.email} → "
                f"Access denied to {request.path}"
            )
            return False

        print(f"✅ 2FA endpoint allowed for {user.email}")
        return True

