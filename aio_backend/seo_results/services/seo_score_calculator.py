"""
SEO Score Calculator Service - Backend implementation matching Flutter's SeoScoreCalculator
Implements all scoring logic from Flutter to ensure consistency across platforms
"""

import json
import math
from typing import Any, Dict, List, Union


class SeoScoreCalculator:
    """
    Backend SEO score calculation service
    Mirrors the Flutter SeoScoreCalculator to ensure consistent scoring
    """

    @staticmethod
    def calculate_seo_content_analysis_score(data: Any) -> int:
        """
        Calculate SEO Content Analysis score from "Overall SEO score" field
        Score Range: 0-100
        """
        if not isinstance(data, dict):
            return 0

        # Look for score in Overview
        overview = data.get('Overview', {})
        if isinstance(overview, dict):
            score = overview.get('Overall SEO score')
            if score is not None:
                # Handle int, float, string
                try:
                    score_val = int(float(score))
                    return max(0, min(100, score_val))
                except (ValueError, TypeError):
                    pass

        # Fallback: Try top-level keys
        # ✅ 'Overall SEO score': Original API key
        # ✅ 'overall_score', 'score': Added by background worker
        for key in ['Overall SEO score', 'overall_score', 'score']:
            score = data.get(key)
            if score is not None:
                try:
                    score_val = int(float(score))
                    return max(0, min(100, score_val))
                except (ValueError, TypeError):
                    continue

        return 0

    @staticmethod
    def calculate_readability_score(data: Any) -> int:
        """
        Calculate Readability Score from Flesch-Kincaid Reading Ease metric
        Score Range: 0-100
        """
        if not isinstance(data, dict):
            return 0

        stats = data.get('data', {})
        if not isinstance(stats, dict):
            return 0

        flesch = stats.get('Flesch Kincaid Reading Ease', {})
        if not isinstance(flesch, dict):
            return 0

        score = flesch.get('score')
        if score is not None:
            score_val = int(score) if isinstance(score, (int, float)) else int(str(score)) if str(score).isdigit() else 0
            return max(0, min(100, score_val))

        return 0

    @staticmethod
    def calculate_canonical_score(data: Any) -> int:
        """
        Calculate Canonical tag score
        0 = not found
        20 = found but empty
        60 = differs from input
        100 = matches input
        """
        data_list = []

        if isinstance(data, list):
            data_list = data
        elif isinstance(data, dict):
            if isinstance(data.get('data'), list):
                data_list = data['data']
            else:
                data_list = [data]
        else:
            return 0

        if not data_list:
            return 0

        first = data_list[0] if isinstance(data_list[0], dict) else {}
        found = str(first.get('Canonical found', '')).lower()
        input_url = first.get('Input URL', '')
        canonical_url = first.get('Canonical', '')

        if not found or found == 'not found':
            return 0
        if not canonical_url:
            return 20
        if input_url == canonical_url:
            return 100
        return 60

    @staticmethod
    def calculate_image_analysis_score(data: Any) -> int:
        """
        Calculate Image Analysis score: (SEO Score / Max SEO score available) * 100
        """
        target_map = {}

        if isinstance(data, list) and data and isinstance(data[0], dict):
            target_map = data[0]
        elif isinstance(data, dict):
            if isinstance(data.get('data'), list) and data['data']:
                first_item = data['data'][0]
                if isinstance(first_item, dict):
                    target_map = first_item
                else:
                    target_map = data
            else:
                target_map = data
        else:
            return 0

        seo_score = target_map.get('SEO Score')
        max_score = target_map.get('Max SEO score available')

        if seo_score is None or max_score is None:
            return 0

        seo_val = float(seo_score) if isinstance(seo_score, (int, float)) else float(str(seo_score)) if str(seo_score).replace('.', '').isdigit() else 0
        max_val = float(max_score) if isinstance(max_score, (int, float)) else float(str(max_score)) if str(max_score).replace('.', '').isdigit() else 1

        if max_val > 0:
            percentage = round((seo_val / max_val) * 100)
            return max(0, min(100, percentage))

        return 0

    @staticmethod
    def calculate_headings_score(data: Any) -> int:
        """
        Calculate Headings score based on h1-h6 structure
        """
        if not isinstance(data, dict):
            return 0

        heading_map = data.copy()
        if isinstance(data.get('data'), dict):
            heading_map = data['data']

        score = 50  # Base score

        # H1 scoring
        h1 = heading_map.get('h1', [])
        h1_count = len(h1) if isinstance(h1, list) else 0

        if h1_count == 0:
            score -= 30
        elif h1_count == 1:
            score += 10
        else:
            score -= 20

        # Total heading count
        total = 0
        for tag in ['h1', 'h2', 'h3', 'h4', 'h5', 'h6']:
            tag_list = heading_map.get(tag, [])
            if isinstance(tag_list, list):
                total += len(tag_list)

        # Heading structure scoring
        if 3 <= total <= 15:
            score += 20
        elif total > 15:
            score -= 10

        return max(0, min(100, score))

    @staticmethod
    def calculate_helpful_content_score(data: Any) -> int:
        """
        Calculate Helpful Content score
        Formula: (main 50% + category average 30% + earned/available ratio 20%)
        """
        if not isinstance(data, dict):
            return 0

        try:
            earned = data.get('earned points', 0)
            available = data.get('available points', 0)

            earned_num = float(earned) if isinstance(earned, (int, float)) else float(str(earned)) if str(earned).replace('.', '').isdigit() else 0
            available_num = float(available) if isinstance(available, (int, float)) else float(str(available)) if str(available).replace('.', '').isdigit() else 0

            if available_num == 0:
                return 0

            main_score = (earned_num / available_num) * 100
            weighted_main = main_score * 0.5

            # Category average
            category_score = data.get('category score', {})
            cat_total = 0
            count = 0

            if isinstance(category_score, dict):
                for _, value in category_score.items():
                    if isinstance(value, dict):
                        c_earned = value.get('earned points', 0)
                        c_available = value.get('available points', 0)

                        c_earned_num = float(c_earned) if isinstance(c_earned, (int, float)) else float(str(c_earned)) if str(c_earned).replace('.', '').isdigit() else 0
                        c_available_num = float(c_available) if isinstance(c_available, (int, float)) else float(str(c_available)) if str(c_available).replace('.', '').isdigit() else 0

                        if c_available_num > 0:
                            cat_total += (c_earned_num / c_available_num) * 100
                            count += 1

            avg_category = cat_total / count if count > 0 else 0
            weighted_category = avg_category * 0.3

            weighted_earned = main_score * 0.2

            final_score = round(weighted_main + weighted_category + weighted_earned)
            return max(0, min(100, final_score))

        except Exception as e:
            print(f"Error in calculate_helpful_content_score: {e}")
            return 0

    @staticmethod
    def calculate_on_page_links_score(data: Any) -> int:
        """
        Calculate On Page Links (internal-links) score from SEO Score field
        """
        if not isinstance(data, dict):
            return 0

        earned = data.get('SEO Score')
        max_score = data.get('Max SEO score available')

        earned_num = float(earned) if isinstance(earned, (int, float)) else float(str(earned)) if str(earned).replace('.', '').isdigit() else 0
        max_num = float(max_score) if isinstance(max_score, (int, float)) else float(str(max_score)) if str(max_score).replace('.', '').isdigit() else 0

        if max_num == 0:
            return 0

        percentage = round((earned_num / max_num) * 100)
        return max(0, min(100, percentage))

    @staticmethod
    def calculate_keyword_suggestions_score(data: Any) -> int:
        """
        Calculate Keyword Suggestions score (Count-based)
        0 suggestions = 100% (fully optimized)
        Many suggestions = lower score
        """
        try:
            suggestions = []

            if isinstance(data, list):
                suggestions = data
            elif isinstance(data, dict):
                if isinstance(data.get('data'), list):
                    suggestions = data['data']
                elif isinstance(data.get('suggestions'), list):
                    suggestions = data['suggestions']

            count = len(suggestions)

            if count == 0:
                return 100  # No suggestions = fully optimized
            elif count <= 5:
                return 75   # Few suggestions
            elif count <= 15:
                return 50   # Moderate keywords
            elif count <= 50:
                return 30   # Many keywords
            else:
                return 10   # Very many keywords

        except Exception as e:
            print(f"Error in calculate_keyword_suggestions_score: {e}")
            return 0

    @staticmethod
    def calculate_keyword_density_score(data: Any) -> int:
        """
        Calculate Keyword Density score
        """
        try:
            keywords = []

            if isinstance(data, list):
                keywords = data
            elif isinstance(data, dict) and isinstance(data.get('data'), list):
                keywords = data['data']
            else:
                return 0

            if not keywords:
                return 0

            total_density = 0
            valid_count = 0
            keyword_types = set()
            has_high_density = False
            has_keyword = False

            for k in keywords:
                if not isinstance(k, dict):
                    continue

                raw_density = k.get('Keyword density') or k.get('keyword density') or k.get('density')
                keyword_type = str(k.get('Keyword type', '')).lower()

                if keyword_type:
                    keyword_types.add(keyword_type)

                density = 0
                if isinstance(raw_density, str):
                    density = float(raw_density.replace('%', ''))
                elif isinstance(raw_density, (int, float)):
                    density = float(raw_density)

                if density > 0:
                    has_keyword = True
                    valid_count += 1
                    total_density += density

                if density > 4:
                    has_high_density = True

            if not has_keyword or valid_count == 0:
                return 0

            avg_density = total_density / valid_count

            # Density Quality (70%)
            if 0.5 <= avg_density <= 2.5:
                density_score = 100
            elif 0.3 <= avg_density < 0.5:
                density_score = 80
            elif 2.5 < avg_density <= 3.5:
                density_score = 70
            elif avg_density >= 0.1:
                density_score = 50
            else:
                density_score = 0

            # Coverage / Distribution (20%)
            keyword_count = len(keyword_types)
            if keyword_count >= 3:
                coverage_score = 100
            elif keyword_count == 2:
                coverage_score = 70
            elif keyword_count == 1:
                coverage_score = 40
            else:
                coverage_score = 0

            score = (density_score * 0.7) + (coverage_score * 0.2)

            # Penalties
            if has_high_density:
                score -= 20
            if avg_density < 0.2:
                score -= 10

            return max(0, min(100, round(score)))

        except Exception as e:
            print(f"Error in calculate_keyword_density_score: {e}")
            return 0

    @staticmethod
    def calculate_pwa_audit_score(data: Any) -> int:
        """
        Calculate PWA Audit score
        Google PWA Score is already a percentage (0-100)
        """
        try:
            target_map = {}

            if isinstance(data, list) and data and isinstance(data[0], dict):
                target_map = data[0]
            elif isinstance(data, dict):
                if isinstance(data.get('data'), list) and data['data']:
                    first_item = data['data'][0]
                    if isinstance(first_item, dict):
                        target_map = first_item
                    else:
                        target_map = data
                else:
                    target_map = data
            else:
                return 0

            score = target_map.get('Google PWA Score')

            if isinstance(score, (int, float)):
                result = round(score)
                return max(0, min(100, result))

            return 0

        except Exception as e:
            print(f"Error in calculate_pwa_audit_score: {e}")
            return 0

    @staticmethod
    def calculate_title_tag_score(data: Any) -> int:
        """
        Calculate Title Tag score
        Formula: (score / max) * 100
        """
        try:
            target_map = {}

            if isinstance(data, list) and data and isinstance(data[0], dict):
                target_map = dict(data[0])
            elif isinstance(data, dict):
                target_map = dict(data)
            else:
                return 0

            seo_score = target_map.get('SEO Score')
            max_score = target_map.get('Max SEO score available')

            if seo_score is not None and max_score is not None:
                if isinstance(max_score, (int, float)) and max_score > 0:
                    seo_val = float(seo_score) if isinstance(seo_score, (int, float)) else float(str(seo_score)) if str(seo_score).replace('.', '').isdigit() else 0
                    percentage = round((seo_val / float(max_score)) * 100)
                    return max(0, min(100, percentage))

            return 0

        except Exception as e:
            print(f"Error in calculate_title_tag_score: {e}")
            return 0

    @staticmethod
    def calculate_meta_description_score(data: Any) -> int:
        """
        Calculate Meta Description score
        Formula: (SEO Score / Max SEO score available) * 100
        """
        try:
            target_map = {}

            if isinstance(data, list) and data and isinstance(data[0], dict):
                target_map = data[0]
            elif isinstance(data, dict):
                target_map = data
            else:
                return 0

            seo_score = target_map.get('SEO Score')
            max_score = target_map.get('Max SEO score available')

            if seo_score is None or max_score is None:
                return 0

            seo_val = float(seo_score) if isinstance(seo_score, (int, float)) else float(str(seo_score)) if str(seo_score).replace('.', '').isdigit() else 0
            max_val = float(max_score) if isinstance(max_score, (int, float)) else float(str(max_score)) if str(max_score).replace('.', '').isdigit() else 1

            if max_val > 0:
                percentage = round((seo_val / max_val) * 100)
                return max(0, min(100, percentage))

            return 0

        except Exception as e:
            print(f"Error in calculate_meta_description_score: {e}")
            return 0

    @staticmethod
    def calculate_word_count_score(data: Any) -> int:
        """
        Calculate Word Count score from SEO Score field
        """
        try:
            target_map = {}

            if isinstance(data, list) and data and isinstance(data[0], dict):
                target_map = data[0]
            elif isinstance(data, dict):
                target_map = data
            else:
                return 0

            seo_score = target_map.get('SEO Score')
            max_score = target_map.get('Max SEO score available')

            if seo_score is None or max_score is None:
                return 0

            earned = float(seo_score) if isinstance(seo_score, (int, float)) else float(str(seo_score)) if str(seo_score).replace('.', '').isdigit() else 0
            max_val = float(max_score) if isinstance(max_score, (int, float)) else float(str(max_score)) if str(max_score).replace('.', '').isdigit() else 1

            if max_val <= 0:
                return 0

            percentage = round((earned / max_val) * 100)
            return max(0, min(100, percentage))

        except Exception as e:
            print(f"Error in calculate_word_count_score: {e}")
            return 0

    @staticmethod
    def get_score_label(score: int) -> str:
        """Get score label based on score value"""
        if score >= 80:
            return 'Excellent'
        elif score >= 60:
            return 'Good'
        elif score >= 40:
            return 'Average'
        else:
            return 'Poor'

    @staticmethod
    def get_score_color(score: int) -> str:
        """Get score color based on score value"""
        if score >= 80:
            return '#28a745'  # Green
        elif score >= 60:
            return '#90EE90'  # Light green
        elif score >= 40:
            return '#FFA500'  # Orange
        else:
            return '#DC143C'  # Red

    @staticmethod
    def calculate_score(endpoint: str, data: Any) -> int:
        """
        Calculate score for any endpoint
        """
        endpoint = endpoint.lower().strip()

        # Scoring logic matching Flutter implementation
        if endpoint in ['title', 'title_tag']:
            return SeoScoreCalculator.calculate_title_tag_score(data)

        elif endpoint in ['pwa', 'pwa_audit']:
            return SeoScoreCalculator.calculate_pwa_audit_score(data)

        elif endpoint in ['keyword', 'keyword_suggestions']:
            return SeoScoreCalculator.calculate_keyword_suggestions_score(data)

        elif endpoint in ['meta', 'meta_description']:
            return SeoScoreCalculator.calculate_meta_description_score(data)

        elif endpoint in ['h1', 'headings']:
            return SeoScoreCalculator.calculate_headings_score(data)

        elif endpoint in ['readability', 'readability_score']:
            return SeoScoreCalculator.calculate_readability_score(data)

        elif endpoint == 'seo_content_analysis':
            return SeoScoreCalculator.calculate_seo_content_analysis_score(data)

        elif endpoint == 'canonical':
            return SeoScoreCalculator.calculate_canonical_score(data)

        elif endpoint == 'image_analysis':
            return SeoScoreCalculator.calculate_image_analysis_score(data)

        elif endpoint == 'helpful_content':
            return SeoScoreCalculator.calculate_helpful_content_score(data)

        elif endpoint in ['on_page_links', 'internal-links']:
            return SeoScoreCalculator.calculate_on_page_links_score(data)

        elif endpoint == 'keyword_density':
            return SeoScoreCalculator.calculate_keyword_density_score(data)

        elif endpoint == 'word_count':
            return SeoScoreCalculator.calculate_word_count_score(data)

        else:
            print(f"Unknown endpoint: {endpoint}")
            return 0


