"""
Scoring Service for PDF Reports and API Responses
Integrates SeoScoreCalculator to enrich data with calculated scores
"""

import logging
from seo_results.services import SeoScoreCalculator, DomainScoreCalculator

logger = logging.getLogger(__name__)


class ScoringService:
    """
    Service to add calculated scores to SEO data structures
    Used by PDF generation and API responses
    """

    @staticmethod
    def enrich_page_scores(page_data: dict) -> dict:
        """
        Add calculated scores to page-level data
        
        Args:
            page_data: Dictionary with endpoint data for a page
            
        Returns:
            Enhanced dictionary with scores added
        """
        enriched = dict(page_data)
        enriched['scores'] = {}
        
        for endpoint, data in page_data.items():
            if endpoint == 'scores' or data is None:
                continue
                
            try:
                score = SeoScoreCalculator.calculate_score(endpoint, data)
                enriched['scores'][endpoint] = {
                    'score': score,
                    'label': SeoScoreCalculator.get_score_label(score),
                    'color': SeoScoreCalculator.get_score_color(score)
                }
            except Exception as e:
                logger.error(f"Error calculating score for endpoint {endpoint}: {e}")
                enriched['scores'][endpoint] = {'score': 0, 'label': 'Poor', 'color': '#DC143C'}
        
        # Calculate overall page score
        if enriched['scores']:
            scores_list = [s['score'] for s in enriched['scores'].values()]
            overall = sum(scores_list) // len(scores_list) if scores_list else 0
            enriched['overall_score'] = overall
            enriched['overall_label'] = SeoScoreCalculator.get_score_label(overall)
            enriched['overall_color'] = SeoScoreCalculator.get_score_color(overall)
        
        return enriched

    @staticmethod
    def enrich_domain_scores(domain_endpoints: dict) -> dict:
        """
        Add calculated scores to domain-level data
        
        Args:
            domain_endpoints: Dictionary with domain endpoint data
            
        Returns:
            Enhanced dictionary with scores added
        """
        enriched = dict(domain_endpoints)
        enriched['scores'] = {}
        
        domain_endpoint_keys = [
            'technical_audit', 'domain_authority', 'backlink_overview',
            'robots_txt', 'website_traffic', 'serp_data'
        ]
        
        for endpoint in domain_endpoint_keys:
            if endpoint not in domain_endpoints:
                continue
                
            try:
                score = DomainScoreCalculator.calculate_domain_score(
                    endpoint,
                    {endpoint: domain_endpoints[endpoint]}
                )
                enriched['scores'][endpoint] = {
                    'score': score,
                    'label': SeoScoreCalculator.get_score_label(score),
                    'color': SeoScoreCalculator.get_score_color(score)
                }
            except Exception as e:
                logger.error(f"Error calculating domain score for endpoint {endpoint}: {e}")
                enriched['scores'][endpoint] = {'score': 0, 'label': 'Poor', 'color': '#DC143C'}
        
        # Calculate overall domain score
        if enriched['scores']:
            scores_list = [s['score'] for s in enriched['scores'].values()]
            overall = sum(scores_list) // len(scores_list) if scores_list else 0
            enriched['overall_score'] = overall
            enriched['overall_label'] = SeoScoreCalculator.get_score_label(overall)
            enriched['overall_color'] = SeoScoreCalculator.get_score_color(overall)
        
        return enriched

    @staticmethod
    def enrich_seo_results(seo_results: dict) -> dict:
        """
        Add calculated scores to complete SEO results
        
        Args:
            seo_results: Dictionary with all endpoint data
            
        Returns:
            Enhanced dictionary with scores added to each endpoint
        """
        enriched = dict(seo_results)
        enriched['endpoint_scores'] = {}
        
        for endpoint, data in seo_results.items():
            if endpoint in ['endpoint_scores'] or data is None:
                continue
                
            try:
                score = SeoScoreCalculator.calculate_score(endpoint, data)
                enriched['endpoint_scores'][endpoint] = {
                    'score': score,
                    'label': SeoScoreCalculator.get_score_label(score),
                    'color': SeoScoreCalculator.get_score_color(score)
                }
            except Exception as e:
                logger.error(f"Error calculating score for endpoint {endpoint}: {e}")
                enriched['endpoint_scores'][endpoint] = {'score': 0, 'label': 'Poor', 'color': '#DC143C'}
        
        # Calculate overall score
        if enriched['endpoint_scores']:
            scores_list = [s['score'] for s in enriched['endpoint_scores'].values()]
            overall = sum(scores_list) // len(scores_list) if scores_list else 0
            enriched['overall_score'] = overall
            enriched['overall_label'] = SeoScoreCalculator.get_score_label(overall)
            enriched['overall_color'] = SeoScoreCalculator.get_score_color(overall)
        
        return enriched

    @staticmethod
    def format_score_for_pdf(score: int, label: str = None) -> str:
        """Format score for PDF display"""
        if label is None:
            label = SeoScoreCalculator.get_score_label(score)
        return f"{score}/100 ({label})"

    @staticmethod
    def get_score_emoji(score: int) -> str:
        """Get emoji for score"""
        if score >= 80:
            return "✅"
        elif score >= 60:
            return "✅"
        elif score >= 40:
            return "⚠️"
        else:
            return "❌"
