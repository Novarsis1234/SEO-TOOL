from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.response import Response
from rest_framework.permissions import AllowAny
from aio_backend.middleware.firebase_auth import FirebaseAuthentication
from payments.models import Project
from .models import PluginConnection
import logging

logger = logging.getLogger(__name__)


@api_view(['POST'])
@authentication_classes([FirebaseAuthentication])
@permission_classes([AllowAny])
def save_wordpress_credentials(request):
    """
    Save WordPress connection credentials for a project
    
    POST /api/auto-implementation/plugin-connection/save-credentials/
    {
        "project_id": 3,
        "site_url": "https://example.com",
        "api_key": "your-api-key"
    }
    """
    # Manual authentication check
    if not request.user or not request.user.is_authenticated:
        logger.warning(f"Unauthenticated attempt to save WordPress credentials. User: {request.user}")
        return Response({
            'success': False,
            'error': 'Authentication required'
        }, status=401)
    
    project_id = request.data.get('project_id')
    site_url = request.data.get('site_url', '').strip()
    api_key = request.data.get('api_key', '').strip()
    
    if not all([project_id, site_url, api_key]):
        return Response({
            'success': False,
            'error': 'project_id, site_url, and api_key are required'
        }, status=400)
    
    try:
        # Get or create the project (ensure user owns it)
        project = Project.objects.get(id=project_id, user=request.user)
        
        # Create or update the plugin connection
        connection, created = PluginConnection.objects.update_or_create(
            project=project,
            defaults={
                'site_url': site_url,
                'api_key': api_key,
                'is_active': True
            }
        )
        
        logger.info(f"✅ WordPress credentials {'created' if created else 'updated'} for project {project_id}")
        
        return Response({
            'success': True,
            'message': 'WordPress credentials saved successfully',
            'project_id': project_id,
            'site_url': site_url,
            'is_active': connection.is_active
        }, status=201 if created else 200)
        
    except Project.DoesNotExist:
        logger.warning(f'Project {project_id} not found or user not authorized')
        return Response({
            'success': False,
            'error': 'Project not found or access denied'
        }, status=404)
    except Exception as e:
        logger.error(f'Error saving WordPress credentials: {e}', exc_info=True)
        return Response({
            'success': False,
            'error': f'Failed to save credentials: {str(e)}'
        }, status=500)
