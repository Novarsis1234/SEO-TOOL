"""
SEO Score Calculator Module

This module contains all score calculation logic for various SEO analysis endpoints.
These functions are ported from the Flutter/Dart implementation and are used to
calculate scores on the backend when returning results.

Endpoints covered:
- seo_content_analysis: Overall SEO score
- readability_score: Flesch-Kincaid Reading Ease
- canonical: Canonical tag analysis
- image_analysis: Image SEO score
- headings: Heading structure analysis
- helpful_content: Helpful content assessment
- on_page_links: Internal links analysis
- keyword_suggestions: Keyword recommendations
- keyword_density: Keyword density analysis
- pwa_audit: Progressive Web App audit
- title_tag: Title tag analysis
- meta_description: Meta description analysis
- word_count: Word count analysis
"""

import logging

logger = logging.getLogger(__name__)


def extract_seo_content_analysis_score(data):
    """
    Extract SEO Content Analysis score from "Overall SEO score" field.
    
    Args:
        data: dict with 'Overall SEO score' field
        
    Returns:
        int: Score 0-100, or None if not found
    """
    if not isinstance(data, dict):
        return None
    
    score = data.get('Overall SEO score')
    if score is not None:
        try:
            score_val = int(score) if isinstance(score, int) else int(str(score))
            return max(0, min(100, score_val))
        except (ValueError, TypeError):
            pass
    
    return None


def extract_readability_score(data):
    """
    Extract Readability Score from Flesch-Kincaid Reading Ease metric.
    
    Structure: data['data']['Flesch Kincaid Reading Ease']['score']
    
    Args:
        data: dict with 'data' containing readability stats
        
    Returns:
        int: Score 0-100, or None if not found
    """
    if not isinstance(data, dict):
        return None
    
    stats = data.get('data')
    if not isinstance(stats, dict):
        return None
    
    flesch = stats.get('Flesch Kincaid Reading Ease')
    if not isinstance(flesch, dict):
        return None
    
    score = flesch.get('score')
    if score is not None:
        try:
            score_val = round(score) if isinstance(score, (int, float)) else int(str(score))
            return max(0, min(100, score_val))
        except (ValueError, TypeError):
            pass
    
    return None


def extract_canonical_score(data):
    """
    Extract Canonical tag score based on canonical URL status.
    
    Scoring:
    - 0: not found
    - 20: found but empty
    - 60: found but differs from input URL
    - 100: matches input URL
    
    Args:
        data: dict with 'data' list containing canonical info
        
    Returns:
        int: Score 0-100, or None if not found
    """
    if not isinstance(data, dict):
        return None
    
    data_list = data.get('data')
    if not isinstance(data_list, list) or len(data_list) == 0:
        return None
    
    first = data_list[0]
    if not isinstance(first, dict):
        return None
    
    found = str(first.get('Canonical found', '')).lower()
    input_url = first.get('Input URL', '')
    canonical_url = first.get('Canonical', '')
    
    if not found or found == 'not found':
        return 0
    elif not canonical_url:
        return 20
    elif input_url == canonical_url:
        return 100
    else:
        return 60


def extract_image_analysis_score(data):
    """
    Extract Image Analysis score.
    
    Formula: (SEO Score / Max SEO score available) * 100
    
    Args:
        data: dict with 'SEO Score' and 'Max SEO score available' fields
        
    Returns:
        int: Score 0-100, or None if not found
    """
    if not isinstance(data, dict):
        return None
    
    seo_score = data.get('SEO Score')
    max_score = data.get('Max SEO score available')
    
    if seo_score is None or max_score is None:
        return None
    
    try:
        seo_val = int(seo_score) if isinstance(seo_score, int) else int(str(seo_score))
        max_val = int(max_score) if isinstance(max_score, int) else int(str(max_score))
        
        if max_val > 0:
            percentage = round((seo_val / max_val) * 100)
            return max(0, min(100, percentage))
    except (ValueError, TypeError):
        pass
    
    return None


def extract_headings_score(data):
    """
    Extract Headings score based on h1-h6 structure.
    
    Scoring logic:
    - h1 count: 0=-50, 1=+50, >1=-30
    - total headings: <5=+20, <20=+40, >=20=-20
    
    Args:
        data: dict with 'h1', 'h2', 'h3', 'h4', 'h5', 'h6' lists
        
    Returns:
        int: Score 0-100
    """
    if not isinstance(data, dict):
        return None
    
    score = 0
    
    # Count h1 tags
    h1 = data.get('h1', [])
    h1_count = len(h1) if isinstance(h1, list) else 0
    
    if h1_count == 0:
        score -= 50
    elif h1_count == 1:
        score += 50
    else:
        score -= 30
    
    # Count total headings
    total = 0
    for tag in ['h1', 'h2', 'h3', 'h4', 'h5', 'h6']:
        tag_list = data.get(tag, [])
        if isinstance(tag_list, list):
            total += len(tag_list)
    
    if total < 5:
        score += 20
    elif total < 20:
        score += 40
    else:
        score -= 20
    
    return max(0, min(100, score))


def extract_helpful_content_score(data):
    """
    Extract Helpful Content score using weighted formula.
    
    Formula: (main 50% + category average 30% + earned/available ratio 20%)
    
    Args:
        data: dict with 'helpful content score', 'category score', 'earned points', 'available points'
        
    Returns:
        int: Score 0-100, or None if not found
    """
    if not isinstance(data, dict):
        return None
    
    try:
        # Extract main helpful content score (primary score 0-100)
        main_score = data.get('helpful content score') or data.get('score') or 0
        main_val = float(main_score) if isinstance(main_score, (int, float)) else float(str(main_score))
        weighted_main = main_val * 0.5
        
        # Extract category scores and calculate average
        category_score = data.get('category score', {})
        if not isinstance(category_score, dict):
            category_score = {}
        
        cat_total = 0
        count = 0
        
        for _, value in category_score.items():
            if isinstance(value, dict):
                earned = value.get('earned points', 0)
                available = value.get('available points', 1)
                
                earned_num = float(earned) if isinstance(earned, (int, float)) else float(str(earned)) if earned else 0
                available_num = float(available) if isinstance(available, (int, float)) else float(str(available)) if available else 1
                
                if available_num > 0:
                    cat_total += (earned_num / available_num) * 100
                    count += 1
        
        avg_category = (cat_total / count) if count > 0 else 0
        weighted_category = avg_category * 0.3
        
        # Extract earned/available points for final calculation
        earned = data.get('earned points', 0)
        available = data.get('available points', 1)
        
        earned_num = float(earned) if isinstance(earned, (int, float)) else float(str(earned)) if earned else 0
        available_num = float(available) if isinstance(available, (int, float)) else float(str(available)) if available else 1
        
        weighted_earned = ((earned_num / available_num) * 100 * 0.2) if available_num > 0 else 0
        
        # Final weighted score
        calculated_score = round(weighted_main + weighted_category + weighted_earned)
        return max(0, min(100, calculated_score))
    
    except (ValueError, TypeError):
        return None


def extract_on_page_links_score(data):
    """
    Extract On Page Links (internal links) score from SEO Score field.
    
    Args:
        data: dict with 'SEO Score' field
        
    Returns:
        int: Score 0-100, or None if not found
    """
    if not isinstance(data, dict):
        return None
    
    score = data.get('SEO Score')
    if score is not None:
        try:
            score_val = int(score) if isinstance(score, int) else int(str(score))
            return max(0, min(100, score_val))
        except (ValueError, TypeError):
            pass
    
    return None


def extract_keyword_suggestions_score(data):
    """
    Extract Keyword Suggestions score using weighted formula.
    
    Formula: (volume 50% + competition 30% + cpc 20%)
    
    Args:
        data: dict with 'data' list containing keyword objects with
              'search_volume', 'competition', 'cpc' fields
        
    Returns:
        int: Score 0-100, or None if not found
    """
    if not isinstance(data, dict):
        return None
    
    try:
        # Extract keyword list
        keyword_list = data.get('data', [])
        if not isinstance(keyword_list, list):
            keyword_list = []
        
        if len(keyword_list) == 0:
            return 0
        
        avg_vol = 0.0
        avg_comp = 0.0
        avg_cpc = 0.0
        
        for keyword in keyword_list:
            if isinstance(keyword, dict):
                vol = keyword.get('search_volume', 0)
                comp = keyword.get('competition', 0)
                cpc = keyword.get('cpc', 0)
                
                vol_val = float(vol) if isinstance(vol, (int, float)) else float(str(vol)) if vol else 0
                comp_val = float(comp) if isinstance(comp, (int, float)) else float(str(comp)) if comp else 0
                cpc_val = float(cpc) if isinstance(cpc, (int, float)) else float(str(cpc)) if cpc else 0
                
                avg_vol += vol_val
                avg_comp += comp_val
                avg_cpc += cpc_val
        
        avg_vol /= len(keyword_list)
        avg_comp /= len(keyword_list)
        avg_cpc /= len(keyword_list)
        
        # Calculate component scores
        if avg_vol > 500000:
            volume_score = 100
        elif avg_vol > 100000:
            volume_score = 70
        elif avg_vol > 20000:
            volume_score = 40
        else:
            volume_score = 20
        
        if avg_comp < 0.3:
            competition_score = 100
        elif avg_comp < 0.6:
            competition_score = 60
        else:
            competition_score = 30
        
        if avg_cpc > 1:
            cpc_score = 100
        elif avg_cpc > 0.5:
            cpc_score = 70
        else:
            cpc_score = 40
        
        final_score = round(
            (volume_score * 0.5) + (competition_score * 0.3) + (cpc_score * 0.2)
        )
        return max(0, min(100, final_score))
    
    except (ValueError, TypeError):
        return None


