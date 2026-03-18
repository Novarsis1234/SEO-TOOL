# payments/pdf_score_fetcher.py
"""
PDF Score Fetcher Service

Fetches pre-calculated SEO scores from the backend API endpoints.
This ensures the PDF displays the exact same scores as the Flutter UI.

Domain-Level Endpoints (6):
- technical_audit
- domain_authority
- backlink_overview
- website_traffic
- serp_data
- robots_txt

Page-Level Endpoints (8):
- seo_content_analysis
- readability_score
- canonical
- headings
- helpful_content
- keyword_suggestions
- keyword_density
- pwa_audit
"""

import logging
from django.db import models
from payments.models import Project
from payments.mongodb_models import DomainLevelSEOResult, PageLevelSEOResult
from seo_results.services import SeoScoreCalculator, DomainScoreCalculator

logger = logging.getLogger(__name__)


class PDFScoreFetcher:
    """Fetches and prepares SEO scores for PDF generation"""
    
    DOMAIN_ENDPOINTS = [
        ("Technical Audit", "technical_audit"),
        ("Domain Authority", "domain_authority"),
        ("Backlink Overview", "backlink_overview"),
        ("Website Traffic", "website_traffic"),
        ("SERP Data", "serp_data"),
        ("Robots.txt", "robots_txt"),
    ]
    
    PAGE_ENDPOINTS = [
        ("SEO Content Analysis", "seo_content_analysis"),
        ("Readability Score", "readability_score"),
        ("Canonical", "canonical"),
        ("Headings", "headings"),
        ("Helpful Content", "helpful_content"),
        ("Keyword Suggestions", "keyword_suggestions"),
        ("Keyword Density", "keyword_density"),
        ("PWA Audit", "pwa_audit"),
        ("Image Analysis", "image_analysis"),
        ("Meta Description", "meta_description"),
        ("Word Count", "word_count"),
        ("Internal Links", "internal_links"),
        ("Title Tag", "title_tag"),
    ]
    
    @staticmethod
    def get_domain_scores(project_id: int) -> dict:
        """
        Fetch domain-level scores from MongoDB
        
        Args:
            project_id: Django Project ID
        
        Returns:
            Dictionary with endpoint names as keys and scores as values
            {
                "technical_audit": 80/100 (Good),
                "domain_authority": 75/100 (Good),
                ...
            }
        """
        scores = {}
        
        try:
            # Get the most recent domain-level result
            domain_result = DomainLevelSEOResult.objects(
                project_id=project_id
            ).order_by('-created_at').first()
            
            if not domain_result:
                logger.debug(f"No domain-level result for project {project_id}")
                return {}
            
            logger.info(f"✅ Found domain result for project {project_id}")
            
            # Calculate score for each domain endpoint
            for endpoint_label, endpoint_key in PDFScoreFetcher.DOMAIN_ENDPOINTS:
                score_val = "N/A"
                
                try:
                    endpoint_data = getattr(domain_result, endpoint_key, None)
                    
                    if endpoint_data is None or not endpoint_data:
                        logger.debug(f"  No data for {endpoint_label}")
                        scores[endpoint_key] = score_val
                        continue
                    
                    # Convert mongoengine DictField to regular dict
                    if hasattr(endpoint_data, 'to_mongo'):
                        endpoint_data = endpoint_data.to_mongo()
                    elif not isinstance(endpoint_data, dict):
                        endpoint_data = dict(endpoint_data)
                    
                    # Calculate score using backend calculator
                    score = DomainScoreCalculator.calculate_domain_score(
                        endpoint_key,
                        {endpoint_key: endpoint_data}
                    )
                    label = SeoScoreCalculator.get_score_label(score)
                    score_val = f"{score}/100 ({label})"
                    logger.info(f"  ✅ {endpoint_label}: {score_val}")
                    
                except Exception as e:
                    logger.error(f"Error calculating score for {endpoint_key}: {e}", exc_info=True)
                    score_val = "N/A"
                
                scores[endpoint_key] = score_val
            
            return scores
            
        except Exception as e:
            logger.error(f"Error fetching domain scores: {e}", exc_info=True)
            return {}

    @staticmethod
    def get_overall_domain_score(project_id: int) -> int:
        """
        Calculate the overall domain score by averaging all available endpoint scores.
        """
        try:
            scores = PDFScoreFetcher.get_domain_scores(project_id)
            if not scores:
                return 0
            
            numeric_scores = []
            for val in scores.values():
                if isinstance(val, str) and "/" in val:
                    try:
                        score_part = val.split("/")[0]
                        numeric_scores.append(int(score_part))
                    except:
                        pass
            
            if not numeric_scores:
                return 0
            
            return sum(numeric_scores) // len(numeric_scores)
        except Exception as e:
            logger.error(f"Error calculating overall domain score: {e}")
            return 0
    
    @staticmethod
    def get_page_scores(project_id: int, page_id: str = None) -> dict:
        """
        Fetch page-level scores from MongoDB
        
        Args:
            project_id: Django Project ID
            page_id: Optional specific page ID. If None, uses latest result
        
        Returns:
            Dictionary with endpoint names as keys and scores as values
            {
                "seo_content_analysis": 78/100 (Good),
                "readability_score": 82/100 (Good),
                ...
            }
        """
        scores = {}
        
        try:
            # Get page-level results
            query = PageLevelSEOResult.objects(project_id=project_id)
            
            if page_id:
                query = query(website_page_id=page_id)
            
            # Get most recent result
            query = query.order_by('-created_at')
            
            if query.count() == 0:
                logger.debug(f"No page-level results for project {project_id}")
                return {}
            
            page_result = query.first()
            logger.info(f"✅ Found page result for project {project_id}")
            
            # Calculate score for each page endpoint
            for endpoint_label, endpoint_key in PDFScoreFetcher.PAGE_ENDPOINTS:
                score_val = "N/A"
                
                try:
                    endpoint_data = getattr(page_result, endpoint_key, None)
                    
                    if endpoint_data is None or not endpoint_data:
                        logger.debug(f"  No data for {endpoint_label}")
                        scores[endpoint_key] = score_val
                        continue
                    
                    # Convert mongoengine DictField to regular dict
                    if hasattr(endpoint_data, 'to_mongo'):
                        endpoint_data = endpoint_data.to_mongo()
                    elif not isinstance(endpoint_data, dict):
                        endpoint_data = dict(endpoint_data)
                    
                    # Calculate score using backend calculator
                    score = SeoScoreCalculator.calculate_score(
                        endpoint_key,
                        endpoint_data
                    )
                    label = SeoScoreCalculator.get_score_label(score)
                    score_val = f"{score}/100 ({label})"
                    logger.info(f"  ✅ {endpoint_label}: {score_val}")
                    
                except Exception as e:
                    logger.error(f"Error calculating score for {endpoint_key}: {e}", exc_info=True)
                    score_val = "N/A"
                
                scores[endpoint_key] = score_val
            
            return scores
            
        except Exception as e:
            logger.error(f"Error fetching page scores: {e}", exc_info=True)
            return {}

    @staticmethod
    def get_overall_page_score(page_result) -> int:
        """
        Calculate the overall page score (primarily from seo_content_analysis).
        """
        try:
            from seo_results.services import SeoScoreCalculator
            
            # 1. Try SEO Content Analysis (matches Flutter's main score)
            if hasattr(page_result, 'seo_content_analysis') and page_result.seo_content_analysis:
                data = page_result.seo_content_analysis
                if hasattr(data, 'to_mongo'):
                    data = data.to_mongo()
                score = SeoScoreCalculator.calculate_score('seo_content_analysis', data)
                if score > 0:
                    return score
            
            # 2. Fallback: Average of all available endpoints
            numeric_scores = []
            for endpoint_label, endpoint_key in PDFScoreFetcher.PAGE_ENDPOINTS:
                endpoint_data = getattr(page_result, endpoint_key, None)
                if endpoint_data:
                    if hasattr(endpoint_data, 'to_mongo'):
                        endpoint_data = endpoint_data.to_mongo()
                    score = SeoScoreCalculator.calculate_score(endpoint_key, endpoint_data)
                    if score > 0:
                        numeric_scores.append(score)
            
            if numeric_scores:
                return sum(numeric_scores) // len(numeric_scores)
            
            return 0
        except Exception as e:
            logger.error(f"Error calculating overall page score: {e}")
            return 0

    @staticmethod
    def get_analyzed_pages_with_scores(project_id: int) -> list:
        """
        Get all analyzed pages for a project with their overall scores.
        """
        try:
            # Fetch all page-level results for this project, latest first
            results = PageLevelSEOResult.objects(project_id=project_id).order_by('-created_at')
            
            # Use a dict to keep only the latest result per URL
            unique_pages = {}
            for res in results:
                if res.url not in unique_pages:
                    unique_pages[res.url] = {
                        "url": res.url,
                        "title": res.title or "Untitled",
                        "score": PDFScoreFetcher.get_overall_page_score(res)
                    }
            
            return list(unique_pages.values())
        except Exception as e:
            logger.error(f"Error fetching analyzed pages with scores: {e}")
            return []
    
    @staticmethod
    def get_all_project_scores(project_id: int) -> dict:
        """
        Fetch both domain-level and page-level scores for a project
        
        Returns:
            {
                "domain": {...},
                "pages": {...}
            }
        """
        return {
            "domain": PDFScoreFetcher.get_domain_scores(project_id),
            "pages": PDFScoreFetcher.get_page_scores(project_id)
        }
