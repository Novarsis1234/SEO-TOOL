from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from django.contrib.auth import get_user_model
from payments.models import PasswordResetOTP
from payments.serializers import (
    PasswordResetRequestSerializer,
    PasswordResetVerifySerializer,
    PasswordResetConfirmSerializer
)
from payments.utils import generate_otp, send_otp_email
from django.utils import timezone

User = get_user_model()


# -------------------------------------------------
# FORGOT PASSWORD - STEP 1: REQUEST OTP
# -------------------------------------------------
@api_view(["POST"])
@permission_classes([AllowAny])  # ✅ Allow unauthenticated access
def forgot_password_request(request):
    """
    Send OTP to user's email for password reset.
    
    POST /api/password/forgot/request/
    Body: {
        "email": "user@example.com"
    }
    
    Response: {
        "message": "OTP sent to your email"
    }
    """
    serializer = PasswordResetRequestSerializer(data=request.data)
    
    if not serializer.is_valid():
        return Response({"error": serializer.errors}, status=400)
    
    email = serializer.validated_data["email"]
    
    try:
        user = User.objects.get(email=email)
    except User.DoesNotExist:
        # Don't reveal if user exists or not for security
        return Response({
            "message": "If this email is registered, you will receive a password reset code"
        }, status=200)
    
    # Generate OTP
    otp = generate_otp()
    
    # Delete any existing OTP for this user
    PasswordResetOTP.objects.filter(user=user).delete()
    
    # Create new OTP
    PasswordResetOTP.objects.create(
        user=user,
        otp=otp,
    )
    
    # Send OTP via email
    try:
        send_otp_email(email, otp)
        print(f"[FORGOT PASSWORD] OTP sent to {email}: {otp}")
    except Exception as e:
        print(f"[FORGOT PASSWORD] Failed to send email: {e}")
        return Response({"error": "Failed to send email"}, status=500)
    
    return Response({
        "message": "Password reset code sent to your email"
    }, status=200)


# -------------------------------------------------
# FORGOT PASSWORD - STEP 2: VERIFY OTP
# -------------------------------------------------
@api_view(["POST"])
@permission_classes([AllowAny])  # ✅ Allow unauthenticated access
def forgot_password_verify_otp(request):
    """
    Verify OTP for password reset.
    
    POST /api/password/forgot/verify/
    Body: {
        "email": "user@example.com",
        "otp": "123456"
    }
    
    Response: {
        "message": "OTP verified successfully",
        "verified": true
    }
    """
    serializer = PasswordResetVerifySerializer(data=request.data)
    
    if not serializer.is_valid():
        return Response({"error": serializer.errors}, status=400)
    
    email = serializer.validated_data["email"]
    otp = serializer.validated_data["otp"]
    
    try:
        user = User.objects.get(email=email)
    except User.DoesNotExist:
        return Response({"error": "Invalid email"}, status=400)
    
    try:
        otp_record = PasswordResetOTP.objects.get(user=user, otp=otp)
    except PasswordResetOTP.DoesNotExist:
        return Response({"error": "Invalid OTP"}, status=400)
    
    # Check if OTP is expired (10 minutes)
    if otp_record.is_expired():
        otp_record.delete()
        return Response({"error": "OTP has expired. Please request a new one"}, status=400)
    
    # Mark OTP as verified
    otp_record.is_verified = True
    otp_record.save()
    
    print(f"[FORGOT PASSWORD] OTP verified for {email}")
    
    return Response({
        "message": "OTP verified successfully",
        "verified": True
    }, status=200)


# -------------------------------------------------
# FORGOT PASSWORD - STEP 3: RESET PASSWORD
# -------------------------------------------------
@api_view(["POST"])
@permission_classes([AllowAny])  # ✅ Allow unauthenticated access
def forgot_password_confirm(request):
    """
    Reset password after OTP verification.
    
    POST /api/password/forgot/confirm/
    Body: {
        "email": "user@example.com",
        "new_password": "newpass123"
    }
    
    Response: {
        "message": "Password reset successfully"
    }
    """
    serializer = PasswordResetConfirmSerializer(data=request.data)
    
    if not serializer.is_valid():
        return Response({"error": serializer.errors}, status=400)
    
    email = serializer.validated_data["email"]
    new_password = serializer.validated_data["new_password"]
    
    try:
        user = User.objects.get(email=email)
    except User.DoesNotExist:
        return Response({"error": "Invalid email"}, status=400)
    
    try:
        otp_record = PasswordResetOTP.objects.get(user=user, is_verified=True)
    except PasswordResetOTP.DoesNotExist:
        return Response({
            "error": "OTP not verified. Please verify OTP first"
        }, status=400)
    
    # Check if OTP is still valid
    if otp_record.is_expired():
        otp_record.delete()
        return Response({
            "error": "OTP has expired. Please request a new one"
        }, status=400)
    
    # Update password
    user.set_password(new_password)
    user.save()
    
    # Delete OTP record after successful password reset
    otp_record.delete()
    
    print(f"[FORGOT PASSWORD] Password reset successfully for {email}")
    
    return Response({
        "message": "Password reset successfully! You can now login with your new password"
    }, status=200)