def extract_keyword_density_score(data):
    """
    Extract Keyword Density score based on density percentage.
    
    Optimal range: 0.5% - 3%
    
    Scoring:
    - 0% = 10
    - < 0.5% = 50
    - 0.5% - 1% = 85
    - 1% - 2% = 100 (optimal)
    - 2% - 3% = 90
    - 3% - 5% = 70
    - > 5% = 40
    
    Args:
        data: dict with 'data' list containing keyword density objects
        
    Returns:
        int: Score 0-100, or None if not found
    """
    if not isinstance(data, dict):
        return None
    
    try:
        keyword_list = data.get('data', [])
        if not isinstance(keyword_list, list) or len(keyword_list) == 0:
            return 0
        
        first_keyword = keyword_list[0]
        if not isinstance(first_keyword, dict):
            return None
        
        # Extract density percentage
        density_str = first_keyword.get('Keyword density') or first_keyword.get('keyword density') or '0%'
        density_percent = float(str(density_str).replace('%', ''))
        
        if density_percent == 0:
            score = 10
        elif density_percent < 0.5:
            score = 50
        elif density_percent < 1.0:
            score = 85
        elif density_percent <= 2.0:
            score = 100  # Optimal range
        elif density_percent <= 3.0:
            score = 90
        elif density_percent <= 5.0:
            score = 70
        else:
            score = 40
        
        return max(0, min(100, score))
    
    except (ValueError, TypeError):
        return None


def extract_pwa_audit_score(data):
    """
    Extract PWA Audit score using weighted formula.
    
    Formula: (Google Score 40% + Optimized ratio 40% + Positive Issues ratio 20%)
    
    Args:
        data: dict with 'data' list containing [summary, issues_list]
        
    Returns:
        int: Score 0-100, or None if not found
    """
    if not isinstance(data, dict):
        return None
    
    try:
        raw = data.get('data', [])
        if not isinstance(raw, list) or len(raw) == 0:
            return 0
        
        # Extract summary (first item in list)
        summary = raw[0] if isinstance(raw[0], dict) else {}
        
        # Extract issues list (second item in list)
        issues = raw[1] if len(raw) > 1 and isinstance(raw[1], list) else []
        
        # Extract PWA metrics
        google_score = summary.get('Google PWA Score', 0)
        optimized = summary.get('Optimized', 0)
        improvements = summary.get('Improvements', 0)
        
        google_val = float(google_score) if isinstance(google_score, (int, float)) else float(str(google_score))
        optimized_val = float(optimized) if isinstance(optimized, (int, float)) else float(str(optimized))
        improvements_val = float(improvements) if isinstance(improvements, (int, float)) else float(str(improvements))
        
        total_checks = optimized_val + improvements_val
        
        # Count positive issues
        positive = sum(
            1 for i in issues
            if isinstance(i, dict) and i.get('Status') in ['positive', 'passed']
        )
        total_issues = len(issues)
        
        # Calculate weighted score
        w_google = (google_val / 100.0) * 40  # 40% - Google PWA score
        w_optimized = ((optimized_val / total_checks) * 100.0 * 0.4) if total_checks > 0 else 0  # 40%
        w_issues = ((positive / total_issues) * 100.0 * 0.2) if total_issues > 0 else 0  # 20%
        
        final_score = round(w_google + w_optimized + w_issues)
        return max(0, min(100, final_score))
    
    except (ValueError, TypeError):
        return None


