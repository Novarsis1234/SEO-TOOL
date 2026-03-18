"""
Auth Provider Management Views
Handles detection and storage of authentication provider (Google vs Email-Password)
Implements industry best practices for multi-auth applications
"""

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response
from rest_framework import status
from django.contrib.auth import get_user_model
from firebase_admin import auth as firebase_auth
import logging

User = get_user_model()
logger = logging.getLogger(__name__)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def store_auth_provider(request):
    """
    Store the authentication provider for a user
    Called after successful login to track how user signed in
    """
    try:
        user = request.user
        auth_provider = request.data.get('auth_provider', 'unknown')
        
        # Validate provider
        if auth_provider not in ['google', 'password', 'unknown']:
            return Response({
                'error': 'Invalid auth provider'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        # Store in user profile or custom model
        # For now, we'll use Firebase custom claims
        try:
            firebase_auth.set_custom_user_claims(
                user.uid if hasattr(user, 'uid') else str(user.id),
                {'auth_provider': auth_provider}
            )
            logger.info(f"✅ Stored auth provider '{auth_provider}' for user {user.email}")
        except Exception as e:
            logger.warning(f"⚠️ Could not set Firebase custom claims: {e}")
        
        return Response({
            'success': True,
            'auth_provider': auth_provider
        })
        
    except Exception as e:
        logger.error(f"❌ Error storing auth provider: {e}")
        return Response({
            'error': str(e)
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_auth_provider(request):
    """
    Get the authentication provider for the current user
    """
    try:
        user = request.user
        
        # Try to get from Firebase custom claims
        try:
            firebase_user = firebase_auth.get_user(
                user.uid if hasattr(user, 'uid') else str(user.id)
            )
            custom_claims = firebase_user.custom_claims or {}
            auth_provider = custom_claims.get('auth_provider', 'unknown')
            
            return Response({
                'auth_provider': auth_provider
            })
        except Exception as e:
            logger.warning(f"⚠️ Could not get Firebase custom claims: {e}")
            return Response({
                'auth_provider': 'unknown'
            })
        
    except Exception as e:
        logger.error(f"❌ Error getting auth provider: {e}")
        return Response({
            'error': str(e)
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['POST'])
@permission_classes([AllowAny])
def check_login_method(request):
    """
    Check which authentication method should be used for an email
    This is called BEFORE login attempt to guide user to correct method
    
    Returns:
        - password_login_allowed: bool
        - auth_provider: 'google' | 'password' | 'unknown'
        - message: User-friendly message if wrong method attempted
    """
    try:
        email = request.data.get('email', '').strip().lower()
        
        if not email:
            return Response({
                'error': 'Email is required'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        # Check if user exists in Firebase
        try:
            firebase_user = firebase_auth.get_user_by_email(email)
            
            # Check provider data to determine sign-in method
            providers = [p.provider_id for p in firebase_user.provider_data]
            
            logger.info(f"🔍 Checking login method for {email}, providers: {providers}")
            
            # If user has Google provider
            if 'google.com' in providers:
                # Check if they also have password provider
                if 'password' in providers:
                    # User has both methods - allow password login
                    return Response({
                        'password_login_allowed': True,
                        'auth_provider': 'both',
                        'message': 'You can sign in with either Google or password'
                    })
                else:
                    # Google-only account
                    return Response({
                        'password_login_allowed': False,
                        'auth_provider': 'google',
                        'message': 'This account was created using Google Sign-In.\nPlease click "Continue with Google" to log in.'
                    })
            
            # If user has password provider
            elif 'password' in providers:
                return Response({
                    'password_login_allowed': True,
                    'auth_provider': 'password',
                    'message': ''
                })
            
            # Unknown provider
            else:
                logger.warning(f"⚠️ Unknown provider for {email}: {providers}")
                return Response({
                    'password_login_allowed': True,
                    'auth_provider': 'unknown',
                    'message': ''
                })
                
        except firebase_auth.UserNotFoundError:
            # User doesn't exist - allow them to try (will fail at Firebase level)
            logger.info(f"ℹ️ User not found: {email}")
            return Response({
                'password_login_allowed': True,
                'auth_provider': 'none',
                'message': ''
            })
        
    except Exception as e:
        logger.error(f"❌ Error checking login method: {e}")
        # On error, allow login attempt (fail-safe)
        return Response({
            'password_login_allowed': True,
            'auth_provider': 'unknown',
            'message': ''
        })


@api_view(['POST'])
@permission_classes([AllowAny])
def can_reset_password(request):
    """
    Check if password reset is available for an email
    Returns false for Google-only accounts
    """
    try:
        email = request.data.get('email', '').strip().lower()
        
        if not email:
            return Response({
                'error': 'Email is required'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            firebase_user = firebase_auth.get_user_by_email(email)
            providers = [p.provider_id for p in firebase_user.provider_data]
            
            # Password reset only available if user has password provider
            can_reset = 'password' in providers
            
            if not can_reset:
                message = 'Password reset is not available for Google Sign-In accounts.\nPlease use "Continue with Google" to log in.'
            else:
                message = ''
            
            return Response({
                'can_reset': can_reset,
                'auth_provider': 'google' if 'google.com' in providers else 'password',
                'message': message
            })
            
        except firebase_auth.UserNotFoundError:
            # User doesn't exist
            return Response({
                'can_reset': False,
                'auth_provider': 'none',
                'message': 'No account found with this email address.'
            })
        
    except Exception as e:
        logger.error(f"❌ Error checking password reset availability: {e}")
        return Response({
            'error': str(e)
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
