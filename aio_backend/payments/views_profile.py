# payments/views_profile.py
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import IsAuthenticated
from django.views.decorators.csrf import csrf_exempt
from rest_framework.response import Response
from rest_framework import status
from django.core.files.storage import default_storage
from django.core.files.base import ContentFile
import os
import uuid
from pymongo import MongoClient
from django.conf import settings

# MongoDB connection
client = MongoClient(settings.MONGODB_URI)
db = client[settings.MONGO_DB_NAME]
users_collection = db['users']


import firebase_admin
from firebase_admin import auth as firebase_auth
from firebase_admin import firestore
from .models import AccountDeletionRequest
from django.contrib.auth import get_user_model

User = get_user_model()


@csrf_exempt
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def update_profile(request):
    """
    Update user profile including profile picture
    Expected fields:
    - firebase_uid: User's Firebase UID (required)
    - first_name: User's first name (optional)
    - last_name: User's last name (optional)
    - phone_number: User's phone number (optional)
    - profile_picture: Image file (optional)
    """
    try:
        firebase_uid = request.data.get('firebase_uid') or getattr(request.user, 'username', None)
        
        if not firebase_uid:
            return Response(
                {'error': 'firebase_uid is required'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Find user in MongoDB
        user = users_collection.find_one({'uuid': firebase_uid})
        
        # Prepare update data
        update_data = {}
        
        # If user doesn't exist in MongoDB, we will create it
        if not user:
            # We can get email from the authenticated request.user (Django user)
            update_data['email'] = request.user.email
            update_data['uuid'] = firebase_uid
            # Set defaults if not provided
            update_data['firstName'] = ''
            update_data['lastName'] = ''
            update_data['phoneNumber'] = ''
            update_data['profilePictureUrl'] = ''
        
        # Update text fields if provided
        if 'first_name' in request.data:
            update_data['firstName'] = request.data['first_name']
        
        if 'last_name' in request.data:
            update_data['lastName'] = request.data['last_name']
        
        if 'phone_number' in request.data:
            update_data['phoneNumber'] = request.data['phone_number']
        
        # Handle profile picture upload
        if 'profile_picture' in request.FILES:
            profile_picture = request.FILES['profile_picture']
            
            # Generate unique filename
            ext = os.path.splitext(profile_picture.name)[1]
            filename = f"profile_{firebase_uid}_{uuid.uuid4()}{ext}"
            
            # Save file
            file_path = default_storage.save(
                f'profile_pictures/{filename}',
                ContentFile(profile_picture.read())
            )
            
            # Get the full URL
            profile_picture_url = request.build_absolute_uri(
                default_storage.url(file_path)
            )
            
            update_data['profilePictureUrl'] = profile_picture_url
        
        # Update user in MongoDB
        if update_data:
            users_collection.update_one(
                {'uuid': firebase_uid},
                {'$set': update_data},
                upsert=True
            )
        
        # Fetch updated user data
        updated_user = users_collection.find_one({'uuid': firebase_uid})
        
        # Prepare response
        response_data = {
            'success': True,
            'message': 'Profile updated successfully',
            'user': {
                'uuid': updated_user.get('uuid'),
                'email': updated_user.get('email'),
                'firstName': updated_user.get('firstName'),
                'lastName': updated_user.get('lastName'),
                'phoneNumber': updated_user.get('phoneNumber'),
                'profilePictureUrl': updated_user.get('profilePictureUrl', ''),
            }
        }
        
        return Response(response_data, status=status.HTTP_200_OK)
        
    except Exception as e:
        return Response(
            {'error': str(e)},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_profile(request):
    """
    Get user profile by Firebase UID
    Query parameter: firebase_uid
    """
    try:
        firebase_uid = request.query_params.get('firebase_uid')
        
        if not firebase_uid:
            return Response(
                {'error': 'firebase_uid is required'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Find user in MongoDB
        user = users_collection.find_one({'uuid': firebase_uid})
        
        if not user:
            # Fallback to Django User (request.user)
            django_user = request.user
            return Response({
                'success': True,
                'user': {
                    'uuid': firebase_uid,
                    'email': django_user.email,
                    'firstName': '', # We don't have it in SQL yet if it was only in MongoDB
                    'lastName': '',
                    'phoneNumber': '',
                    'profilePictureUrl': '',
                }
            }, status=status.HTTP_200_OK)
        
        # Prepare response
        response_data = {
            'success': True,
            'user': {
                'uuid': user.get('uuid'),
                'email': user.get('email'),
                'firstName': user.get('firstName'),
                'lastName': user.get('lastName'),
                'phoneNumber': user.get('phoneNumber'),
                'profilePictureUrl': user.get('profilePictureUrl', ''),
            }
        }
        
        return Response(response_data, status=status.HTTP_200_OK)
        
    except Exception as e:
        return Response(
            {'error': str(e)},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@csrf_exempt
@api_view(['POST'])
def delete_account(request):
    """
    Delete user account
    - Verifies Firebase ID Token
    - Stores deletion reason
    - Deletes from Firebase Auth
    - Deletes from PostgreSQL
    - Deletes from MongoDB
    """
    try:
        # 1. Verify Authorization Header
        auth_header = request.headers.get('Authorization')
        if not auth_header or not auth_header.startswith('Bearer '):
            return Response(
                {'error': 'Missing or invalid Authorization header'}, 
                status=status.HTTP_401_UNAUTHORIZED
            )
        
        id_token = auth_header.split(' ')[1]
        
        try:
            # Verify the token with Firebase
            decoded_token = firebase_auth.verify_id_token(id_token)
            firebase_uid = decoded_token['uid']
            email = decoded_token.get('email', '')
        except Exception as e:
            return Response(
                {'error': f'Invalid ID token: {str(e)}'}, 
                status=status.HTTP_401_UNAUTHORIZED
            )

        # 2. Get Request Data
        reason = request.data.get('reason')
        other_feedback = request.data.get('other_feedback')

        # 3. Store Deletion Request (Log it before deleting user)
        try:
            AccountDeletionRequest.objects.create(
                user_email=email,
                user_uuid=firebase_uid,
                reason=reason,
                other_feedback=other_feedback
            )
        except Exception as e:
            print(f"Error logging deletion request: {e}")

        # 4. Delete from Firebase Auth & Firestore
        try:
            # Delete from Authentication
            firebase_auth.delete_user(firebase_uid)
            print(f"✅ User {firebase_uid} deleted from Firebase Auth")
            
            # Delete from Firestore (if used)
            try:
                db_firestore = firestore.client()
                # Assuming 'users' collection stores user data by firebase_uid
                db_firestore.collection('users').document(firebase_uid).delete()
                print(f"✅ User {firebase_uid} deleted from Firestore")
            except Exception as fs_e:
                 print(f"⚠️ Error deleting from Firestore (or not used): {fs_e}")

        except firebase_auth.UserNotFoundError:
            print(f"⚠️ User {firebase_uid} not found in Firebase Auth (might already be deleted)")
        except Exception as e:
            print(f"❌ Error deleting from Firebase Auth: {e}")
            # We continue even if Firebase fails, to ensure local cleanup

        # 5. Delete from MongoDB
        try:
            result = users_collection.delete_one({'uuid': firebase_uid})
            if result.deleted_count > 0:
                print(f"✅ User {firebase_uid} deleted from MongoDB")
            else:
                print(f"⚠️ User {firebase_uid} not found in MongoDB")
        except Exception as e:
            print(f"❌ Error deleting from MongoDB: {e}")

        # 6. Delete from PostgreSQL (Django User)
        try:
            # Find by username (which we usually set to firebase_uid) or email
            user = User.objects.filter(username=firebase_uid).first()
            if not user and email:
                 user = User.objects.filter(email=email).first()
            
            if user:
                user.delete()
                print(f"✅ User {user.email} deleted from PostgreSQL")
            else:
                print(f"⚠️ User not found in PostgreSQL")
        except Exception as e:
             print(f"❌ Error deleting from PostgreSQL: {e}")

        return Response({
            'success': True, 
            'message': 'Account and data deleted successfully'
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response(
            {'error': str(e)},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )