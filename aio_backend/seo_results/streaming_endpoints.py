# ===============================
# NEW STREAMING SEO ENDPOINTS
# ===============================
# These endpoints support the progressive UI flow where results appear one-by-one
# as backend analysis completes for each page

from rest_framework.decorators import api_view, permission_classes, authentication_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from payments.models import Project
from aio_backend.middleware.firebase_auth import FirebaseAuthentication
from .models import WebsitePage, SEOAnalysisResult
from concurrent.futures import ThreadPoolExecutor
import logging

logger = logging.getLogger(__name__)


def _get_project_for_user(user, project_id):
    """Get a project by ID, ensuring it belongs to the user."""
    try:
        project = Project.objects.get(id=project_id, user=user)
        return project, None
    except Project.DoesNotExist:
        return None, Response(
            {"error": "Project not found or you don't have access"},
            status=404
        )


@api_view(["POST"])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def start_seo_analysis(request):
    """
    Start async SEO analysis for selected pages.
    Returns immediately while backend processes pages in background.
    
    Body:
    {
        "page_ids": ["1", "2", "3"],
        "keyword": "optional keyword",
        "location": "US",
        "language": "en"
    }
    
    Returns:
    {
        "status": "success",
        "message": "Analysis started for 3 pages",
        "pages_queued": 3
    }
    """
    try:
        project_id = request.data.get("project_id")
        page_ids = request.data.get("page_ids", [])
        keyword = request.data.get("keyword", "")
        location = request.data.get("location", "US")
        language = request.data.get("language", "en")
        
        if not project_id:
            return Response(
                {"error": "project_id is required"},
                status=400
            )
        
        if not page_ids or len(page_ids) == 0:
            return Response(
                {"error": "page_ids list is required and cannot be empty"},
                status=400
            )
        
        # Validate project ownership
        project, err = _get_project_for_user(request.user, project_id)
        if err:
            return err
        
        # Convert page IDs to integers
        try:
            page_ids_int = [int(pid) for pid in page_ids]
        except (ValueError, TypeError):
            return Response(
                {"error": "Invalid page IDs - must be integers"},
                status=400
            )
        
        # Get all pages to analyze
        pages_to_analyze = WebsitePage.objects.filter(
            project=project,
            id__in=page_ids_int
        )
        
        if not pages_to_analyze.exists():
            return Response(
                {"error": "No matching pages found for analysis"},
                status=404
            )
        
        # Mark all pages as pending
        pages_to_analyze.update(
            seo_analysis_status="pending",
            seo_analysis_keyword=keyword,
            seo_analysis_location=location,
            seo_analysis_language=language
        )
        
        logger.info(
            f"✅ SEO Analysis queued for {pages_to_analyze.count()} pages - "
            f"project_id={project_id}, keyword={keyword}, location={location}"
        )
        
        # Start analysis in background (non-blocking)
        _queue_page_analyses(project, pages_to_analyze, keyword, location, language)
        
        return Response({
            "status": "success",
            "message": f"Analysis started for {pages_to_analyze.count()} pages",
            "pages_queued": pages_to_analyze.count(),
            "keyword": keyword,
            "location": location
        }, status=200)
        
    except Exception as e:
        logger.error(f"❌ Error starting SEO analysis: {str(e)}", exc_info=True)
        return Response(
            {"error": f"Error starting analysis: {str(e)}"},
            status=500
        )


def _queue_page_analyses(project, pages, keyword, location, language):
    """
    Queue pages for analysis. Runs in background.
    Each page's analysis runs independently and updates results when complete.
    """
    def analyze_page(page):
        """Analyze a single page."""
        try:
            logger.info(f"🔄 Analyzing page {page.id}: {page.url}")
            
            # TODO: Call SEO API for this specific page
            # For now, simulate with dummy data
            result = {
                "overall_score": 75,
                "meta_description_score": 80,
                "headings_score": 70,
                "mobile_friendly_score": 85,
                "page_speed_score": 65,
                "keyword_optimization": 75,
                "analyzed_at": timezone.now().isoformat()
            }
            
            # Update page with result
            page.seo_analysis_result = result
            page.seo_analysis_status = "completed"
            page.save()
            
            logger.info(f"✅ Analysis complete for page {page.id}")
            return True
            
        except Exception as e:
            logger.error(f"❌ Error analyzing page {page.id}: {str(e)}")
            page.seo_analysis_status = "failed"
            page.save()
            return False
    
    # Start analyses in background with thread pool
    try:
        with ThreadPoolExecutor(max_workers=3) as executor:
            futures = [executor.submit(analyze_page, page) for page in pages]
            # Don't wait for completion - return immediately
    except Exception as e:
        logger.error(f"❌ Error queuing analyses: {str(e)}")


