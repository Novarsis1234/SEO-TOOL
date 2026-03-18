from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from django.contrib.auth import get_user_model
from firebase_admin import auth as firebase_auth

from .serializers import ChangePasswordSerializer

User = get_user_model()


# -------------------------------------------------
# CHANGE PASSWORD (FOR LOGGED IN USERS)
# -------------------------------------------------
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def change_password(request):
    """
    Change password for authenticated user.
    Requires current password verification.
    
    POST /api/password/change/
    Body: {
        "current_password": "old123",
        "new_password": "new123",
        "confirm_password": "new123"
    }
    
    Note: Firebase-authenticated users need to set their Django password first.
    """
    print(f"[PASSWORD CHANGE] User: {request.user.email}")
    print(f"[PASSWORD CHANGE] User has usable password: {request.user.has_usable_password()}")
    print(f"[PASSWORD CHANGE] Request data keys: {list(request.data.keys())}")
    print(f"[PASSWORD CHANGE] Current password value: '{request.data.get('current_password', 'NOT PROVIDED')}'")
    
    serializer = ChangePasswordSerializer(data=request.data)
    
    if not serializer.is_valid():
        print(f"[PASSWORD CHANGE] Validation errors: {serializer.errors}")
        return Response({"error": str(serializer.errors)}, status=400)

    user = request.user
    current_password = serializer.validated_data["current_password"]
    new_password = serializer.validated_data["new_password"]

    print(f"[PASSWORD CHANGE] After validation - current_password: '{current_password}'")
    print(f"[PASSWORD CHANGE] User has usable password: {user.has_usable_password()}")

    # PRIORITY 1: Check if Firebase placeholder is sent (highest priority)
    if current_password == "firebase-initial-setup":
        print(f"[PASSWORD CHANGE] Firebase placeholder detected - allowing password set/reset")
        
        # Set Django password
        user.set_password(new_password)
        user.save()
        
        # CRITICAL: Also update Firebase password
        try:
            firebase_auth.update_user(
                user.username,  # Firebase UID
                password=new_password
            )
            print(f"[PASSWORD CHANGE] Firebase password updated successfully")
        except Exception as firebase_error:
            print(f"[PASSWORD CHANGE] Failed to update Firebase password: {firebase_error}")
            return Response({
                "error": f"Failed to update Firebase password: {str(firebase_error)}"
            }, status=500)
        
        # Verify Django password was saved
        user.refresh_from_db()
        password_check = user.check_password(new_password)
        print(f"[PASSWORD CHANGE] Django password set and verified: {password_check}")
        print(f"[PASSWORD CHANGE] User {user.email} can now login with email/password")
        
        return Response({
            "message": "Password updated successfully! You can now login with your new password.",
            "is_initial_setup": True
        }, status=200)
    
    # PRIORITY 2: Check if user has NO Django password (Firebase user without password)
    if not user.has_usable_password():
        print(f"[PASSWORD CHANGE] User has no Django password - setting initial password")
        
        # Set Django password
        user.set_password(new_password)
        user.save()
        
        # CRITICAL: Also update Firebase password
        try:
            firebase_auth.update_user(
                user.username,  # Firebase UID
                password=new_password
            )
            print(f"[PASSWORD CHANGE] Firebase password updated successfully")
        except Exception as firebase_error:
            print(f"[PASSWORD CHANGE] Failed to update Firebase password: {firebase_error}")
            return Response({
                "error": f"Failed to update Firebase password: {str(firebase_error)}"
            }, status=500)
        
        # Verify Django password was saved
        user.refresh_from_db()
        password_check = user.check_password(new_password)
        print(f"[PASSWORD CHANGE] Django password set and verified: {password_check}")
        print(f"[PASSWORD CHANGE] Initial password set successfully")
        
        return Response({
            "message": "Password set successfully! You can now login with email and password.",
            "is_initial_setup": True
        }, status=200)
    
    # PRIORITY 3: Verify current password for users with existing Django password
    if not user.check_password(current_password):
        print(f"[PASSWORD CHANGE] Current password incorrect for {user.email}")
        return Response({
            "error": "Current password is incorrect. If you signed in with Google, you may not have a password set yet. Contact support for assistance."
        }, status=400)

    # Set new Django password
    user.set_password(new_password)
    user.save()
    
    # CRITICAL: Also update Firebase password
    try:
        firebase_auth.update_user(
            user.username,  # Firebase UID
            password=new_password
        )
        print(f"[PASSWORD CHANGE] Firebase password updated successfully")
    except Exception as firebase_error:
        print(f"[PASSWORD CHANGE] Failed to update Firebase password: {firebase_error}")
        # Rollback Django password change
        user.set_password(current_password)
        user.save()
        return Response({
            "error": f"Failed to update Firebase password: {str(firebase_error)}"
        }, status=500)
    
    print(f"[PASSWORD CHANGE] Password changed successfully for {user.email}")
    return Response({"message": "Password changed successfully"}, status=200)

    return Response({"message": "Password changed successfully"})