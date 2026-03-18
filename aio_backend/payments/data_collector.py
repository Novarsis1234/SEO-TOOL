# payments/data_collector.py

from payments.models import UserPlan, Project, ReportSettings
from payments.mongodb_models import DomainLevelSEOResult, PageLevelSEOResult
from seo_results.models import SEOStoredResponse
from datetime import timedelta
from django.utils import timezone
from pymongo import MongoClient
import os
import logging

logger = logging.getLogger(__name__)

ALLOWED_FIELDS = {
    "seo_content_analysis",
    "technical_audit",
    "authority_score",
    "backlink_overview",
    "internal_links",
    "canonical",
    "meta_description",
    "headings",
    "title_tag",
    "word_count",
    "pwa_audit",
    "backlinks",
    "lost_backlinks",
    "keyword_suggestions",
    "keyword_ideas",
    "related_keyword",
    "content_writer",
    "news_discover",
    "image_analysis",
}

def get_frequency_date_range(frequency):
    """
    Get date range based on report frequency
    
    Returns: (start_date, end_date) tuple
    """
    today = timezone.now().date()
    
    if frequency == "Daily":
        # Last 24 hours (yesterday to today)
        start_date = today - timedelta(days=1)
        end_date = today
        
    elif frequency == "Weekly":
        # Last 7 days (Monday to Sunday)
        days_back = today.weekday()
        start_date = today - timedelta(days=days_back)
        end_date = today + timedelta(days=1)
        
    elif frequency == "Monthly":
        # Last 30 days
        start_date = today - timedelta(days=30)
        end_date = today
        
    else:  # Default to Weekly
        days_back = today.weekday()
        start_date = today - timedelta(days=days_back)
        end_date = today + timedelta(days=1)
    
    return start_date, end_date

def collect_full_seo_data(user, frequency="Weekly"):
    """
    Collect full SEO data for reports from MongoDB (current implementation).
    Falls back to legacy SEOStoredResponse if MongoDB data not available.
    
    Args:
        user: Django user object
        frequency: Report frequency (Daily, Weekly, Monthly)
    
    Returns: Dictionary with plan, projects, and metadata
    """
    # ---- USER PLAN ----
    plan = UserPlan.objects.filter(user=user, active=True).last()

    plan_data = {
        "plan_name": plan.plan_name if plan else "No active plan",
        "purchase_date": plan.purchase_date if plan else None,
        "expiry_date": plan.expiry_date if plan else None,
        "remaining_credits": plan.remaining_credits if plan else 0,
        "billing_cycle": plan.billing_cycle if plan else None,
    }

    # ---- USER PROJECTS ----
    projects = Project.objects.filter(user=user)
    project_data = []
    
    # Get date range based on frequency
    start_date, end_date = get_frequency_date_range(frequency)

    for project in projects:
        seo_json = {}
        
        try:
            # ========================================
            # TRY MONGODB FIRST (Current Implementation)
            # ========================================
            
            # Get domain-level results
            domain_result = DomainLevelSEOResult.objects.filter(
                project_id=project.id,
                created_at__gte=start_date,
                created_at__lte=end_date
            ).order_by('-created_at').first()
            
            if domain_result:
                logger.info(f"✅ Found domain-level MongoDB result for project {project.id}")
                # Extract domain-level endpoints
                domain_fields = [
                    "technical_audit",
                    "domain_authority",
                    "backlink_overview",
                    "website_traffic",
                    "serp_data",
                    "robots_txt",
                ]
                
                for field in domain_fields:
                    if hasattr(domain_result, field):
                        field_data = getattr(domain_result, field, {})
                        # Convert mongoengine DictField to plain dict
                        if field_data:
                            if hasattr(field_data, 'to_mongo'):
                                field_data = field_data.to_mongo()
                            elif not isinstance(field_data, dict):
                                field_data = dict(field_data)
                            
                            if field_data:
                                seo_json[field] = field_data
                                logger.debug(f"  ✅ {field}: {list(field_data.keys())}")
            
            # Get page-level results (aggregate all pages for this project)
            page_results = PageLevelSEOResult.objects.filter(
                project_id=project.id,
                created_at__gte=start_date,
                created_at__lte=end_date
            ).order_by('-created_at')
            
            # Check if results exist (mongoengine doesn't have .exists(), use count)
            if page_results.count() > 0:
                logger.info(f"✅ Found {page_results.count()} page-level MongoDB results for project {project.id}")
                
                # Get the most recent page-level result (we use the latest analysis)
                latest_page_result = page_results[0]  # mongoengine uses indexing instead of .first()
                
                page_fields = [
                    "seo_content_analysis",
                    "readability_score",
                    "canonical",
                    "headings",
                    "helpful_content",
                    "keyword_suggestions",
                    "keyword_density",
                    "pwa_audit",
                    "image_analysis",
                    "meta_description",
                    "word_count",
                    "internal_links",
                    "title_tag",
                ]
                
                for field in page_fields:
                    if hasattr(latest_page_result, field):
                        field_data = getattr(latest_page_result, field, {})
                        # Convert mongoengine DictField to plain dict
                        if field_data:
                            if hasattr(field_data, 'to_mongo'):
                                field_data = field_data.to_mongo()
                            elif not isinstance(field_data, dict):
                                field_data = dict(field_data)
                            
                            if field_data:
                                seo_json[field] = field_data
                                logger.debug(f"  ✅ {field}: {list(field_data.keys())}")
        
        except Exception as e:
            logger.warning(f"⚠️ MongoDB retrieval failed for project {project.id}: {e}")
            seo_json = {}
        
        # If no MongoDB data, try legacy SEOStoredResponse
        if not seo_json:
            try:
                logger.info(f"Falling back to legacy SEOStoredResponse for project {project.id}")
                seo_response = SEOStoredResponse.objects.filter(
                    project=project,
                    updated_at__date__gte=start_date,
                    updated_at__date__lte=end_date
                ).latest('updated_at')
                seo_json = seo_response.seo_results
            except SEOStoredResponse.DoesNotExist:
                logger.warning(f"No SEO results found for project {project.id}")
                seo_json = {}

        # Filter SEO data to allowed fields
        filtered_seo = {k: seo_json.get(k) for k in ALLOWED_FIELDS if k in seo_json}

        project_data.append({
            "domain_name": project.domain_name,
            "domain_url": project.domain_url,
            "keyword": project.keyword,
            "seo_results": filtered_seo,
            "frequency": frequency,
            "date_range": {
                "start": str(start_date),
                "end": str(end_date)
            }
        })

    return {
        "plan": plan_data,
        "projects": project_data,
        "metadata": {
            "frequency": frequency,
            "date_range": {
                "start": str(start_date),
                "end": str(end_date)
            }
        }
    }