@api_view(["GET"])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def get_page_result(request, project_id, page_id):
    """
    Get SEO analysis result for a specific page.
    Returns 404 if result not ready yet (still analyzing).
    Returns the result object when ready.
    
    URL: /api/seo_results/projects/{project_id}/page-result/{page_id}/
    """
    try:
        # Validate project ownership
        project, err = _get_project_for_user(request.user, project_id)
        if err:
            return err
        
        # Get the page
        try:
            page = WebsitePage.objects.get(id=page_id, project=project)
        except WebsitePage.DoesNotExist:
            return Response(
                {"error": "Page not found"},
                status=404
            )
        
        # Check if analysis is complete
        if page.seo_analysis_status != "completed":
            # Not ready yet - return 404 so client knows to retry
            return Response(
                {"error": f"Analysis not ready yet. Status: {page.seo_analysis_status}"},
                status=404
            )
        
        # Return the result
        result = page.seo_analysis_result or {}
        
        # Calculate overall score using SeoScoreCalculator for consistency
        from seo_results.services import SeoScoreCalculator
        overall_score = 0
        if result:
            seo_content_data = result.get("seo_content_analysis")
            if seo_content_data:
                overall_score = SeoScoreCalculator.calculate_score('seo_content_analysis', seo_content_data)
            else:
                overall_score = result.get("overall_score", 0)
        
        return Response({
            "page_id": page.id,
            "url": page.url,
            "title": page.title or "Untitled",
            "status": "completed",
            "overall_score": overall_score,
            "meta_description_score": result.get("meta_description_score", 0),
            "headings_score": result.get("headings_score", 0),
            "mobile_friendly_score": result.get("mobile_friendly_score", 0),
            "page_speed_score": result.get("page_speed_score", 0),
            "full_result": result
        }, status=200)
        
    except Exception as e:
        logger.error(f"❌ Error fetching page result: {str(e)}", exc_info=True)
        return Response(
            {"error": f"Error: {str(e)}"},
            status=500
        )


@api_view(["GET"])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def get_page_results(request, project_id):
    """
    Get all SEO analysis results for a project (only completed ones).
    Can filter by page_ids query param: ?page_ids=1,2,3
    
    URL: /api/seo_results/projects/{project_id}/page-results/
    """
    try:
        # Validate project ownership
        project, err = _get_project_for_user(request.user, project_id)
        if err:
            return err
        
        # Get page IDs from query params (optional)
        page_ids_str = request.query_params.get("page_ids", "")
        
        # Query completed results
        query = WebsitePage.objects.filter(
            project=project,
            seo_analysis_status="completed"
        )
        
        if page_ids_str:
            try:
                page_ids = [int(pid.strip()) for pid in page_ids_str.split(",")]
                query = query.filter(id__in=page_ids)
            except ValueError:
                pass
        
        pages = query.order_by('-updated_at')
        
        results = []
        for page in pages:
            result = page.seo_analysis_result or {}
            
            # Calculate overall score using SeoScoreCalculator for consistency
            from seo_results.services import SeoScoreCalculator
            overall_score = 0
            if result:
                seo_content_data = result.get("seo_content_analysis")
                if seo_content_data:
                    overall_score = SeoScoreCalculator.calculate_score('seo_content_analysis', seo_content_data)
                else:
                    overall_score = result.get("overall_score", 0)
            
            results.append({
                "page_id": page.id,
                "url": page.url,
                "title": page.title or "Untitled",
                "status": "completed",
                "overall_score": overall_score,
                "full_result": result
            })
        
        return Response({
            "status": "success",
            "count": len(results),
            "results": results
        }, status=200)
        
    except Exception as e:
        logger.error(f"❌ Error fetching page results: {str(e)}", exc_info=True)
        return Response(
            {"error": f"Error: {str(e)}"},
            status=500
        )
