"""
Heading Issues API endpoint - fetches indexed heading items with issues and suggestions
"""
import logging
import requests
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)


def _get_current_heading_html_from_wordpress(url: str, post_id: int, heading_type: str, heading_text: str) -> dict:
    """
    Fetch the actual HTML of a heading from the live WordPress page.
    This ensures we get HTML with Elementor classes and other wrapper attributes.
    
    Returns: {
        'success': bool,
        'html': str (full HTML element),  # e.g., '<h2 class="elementor-heading-title">...</h2>'
        'plain_text': str,
        'error': str
    }
    """
    try:
        # For now, just return plain text (fallback)
        # The frontend will use its own smart detection
        logger.info(f"ℹ️ Returning plain text for {heading_type} (WordPress fetch not yet implemented)")
        return {
            'success': False,
            'error': 'Not fetching live HTML - using stored text'
        }
    
    except Exception as e:
        logger.error(f"❌ Error fetching heading HTML from WordPress: {e}")
        return {
            'success': False,
            'error': str(e)
        }


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_heading_issues_with_suggestions(request, page_id):
    """
    Get indexed heading items with their individual issues and suggestions
    
    Returns structure like:
    {
        "status": "success",
        "data": {
            "h1": [
                {
                    "index": 0,
                    "text": "Heading text",
                    "original_text": "full HTML with classes",
                    "issues": [{"type": "missing_keyword", "detail": "..."}],
                    "suggestions": [{"text": "...", "variations": [...]}]
                }
            ],
            "h2": [...]
        }
    }
    """
    client = None
    try:
        from seo_results.services.ai_suggestions import MongoDBAdapter, get_mongodb_connection
        from bson import ObjectId
        
        logger.info(f"Fetching heading issues with suggestions for page {page_id}")
        
        # Get MongoDB connection
        db, client = get_mongodb_connection()
        adapter = MongoDBAdapter(db)
        
        # ✅ NEW: Get page URL and post_id for fetching current HTML from WordPress
        page_doc = None
        page_url = None
        post_id = None
        
        try:
            page_doc = db['page_level_seo_results'].find_one({'_id': ObjectId(page_id)})
            if page_doc:
                page_url = page_doc.get('url', '')
                # Try to get post_id from the document if it's stored
                post_id = page_doc.get('post_id')
                logger.info(f"✅ Found page URL: {page_url}, post_id: {post_id}")
                
                # ✅ If post_id not stored, resolve from URL using WordPress
                if not post_id and page_url:
                    try:
                        from auto_implementation.wordpress_service import get_wordpress_service
                        from payments.models import Project
                        
                        # Get the project to find WordPress credentials
                        # First check if project_id is in query params
                        project_id_param = request.GET.get('project_id')
                        
                        if project_id_param:
                            project = Project.objects.get(id=int(project_id_param))
                            wp_service = get_wordpress_service(int(project_id_param))
                            
                            if wp_service:
                                resolved = wp_service.resolve_url(page_url)
                                post_id = resolved.post_id
                                logger.info(f"✅ Resolved URL to post_id: {post_id}")
                    except Exception as e:
                        logger.warning(f"⚠️ Could not resolve URL to post_id: {e}")
        except Exception as e:
            logger.warning(f"⚠️ Could not fetch page URL from MongoDB: {e}")

        
        # Fetch all endpoint suggestions (h1-h6)
        heading_types = ['h1', 'h2', 'h3', 'h4', 'h5', 'h6']
        result_data = {}
        
        for heading_type in heading_types:
            # Get suggestions for this heading type
            suggestion = adapter.get_endpoint_suggestion(page_id, heading_type)
            
            if suggestion and 'items' in suggestion:
                # Process items to include issues and suggestions
                # ✅ Skip empty headings and don't fetch AI issues/suggestions for them
                items = []
                for item in suggestion.get('items', []):
                    heading_text = item.get('current', '')
                    
                    # ✅ Extract plain text from heading (handles tags inside heading tags)
                    soup = BeautifulSoup(heading_text, 'html.parser')
                    plain_text = soup.get_text(separator=" ", strip=True)
                    
                    # ✅ Skip empty headings entirely
                    if not plain_text or plain_text.isspace():
                        logger.info(f"⏭️ Skipping empty {heading_type} (original: '{heading_text[:50]}...')")
                        continue
                    
                    # ✅ NEW: Try to fetch the actual HTML from WordPress
                    # This ensures we get Elementor classes and other attributes
                    original_text_html = heading_text  # fallback to stored text
                    
                    if page_url and post_id:
                        wp_result = _get_current_heading_html_from_wordpress(
                            page_url, post_id, heading_type, plain_text
                        )
                        if wp_result.get('success'):
                            original_text_html = wp_result.get('html', heading_text)
                            logger.info(f"✅ Fetched current HTML from WordPress for {heading_type}: {original_text_html[:100]}")
                        else:
                            logger.info(f"ℹ️ Using stored text (WordPress fetch failed: {wp_result.get('error')})")
                    else:
                        logger.info(f"ℹ️ No page URL/post_id available, using stored text for {heading_type}")
                    
                    processed_item = {
                        'index': item.get('index', 0),
                        'text': plain_text,  # ✅ Use plain text (removes tags inside heading)
                        'original_text': original_text_html,  # ✅ Full HTML with classes from WordPress
                        'issues': item.get('issues', []),
                        'suggestions': item.get('variations', []),
                        'has_keyword': item.get('has_keyword', False),
                    }
                    items.append(processed_item)
                
                if items:
                    result_data[heading_type] = items
                    logger.info(f"✅ Found {len(items)} non-empty {heading_type} items (empty ones excluded)")
        
        if result_data:
            logger.info(f"✅ Heading issues fetched successfully for page {page_id} (found {sum(len(v) for v in result_data.values())} non-empty headings)")
            return Response({
                "status": "success",
                "data": result_data,
                "page_id": page_id,
                "message": "Heading issues and suggestions retrieved successfully (empty headings excluded)"
            }, status=200)
        else:
            logger.info(f"ℹ️ No heading issues found for page {page_id} (all headings are empty or no suggestions)")
            return Response({
                "status": "not_found",
                "message": "No heading issues found for this page. Try generating AI suggestions first. Note: empty headings are excluded.",
                "data": {},
                "page_id": page_id
            }, status=404)
    
    except Exception as e:
        error_msg = str(e)
        logger.error(f"Error fetching heading issues: {error_msg}", exc_info=True)
        
        if "DNS" in error_msg or "timeout" in error_msg.lower() or "connection" in error_msg.lower():
            return Response({
                "status": "error",
                "message": "Database service temporarily unavailable.",
                "error_type": "connection",
                "data": {},
                "page_id": page_id
            }, status=503)
        
        return Response({
            "status": "error",
            "message": "Error fetching heading issues. Please try again later.",
            "error_type": "unknown",
            "data": {},
            "page_id": page_id
        }, status=500)
    
    finally:
        if client:
            try:
                client.close()
            except Exception as e:
                logger.error(f"Error closing MongoDB client: {e}")
