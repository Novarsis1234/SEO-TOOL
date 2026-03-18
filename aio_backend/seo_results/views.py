import os
import requests
import traceback
import logging
import time
import json
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
from django.utils import timezone
from django.db import IntegrityError
from rest_framework.decorators import api_view, permission_classes, authentication_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from payments.models import Project, UserPlan, DeviceToken, InAppNotification
from payments.utils import safe_deduct_credits, send_in_app_and_fcm, fetch_serp_rank, get_location_name
from aio_backend.middleware.firebase_auth import FirebaseAuthentication
from .models import SEOStoredResponse, WebsitePage, SEOAnalysisResult
from .services import SeoScoreCalculator, DomainScoreCalculator

"""
⚠️ DEPRECATED NOTICE:
This module contains legacy SEO functionality that has been consolidated into the payments app.
All new SEO features should be implemented in payments/views.py instead.

Migration Guide:
- crawl_website → payments.views.crawl_website
- get_discovered_pages → payments.views.get_discovered_pages  
- select_pages_for_analysis → payments.views.select_pages_for_analysis
- run_seo_analysis → payments.views.run_seo_analysis
- get_seo_analysis_results → payments.views.get_seo_analysis_results
- get_seo_analysis_results_combined → payments.views.get_seo_analysis_results_combined
- NEW: payments.views.get_seo_analysis_runs (get all historical runs)
- NEW: payments.views.get_seo_run_details (get specific run details)

These endpoints are kept for backwards compatibility but will be removed in a future version.
"""

# ===============================
# CONSTANTS
# ===============================
SEO_REVIEW_API_KEY = os.getenv("SEO_REVIEW_API_KEY")
BASE_V1 = "https://api.seoreviewtools.com"
BASE_V2 = "https://api.seoreviewtools.com/v2"

TIMEOUT = 120
TIMEOUT_DOMAIN = 150
TIMEOUT_PAGE = 120
MAX_WORKERS = 12

MAX_RETRIES = 3
RETRY_DELAYS = [1, 3, 8]

logger = logging.getLogger(__name__)

# Credits
# COST_FULL_SCAN = 146  # REMOVED - Now using domain + page level
COST_KEYWORD_CHECK = 5
COST_DOMAIN_LEVEL = 24
COST_PAGE_LEVEL = 20

# Global state for API key status
API_KEY_STATE = {"is_expired": False}

def _get_mock_fallback(endpoint_name, url):
    """Helper to retrieve mock data from stored responses."""
    try:
        from .mock_seo_responses import get_mock_domain_data, get_mock_page_data
        
        # Clean endpoint name (remove URL suffix if present)
        base_endpoint = endpoint_name.split(" (")[0].strip()
        
        if "novarsistech.in" not in str(url):
            return None
            
        # Try as domain level first
        data = get_mock_domain_data(base_endpoint)
        if data:
            return data
            
        # Try as page level
        data = get_mock_page_data(url, base_endpoint)
        return data
    except Exception as e:
        logger.error(f"Error getting mock fallback: {e}")
        return None

from bson import ObjectId

def oid(val):
    return str(val) if isinstance(val, ObjectId) else val