def extract_title_tag_score(data):
    """
    Extract Title Tag score from SEO Score field or calculate from metrics.
    
    Args:
        data: dict with 'SEO Score' or title metrics
        
    Returns:
        int: Score 0-100, or None if not found
    """
    if not isinstance(data, dict):
        return None
    
    try:
        # First check for direct SEO Score field
        direct_score = data.get('SEO Score')
        if direct_score is not None:
            score_val = int(direct_score) if isinstance(direct_score, int) else int(str(direct_score))
            return max(0, min(100, score_val))
        
        # Calculate from available metrics
        score = 50  # Default baseline
        
        # Check if title exists
        if data.get('Title tag') and str(data.get('Title tag')).strip():
            score += 20
        
        # Check title length (optimal: 50-60 characters)
        title_length = data.get('Title length', 0)
        title_length_val = int(title_length) if isinstance(title_length, int) else int(str(title_length)) if title_length else 0
        
        if 30 <= title_length_val <= 70:
            score += 25
        elif title_length_val > 0:
            score += 10
        
        # Check for feedback issues
        feedback_details = data.get('Feedback details')
        if isinstance(feedback_details, dict):
            issue_count = len(feedback_details)
            if issue_count == 0:
                score += 15
            elif issue_count <= 2:
                score += 5
        elif not feedback_details or str(feedback_details).strip() == '':
            score += 10
        
        return max(0, min(100, score))
    
    except (ValueError, TypeError):
        return None


def extract_meta_description_score(data):
    """
    Extract Meta Description score.
    
    Formula: (SEO Score / Max SEO score available) * 100
    
    Args:
        data: dict with 'SEO Score' and 'Max SEO score available' fields
        
    Returns:
        int: Score 0-100, or None if not found
    """
    if not isinstance(data, dict):
        return None
    
    seo_score = data.get('SEO Score')
    max_score = data.get('Max SEO score available')
    
    if seo_score is None or max_score is None:
        return None
    
    try:
        seo_val = float(seo_score) if isinstance(seo_score, (int, float)) else float(str(seo_score))
        max_val = float(max_score) if isinstance(max_score, (int, float)) else float(str(max_score))
        
        if max_val > 0:
            percentage = round((seo_val / max_val) * 100)
            return max(0, min(100, percentage))
    except (ValueError, TypeError):
        pass
    
    return None


def extract_word_count_score(data):
    """
    Extract Word Count score from SEO Score field.
    
    Args:
        data: dict with 'SEO Score' field
        
    Returns:
        int: Score 0-100, or None if not found
    """
    if not isinstance(data, dict):
        return None
    
    score = data.get('SEO Score')
    if score is not None:
        try:
            score_val = int(score) if isinstance(score, int) else int(str(score))
            return max(0, min(100, score_val))
        except (ValueError, TypeError):
            pass
    
    return None


def calculate_score_for_endpoint(endpoint_name, endpoint_data):
    """
    Calculate score for any endpoint by dispatching to the appropriate extractor.
    
    Args:
        endpoint_name: str, name of the endpoint (snake_case)
        endpoint_data: dict, the endpoint response data
        
    Returns:
        int: Score 0-100, or None if unable to calculate
    """
    if not isinstance(endpoint_data, dict):
        return None
    
    endpoint_name = endpoint_name.lower().strip()
    
    # Map endpoint names to their score extractors
    extractors = {
        'seo_content_analysis': extract_seo_content_analysis_score,
        'readability_score': extract_readability_score,
        'canonical': extract_canonical_score,
        'image_analysis': extract_image_analysis_score,
        'headings': extract_headings_score,
        'helpful_content': extract_helpful_content_score,
        'on_page_links': extract_on_page_links_score,
        'internal-links': extract_on_page_links_score,  # Alias
        'keyword_suggestions': extract_keyword_suggestions_score,
        'keyword_density': extract_keyword_density_score,
        'pwa_audit': extract_pwa_audit_score,
        'title_tag': extract_title_tag_score,
        'meta_description': extract_meta_description_score,
        'word_count': extract_word_count_score,
    }
    
    extractor = extractors.get(endpoint_name)
    if extractor:
        return extractor(endpoint_data)
    
    logger.warning(f"No score extractor found for endpoint: {endpoint_name}")
    return None