# -------------------------------------------------
# WEB VIEW FOR PASSWORD RESET (Browser Support)
# -------------------------------------------------
@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def web_password_reset_view(request):
    """
    Serve HTML form for password reset and handle submission.
    This allows users to reset password via browser if app not installed.
    """
    from django.http import HttpResponse
    
    email = request.GET.get("email", "") or request.POST.get("email", "")
    otp = request.GET.get("otp", "") or request.POST.get("otp", "")
    message = ""
    error = ""
    success = False
    
    if request.method == "POST":
        new_password = request.POST.get("new_password")
        confirm_password = request.POST.get("confirm_password")
        
        if new_password != confirm_password:
            error = "Passwords do not match"
        else:
            try:
                user = User.objects.get(email=email)
                # Find valid OTP (not verified yet for this flow, or verified?)
                # We check directly against OTP record
                otp_record = PasswordResetOTP.objects.get(user=user, otp=otp)
                
                if otp_record.is_expired():
                    error = "Authorization code expired. Please request a new one."
                else:
                    user.set_password(new_password)
                    user.save()
                    otp_record.delete()
                    success = True
                    message = "Password reset successfully! You can now login in the app."
            except User.DoesNotExist:
                error = "Invalid email address."
            except PasswordResetOTP.DoesNotExist:
                error = "Invalid verification code."
            except Exception as e:
                error = f"Error: {str(e)}"

    html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Reset Password - SEO UP Rank</title>
        <style>
            body {{ font-family: 'Segoe UI', sans-serif; background: #f4f7fa; display: flex; justify-content: center; align-items: center; height: 100vh; margin: 0; }}
            .card {{ background: white; padding: 2rem; border-radius: 12px; box-shadow: 0 4px 12px rgba(0,0,0,0.1); width: 100%; max-width: 400px; }}
            h2 {{ color: #333; text-align: center; margin-bottom: 1.5rem; }}
            .form-group {{ margin-bottom: 1rem; }}
            label {{ display: block; margin-bottom: 0.5rem; color: #666; font-size: 0.9rem; }}
            input {{ width: 100%; padding: 0.75rem; border: 1px solid #ddd; border-radius: 6px; box-sizing: border-box; font-size: 1rem; }}
            button {{ width: 100%; padding: 0.75rem; background: linear-gradient(135deg, #008300, #006600); color: white; border: none; border-radius: 6px; font-weight: bold; cursor: pointer; font-size: 1rem; margin-top: 1rem; }}
            button:hover {{ opacity: 0.9; }}
            .alert {{ padding: 0.75rem; border-radius: 6px; margin-bottom: 1rem; font-size: 0.9rem; }}
            .alert-error {{ background: #ffebee; color: #c62828; }}
            .alert-success {{ background: #e8f5e9; color: #2e7d32; }}
            .hidden {{ display: none; }}
        </style>
    </head>
    <body>
        <div class="card">
            <h2>Reset Password</h2>
            
            {'<div class="alert alert-success">' + message + '</div>' if message else ''}
            {'<div class="alert alert-error">' + error + '</div>' if error else ''}
            
            <form method="POST" class="{ 'hidden' if success else '' }">
                <input type="hidden" name="email" value="{email}">
                <input type="hidden" name="otp" value="{otp}">
                
                <div class="form-group">
                    <label>New Password</label>
                    <input type="password" name="new_password" required minlength="6" placeholder="Enter new password">
                </div>
                
                <div class="form-group">
                    <label>Confirm Password</label>
                    <input type="password" name="confirm_password" required minlength="6" placeholder="Confirm new password">
                </div>
                
                <button type="submit">Reset Password</button>
            </form>
            
            <div class="{ '' if success else 'hidden' }" style="text-align: center;">
                <p>Your password has been updated.</p>
                <p>Please open the SEO UP Rank app to login.</p>
            </div>
        </div>
    </body>
    </html>
    """
    return HttpResponse(html)