def clean_object_ids(obj):
    if isinstance(obj, dict):
        return {k: clean_object_ids(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [clean_object_ids(i) for i in obj]
    if isinstance(obj, ObjectId):
        return str(obj)
    return obj


# ===============================
# UTILITIES
# ===============================
def _get_project_for_user(user, project_id):
    """
    Get a project by ID, ensuring it belongs to the user.
    Returns (project, None) on success or (None, error_response) on failure.
    """
    try:
        project = Project.objects.get(id=project_id, user=user)
        return project, None
    except Project.DoesNotExist:
        return None, Response(
            {"error": "Project not found or you don't have access"},
            status=404
        )


def snake(s):
    """Convert CamelCase to snake_case."""
    import re
    s = re.sub('(.)([A-Z][a-z]+)', r'\1_\2', s)
    return re.sub('([a-z0-9])([A-Z])', r'\1_\2', s).lower()


# Placeholder endpoint constants (copy from payments views)
ENDPOINTS = {
    "TechnicalAudit": {"needs_url": True, "needs_keyword": False},
    "AuthorityScore": {"needs_url": True, "needs_keyword": False},
    "BacklinkOverview": {"needs_url": True, "needs_keyword": False},
    "WebsiteTraffic": {"needs_url": True, "needs_keyword": False},
    "KeywordDensity": {"needs_url": True, "needs_keyword": True},
    "Serp": {"needs_url": False, "needs_keyword": True},
}


def call_one(endpoint, url, keyword, country="us"):
    """Placeholder for API endpoint call."""
    return {"status": "success", "data": {}}


def fetch_seo_api_with_retry(api_url, params, timeout=TIMEOUT, endpoint_name="unknown"):
    from requests.exceptions import Timeout, ConnectionError, RequestException
    
    last_exception = None
    
    url_to_check = params.get('url', '') or params.get('domain', '')
    is_mock_target = "novarsistech.in" in str(url_to_check)
    
    # Check if we should use mock data immediately
    if (API_KEY_STATE["is_expired"] or not SEO_REVIEW_API_KEY) and is_mock_target:
        logger.info(f"⚡ [MOCK] Providing fallback SEO data for {endpoint_name} (API key expired/missing)")
        mock_data = _get_mock_fallback(endpoint_name, url_to_check)
        if mock_data:
            return mock_data, None

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            logger.info(f"[Attempt {attempt}/{MAX_RETRIES}] Fetching {endpoint_name} from {api_url}")
            
            response = requests.get(
                api_url,
                params=params,
                timeout=timeout,
                headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
            )
            response.raise_for_status()
            
            data = response.json()
            
            # Check for API key errors in response
            if isinstance(data, dict) and data.get("status") == "error":
                err_msg = str(data.get("error message", "") or data.get("error_message", "")).lower()
                if any(x in err_msg for x in ["api key", "expired", "invalid", "limit", "credits", "quota"]):
                    logger.warning(f"⚠️ SEO API Key issue detected: {err_msg}")
                    API_KEY_STATE["is_expired"] = True
                    if is_mock_target:
                        mock_data = _get_mock_fallback(endpoint_name, url_to_check)
                        if mock_data:
                            logger.info(f"⚡ [MOCK] Fallback triggered after API error for {endpoint_name}")
                            return mock_data, None
            
            logger.info(f"Successfully fetched {endpoint_name} (attempt {attempt})")
            return data, None
            
        except Timeout as e:
            last_exception = e
            logger.warning(f"Timeout fetching {endpoint_name} (attempt {attempt}/{MAX_RETRIES}): {str(e)}")
            if attempt < MAX_RETRIES:
                wait_time = RETRY_DELAYS[attempt - 1]
                logger.info(f"Retrying {endpoint_name} in {wait_time} seconds...")
                time.sleep(wait_time)
        
        except (ConnectionError, RequestException) as e:
            last_exception = e
            logger.warning(f"Connection error fetching {endpoint_name} (attempt {attempt}/{MAX_RETRIES}): {str(e)}")
            if attempt < MAX_RETRIES:
                wait_time = RETRY_DELAYS[attempt - 1]
                logger.info(f"Retrying {endpoint_name} in {wait_time} seconds...")
                time.sleep(wait_time)
        
        except Exception as e:
            last_exception = e
            logger.error(f"Error fetching {endpoint_name} (attempt {attempt}/{MAX_RETRIES}): {str(e)}")
            if attempt < MAX_RETRIES:
                wait_time = RETRY_DELAYS[attempt - 1]
                logger.info(f"Retrying {endpoint_name} in {wait_time} seconds...")
                time.sleep(wait_time)
    
    # All retries exhausted
    error_msg = f"Failed to fetch {endpoint_name} after {MAX_RETRIES} attempts: {str(last_exception)}"
    logger.error(error_msg)
    return None, {
        "endpoint": endpoint_name,
        "error": error_msg,
        "last_exception": str(last_exception)
    }


# ===============================
# SEO ENDPOINTS
# ===============================

@api_view(["POST"])
@permission_classes([IsAuthenticated])
@authentication_classes([FirebaseAuthentication])
def start_seo_check(request):
    """
    🚀 INSTANT SEO CHECK - Returns immediately with run_id
    
    Analysis runs in the background. Client polls progress using run_id.
    """
    import uuid
    from payments.mongodb_models import SEOAnalysisProgress
    from seo_results.tasks import start_seo_analysis_async
    
    try:
        project_id = request.data.get("project_id")
        if not project_id:
            return Response({"error": "project_id is required"}, status=400)

        # 1) Validate project
        project, err = _get_project_for_user(request.user, project_id)
        if err:
            return err

        # 2) Calculate credit cost: Domain level (23) + Page level (21 per page)
        page_count = project.website_pages.count()
        domain_cost = COST_DOMAIN_LEVEL  # 23 credits
        page_cost = page_count * COST_PAGE_LEVEL  # 21 credits per page
        total_cost = domain_cost + page_cost
        
        # Deduct credits FIRST (validate before returning)
        ok, remaining_after, err = safe_deduct_credits(request.user, total_cost)
        if not ok:
            if err == "NO_PLAN":
                return Response({"error": "NO_PLAN"}, status=403)
            if err == "PLAN_EXPIRED":
                return Response({"error": "PLAN_EXPIRED"}, status=403)
            if err == "NO_CREDITS":
                return Response({"error": "NO_CREDITS", "need": total_cost}, status=403)
            return Response({"error": "CREDIT_ERROR"}, status=403)

        # 3) Create unique run_id for tracking progress
        run_id = str(uuid.uuid4())
        
        # 4) Create progress tracker
        progress = SEOAnalysisProgress(
            user_id=request.user.id,
            project_id=project.id,
            run_id=run_id,
            status='queued',
            total_endpoints=len(ENDPOINTS),
        )
        progress.pending_results = list(ENDPOINTS.keys())
        progress.save()
        
        # 5) Get location data from request
        latitude = request.data.get("latitude")
        longitude = request.data.get("longitude")
        country = request.data.get("country", "us").lower()

        # 6) Prepare inputs
        url = project.domain_url
        keyword = project.keyword

        # 7) Store location metadata
        location_data = {
            "country": country,
            "latitude": latitude,
            "longitude": longitude,
        }

        logger.info(f"START_SEO_CHECK_QUEUED | User: {request.user.id} | Project: {project_id} | RunID: {run_id} | Pages: {page_count} | Cost: {total_cost} | Remaining: {remaining_after}")

        # 🚀 START BACKGROUND TASK - Returns instantly
        start_seo_analysis_async(
            user_id=request.user.id,
            project_id=project.id,
            run_id=run_id,
            url=url,
            keyword=keyword,
            country=country
        )

        # 🚀 RETURN INSTANTLY - Analysis will run in background
        return Response({
            "status": "processing",
            "message": "SEO Scan started. Check progress using run_id.",
            "run_id": run_id,
            "project_id": project.id,
            "pages_analyzed": page_count,
            "cost_breakdown": {
                "domain_level": domain_cost,
                "page_level": page_cost,
                "total_deducted": total_cost
            },
            "remaining_credits": remaining_after,
            "location": location_data,
        }, status=202)  # 202 Accepted

    except Exception as e:
        logger.error(f"START_SEO_CHECK_ERROR | {str(e)}")
        return Response({"error": str(e)}, status=500)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
@authentication_classes([FirebaseAuthentication])
def get_seo_progress(request, run_id):
    """
    📊 Check real-time progress of ongoing SEO analysis
    
    Returns:
    - status: queued, processing, completed, or failed
    - progress_percentage: 0-100
    - completed_results: Dict of finished endpoints with data
    - pending_results: List of endpoints still being processed
    - failed_endpoints: Dict of failed endpoints with error messages
    """
    from payments.mongodb_models import SEOAnalysisProgress
    
    try:
        progress = SEOAnalysisProgress.objects(
            run_id=run_id,
            user_id=request.user.id
        ).first()
        
        if not progress:
            return Response({
                "error": "Progress not found",
                "run_id": run_id
            }, status=404)
        
        return Response({
            "status": "success",
            "data": progress.to_dict()
        }, status=200)
    
    except Exception as e:
        logger.error(f"GET_SEO_PROGRESS_ERROR | RunID: {run_id} | {str(e)}")
        return Response({"error": str(e)}, status=500)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
@authentication_classes([FirebaseAuthentication])
def get_full_seo_results(request, project_id):
    try:
        stored = SEOStoredResponse.objects.get(project_id=project_id, project__user=request.user)
    except SEOStoredResponse.DoesNotExist:
        return Response({"error": "No results found"}, status=404)
    return Response({"status": "success", "project_id": project_id, "results": stored.seo_results})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
@authentication_classes([FirebaseAuthentication])
def get_seo_result(request, project_id, endpoint):
    """
    Fetch SEO results from MongoDB (new analysis) or Django ORM (legacy).
    Supports both domain-level and page-level endpoints.
    """
    endpoint_key = snake(endpoint)
    logger.info(f"🔍 get_seo_result called: project_id={project_id}, endpoint={endpoint}, endpoint_key={endpoint_key}")

    project, err = _get_project_for_user(request.user, project_id)
    if err:
        return err

    # ========================================
    # Domain-level endpoints list
    # ========================================
    domain_level_endpoints = [
        "technical_audit",
        "domain_authority",
        "backlink_overview",
        "website_traffic",
        "serp_data",
        "robots_txt",
    ]
    
    # ========================================
    # STEP 1: Try MongoDB (new analysis)
    # ========================================
    try:
        from payments.mongodb_models import DomainLevelSEOResult, PageLevelSEOResult
        
        if endpoint_key in domain_level_endpoints:
            logger.info(f"📊 Fetching DOMAIN-LEVEL endpoint from MongoDB: {endpoint_key}")
            
            # Get the latest domain-level result
            domain_result = DomainLevelSEOResult.objects(
                user_id=request.user.id,
                project_id=project_id
            ).order_by("-created_at").first()
            
            if domain_result:
                # Try to get the endpoint data from the document
                data = getattr(domain_result, endpoint_key, None)
                if data:
                    logger.info(f"✅ Found domain-level data in MongoDB for '{endpoint_key}'")
                    return Response(
                        {
                            "status": "success",
                            "project_id": project.id,
                            "endpoint": endpoint_key,
                            "data": clean_object_ids(data),
                        },
                        status=200,
                    )
                else:
                    logger.warning(f"⚠️ Domain result found but no data for '{endpoint_key}'")
        else:
            logger.info(f"📄 Fetching PAGE-LEVEL endpoint from MongoDB: {endpoint_key}")
            
            # Get the latest page-level result for this endpoint
            page_result = PageLevelSEOResult.objects(
                user_id=request.user.id,
                project_id=project_id
            ).order_by("-created_at").first()
            
            if page_result:
                data = getattr(page_result, endpoint_key, None)
                if data:
                    logger.info(f"✅ Found page-level data in MongoDB for '{endpoint_key}'")
                    return Response(
                        {
                            "status": "success",
                            "project_id": project.id,
                            "endpoint": endpoint_key,
                            "data": clean_object_ids(data),
                        },
                        status=200,
                    )
                else:
                    logger.warning(f"⚠️ Page result found but no data for '{endpoint_key}'")
    except Exception as e:
        logger.warning(f"⚠️ MongoDB query failed: {e}. Falling back to Django ORM.")
    
    # ========================================
    # STEP 2: Fall back to Django ORM (legacy)
    # ========================================
    logger.info(f"📚 Falling back to Django ORM for endpoint: {endpoint_key}")
    
    if endpoint_key in domain_level_endpoints:
        # Domain-level results are stored on the FIRST page
        page = (
            WebsitePage.objects
            .filter(
                project=project,
                domain_level_status__in=["completed", "partial"],
                domain_level_results__has_key=endpoint_key
            )
            .order_by("-updated_at")
            .first()
        )
        
        if not page:
            logger.warning(f"⚠️ No domain-level page found in Django ORM for endpoint '{endpoint_key}'")
            return Response(
                {"status": "success", "data": {}},
                status=200
            )
        
        data = (page.domain_level_results or {}).get(endpoint_key, {})
        logger.info(f"✅ Returning domain-level data from Django ORM for endpoint '{endpoint_key}'")
    else:
        # Page-level endpoints
        page = (
            WebsitePage.objects
            .filter(
                project=project,
                page_level_status__in=["completed", "partial"],
                page_level_results__has_key=endpoint_key
            )
            .order_by("-updated_at")
            .first()
        )
        
        if not page:
            logger.warning(f"⚠️ No page-level results found in Django ORM for endpoint '{endpoint_key}'")
            return Response(
                {"status": "success", "data": {}},
                status=200
            )
        
        data = (page.page_level_results or {}).get(endpoint_key, {})
        logger.info(f"✅ Returning page-level data from Django ORM for endpoint '{endpoint_key}'")

    return Response(
        {
            "status": "success",
            "project_id": project.id,
            "endpoint": endpoint_key,
            "data": clean_object_ids(data),
        },
        status=200,
    )



@api_view(["GET"])
@permission_classes([IsAuthenticated])
@authentication_classes([FirebaseAuthentication])
def project_extra_info(request, project_id):
    try:
        project = Project.objects.get(id=project_id, user=request.user)
    except Project.DoesNotExist:
        return Response({"error": "Project not found"}, status=404)
    
    last_scanned = None
    try:
        stored = SEOStoredResponse.objects.get(project=project)
        last_scanned = stored.updated_at.isoformat()
    except SEOStoredResponse.DoesNotExist:
        pass
    
    try:
        plan = UserPlan.objects.filter(user=request.user, active=True).latest("purchase_date")
        remaining = plan.credits_allowed - plan.credits_used
    except UserPlan.DoesNotExist:
        remaining = 0
    
    return Response({
        "last_scanned": last_scanned,
        "remaining_credits": remaining,
        "keyword": project.keyword,
    })


@api_view(["POST"])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def crawl_website(request):
    """
    Crawl a website and discover all pages.
    """
    from payments.website_crawler import WebsiteCrawler
    
    project_id = request.data.get("project_id")
    max_pages = request.data.get("max_pages", 500)
    
    logger.info(f"crawl_website called: request_user_id={getattr(request.user,'id',None)} project_id={project_id}")
    
    if not project_id:
        return Response({"error": "project_id required"}, status=400)
    
    project, err = _get_project_for_user(request.user, project_id)
    if err:
        return err
    
    try:
        pages_before = project.website_pages.count()
    except Exception:
        pages_before = None
    logger.info(f"crawl_website called for project={project_id} domain={project.domain_url} pages_before={pages_before}")
    project.website_pages.all().delete()
    logger.info(f"Deleted old pages for project={project_id}")
    
    try:
        crawler = WebsiteCrawler(
            base_url=project.domain_url,
            max_pages=max_pages,
            timeout=15
        )
        discovered_urls = crawler.crawl()

        logger.info(f"Crawl completed for project={project_id} url={project.domain_url} found={len(discovered_urls)}")
        sample = discovered_urls[:50]
        logger.debug(f"Discovered sample (first 50) for project={project_id}: {sample}")

        pages_to_create = []
        for url in discovered_urls:
            pages_to_create.append(
                WebsitePage(project=project, url=url)
            )

        created_count = 0
        try:
            WebsitePage.objects.bulk_create(pages_to_create, batch_size=100)
            created_count = len(pages_to_create)
            logger.info(f"bulk_create successful: created {created_count} pages for project={project_id}")
        except IntegrityError as ie:
            logger.warning(f"bulk_create failed for project={project_id}, falling back to per-row insert: {ie}")
            created = 0
            skipped = 0
            for wp in pages_to_create:
                try:
                    obj, was_created = WebsitePage.objects.get_or_create(
                        project_id=project.id,
                        url=wp.url,
                        defaults={
                            'title': wp.title,
                            'meta_description': wp.meta_description
                        }
                    )
                    if was_created:
                        created += 1
                    else:
                        skipped += 1
                except Exception as e:
                    logger.warning(f"Failed to create WebsitePage {wp.url}: {e}")
                    skipped += 1

            created_count = created
            logger.info(f"Fallback created {created} pages, skipped {skipped} duplicates for project={project_id}")

        return Response({
            "status": "success",
            "total_pages": created_count,
            "total_pages_found": len(discovered_urls),
            "total_pages_saved": created_count,
            "discovered_sample": sample,
            "message": f"Found {len(discovered_urls)} pages, saved {created_count}"
        }, status=200)
    
    except Exception as e:
        logger.exception(f"Exception during crawl_website for project {project_id}: {e}")
        return Response({
            "status": "error",
            "message": "Internal error during crawling"
        }, status=500)


@api_view(["GET"])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def get_discovered_pages(request, project_id):
    """
    Get all discovered pages for a project with pagination.
    """
    logger.info(f"get_discovered_pages called: request_user_id={getattr(request.user,'id',None)} project_id={project_id} request_user_email={getattr(request.user,'email',None)}")
    project, err = _get_project_for_user(request.user, project_id)
    if err:
        try:
            logger.warning(f"get_discovered_pages access denied: {err.data}")
        except Exception:
            logger.warning(f"get_discovered_pages access denied for project_id={project_id}")
        return err
    
    page = int(request.query_params.get("page", 1))
    page_size = int(request.query_params.get("page_size", 20))
    
    all_pages = project.website_pages.all().order_by('-created_at')
    total_count = all_pages.count()
    
    start = (page - 1) * page_size
    end = start + page_size
    pages = all_pages[start:end]
    
    pages_data = [
        {
            "id": p.id,
            "url": p.url,
            "title": p.title,
            "meta_description": p.meta_description,
            "selected_for_analysis": p.selected_for_analysis,
            "seo_analysis_status": p.seo_analysis_status,
        }
        for p in pages
    ]
    
    return Response({
        "status": "success",
        "total_count": total_count,
        "page": page,
        "page_size": page_size,
        "total_pages": (total_count + page_size - 1) // page_size,
        "pages": pages_data
    }, status=200)


@api_view(["POST"])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def select_pages_for_analysis(request):
    """
    Select which pages to analyze for SEO.
    """
    project_id = request.data.get("project_id")
    page_ids = request.data.get("page_ids", [])
    select_all = request.data.get("select_all", False)
    select_first_n = request.data.get("select_first_n")
    
    if not project_id:
        return Response({"error": "project_id required"}, status=400)
    
    project, err = _get_project_for_user(request.user, project_id)
    if err:
        return err
    
    project.website_pages.all().update(selected_for_analysis=False)
    
    selected_count = 0
    
    if select_all:
        project.website_pages.all().update(selected_for_analysis=True)
        selected_count = project.website_pages.count()
    
    elif select_first_n:
        try:
            n = int(select_first_n)
            pages_to_select = project.website_pages.all()[:n]
            for p in pages_to_select:
                p.selected_for_analysis = True
                p.save()
            selected_count = len(pages_to_select)
        except (ValueError, TypeError):
            return Response({"error": "Invalid select_first_n value"}, status=400)
    
    elif page_ids:
        selected = project.website_pages.filter(id__in=page_ids).update(selected_for_analysis=True)
        selected_count = selected
    
    return Response({
        "status": "success",
        "selected_count": selected_count,
        "domain_cost": COST_DOMAIN_LEVEL,
        "per_page_cost": COST_PAGE_LEVEL,
        "estimated_cost": (COST_DOMAIN_LEVEL + (selected_count * COST_PAGE_LEVEL))
    }, status=200)


# @api_view(["POST"])
# @authentication_classes([FirebaseAuthentication])
# @permission_classes([IsAuthenticated])
# def run_seo_analysis(request):
#     """
#     Run SEO analysis on selected pages.
#     """
#     project_id = request.data.get("project_id")

#     if not project_id:
#         return Response({"error": "project_id required"}, status=400)

#     project, err = _get_project_for_user(request.user, project_id)
#     if err:
#         return err

#     selected_pages = project.website_pages.filter(selected_for_analysis=True)
#     selected_count = selected_pages.count()

#     if selected_count == 0:
#         return Response(
#             {"status": "error", "message": "No pages selected for analysis"},
#             status=400,
#         )

#     total_cost = COST_DOMAIN_LEVEL + (selected_count * COST_PAGE_LEVEL)
#     ok, remaining, err = safe_deduct_credits(request.user, total_cost)

#     if not ok:
#         return Response(
#             {
#                 "status": "error",
#                 "error_code": err,
#                 "message": f"Not enough credits. Need {total_cost}, have {remaining}",
#             },
#             status=403,
#         )

#     logger.info(
#         f"RUN_SEO_ANALYSIS | User={request.user.id} | Project={project_id} | "
#         f"Pages={selected_count} | Cost={total_cost} | Remaining={remaining}"
#     )

#     # ==================================================
#     # STEP 1: DOMAIN LEVEL (RUN ONCE)
#     # ==================================================
#     domain_level_results = {}
#     domain_level_errors = []

#     first_page_url = (
#         selected_pages.first().url
#         if selected_pages.exists()
#         else project.domain_url
#     )

#     domain_endpoints = {
#         "technical_audit": "technical-seo-audit",
#         "domain_authority": "authority-score",
#         "backlink_overview": "backlink-overview",
#         "website_traffic": "traffic-by-country",
#         "serp_data": "serp",
#         "robots_txt": "robot-txt",
#     }

#     for name, path in domain_endpoints.items():
#         params = {"key": SEO_REVIEW_API_KEY, "url": first_page_url}

#         if name == "domain_authority":
#             params["metrics"] = "pa|da"

#         data, error = fetch_seo_api_with_retry(
#             f"{BASE_V1}/{path}",
#             params,
#             timeout=TIMEOUT_DOMAIN,
#             endpoint_name=name,
#         )

#         if error:
#             domain_level_errors.append(error)
#             domain_level_results[name] = {"error": error["error"]}
#         else:
#             domain_level_results[name] = clean_object_ids(data)

#     # Save domain-level results on first page
#     first_page = selected_pages.first()
#     first_page.domain_level_results = domain_level_results
#     first_page.domain_level_status = (
#         "completed" if not domain_level_errors else "partial"
#     )
#     first_page.save()

#     # ==================================================
#     # STEP 2: PAGE LEVEL (PER PAGE)
#     # ==================================================
#     page_results = []

#     page_level_endpoints = {
#         "seo_content_analysis": "seo-content-analysis-4-1",
#         "readability_score": "readability-score",
#         "canonical": "canonical",
#         "robots_txt": "robot-txt",
#         "headings": "headings",
#         "helpful_content": "helpful-content-analysis",
#         "keyword_suggestions": "keyword-suggestions",
#         "keyword_density": "keyword-density",
#         "pwa_audit": "pwa",
#     }

#     for page in selected_pages:
#         page_result = {
#             "page_id": oid(page.id),  # ✅ STRING
#             "url": page.url,
#             "title": page.title or "N/A",
#             "page_level_results": {},
#             "page_level_errors": [],
#             "status": "completed",
#         }

#         try:
#             for name, path in page_level_endpoints.items():
#                 params = {"key": SEO_REVIEW_API_KEY, "url": page.url}

#                 data, error = fetch_seo_api_with_retry(
#                     f"{BASE_V1}/{path}",
#                     params,
#                     timeout=TIMEOUT_PAGE,
#                     endpoint_name=f"{name} ({page.url})",
#                 )

#                 if error:
#                     page_result["page_level_errors"].append(error)
#                     page_result["page_level_results"][name] = {
#                         "error": error["error"]
#                     }
#                 else:
#                     page_result["page_level_results"][name] = clean_object_ids(
#                         data
#                     )

#             # SAVE SAFELY (NO OBJECTIDS)
#             page.page_level_results = page_result["page_level_results"]
#             page.page_level_status = (
#                 "completed"
#                 if not page_result["page_level_errors"]
#                 else "partial"
#             )
#             page.seo_analysis_status = "completed"
#             page.seo_analysis_result = page_result["page_level_results"]
#             page.save()

#         except Exception as e:
#             logger.error(f"Failed to analyze page {page.url}: {e}")

#             page.page_level_status = "failed"
#             page.seo_analysis_status = "failed"
#             page.save()

#             page_result["status"] = "failed"
#             page_result["error"] = str(e)

#         page_results.append(page_result)

#     # ==================================================
#     # FINAL RESPONSE (NO OBJECTIDS)
#     # ==================================================
#     return Response(
#         {
#             "status": "success",
#             "project_id": str(project.id),
#             "pages_analyzed": selected_count,
#             "domain_level_results": domain_level_results,
#             "domain_level_errors": domain_level_errors,
#             "domain_cost": COST_DOMAIN_LEVEL,
#             "per_page_cost": COST_PAGE_LEVEL,
#             "total_cost": total_cost,
#             "remaining_credits": remaining,
#             "page_results": page_results,
#         },
#         status=200,
#     )

@api_view(["POST"])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def run_seo_analysis(request):
    """
    Run SEO analysis on selected pages.
    """

    project_id = request.data.get("project_id")
    if not project_id:
        return Response({"error": "project_id required"}, status=400)

    project, err = _get_project_for_user(request.user, project_id)
    if err:
        return err

    selected_pages = project.website_pages.filter(selected_for_analysis=True)
    selected_count = selected_pages.count()

    if selected_count == 0:
        return Response(
            {"status": "error", "message": "No pages selected for analysis"},
            status=400,
        )

    total_cost = COST_DOMAIN_LEVEL + (selected_count * COST_PAGE_LEVEL)
    ok, remaining, err = safe_deduct_credits(request.user, total_cost)

    if not ok:
        return Response(
            {
                "status": "error",
                "error_code": err,
                "message": f"Not enough credits. Need {total_cost}, have {remaining}",
            },
            status=403,
        )

    logger.info(
        f"RUN_SEO_ANALYSIS | User={request.user.id} | Project={project_id} | "
        f"Pages={selected_count} | Cost={total_cost} | Remaining={remaining}"
    )

    # ==================================================
    # STEP 1: DOMAIN LEVEL (RUN ONCE)
    # ==================================================
    domain_level_results = {}
    domain_level_errors = []

    first_page_url = (
        selected_pages.first().url
        if selected_pages.exists()
        else project.domain_url
    )

    # Normalize domain (IMPORTANT for traffic endpoint)
    domain = (
        first_page_url
        .replace("https://", "")
        .replace("http://", "")
        .split("/")[0]
    )

    domain_endpoints = {
        "technical_audit": "technical-seo-audit",
        "domain_authority": "authority-score",
        "backlink_overview": "backlink-overview",
        "website_traffic": "traffic-by-country",
        "serp_data": "serp",
        "robots_txt": "robot-txt",
    }

    for name, path in domain_endpoints.items():

        # ---------------------------
        # PARAMETER HANDLING (FIXED)
        # ---------------------------
        if name == "website_traffic":
            params = {
                "key": SEO_REVIEW_API_KEY,
                "url": domain,  # MUST be domain only
            }

        elif name == "serp_data":
            # ✅ FIX: Convert location code to full name for SERP API
            # Example: "US" -> "United States", "GB" -> "United Kingdom"
            location_name = get_location_name(project.location or "US")
            
            params = {
                "key": SEO_REVIEW_API_KEY,
                "keyword": project.keyword,          # REQUIRED
                "hl": "English",                      # From docs
                "location": location_name,
            }
            
            logger.info(
                f"SERP API call: keyword={project.keyword}, "
                f"location={location_name}, project_id={project.id}"
            )

        else:
            params = {
                "key": SEO_REVIEW_API_KEY,
                "url": first_page_url,
            }

        if name == "domain_authority":
            params["metrics"] = "pa|da"

        data, error = fetch_seo_api_with_retry(
            f"{BASE_V1}/{path}/",
            params,
            timeout=TIMEOUT_DOMAIN,
            endpoint_name=name,
        )

        if error:
            domain_level_errors.append(error)
            domain_level_results[name] = {
                "status": "error",
                "error": error.get("error"),
            }
        else:
            domain_level_results[name] = clean_object_ids(data)

    # Save domain-level results on first page
    first_page = selected_pages.first()
    first_page.domain_level_results = domain_level_results
    first_page.domain_level_status = (
        "completed" if not domain_level_errors else "partial"
    )
    first_page.save()

    # ==================================================
    # STEP 2: PAGE LEVEL (PER PAGE)
    # ==================================================
    page_results = []

    page_level_endpoints = {
        "seo_content_analysis": "seo-content-analysis-4-1",
        "readability_score": "readability-score",
        "canonical": "canonical",
        "robots_txt": "robot-txt",
        "headings": "headings",
        "helpful_content": "helpful-content-analysis",
        "keyword_suggestions": "keyword-suggestions",
        "keyword_density": "keyword-density",
        "pwa_audit": "pwa",
    }

    for page in selected_pages:
        page_result = {
            "page_id": str(page.id),
            "url": page.url,
            "title": page.title or "N/A",
            "page_level_results": {},
            "page_level_errors": [],
            "status": "completed",
        }

        try:
            for name, path in page_level_endpoints.items():
                params = {
                    "key": SEO_REVIEW_API_KEY,
                    "url": page.url,
                }

                data, error = fetch_seo_api_with_retry(
                    f"{BASE_V1}/{path}/",
                    params,
                    timeout=TIMEOUT_PAGE,
                    endpoint_name=f"{name} ({page.url})",
                )

                if error:
                    page_result["page_level_errors"].append(error)
                    page_result["page_level_results"][name] = {
                        "status": "error",
                        "error": error.get("error"),
                    }
                else:
                    page_result["page_level_results"][name] = clean_object_ids(data)

            page.page_level_results = page_result["page_level_results"]
            page.page_level_status = (
                "completed"
                if not page_result["page_level_errors"]
                else "partial"
            )
            page.seo_analysis_status = "completed"
            page.seo_analysis_result = page_result["page_level_results"]
            page.save()

        except Exception as e:
            logger.error(f"Failed to analyze page {page.url}: {e}")

            page.page_level_status = "failed"
            page.seo_analysis_status = "failed"
            page.save()

            page_result["status"] = "failed"
            page_result["error"] = str(e)

        page_results.append(page_result)

    # ==================================================
    # FINAL RESPONSE
    # ==================================================
    return Response(
        {
            "status": "success",
            "project_id": str(project.id),
            "pages_analyzed": selected_count,
            "domain_level_results": domain_level_results,
            "domain_level_errors": domain_level_errors,
            "domain_cost": COST_DOMAIN_LEVEL,
            "per_page_cost": COST_PAGE_LEVEL,
            "total_cost": total_cost,
            "remaining_credits": remaining,
            "page_results": page_results,
        },
        status=200,
    )


@api_view(["GET"])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def get_seo_analysis_results_combined(request, project_id):
    """
    Get SEO analysis results with domain-level and page-level data combined.
    Includes credit calculation details.
    """
    project, err = _get_project_for_user(request.user, project_id)
    if err:
        return err
    
    page = int(request.query_params.get("page", 1))
    page_size = int(request.query_params.get("page_size", 10))
    
    analyzed_pages = project.website_pages.filter(
        page_level_status__in=["completed", "partial"]
    ).order_by('-updated_at')
    
    total_count = analyzed_pages.count()
    
    domain_level_results = {}
    if analyzed_pages.exists():
        first_page = analyzed_pages.first()
        domain_level_results = first_page.domain_level_results or {}
    
    start = (page - 1) * page_size
    end = start + page_size
    pages = analyzed_pages[start:end]
    
    page_results = []
    for p in pages:
        page_level_data = p.page_level_results or {}
        
        page_results.append({
            "page_id": p.id,
            "url": p.url,
            "title": p.title or "N/A",
            "page_level_results": page_level_data,
            "status": p.page_level_status,
            "analyzed_at": p.updated_at.isoformat()
        })
    
    # ===============================
    # CREDIT CALCULATION & USER INFO
    # ===============================
    domain_cost = COST_DOMAIN_LEVEL  # 24 credits (fixed)
    per_page_cost = COST_PAGE_LEVEL  # 20 credits per page
    total_pages_analyzed = total_count
    
    # Total cost for this analysis
    total_cost = domain_cost + (total_pages_analyzed * per_page_cost)
    
    # Get user's current credit information
    try:
        user_plan = UserPlan.objects.get(user_id=request.user.id)
        current_credits = user_plan.credits_allowed - user_plan.credits_used
        credits_deducted = total_cost
        remaining_credits = current_credits - credits_deducted
    except UserPlan.DoesNotExist:
        current_credits = 0
        credits_deducted = total_cost
        remaining_credits = 0
    
    return Response({
        "status": "success",
        "domain_level_results": domain_level_results,
        "page_results": page_results,
        "total_pages": total_count,
        "current_page": page,
        "page_size": page_size,
        "total_page_numbers": (total_count + page_size - 1) // page_size,
        # Credit Information
        "credits": {
            "domain_cost": domain_cost,
            "per_page_cost": per_page_cost,
            "pages_analyzed": total_pages_analyzed,
            "total_cost": total_cost,
            "current_credits": current_credits,
            "credits_deducted": credits_deducted,
            "remaining_credits": remaining_credits,
        }
    }, status=200)


@api_view(["GET"])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def get_seo_analysis_results(request, project_id):
    """
    Get SEO analysis results for all analyzed pages in a project.
    """
    project, err = _get_project_for_user(request.user, project_id)
    if err:
        return err
    
    page = int(request.query_params.get("page", 1))
    page_size = int(request.query_params.get("page_size", 10))
    
    analyzed_pages = project.website_pages.filter(
        seo_analysis_status="completed"
    ).order_by('-updated_at')
    
    total_count = analyzed_pages.count()
    
    start = (page - 1) * page_size
    end = start + page_size
    pages = analyzed_pages[start:end]
    
    results = []
    for p in pages:
        result_data = p.seo_analysis_result or {}
        
        # Calculate overall score using SeoScoreCalculator for consistency
        overall_score = 0
        if result_data:
            # Try to get seo_content_analysis data
            seo_content_data = result_data.get("seo_content_analysis")
            if seo_content_data:
                overall_score = SeoScoreCalculator.calculate_score('seo_content_analysis', seo_content_data)
            else:
                # Fallback: use page_score if available
                overall_score = result_data.get("page_score", 0)
        
        results.append({
            "page_id": p.id,
            "url": p.url,
            "title": p.title or "N/A",
            "overall_score": overall_score,
            "status": p.seo_analysis_status,
            "analyzed_at": p.updated_at.isoformat(),
            "full_result": result_data
        })
    
    return Response({
        "status": "success",
        "total_results": total_count,
        "page": page,
        "page_size": page_size,
        "total_pages": (total_count + page_size - 1) // page_size,
        "results": results
    }, status=200)


# ============================================================
# AI SEO SUGGESTIONS ENDPOINTS
# ============================================================

@api_view(['POST'])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def generate_ai_suggestions(request):
    from seo_results.services.ai_suggestions import generate_suggestions_for_page
    
    try:
        data = request.data
        page_id = data.get('page_id')
        project_id = data.get('project_id')
        url = data.get('url')
        
        # Get page_id from project_id + url if needed
        if not page_id and project_id and url:
            try:
                from seo_results.services.ai_suggestions import MongoDBAdapter
                adapter = MongoDBAdapter()
                seo_data = adapter.get_seo_data_by_url(project_id, url)
                if seo_data:
                    page_id = seo_data['_id']
                else:
                    return Response({
                        "status": "error",
                        "message": f"No SEO data found for project {project_id}, url {url}"
                    }, status=400)
            except Exception as e:
                logger.error(f"Error getting page by URL: {e}")
                return Response({
                    "status": "error",
                    "message": "Error retrieving page data"
                }, status=500)
        
        if not page_id:
            return Response({
                "status": "error",
                "message": "Either page_id or (project_id + url) required"
            }, status=400)
        
        # Generate suggestions
        logger.info(f"Generating AI suggestions for page {page_id}")
        
        # Get MongoDB connection
        from seo_results.services.ai_suggestions import get_mongodb_connection
        db, client = get_mongodb_connection()
        
        try:
            suggestions = generate_suggestions_for_page(db, page_id)
            
            if suggestions.get("status") == "error":
                return Response(suggestions, status=400)
            
            return Response(suggestions, status=200)
        finally:
            client.close()
    
    except Exception as e:
        logger.error(f"Error generating suggestions: {e}")
        return Response({
            "status": "error",
            "message": str(e)
        }, status=500)


@api_view(['GET'])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def get_ai_suggestions(request, page_id):
    logger.info(f"get_ai_suggestions called for page_id: {page_id}")
    
    adapter = None
    client = None
    try:
        from seo_results.services.ai_suggestions import MongoDBAdapter, get_mongodb_connection
        
        # Get MongoDB connection
        db, client = get_mongodb_connection()
        
        # Create adapter with provided db
        adapter = MongoDBAdapter(db)
        logger.info(f"MongoDBAdapter created, fetching suggestions for page_id: {page_id}")
        
        # Get MongoDB collection and look for saved suggestions
        page_collection = db['page_level_seo_results']
        page_doc = page_collection.find_one(
            {"_id": ObjectId(page_id)},
            {"ai_suggestions": 1}
        )
        
        if page_doc and page_doc.get("ai_suggestions"):
            suggestions = page_doc.get("ai_suggestions")
            logger.info(f"✅ Suggestions found for page {page_id}")
            return Response({
                "status": "success",
                "suggestions": suggestions
            }, status=200)
        else:
            logger.warning(f"No suggestions generated yet for page {page_id}")
            return Response({
                "status": "not_found",
                "message": "AI suggestions are being generated. Please refresh in a few moments.",
                "page_id": page_id
            }, status=404)
    
    except Exception as e:
        error_msg = str(e)
        logger.error(f"Error retrieving suggestions for page {page_id}: {error_msg}", exc_info=True)
        
        # Check if it's a connection error
        if "DNS" in error_msg or "timeout" in error_msg.lower() or "connection" in error_msg.lower() or "ConfigurationError" in error_msg:
            return Response({
                "status": "error",
                "message": "AI suggestions service temporarily unavailable. Please try again in a moment.",
                "error_type": "connection",
                "page_id": page_id
            }, status=503)  # Service Unavailable
        
        return Response({
            "status": "error",
            "message": "Error retrieving AI suggestions. Please try again later.",
            "error_type": "unknown",
            "page_id": page_id
        }, status=500)
    
    finally:
        if client:
            try:
                client.close()
            except Exception as e:
                logger.error(f"Error closing MongoDB client: {e}")


@api_view(['GET'])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def get_heading_issues_with_suggestions(request, page_id):
    logger.info(f"get_heading_issues_with_suggestions called for page_id: {page_id}")
    
    try:
        from seo_results.services.ai_suggestions import MongoDBAdapter
        
        adapter = MongoDBAdapter()
        
        # Get AI suggestions for the page
        suggestions = adapter.get_suggestions(page_id)
        logger.info(f"Suggestions retrieved: {suggestions is not None}")
        
        if not suggestions:
            logger.warning(f"No suggestions found for page {page_id}")
            return Response({
                "status": "not_found",
                "message": "No suggestions generated yet for this page",
                "page_id": page_id,
                "data": {}
            }, status=404)
        
        # Extract heading suggestions grouped by type and index
        heading_data = {}
        
        if suggestions and isinstance(suggestions, dict):
            suggestion_list = suggestions.get("suggestions", [])
            
            # Group suggestions by heading type and index
            suggestions_by_type_index = {}
            for suggestion in suggestion_list:
                if isinstance(suggestion, dict):
                    sug_type = suggestion.get("type", "").lower()
                    
                    # Only handle heading types
                    if sug_type in ["h1", "h2", "h3", "h4"]:
                        # Check if suggestion has index info
                        if "items" in suggestion and isinstance(suggestion["items"], list):
                            # Semi-auto heading (h2, h3, h4) with multiple items
                            for item in suggestion["items"]:
                                if isinstance(item, dict):
                                    idx = item.get("index", 0)
                                    key = f"{sug_type}_{idx}"
                                    if key not in suggestions_by_type_index:
                                        suggestions_by_type_index[key] = []
                                    
                                    # Create indexed suggestion with only this item's data
                                    indexed_suggestion = suggestion.copy()
                                    indexed_suggestion["items"] = [item]
                                    indexed_suggestion["index"] = idx
                                    suggestions_by_type_index[key].append(indexed_suggestion)
                                    logger.info(f"Added suggestion for {key}: {idx} with issues {item.get('issues', [])}")
                        else:
                            # Full-auto heading (h1) - single suggestion
                            key = f"{sug_type}_0"
                            if key not in suggestions_by_type_index:
                                suggestions_by_type_index[key] = []
                            suggestions_by_type_index[key].append(suggestion)
                            logger.info(f"Added suggestion for {key}: full-auto")
            
            logger.info(f"Grouped suggestions by type/index: {list(suggestions_by_type_index.keys())}")
            
            # Get extracted heading data from suggestions
            extracted_data = suggestions.get("extracted_data", {})
            heading_structure = extracted_data.get("heading_structure", {})
            
            # Build response with issues and suggestions for each heading instance
            for heading_type in ["h1", "h2", "h3", "h4"]:
                headings_list = heading_structure.get(heading_type, [])
                heading_data[heading_type] = []
                
                for idx, heading_text in enumerate(headings_list):
                    # ✅ SKIP EMPTY HEADINGS: Extract plain text and skip if empty
                    # This handles tags inside heading tags (e.g., <h2><strong>Text</strong></h2>)
                    from bs4 import BeautifulSoup
                    soup = BeautifulSoup(heading_text, 'html.parser')
                    plain_text = soup.get_text(separator=" ", strip=True)
                    
                    if not plain_text or plain_text.isspace():
                        logger.info(f"⏭️ Skipping empty {heading_type}[{idx}] (original: '{heading_text[:50]}...')")
                        continue  # Skip empty headings - don't fetch issues or suggestions
                    
                    logger.info(f"Processing {heading_type}[{idx}]: plain_text='{plain_text[:50]}...'")
                    
                    key = f"{heading_type}_{idx}"
                    heading_suggestions = suggestions_by_type_index.get(key, [])
                    
                    # Extract issues from suggestion data
                    issues = []
                    if heading_suggestions:
                        suggestion = heading_suggestions[0]  # Get first suggestion for this instance
                        
                        # Extract issues from suggestion
                        if "issues" in suggestion:
                            issues = suggestion.get("issues", [])
                        elif "items" in suggestion and isinstance(suggestion["items"], list) and len(suggestion["items"]) > 0:
                            # For multi-item suggestions, get the issues from the first (and only) item
                            item = suggestion["items"][0]
                            if isinstance(item, dict):
                                issues = item.get("issues", [])
                    
                    # Flatten suggestions for easier frontend consumption
                    flattened_suggestions = []
                    for suggestion in heading_suggestions:
                        if suggestion.get("items") and isinstance(suggestion["items"], list) and len(suggestion["items"]) > 0:
                            # For multi-item suggestions, extract from the item
                            item = suggestion["items"][0]
                            flattened_suggestions.append({
                                "type": suggestion.get("type", ""),
                                "text": item.get("current", ""),
                                "variations": item.get("variations", []),
                                "items": [item],  # Keep original for reference
                                "index": idx,
                            })
                        else:
                            # For single-item suggestions (h1), use as-is
                            flattened_suggestions.append(suggestion)
                    
                    # ✅ Use plain text for display (removes tags inside heading tags)
                    # But keep original_text WITH class attributes for accurate find/replace
                    heading_data[heading_type].append({
                        "index": idx,
                        "text": plain_text,  # ✅ Display as plain text (clean, no tags)
                        "original_text": heading_text,  # ✅ Full HTML with class attributes for find/replace
                        "issues": issues,
                        "suggestions": flattened_suggestions,
                        "has_issues": len(issues) > 0,
                        "has_suggestions": len(flattened_suggestions) > 0
                    })
                    
                    logger.info(f"Processed {heading_type}[{idx}]: text='{plain_text[:30]}...' issues={len(issues)} suggestions={len(flattened_suggestions)}")
        
        adapter.close()
        
        logger.info(f"Final heading_data structure: {json.dumps({k: len(v) for k, v in heading_data.items()})}")
        
        return Response({
            "status": "success",
            "page_id": page_id,
            "data": heading_data,
            "message": "Heading issues and suggestions retrieved successfully"
        }, status=200)
    
    except Exception as e:
        logger.error(f"Error retrieving heading issues for page {page_id}: {e}", exc_info=True)
        return Response({
            "status": "error",
            "message": str(e),
            "page_id": page_id
        }, status=500)


@api_view(['GET'])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def get_ai_issues(request, page_id):
    """Get extracted AI issues for a page (before suggestions generated)"""
    logger.info(f"get_ai_issues called for page_id: {page_id}")
    
    client = None
    try:
        from seo_results.services.ai_suggestions import MongoDBAdapter, SEODataExtractor, get_mongodb_connection
        
        # Get MongoDB connection
        db, client = get_mongodb_connection()
        adapter = MongoDBAdapter(db)
        
        # Get SEO data
        seo_data = adapter.get_seo_data(page_id)
        if not seo_data:
            return Response({
                "status": "not_found",
                "message": "Page not found"
            }, status=404)
        
        # Extract all issues
        extractor = SEODataExtractor(seo_data)
        extracted = extractor.extract_all()
        
        logger.info(f"✅ Extracted {len(extracted)} issue types for page {page_id}")
        
        return Response({
            "status": "success",
            "page_id": page_id,
            "url": seo_data.get("url"),
            "keyword": seo_data.get("keyword"),
            "issues": extracted,
            "extracted_at": datetime.now().isoformat()
        }, status=200)
    
    except Exception as e:
        error_msg = str(e)
        logger.error(f"Error extracting issues for page {page_id}: {error_msg}", exc_info=True)
        return Response({
            "status": "error",
            "message": str(e),
            "page_id": page_id
        }, status=500)
    
    finally:
        if client:
            try:
                client.close()
            except Exception as e:
                logger.error(f"Error closing MongoDB client: {e}")


@api_view(['GET'])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def get_ai_suggestions_details(request, page_id):
    """Get detailed AI suggestions with all variations and options"""
    logger.info(f"get_ai_suggestions_details called for page_id: {page_id}")
    
    client = None
    try:
        from seo_results.services.ai_suggestions import MongoDBAdapter, get_mongodb_connection
        
        # Get MongoDB connection
        db, client = get_mongodb_connection()
        adapter = MongoDBAdapter(db)
        
        # Get suggestions from MongoDB
        page_collection = db['page_level_seo_results']
        page_doc = page_collection.find_one(
            {"_id": ObjectId(page_id)},
            {"ai_suggestions": 1, "url": 1, "keyword": 1}
        )
        
        if not page_doc or not page_doc.get("ai_suggestions"):
            return Response({
                "status": "not_found",
                "message": "Suggestions not generated yet for this page",
                "page_id": page_id
            }, status=404)
        
        suggestions = page_doc.get("ai_suggestions")
        
        logger.info(f"✅ Retrieved {len(suggestions.get('suggestions', []))} suggestions for page {page_id}")
        
        return Response({
            "status": "success",
            "page_id": page_id,
            "url": page_doc.get("url"),
            "keyword": page_doc.get("keyword"),
            "data": suggestions,
            "retrieved_at": datetime.now().isoformat()
        }, status=200)
    
    except Exception as e:
        error_msg = str(e)
        logger.error(f"Error retrieving suggestions details for page {page_id}: {error_msg}", exc_info=True)
        return Response({
            "status": "error",
            "message": str(e),
            "page_id": page_id
        }, status=500)
    
    finally:
        if client:
            try:
                client.close()
            except Exception as e:
                logger.error(f"Error closing MongoDB client: {e}")


@api_view(['GET'])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def list_pages_for_suggestions(request):
    try:
        from seo_results.services.ai_suggestions import MongoDBAdapter
        
        limit = min(int(request.query_params.get('limit', 10)), 50)
        
        adapter = MongoDBAdapter()
        pages = adapter.list_pages(limit=limit)
        
        # Format response
        pages_list = [{
            "page_id": str(p.get('_id')),
            "url": p.get('url', '')[:100],
            "keyword": p.get('keyword', 'N/A'),
            "project_id": p.get('project_id'),
            "status": p.get('status', 'unknown')
        } for p in pages]
        
        return Response({
            "status": "success",
            "total": len(pages_list),
            "pages": pages_list
        }, status=200)
    
    except Exception as e:
        logger.error(f"Error listing pages: {e}")
        return Response({
            "status": "error",
            "message": str(e)
        }, status=500)
    finally:
        if 'adapter' in locals():
            adapter.close()


# ============================================================
# ENDPOINT-SPECIFIC AI GENERATION ENDPOINTS
# ============================================================

def _generate_ai_in_background(page_id: str, endpoint: str):
    """
    Background task to generate AI suggestions asynchronously
    Gets its own MongoDB connection to avoid connection sharing issues
    """
    from seo_results.services.ai_suggestions import generate_suggestions_for_endpoint, get_mongodb_connection
    
    db = None
    client = None
    try:
        # Get fresh MongoDB connection for this background task
        db, client = get_mongodb_connection()
        
        logger.info(f"🔄 Background task started: generating AI for endpoint '{endpoint}', page {page_id}")
        
        # Generate and save
        result = generate_suggestions_for_endpoint(db, page_id, endpoint)
        
        if result.get("status") == "success":
            logger.info(f"✅ Background task completed successfully: endpoint '{endpoint}', page {page_id}")
        else:
            logger.warning(f"⚠️ Background task completed with status '{result.get('status')}': {result.get('message')}")
            
    except Exception as e:
        logger.error(f"❌ Background task failed for endpoint '{endpoint}', page {page_id}: {e}", exc_info=True)
    finally:
        if client:
            client.close()
            logger.info(f"🔌 Background task closed MongoDB connection")


@api_view(['POST'])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def generate_ai_suggestions_for_endpoint(request, endpoint):
    """
    Generate AI suggestions for a specific SEO endpoint
    Stores in page-level collection under ai_suggestions_by_endpoint.{endpoint}
    
    Args:
        endpoint: The SEO endpoint type (title, meta, h1, h2, h3, h4, content, images, links)
    
    Body:
        {
            "page_id": "...",
            "project_id": 123,
            "url": "..." (optional, used if page_id not provided)
        }
    """
    from seo_results.services.ai_suggestions import generate_suggestions_for_endpoint, get_mongodb_connection
    
    client = None
    try:
        data = request.data
        page_id = data.get('page_id')
        project_id = data.get('project_id')
        url = data.get('url')
        
        # Get page_id from project_id + url if needed
        if not page_id and project_id and url:
            try:
                from seo_results.services.ai_suggestions import MongoDBAdapter
                db, temp_client = get_mongodb_connection()
                adapter = MongoDBAdapter(db)
                seo_data = adapter.get_seo_data_by_url(project_id, url)
                if seo_data:
                    page_id = seo_data['_id']
                else:
                    return Response({
                        "status": "error",
                        "message": f"No SEO data found for project {project_id}, url {url}"
                    }, status=400)
                temp_client.close()
            except Exception as e:
                logger.error(f"Error getting page by URL: {e}")
                return Response({
                    "status": "error",
                    "message": "Error retrieving page data"
                }, status=500)
        
        if not page_id:
            return Response({
                "status": "error",
                "message": "Either page_id or (project_id + url) required"
            }, status=400)
        
        # Validate endpoint
        valid_endpoints = ['title', 'meta', 'h1', 'h2', 'h3', 'h4', 'content', 'images', 'links']
        if endpoint not in valid_endpoints:
            return Response({
                "status": "error",
                "message": f"Invalid endpoint '{endpoint}'. Valid endpoints: {', '.join(valid_endpoints)}"
            }, status=400)
        
        logger.info(f"Generating AI suggestions for endpoint '{endpoint}', page {page_id}")
        
        # Return immediately with "processing" status
        # Backend will continue processing in background with its own DB connection
        # Groq API generation runs asynchronously - should complete in 3-5 seconds
        logger.info(f"Starting background AI generation for endpoint '{endpoint}', page {page_id}")
        
        # Start background task (non-blocking)
        # The background function will get its own MongoDB connection
        from threading import Thread
        thread = Thread(
            target=_generate_ai_in_background,
            args=(page_id, endpoint),
            daemon=True
        )
        thread.start()
        
        # Return immediately to frontend
        return Response({
            "status": "processing",
            "message": f"AI generation started for endpoint '{endpoint}'. Check again in 3-5 seconds.",
            "endpoint": endpoint,
            "page_id": page_id
        }, status=202)  # 202 Accepted
    
    except Exception as e:
        logger.error(f"Error generating endpoint suggestions: {e}", exc_info=True)
        return Response({
            "status": "error",
            "message": str(e),
            "endpoint": endpoint
        }, status=500)


@api_view(['GET'])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def get_ai_suggestions_for_endpoint(request, page_id, endpoint):
    """
    Get AI suggestions for a specific endpoint
    Retrieves from page-level storage: ai_suggestions_by_endpoint.{endpoint}
    
    Args:
        page_id: The page ID
        endpoint: The SEO endpoint type
    """
    client = None
    try:
        from seo_results.services.ai_suggestions import MongoDBAdapter, get_mongodb_connection
        
        # Validate endpoint
        valid_endpoints = ['title', 'meta', 'h1', 'h2', 'h3', 'h4', 'content', 'images', 'links']
        if endpoint not in valid_endpoints:
            return Response({
                "status": "error",
                "message": f"Invalid endpoint '{endpoint}'. Valid endpoints: {', '.join(valid_endpoints)}"
            }, status=400)
        
        logger.info(f"Fetching AI suggestions for endpoint '{endpoint}', page {page_id}")
        logger.info(f"DEBUG: page_id value='{page_id}', type={type(page_id)}, length={len(str(page_id))}")
        
        # Get MongoDB connection
        db, client = get_mongodb_connection()
        adapter = MongoDBAdapter(db)
        
        # Get endpoint-specific suggestion
        suggestion = adapter.get_endpoint_suggestion(page_id, endpoint)
        
        if suggestion:
            logger.info(f"✅ Suggestion found for endpoint '{endpoint}', page {page_id}")
            return Response({
                "status": "success",
                "endpoint": endpoint,
                "page_id": page_id,
                "suggestion": suggestion
            }, status=200)
        else:
            logger.warning(f"No suggestions found for endpoint '{endpoint}', page {page_id}")
            return Response({
                "status": "not_found",
                "message": f"AI suggestions are being generated for '{endpoint}'. Please refresh in a few moments.",
                "endpoint": endpoint,
                "page_id": page_id
            }, status=404)
    
    except Exception as e:
        error_msg = str(e)
        logger.error(f"Error retrieving endpoint suggestions: {error_msg}", exc_info=True)
        
        # Check if it's a connection error
        if "DNS" in error_msg or "timeout" in error_msg.lower() or "connection" in error_msg.lower() or "ConfigurationError" in error_msg:
            return Response({
                "status": "error",
                "message": "AI suggestions service temporarily unavailable. Please try again in a moment.",
                "error_type": "connection",
                "endpoint": endpoint,
                "page_id": page_id
            }, status=503)
        
        return Response({
            "status": "error",
            "message": "Error retrieving AI suggestions. Please try again later.",
            "error_type": "unknown",
            "endpoint": endpoint,
            "page_id": page_id
        }, status=500)
    
    finally:
        if client:
            try:
                client.close()
            except Exception as e:
                logger.error(f"Error closing MongoDB client: {e}")

# ============================================================
# ✅ TEST ENDPOINTS - Store data without API keys
# ============================================================

@api_view(['POST'])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def test_store_website_traffic(request):
    """
    TEST ENDPOINT: Store mock website traffic data without API key
    
    POST /api/seo-results/test/store-website-traffic/
    {
        "project_id": 2,
        "domain": "ajcraft.pk",
        "traffic_data": {
            "organic_traffic": 1500,
            "direct_traffic": 800,
            "referral_traffic": 450,
            "social_traffic": 320
        }
    }
    """
    try:
        project_id = request.data.get('project_id')
        domain = request.data.get('domain', '')
        traffic_data = request.data.get('traffic_data', {})
        
        if not project_id:
            return Response({'error': 'project_id required'}, status=400)
        
        # Get MongoDB connection
        from pymongo import MongoClient
        from bson import ObjectId
        
        mongo_uri = os.getenv('MONGODB_URI')
        if not mongo_uri:
            return Response({'error': 'MongoDB not configured'}, status=500)
        
        client = MongoClient(mongo_uri)
        db = client['seo_data']
        
        # Store in traffic collection
        result = db['website_traffic'].insert_one({
            'project_id': project_id,
            'domain': domain,
            'traffic': traffic_data,
            'created_at': datetime.utcnow(),
            'source': 'test_endpoint'
        })
        
        client.close()
        
        logger.info(f'✅ Test website traffic stored: project_id={project_id}, domain={domain}')
        
        return Response({
            'status': 'success',
            'message': 'Website traffic data stored successfully',
            'data_id': str(result.inserted_id),
            'project_id': project_id,
            'domain': domain,
            'traffic': traffic_data
        }, status=201)
        
    except Exception as e:
        logger.error(f'❌ Error storing test traffic: {e}')
        return Response({
            'status': 'error',
            'error': str(e)
        }, status=500)


@api_view(['POST'])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def test_store_serp_data(request):
    """
    TEST ENDPOINT: Store mock SERP data without API key
    
    POST /api/seo-results/test/store-serp-data/
    {
        "project_id": 2,
        "keyword": "AI SEO tools",
        "serp_data": {
            "position": 5,
            "url_rank": 7,
            "serp_url": "https://ajcraft.pk",
            "title": "AI SEO Tools - Expert Solutions",
            "meta_description": "Best AI powered SEO analysis and optimization"
        }
    }
    """
    try:
        project_id = request.data.get('project_id')
        keyword = request.data.get('keyword', '')
        serp_data = request.data.get('serp_data', {})
        
        if not project_id:
            return Response({'error': 'project_id required'}, status=400)
        
        # Get MongoDB connection
        from pymongo import MongoClient
        
        mongo_uri = os.getenv('MONGODB_URI')
        if not mongo_uri:
            return Response({'error': 'MongoDB not configured'}, status=500)
        
        client = MongoClient(mongo_uri)
        db = client['seo_data']
        
        # Store in SERP collection
        result = db['serp_rankings'].insert_one({
            'project_id': project_id,
            'keyword': keyword,
            'serp': serp_data,
            'created_at': datetime.utcnow(),
            'source': 'test_endpoint'
        })
        
        client.close()
        
        logger.info(f'✅ Test SERP data stored: project_id={project_id}, keyword={keyword}')
        
        return Response({
            'status': 'success',
            'message': 'SERP data stored successfully',
            'data_id': str(result.inserted_id),
            'project_id': project_id,
            'keyword': keyword,
            'serp': serp_data
        }, status=201)
        
    except Exception as e:
        logger.error(f'❌ Error storing test SERP: {e}')
        return Response({
            'status': 'error',
            'error': str(e)
        }, status=500)


@api_view(['GET'])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def test_get_website_traffic(request, project_id):
    """
    TEST ENDPOINT: Retrieve stored website traffic data
    
    GET /api/seo-results/test/get-website-traffic/2/
    """
    try:
        from pymongo import MongoClient
        
        mongo_uri = os.getenv('MONGODB_URI')
        if not mongo_uri:
            return Response({'error': 'MongoDB not configured'}, status=500)
        
        client = MongoClient(mongo_uri)
        db = client['seo_data']
        
        # Retrieve data
        traffic_docs = list(db['website_traffic'].find(
            {'project_id': int(project_id)},
            {'_id': 0}
        ).sort('created_at', -1).limit(10))
        
        client.close()
        
        return Response({
            'status': 'success',
            'project_id': project_id,
            'count': len(traffic_docs),
            'data': traffic_docs
        }, status=200)
        
    except Exception as e:
        logger.error(f'❌ Error retrieving test traffic: {e}')
        return Response({
            'status': 'error',
            'error': str(e)
        }, status=500)


@api_view(['GET'])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def test_get_serp_data(request, project_id):
    """
    TEST ENDPOINT: Retrieve stored SERP data
    
    GET /api/seo-results/test/get-serp-data/2/
    """
    try:
        from pymongo import MongoClient
        
        mongo_uri = os.getenv('MONGODB_URI')
        if not mongo_uri:
            return Response({'error': 'MongoDB not configured'}, status=500)
        
        client = MongoClient(mongo_uri)
        db = client['seo_data']
        
        # Retrieve data
        serp_docs = list(db['serp_rankings'].find(
            {'project_id': int(project_id)},
            {'_id': 0}
        ).sort('created_at', -1).limit(10))
        
        client.close()
        
        return Response({
            'status': 'success',
            'project_id': project_id,
            'count': len(serp_docs),
            'data': serp_docs
        }, status=200)
        
    except Exception as e:
        logger.error(f'❌ Error retrieving test SERP: {e}')
        return Response({
            'status': 'error',
            'error': str(e)
        }, status=500)


# ===============================
# SEO SCORE CALCULATION ENDPOINTS
# ===============================

@api_view(['GET'])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def get_page_endpoint_score(request, project_id, page_id, endpoint):
    """
    Calculate and return score for a specific page endpoint
    GET /api/score/page/{project_id}/{page_id}/{endpoint}/
    
    Example: /api/score/page/123/456/title_tag/
    Returns: {"score": 85, "label": "Good", "color": "#90EE90"}
    """
    try:
        project, error = _get_project_for_user(request.user, project_id)
        if error:
            return error

        # Get page data from database
        page = WebsitePage.objects.get(id=page_id, project=project)
        
        # Get SEO result for this page
        seo_result = SEOAnalysisResult.objects.filter(page=page).first()
        if not seo_result:
            return Response(
                {'error': 'No SEO analysis found for this page'},
                status=404
            )

        # Get endpoint data from stored response
        seo_data = seo_result.seo_data or {}
        endpoint_data = seo_data.get(endpoint)

        if endpoint_data is None:
            return Response(
                {'error': f'Endpoint data "{endpoint}" not found'},
                status=404
            )

        # Calculate score
        score = SeoScoreCalculator.calculate_score(endpoint, endpoint_data)
        label = SeoScoreCalculator.get_score_label(score)
        color = SeoScoreCalculator.get_score_color(score)

        return Response({
            'status': 'success',
            'project_id': project_id,
            'page_id': page_id,
            'endpoint': endpoint,
            'score': score,
            'label': label,
            'color': color,
            'data': endpoint_data
        }, status=200)

    except WebsitePage.DoesNotExist:
        return Response({'error': 'Page not found'}, status=404)
    except Exception as e:
        logger.error(f'❌ Error calculating page score: {e}')
        return Response({
            'status': 'error',
            'error': str(e)
        }, status=500)


@api_view(['GET'])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def get_page_all_scores(request, project_id, page_id):
    """
    Calculate and return scores for ALL endpoints of a page
    GET /api/score/page/{project_id}/{page_id}/all/
    
    Returns: {
        "page_id": 456,
        "scores": {
            "title_tag": {"score": 85, "label": "Good"},
            "meta_description": {"score": 90, "label": "Excellent"},
            ...
        },
        "overall_score": 87
    }
    """
    try:
        project, error = _get_project_for_user(request.user, project_id)
        if error:
            return error

        page = WebsitePage.objects.get(id=page_id, project=project)
        seo_result = SEOAnalysisResult.objects.filter(page=page).first()
        
        if not seo_result:
            return Response(
                {'error': 'No SEO analysis found for this page'},
                status=404
            )

        seo_data = seo_result.seo_data or {}
        scores = {}
        total_score = 0
        count = 0

        # Calculate scores for each endpoint
        for endpoint, data in seo_data.items():
            if data is not None:
                score = SeoScoreCalculator.calculate_score(endpoint, data)
                scores[endpoint] = {
                    'score': score,
                    'label': SeoScoreCalculator.get_score_label(score),
                    'color': SeoScoreCalculator.get_score_color(score)
                }
                total_score += score
                count += 1

        overall_score = round(total_score / count) if count > 0 else 0

        return Response({
            'status': 'success',
            'project_id': project_id,
            'page_id': page_id,
            'scores': scores,
            'overall_score': overall_score,
            'overall_label': SeoScoreCalculator.get_score_label(overall_score),
            'overall_color': SeoScoreCalculator.get_score_color(overall_score)
        }, status=200)

    except WebsitePage.DoesNotExist:
        return Response({'error': 'Page not found'}, status=404)
    except Exception as e:
        logger.error(f'❌ Error calculating all page scores: {e}')
        return Response({
            'status': 'error',
            'error': str(e)
        }, status=500)


@api_view(['GET'])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def get_domain_endpoint_score(request, project_id, endpoint):
    """
    Calculate and return score for a specific domain endpoint
    GET /api/score/domain/{project_id}/{endpoint}/
    
    Example: /api/score/domain/123/technical_audit/
    Returns: {"score": 75, "label": "Good", "color": "#90EE90"}
    """
    try:
        project, error = _get_project_for_user(request.user, project_id)
        if error:
            return error

        # Get domain data from project's stored responses
        stored_response = SEOStoredResponse.objects.filter(
            project=project,
            endpoint=endpoint
        ).first()

        if not stored_response:
            return Response(
                {'error': f'Domain data for endpoint "{endpoint}" not found'},
                status=404
            )

        data = stored_response.data or {}

        # Calculate score
        score = DomainScoreCalculator.calculate_domain_score(endpoint, {endpoint: data})
        label = SeoScoreCalculator.get_score_label(score)
        color = SeoScoreCalculator.get_score_color(score)

        return Response({
            'status': 'success',
            'project_id': project_id,
            'endpoint': endpoint,
            'score': score,
            'label': label,
            'color': color,
            'data': data
        }, status=200)

    except Exception as e:
        logger.error(f'❌ Error calculating domain score: {e}')
        return Response({
            'status': 'error',
            'error': str(e)
        }, status=500)


@api_view(['GET'])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def get_domain_all_scores(request, project_id):
    """
    Calculate and return scores for ALL domain endpoints
    GET /api/score/domain/{project_id}/all/
    
    Returns: {
        "project_id": 123,
        "scores": {
            "technical_audit": {"score": 80, "label": "Good"},
            "domain_authority": {"score": 70, "label": "Good"},
            ...
        },
        "overall_score": 75
    }
    """
    try:
        project, error = _get_project_for_user(request.user, project_id)
        if error:
            return error

        # Get all domain-level stored responses
        stored_responses = SEOStoredResponse.objects.filter(project=project)
        
        scores = {}
        total_score = 0
        count = 0

        for stored in stored_responses:
            endpoint = stored.endpoint
            data = stored.data or {}

            score = DomainScoreCalculator.calculate_domain_score(endpoint, {endpoint: data})
            
            scores[endpoint] = {
                'score': score,
                'label': SeoScoreCalculator.get_score_label(score),
                'color': SeoScoreCalculator.get_score_color(score)
            }
            total_score += score
            count += 1

        overall_score = round(total_score / count) if count > 0 else 0

        return Response({
            'status': 'success',
            'project_id': project_id,
            'scores': scores,
            'overall_score': overall_score,
            'overall_label': SeoScoreCalculator.get_score_label(overall_score),
            'overall_color': SeoScoreCalculator.get_score_color(overall_score)
        }, status=200)

    except Exception as e:
        logger.error(f'❌ Error calculating all domain scores: {e}')
        return Response({
            'status': 'error',
            'error': str(e)
        }, status=500)