# Domain-level score calculations
class DomainScoreCalculator:
    """Domain-level SEO score calculations"""

    @staticmethod
    def calculate_technical_audit_score(raw_data: Dict[str, Any]) -> int:
        """
        Calculate Technical Audit score
        Percentage of passed/optimized checks
        """
        try:
            analysis = raw_data.get('data', {}).get('data', {}).get('Technical analysis', {})

            failed = analysis.get('Failed', []) if isinstance(analysis.get('Failed'), list) else []
            passed = analysis.get('Passed', []) if isinstance(analysis.get('Passed'), list) else []

            all_items = [*failed, *passed]
            unique = {}

            for item in all_items:
                if isinstance(item, dict):
                    key = str(item.get('element name', '')).lower().strip()
                    if key:
                        unique[key] = item

            values = list(unique.values())
            if not values:
                return 0

            passed_count = sum(
                1 for e in values
                if 'optimized' in str(e.get('status', '')).lower()
            )

            return round((passed_count / len(values)) * 100)

        except Exception as e:
            print(f"Error in calculate_technical_audit_score: {e}")
            return 0

    @staticmethod
    def calculate_domain_authority_score(raw_data: Dict[str, Any]) -> int:
        """
        Calculate Domain Authority score
        Formula: (DA * 0.7) + (PA * 0.3)
        """
        try:
            data_list = raw_data.get('data', {}).get('data')
            if not isinstance(data_list, list):
                return 0

            domain_authority = 0
            page_authority = 0

            for item in data_list:
                if isinstance(item, dict):
                    domain_authority = item.get('Domain Authority Score', domain_authority)
                    page_authority = item.get('Page Authority Score', page_authority)

            score = round((domain_authority * 0.7) + (page_authority * 0.3))
            return max(0, min(100, score))

        except Exception as e:
            print(f"Error in calculate_domain_authority_score: {e}")
            return 0

    @staticmethod
    def calculate_backlink_score(data: Dict[str, Any]) -> int:
        """
        Calculate Backlink score
        Factors: unique domains, backlinks, DA, spam score, broken backlinks
        """
        try:
            backlinks = data.get("Backlinks total", 0) or 0
            domains = data.get("Unique domains", 0) or 0
            da = data.get("Domain Authority", 0) or 0
            spam = data.get("Spam Score", 0) or 0
            broken = data.get("Broken backlinks", 0) or 0

            score = 0
            score += (min(domains, 50) / 50) * 35
            score += (min(backlinks, 100) / 100) * 20
            score += (min(da, 40) / 40) * 20
            score += (min(10 - spam, 10) / 10) * 15
            score += 10 if broken == 0 else 4

            return max(0, min(100, round(score)))

        except Exception as e:
            print(f"Error in calculate_backlink_score: {e}")
            return 0

    @staticmethod
    def calculate_website_traffic_score(raw_data: Dict[str, Any]) -> int:
        """
        Calculate Website Traffic score
        """
        try:
            data_list = raw_data.get('data', {}).get('data', [])
            if not data_list:
                return 0

            metrics = data_list[0].get('metrics', {}) if isinstance(data_list[0], dict) else {}

            organic = float(metrics.get('organic', {}).get('traffic', 0) or 0) if isinstance(metrics.get('organic'), dict) else 0
            paid = float(metrics.get('paid', {}).get('traffic', 0) or 0) if isinstance(metrics.get('paid'), dict) else 0
            cost = float(metrics.get('paid', {}).get('costs', 0) or 0) if isinstance(metrics.get('paid'), dict) else 0

            organic_score = (organic / 50) * 70
            organic_score = min(organic_score, 70)

            paid_score = 20 if paid > 0 else 0
            cost_score = 10 if cost > 0 else 0

            score = round(organic_score + paid_score + cost_score)
            return max(0, min(100, score))

        except Exception as e:
            print(f"Error in calculate_website_traffic_score: {e}")
            return 0

    @staticmethod
    def calculate_serp_data_score(raw_data: Dict[str, Any]) -> int:
        """
        Calculate SERP Data score
        Percentage of keywords in top 10
        """
        try:
            data_list = raw_data.get('data', {}).get('data', [])
            if not data_list:
                return 0

            top10 = sum(
                1 for e in data_list
                if isinstance(e, dict) and isinstance(e.get('rank_absolute'), int) and e['rank_absolute'] <= 10
            )

            score = round((top10 / len(data_list)) * 100) if data_list else 0
            return max(0, min(100, score))

        except Exception as e:
            print(f"Error in calculate_serp_data_score: {e}")
            return 0

    @staticmethod
    def calculate_robots_txt_score(raw_data: Dict[str, Any]) -> int:
        """Calculate Robots.txt score"""
        try:
            data_list = raw_data.get('data', {}).get('data', [])
            if not data_list or not isinstance(data_list[0], dict):
                return 0

            found = data_list[0].get('Robots.txt file found')
            return 100 if found == 'Found' else 0

        except Exception as e:
            print(f"Error in calculate_robots_txt_score: {e}")
            return 0

    @staticmethod
    def calculate_domain_score(endpoint: str, domain_data: Dict[str, Any]) -> int:
        """
        Calculate domain-level score based on endpoint
        """
        data = domain_data.get(endpoint)
        if not data:
            return 0

        endpoint = endpoint.lower().strip()

        if endpoint == 'technical_audit':
            return DomainScoreCalculator.calculate_technical_audit_score(data)

        elif endpoint == 'domain_authority':
            return DomainScoreCalculator.calculate_domain_authority_score(data)

        elif endpoint == 'backlink_overview':
            data_list = data.get('data', {}).get('data', [])
            if data_list and isinstance(data_list[0], dict):
                return DomainScoreCalculator.calculate_backlink_score(data_list[0])
            return 0

        elif endpoint == 'robots_txt':
            return DomainScoreCalculator.calculate_robots_txt_score(data)

        elif endpoint == 'website_traffic':
            return DomainScoreCalculator.calculate_website_traffic_score(data)

        elif endpoint == 'serp_data':
            return DomainScoreCalculator.calculate_serp_data_score(data)

        else:
            return 0
