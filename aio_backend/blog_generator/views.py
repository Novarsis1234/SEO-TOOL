"""
API views for blog generator
- generate/ - Generate blog content
- search-images/ - Search Pixabay images
- create-action/ - Create ActionQueue entry for WordPress
- wp/pending-actions/ - WordPress plugin polls this
- wp/mark-complete/ - WordPress plugin marks action complete
"""

import os
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from django.conf import settings
from django.utils import timezone
from django.shortcuts import get_object_or_404
from payments.models import Project
from auto_implementation.models import PluginConnection

from .models import ActionQueue
from .serializers import (
    ActionQueueSerializer,
    BlogGenerateRequestSerializer,
    ImageSearchRequestSerializer,
    CreateBlogActionRequestSerializer,
    MarkCompleteRequestSerializer,
)
from .services import (
    ResearchRouter,
    TavilyResearcher,
    BlogPlanner,
    ContentWriter,
    UserControlledImageService,
)

import logging
logger = logging.getLogger(__name__)


# ============================================================
# BLOG GENERATION ENDPOINT
# ============================================================

@api_view(['GET', 'POST'])
@permission_classes([AllowAny])
def generate_blog(request):
    """
    Generate blog content with AI
   
    POST /api/blog/generate/
    {
        "topic": "AI in healthcare",
        "audience": "professionals",
        "goal": "educate",
        "tone": "professional",
        "length": "medium",
        "keywords": ["AI", "healthcare"],
        "notes": ""
    }
    """
    if request.method == 'GET':
        return Response({
            'message': 'This endpoint generates blog content. Use POST to generate.',
            'example_payload': {
                'topic': 'Future of AI',
                'audience': 'Developers',
                'goal': 'Educate',
                'tone': 'Professional',
                'length': 'medium'
            }
        })
   
    serializer = BlogGenerateRequestSerializer(data=request.data)
    if not serializer.is_valid():
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
   
    data = serializer.validated_data
   
    try:
        # Get API keys from settings
        groq_api_key = getattr(settings, 'GROQ_API_KEY', os.getenv('GROQ_API_KEY'))
        tavily_api_key = getattr(settings, 'TAVILY_API_KEY', os.getenv('TAVILY_API_KEY'))
       
        if not groq_api_key:
            return Response(
                {'error': 'GROQ_API_KEY not configured'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
       
        # Phase 1: Research Router
        router = ResearchRouter(groq_api_key)
        decision = router.decide_research(
            topic=data['topic'],
            goal=data['goal'],
            audience=data['audience']
        )
       
        # Phase 2: Web Research (if needed)
        research_sources = []
        if decision['needs_research'] and tavily_api_key:
            researcher = TavilyResearcher(tavily_api_key)
            research_sources = researcher.search(
                queries=decision.get('queries', []),
                max_results=5
            )
       
        # Phase 3: Create Plan
        planner = BlogPlanner(groq_api_key)
        plan = planner.create_plan(
            topic=data['topic'],
            audience=data['audience'],
            goal=data['goal'],
            tone=data['tone'],
            length=data['length'],
            keywords=data.get('keywords', []),
            research_sources=research_sources,
            notes=data.get('notes', '')
        )
       
        # Phase 4: Write Content
        writer = ContentWriter(groq_api_key)
        content = writer.write_content(
            plan=plan,
            topic=data['topic'],
            research_sources=research_sources
        )
       
        # Build sources list
        sources = []
        for src in research_sources:
            sources.append({
                'title': src.title,
                'url': src.url,
                'snippet': src.snippet
            })
       
        return Response({
            'success': True,
            'blog': {
                'title': plan.title,
                'seo_title': plan.seo_title,
                'meta_description': plan.meta_description,
                'content': content,
                'audience': plan.audience,
                'tone': plan.tone,
                'word_count': len(content.split()),
                'sections_count': len(plan.sections),
                'sources': sources,
            },
            'research_mode': decision['mode'],
            'sources_used': len(sources)
        })
       
    except Exception as e:
        logger.error(f"Blog generation error: {str(e)}")
        return Response(
            {'error': str(e)},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )


# ============================================================
# IMAGE SEARCH ENDPOINT
# ============================================================

@api_view(['POST'])
@permission_classes([AllowAny])
def search_images(request):
    """
    Search for images on Pixabay
   
    POST /api/blog/search-images/
    {
        "keyword": "artificial intelligence",
        "count": 10
    }
    """
    if request.method != 'POST':
        return Response({'error': 'Method not allowed'}, status=status.HTTP_405_METHOD_NOT_ALLOWED)
   
    serializer = ImageSearchRequestSerializer(data=request.data)
    if not serializer.is_valid():
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
   
    data = serializer.validated_data
    keyword = data['keyword']
    count = data['count']
    print(f"\n🔍 [search_images] Received request: keyword='{keyword}', count={count}")
   
    try:
        pixabay_api_key = getattr(settings, 'PIXABAY_API_KEY', os.getenv('PIXABAY_API_KEY'))
       
        if not pixabay_api_key:
            print("❌ [search_images] PIXABAY_API_KEY not configured")
            return Response(
                {'error': 'PIXABAY_API_KEY not configured'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
       
        image_service = UserControlledImageService(pixabay_api_key)
        images = image_service.search_images(
            keyword=keyword,
            count=count
        )
        
        images_dict = [img.dict() for img in images]
        print(f"✅ [search_images] Returning {len(images_dict)} images")
        if images_dict:
            print(f"📸 [search_images] First image: {images_dict[0]}")
       
        return Response({
            'success': True,
            'images': images_dict,
            'count': len(images_dict)
        })
       
    except Exception as e:
        print(f"❌ [search_images] Error: {str(e)}")
        logger.error(f"Image search error: {str(e)}")
        return Response(
            {'error': str(e)},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )


# ============================================================
# CREATE BLOG ACTION (Queue for WordPress)
# ============================================================

@api_view(['POST'])
@permission_classes([AllowAny])
def create_blog_action(request):
    """
    Create an ActionQueue entry for WordPress plugin to poll
   
    POST /api/blog/create-action/
    {
        "project_id": 123,
        "action_type": "create_blog_post",
        "payload": {
            "title": "Blog Title",
            "content": "<p>HTML content...</p>",
            "se o_title": "SEO Title",
            "meta_description": "Meta description",
            "categories": ["Tech"],
            "tags": ["AI"],
            "custom_color": "#667eea",
            "featured_image_url": "https://...",
            "status": "publish"
        }
    }
    """
   
    serializer = CreateBlogActionRequestSerializer(data=request.data)
    if not serializer.is_valid():
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
   
    data = serializer.validated_data
   
    try:
        project = get_object_or_404(Project, id=data['project_id'])
       
        # Check if plugin is connected
        connection = PluginConnection.objects.filter(
            project=project,
            is_active=True
        ).first()
       
        if not connection:
            return Response(
                {'error': 'WordPress plugin not connected for this project'},
                status=status.HTTP_400_BAD_REQUEST
            )
       
        # Create action queue entry
        action = ActionQueue.objects.create(
            project=project,
            action_type=data['action_type'],
            status='pending',
            payload=data['payload']
        )
       
        logger.info(f"✅ Blog action created: ID={action.id}, Project={project.id}")
       
        return Response({
            'success': True,
            'action_id': action.id,
            'status': 'pending',
            'message': 'Blog queued for publishing. WordPress plugin will process it shortly.'
        })
       
    except Exception as e:
        logger.error(f"Create action error: {str(e)}")
        return Response(
            {'error': str(e)},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )


# ============================================================
# WORDPRESS PLUGIN: POLL PENDING ACTIONS
# ============================================================

@api_view(['GET'])
@permission_classes([AllowAny])
def get_pending_actions(request):
    """
    WordPress plugin polls this endpoint for pending blog actions
   
    GET /api/blog/wp/pending-actions/?api_key=xxx
    """
   
    api_key = request.query_params.get('api_key')
   
    if not api_key:
        return Response(
            {'error': 'api_key required'},
            status=status.HTTP_400_BAD_REQUEST
        )
   
    try:
        # Find project by API key
        connection = PluginConnection.objects.filter(
            api_key=api_key,
            is_active=True
        ).first()
       
        if not connection:
            return Response(
                {'error': 'Invalid API key'},
                status=status.HTTP_401_UNAUTHORIZED
            )
       
        # Get pending actions for this project
        pending_actions = ActionQueue.objects.filter(
            project=connection.project,
            status='pending'
        ).order_by('created_at')[:10]  # Max 10 at a time
       
        actions_data = []
        for action in pending_actions:
            actions_data.append({
                'action_id': action.id,
                'action_type': action.action_type,
                'payload': action.payload,
                'created_at': action.created_at.isoformat()
            })
       
        logger.info(f"📡 Plugin poll: {len(actions_data)} pending actions for project {connection.project.id}")
       
        return Response({
            'actions': actions_data
        })
       
    except Exception as e:
        logger.error(f"Get pending actions error: {str(e)}")
        return Response(
            {'error': str(e)},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )


# ============================================================
# WORDPRESS PLUGIN: MARK ACTION COMPLETE
# ============================================================

@api_view(['POST'])
@permission_classes([AllowAny])
def mark_action_complete(request):
    """
    WordPress plugin calls this after creating/updating blog post
   
    POST /api/blog/wp/mark-complete/
    {
        "api_key": "xxx",
        "action_id": 123,
        "success": true,
        "wordpress_post_id": 456,
        "wordpress_post_url": "https://site.com/post/",
        "error_message": ""
    }
    """
   
    serializer = MarkCompleteRequestSerializer(data=request.data)
    if not serializer.is_valid():
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
   
    data = serializer.validated_data
    api_key = request.data.get('api_key')
   
    if not api_key:
        return Response(
            {'error': 'api_key required'},
            status=status.HTTP_400_BAD_REQUEST
        )
   
    try:
        # Verify API key
        connection = PluginConnection.objects.filter(
            api_key=api_key,
            is_active=True
        ).first()
       
        if not connection:
            return Response(
                {'error': 'Invalid API key'},
                status=status.HTTP_401_UNAUTHORIZED
            )
       
        # Get action
        action = get_object_or_404(ActionQueue, id=data['action_id'])
       
        # Update action status
        if data['success']:
            action.status = 'completed'
            action.wordpress_post_id = data.get('wordpress_post_id')
            action.wordpress_post_url = data.get('wordpress_post_url')
            action.completed_at = timezone.now()
           
            logger.info(f"✅ Action {action.id} completed: WP Post ID={action.wordpress_post_id}")
        else:
            action.status = 'failed'
            action.error_message = data.get('error_message', 'Unknown error')
           
            logger.error(f"❌ Action {action.id} failed: {action.error_message}")
       
        action.save()
       
        return Response({
            'success': True,
            'message': 'Action status updated'
        })
       
    except Exception as e:
        logger.error(f"Mark complete error: {str(e)}")
        return Response(
            {'error': str(e)},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )


# ============================================================
# CHECK ACTION STATUS (for React frontend)
# ============================================================

@api_view(['GET'])
@permission_classes([AllowAny])
def get_action_status(request, action_id):
    """
    Check status of a blog action
   
    GET /api/blog/status/{action_id}/
    """
   
    try:
        action = get_object_or_404(ActionQueue, id=action_id)
       
        return Response({
            'action_id': action.id,
            'status': action.status,
            'wordpress_post_id': action.wordpress_post_id,
            'wordpress_post_url': action.wordpress_post_url,
            'error_message': action.error_message,
            'created_at': action.created_at,
            'completed_at': action.completed_at
        })
       
    except Exception as e:
        return Response(
            {'error': str(e)},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )
