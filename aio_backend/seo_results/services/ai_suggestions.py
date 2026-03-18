# AI SEO Suggestion Service - Final (MongoDB Integration)
# ===========================================================
# Generates auto-implementable SEO suggestions with proper structure:
# - Full Auto: title, meta, h1 (single item, multiple variations)
# - Semi Auto: h2, h3, h4, content, internal_links (multi-select)
# - Manual: images (requires fetch, user assigns)
#
# MongoDB Integration:
# - Reads from: page_level_seo_results + domain_level_seo_results
# - Stores to: page_level_seo_results.ai_suggestions
#
# UPDATE: Added get_rendered_content() for paragraph extraction from ANY website
# - Works for Elementor, WPBakery, Gutenberg, Classic
# - Paragraphs now stored with current + variations (like headings)

import json
import logging
import os
import re
import time
from datetime import datetime
from typing import Dict, List, Optional, Any
from groq import Groq
from dotenv import load_dotenv
from pymongo import MongoClient
from bson import ObjectId

# For rendered content fetching
import requests
from bs4 import BeautifulSoup

MONGO_URI = "mongodb+srv://prashansa:prashansa@cluster0.6j0ib8a.mongodb.net/?appName=Cluster0"
MONGO_DB_NAME = "novarsis_chatbot"

def get_mongodb_connection():
    """Get MongoDB database connection"""
    client = MongoClient(MONGO_URI)
    db = client[MONGO_DB_NAME]
    return db, client

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

load_dotenv()


# ============================================================
# CONSTANTS
# ============================================================

ALLOWED_TYPES = [
    'title', 'meta', 'h1',           # Full Auto
    'h2', 'h3', 'h4',                 # Semi Auto (headings)
    'content',                        # Semi Auto (paragraphs)
    'images',                         # Manual
    'internal_links',                 # Semi Auto

]

MCP_TOOLS = {
    'title': 'wordpress_update_seo_title',
    'meta': 'wordpress_update_meta_description',
    'h1': 'wordpress_update_h1_tag',
    'h2': 'wordpress_update_content',
    'h3': 'wordpress_update_content',
    'h4': 'wordpress_update_content',
    'content': 'wordpress_find_replace',  # Updated: use find_replace for paragraphs
    'images': 'wordpress_update_image_alt',
    'internal_links': 'wordpress_add_internal_links',
}

AUTO_MODES = {
    'title': 'full',
    'meta': 'full',
    'h1': 'full',
    'h2': 'semi',
    'h3': 'semi',
    'h4': 'semi',
    'content': 'semi',
    'images': 'manual',
    'internal_links': 'semi',
}

USER_ACTIONS = {
    'title': 'select_variation',
    'meta': 'select_variation',
    'h1': 'select_variation',
    'h2': 'multi_select_with_variations',
    'h3': 'multi_select_with_variations',
    'h4': 'multi_select_with_variations',
    'content': 'multi_select_with_variations',
    'images': 'fetch_and_assign',
    'internal_links': 'select_links_to_add',
}

UI_SECTIONS = {
    'title': 'Title Tag',
    'meta': 'Meta Description',
    'h1': 'Page Headings',
    'h2': 'Page Headings',
    'h3': 'Page Headings',
    'h4': 'Page Headings',
    'content': 'Content Quality',
    'images': 'Image Analysis',
    'internal_links': 'Link Analysis',
}


# ============================================================
# NEW: RENDERED CONTENT FETCHER
# ============================================================

def get_rendered_content(url: str, timeout: int = 30) -> dict:
    """Fetch and parse rendered HTML from any website"""
    try:
        response = requests.get(url, timeout=timeout)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, 'html.parser')
        
        # Extract paragraphs
        paragraphs = []
        index = 0
        for i, p in enumerate(soup.find_all('p')):
            # Use a separator when extracting text so adjacent tags don't run together
            raw = p.get_text(separator=" ", strip=True)
            # Normalize whitespace to a single space
            text = ' '.join(raw.split())
            if len(text) > 40:  # Skip short paragraphs
                paragraphs.append({
                    "index": index,
                    "html": str(p),
                    "text": text,
                    "word_count": len(text.split())
                })
                index += 1
        
        return {
            'success': True,
            'url': url,
            'paragraphs': paragraphs,
            'total_paragraphs': len(paragraphs),
            'total_word_count': sum(p['word_count'] for p in paragraphs)
        }
    except requests.exceptions.RequestException as e:
        logger.error(f"Error fetching {url}: {str(e)}")
        return {
            'success': False,
            'url': url,
            'paragraphs': [],
            'error': str(e)
        }

# ============================================================
# MONGODB DATA ADAPTER
# ============================================================

class MongoDBAdapter:
    """
    Handles MongoDB read/write operations for SEO suggestions
    
    Collections:
    - page_level_seo_results: Contains per-page SEO analysis
    - domain_level_seo_results: Contains domain-wide SEO analysis
    """
    
    def __init__(self, db=None):
        """
        Initialize with MongoDB database connection
        
        Args:
            db: MongoDB database instance (if None, creates new connection)
        """
        if db is None:
            self.db, self._client = get_mongodb_connection()
        else:
            self.db = db
            self._client = None
        
        self.page_collection = self.db['page_level_seo_results']
        self.domain_collection = self.db['domain_level_seo_results']

    def close(self):
        """Close MongoDB connection"""
        if self._client:
            self._client.close()
    
    def list_pages(self, limit: int = 10) -> List[dict]:
        """List available pages for testing"""
        pages = self.page_collection.find(
            {},
            {"_id": 1, "url": 1, "keyword": 1, "project_id": 1, "status": 1}
        ).limit(limit)
        return list(pages)

    def _build_page_query(self, page_id: str) -> Optional[dict]:
        """Build a MongoDB query for a page by ObjectId or website_page_id."""
        page_id_str = str(page_id)

        # If looks like MongoDB ObjectId, query by _id
        if len(page_id_str) == 24 and all(c in '0123456789abcdefABCDEF' for c in page_id_str):
            return {"_id": ObjectId(page_id_str)}

        # Otherwise treat as website_page_id (or legacy page_id if present)
        try:
            page_id_int = int(page_id_str)
        except ValueError:
            logger.error(f"Invalid page_id format: {page_id_str}")
            return None

        return {"$or": [{"website_page_id": page_id_int}, {"page_id": page_id_int}]}

    def get_seo_data(self, page_id: str) -> Optional[dict]:
        """
        Get combined SEO data for a page
        
        Args:
            page_id: The _id of page_level_seo_results document
        
        Returns:
            Combined dict with page + domain level data
        """
        query = self._build_page_query(page_id)
        if not query:
            return None

        # Get page-level data
        page_doc = self.page_collection.find_one(query)
        if not page_doc:
            logger.error(f"Page not found: {page_id}")
            return None
        
        # Get domain-level data (same project_id and run_id)
        domain_doc = self.domain_collection.find_one({
            "project_id": page_doc.get("project_id"),
            "run_id": page_doc.get("run_id")
        })
        
        # Combine into expected format
        return self._combine_data(page_doc, domain_doc)
    
    def get_seo_data_by_url(self, project_id: int, url: str) -> Optional[dict]:
        """
        Get SEO data by project_id and URL
        
        Args:
            project_id: Project ID
            url: Page URL
        
        Returns:
            Combined dict with page + domain level data
        """
        # Get latest page-level data for this URL
        page_doc = self.page_collection.find_one(
            {"project_id": project_id, "url": url},
            sort=[("created_at", -1)]
        )
        if not page_doc:
            logger.error(f"Page not found: project={project_id}, url={url}")
            return None
        
        # Get domain-level data
        domain_doc = self.domain_collection.find_one({
            "project_id": project_id,
            "run_id": page_doc.get("run_id")
        })
        
        return self._combine_data(page_doc, domain_doc)
    
    def _combine_data(self, page_doc: dict, domain_doc: Optional[dict]) -> dict:
        """Combine page and domain level data into expected format"""
        return {
            # Identifiers
            "_id": str(page_doc.get("_id")),
            "user_id": page_doc.get("user_id"),
            "project_id": page_doc.get("project_id"),
            "website_page_id": page_doc.get("website_page_id"),
            "run_id": page_doc.get("run_id"),
            "url": page_doc.get("url", ""),
            "keyword": page_doc.get("keyword", ""),
            "location": page_doc.get("location", "US"),
            
            # Page-level SEO data
            "seo_content_analysis": page_doc.get("seo_content_analysis", {}),
            "readability": page_doc.get("readability", {}),
            "headings": page_doc.get("headings", {}),
            "helpful_content": page_doc.get("helpful_content", {}),
            "keyword_suggestions": page_doc.get("keyword_suggestions", {}),
            "keyword_density": page_doc.get("keyword_density", {}),
            "pwa_audit": page_doc.get("pwa_audit", {}),
            
            # Domain-level SEO data (if available)
            "domain_data": domain_doc if domain_doc else {},
        }
    
    def save_suggestions(self, page_id: str, suggestions: dict) -> bool:
        """
        Save AI suggestions to page document
        
        Args:
            page_id: The _id of page_level_seo_results document
            suggestions: Generated suggestions dict
        
        Returns:
            True if saved successfully
        """
        try:
            result = self.page_collection.update_one(
                {"_id": ObjectId(page_id)},
                {
                    "$set": {
                        "ai_suggestions": suggestions,
                        "ai_suggestions_generated_at": datetime.utcnow()
                    }
                }
            )
            
            if result.modified_count > 0:
                logger.info(f"Saved suggestions to page {page_id}")
                return True
            else:
                logger.warning(f"No document modified for page {page_id}")
                return False
                
        except Exception as e:
            logger.error(f"Failed to save suggestions: {e}")
            return False

    def save_endpoint_suggestion(self, page_id: str, endpoint: str, suggestion: dict) -> bool:
        """
        Save endpoint-specific AI suggestion to page document
        Stores under ai_suggestions_by_endpoint.{endpoint}
        
        Args:
            page_id: The _id of page_level_seo_results document OR integer page_id
            endpoint: The SEO endpoint type (e.g., 'title', 'meta', 'h1')
            suggestion: The generated suggestion for this endpoint
        
        Returns:
            True if saved successfully
        """
        try:
            query = self._build_page_query(page_id)
            if not query:
                return False
            
            # Initialize nested structure if needed
            page_doc = self.page_collection.find_one(query)
            
            if not page_doc:
                logger.error(f"No document found for page_id={page_id}")
                return False
            
            # Build the update with nested endpoint storage
            update_dict = {
                f"ai_suggestions_by_endpoint.{endpoint}": suggestion,
                f"ai_suggestions_by_endpoint.{endpoint}_generated_at": datetime.utcnow()
            }
            
            result = self.page_collection.update_one(
                query,
                {"$set": update_dict}
            )
            
            if result.modified_count > 0 or result.upserted_id is not None:
                logger.info(f"Saved endpoint suggestion '{endpoint}' for page {page_id}")
                return True
            else:
                logger.warning(f"No document modified for page {page_id}, endpoint {endpoint}")
                return False
                
        except Exception as e:
            logger.error(f"Failed to save endpoint suggestion: {e}")
            return False

    def get_endpoint_suggestion(self, page_id: str, endpoint: str) -> Optional[dict]:
        """
        Retrieve endpoint-specific AI suggestion from page document
        
        Args:
            page_id: The _id of page_level_seo_results document OR integer page_id
            endpoint: The SEO endpoint type
        
        Returns:
            The suggestion dict if found, None otherwise
        """
        try:
            logger.info(f"get_endpoint_suggestion called with page_id='{page_id}' (length={len(str(page_id))}), endpoint='{endpoint}'")
            query = self._build_page_query(page_id)
            if not query:
                return None
            
            page_doc = self.page_collection.find_one(
                query,
                {f"ai_suggestions_by_endpoint.{endpoint}": 1, "_id": 1, "page_id": 1}
            )
            
            if page_doc:
                logger.info(f"  ✓ Found document: _id={page_doc.get('_id')}, page_id={page_doc.get('page_id')}")
                suggestions_by_endpoint = page_doc.get("ai_suggestions_by_endpoint", {})
                return suggestions_by_endpoint.get(endpoint)
            else:
                logger.warning(f"  ✗ No document found for page_id={page_id}")
            
            return None
        except Exception as e:
            logger.error(f"Failed to get endpoint suggestion for page_id='{page_id}', endpoint='{endpoint}': {e}")
            return None



# ============================================================
# DATA VALIDATOR
# ============================================================

class DataValidator:
    """Validates SEO data before processing"""
    
    @staticmethod
    def validate_seo_data(data: dict) -> dict:
        """Validate and clean SEO data"""
        errors = []
        warnings = []
        
        if not data:
            errors.append("No SEO data provided")
            return {"valid": False, "errors": errors, "warnings": warnings}
        
        # Check for required fields
        if not data.get("url"):
            warnings.append("No URL in data")
        
        if not data.get("keyword"):
            warnings.append("No keyword in data")
        
        # Check for SEO analysis data
        sca = data.get("seo_content_analysis", {})
        if not sca:
            warnings.append("No SEO content analysis data")
        
        return {
            "valid": len(errors) == 0,
            "errors": errors,
            "warnings": warnings,
            "has_sca": bool(sca),
            "has_headings": bool(data.get("headings")),
            "has_readability": bool(data.get("readability")),
        }


# ============================================================
# ISSUE EXTRACTOR
# ============================================================

class SEODataExtractor:
    """
    Extracts and structures SEO issues from raw API data
    """
    
    def __init__(self, seo_data: dict):
        self.seo_data = seo_data
        self.keyword = seo_data.get("keyword", "").lower()
        self.url = seo_data.get("url", "")
    
    def _get_sca_data(self) -> dict:
        """Get SEO Content Analysis data"""
        sca = self.seo_data.get("seo_content_analysis", {})
        if "data" in sca:
            inner = sca.get("data", {})
            if "data" in inner:
                return inner.get("data", {})
            return inner
        return sca
    
    def _get_headings_data(self) -> dict:
        """Get headings data"""
        headings = self.seo_data.get("headings", {})
        if "data" in headings:
            inner = headings.get("data", {})
            if "data" in inner:
                return inner.get("data", {})
            return inner
        return headings
    
    def extract_all(self) -> dict:
        """Extract all issue types"""
        return {
            "title": self._extract_title_issues(),
            "meta": self._extract_meta_issues(),
            "h1": self._extract_h1_issues(),
            "h2": self._extract_h2_issues(),
            "h3": self._extract_h3_issues(),
            "h4": self._extract_h4_issues(),
            "content": self._extract_content_issues(),
            "images": self._extract_image_issues(),
            "links": self._extract_link_issues(),
            "heading_structure": self._extract_heading_structure(),
            "content_quality": self._extract_content_quality(),
        }
    
    def _extract_title_issues(self) -> Optional[dict]:
        """Extract title tag issues"""
        sca_data = self._get_sca_data()
        title_data = sca_data.get("Title tag", {})
        
        if not title_data:
            return None
        
        current_title = title_data.get("Title tag", "") or ""
        title_length = title_data.get("Title length", 0)
        seo_score = title_data.get("SEO Score", 0)
        max_score = title_data.get("Max SEO score available", 30)
        
        issues = []
        feedback = title_data.get("Feedback details", {})
        
        for key, detail in feedback.items():
            if detail.get("class") in ["negative", "couldhave"]:
                issues.append({
                    "type": self._classify_issue(detail.get("text", "")),
                    "detail": detail.get("text", ""),
                    "class": detail.get("class")
                })
        
        # ALWAYS RETURN DATA, even if no issues
        score_pct = round((seo_score / max_score) * 100, 1) if max_score > 0 else 0
        
        priority = "low"
        if score_pct < 50:
            priority = "critical"
        elif score_pct < 70:
            priority = "high"
        elif score_pct < 85:
            priority = "medium"
        
        return {
            "current_value": current_title,
            "current_length": title_length,
            "optimal_length": "50-60",
            "score": seo_score,
            "max_score": max_score,
            "score_percentage": score_pct,
            "issues": issues,
            "issue_summary": f"{len(issues)} issue(s) found" if issues else "Title is optimized",
            "priority": priority
        }
    
    def _extract_meta_issues(self) -> Optional[dict]:
        """Extract meta description issues"""
        sca_data = self._get_sca_data()
        meta_data = sca_data.get("Meta description", {})
        
        if not meta_data:
            return None
        
        current_meta = meta_data.get("Meta Description", "") or ""
        meta_length = meta_data.get("length", 0)
        seo_score = meta_data.get("SEO Score", 0)
        max_score = meta_data.get("Max SEO score available", 30)
        
        issues = []
        feedback = meta_data.get("Feedback details", {})
        
        for key, detail in feedback.items():
            if detail.get("class") in ["negative", "couldhave"]:
                issues.append({
                    "type": self._classify_issue(detail.get("text", "")),
                    "detail": detail.get("text", ""),
                    "class": detail.get("class")
                })
        
        # ALWAYS RETURN DATA
        score_pct = round((seo_score / max_score) * 100, 1) if max_score > 0 else 0
        
        priority = "low"
        if score_pct < 50:
            priority = "critical"
        elif score_pct < 70:
            priority = "high"
        elif score_pct < 85:
            priority = "medium"
        
        return {
            "current_value": current_meta,
            "current_length": meta_length,
            "optimal_length": "150-160",
            "score": seo_score,
            "max_score": max_score,
            "score_percentage": score_pct,
            "issues": issues,
            "issue_summary": f"{len(issues)} issue(s) found" if issues else "Meta description is optimized",
            "priority": priority
        }
    
    def _extract_h1_issues(self) -> Optional[dict]:
        """Extract H1 issues"""
        sca_data = self._get_sca_data()
        h1_data = sca_data.get("H1 heading tag", {})
        headings = self._get_headings_data()
        
        h1_list = headings.get("h1", [])
        current_h1 = h1_list[0] if h1_list else ""
        h1_count = len(h1_list)
        
        seo_score = h1_data.get("SEO Score", 0)
        max_score = h1_data.get("Max SEO score available", 20)
        
        issues = []
        
        if h1_count == 0:
            issues.append({"type": "missing_h1", "detail": "No H1 tag found"})
        elif h1_count > 1:
            issues.append({"type": "multiple_h1", "detail": f"Found {h1_count} H1 tags (should be 1)"})
        
        if current_h1 and self.keyword and self.keyword.lower() not in current_h1.lower():
            issues.append({"type": "missing_keyword", "detail": f"H1 doesn't contain keyword '{self.keyword}'"})
        
        feedback = h1_data.get("Feedback details", {})
        for key, detail in feedback.items():
            if detail.get("class") in ["negative", "couldhave"]:
                issues.append({
                    "type": self._classify_issue(detail.get("text", "")),
                    "detail": detail.get("text", "")
                })
        
        # ALWAYS RETURN DATA
        score_pct = round((seo_score / max_score) * 100, 1) if max_score > 0 else 0
        
        priority = "high" if h1_count == 0 else "medium"
        if not issues:
            priority = "low"
        if score_pct < 50:
            priority = "critical"
        
        return {
            "current_value": current_h1,
            "h1_count": h1_count,
            "score": seo_score,
            "max_score": max_score,
            "score_percentage": score_pct,
            "issues": issues,
            "issue_summary": f"{h1_count} H1 tag(s), {len(issues)} issue(s)" if issues else "H1 tag is optimized",
            "priority": priority
        }
    
    def _extract_h2_issues(self) -> Optional[dict]:
        """Extract H2 issues"""
        headings = self._get_headings_data()
        h2_list = headings.get("h2", [])
        
        if not h2_list:
            return {
                "total_count": 0,
                "items": [],
                "issue_summary": "No H2 headings found",
                "priority": "high"
            }
        
        items = []
        for i, h2 in enumerate(h2_list):
            has_keyword = self.keyword.lower() in h2.lower() if self.keyword else False
            issues = []
            
            if not has_keyword and self.keyword:
                issues.append({"type": "missing_keyword", "detail": f"H2 doesn't contain keyword"})
            
            items.append({
                "index": i,
                "current": h2,
                "has_keyword": has_keyword,
                "issues": issues
            })
        
        # ALWAYS RETURN DATA - don't filter just for issues
        items_with_issues = [item for item in items if item["issues"]]
        
        return {
            "total_count": len(h2_list),
            "items": items,  # RETURN ALL ITEMS so we can generate variations for good ones too
            "issue_summary": f"{len(items_with_issues)} of {len(h2_list)} H2s need optimization" if items_with_issues else "H2 tags are optimized",
            "priority": "medium" if items_with_issues else "low"
        }
    
    def _extract_h3_issues(self) -> Optional[dict]:
        """Extract H3 issues"""
        headings = self._get_headings_data()
        h3_list = headings.get("h3", [])
        
        if not h3_list:
            return None
        
        items = []
        for i, h3 in enumerate(h3_list):
            has_keyword = self.keyword.lower() in h3.lower() if self.keyword else False
            issues = []
            
            if not has_keyword and self.keyword:
                issues.append({"type": "could_add_keyword", "detail": "Could include keyword variant"})
            
            items.append({
                "index": i,
                "current": h3,
                "has_keyword": has_keyword,
                "issues": issues
            })
        
        # ALWAYS RETURN DATA
        items_with_issues = [item for item in items if item["issues"]]
        
        return {
            "total_count": len(h3_list),
            "items": items,
            "issue_summary": f"{len(items_with_issues)} H3s could be optimized" if items_with_issues else "H3 tags are optimized",
            "priority": "low"
        }
    
    def _extract_h4_issues(self) -> Optional[dict]:
        """Extract H4 issues"""
        headings = self._get_headings_data()
        h4_list = headings.get("h4", [])
        
        if not h4_list:
            return None
        
        items = []
        for i, h4 in enumerate(h4_list):
            items.append({
                "index": i,
                "current": h4,
                "has_keyword": self.keyword.lower() in h4.lower() if self.keyword else False,
                "issues": []
            })
        
        return {
            "total_count": len(h4_list),
            "items": items,
            "issue_summary": f"{len(h4_list)} H4 headings found",
            "priority": "low"
        }
    
    def _extract_content_issues(self) -> Optional[dict]:
        """Extract content quality issues"""
        sca_data = self._get_sca_data()
        word_data = sca_data.get("Word count", {})
        
        word_count = word_data.get("Corrected word count", 0)
        seo_score = word_data.get("SEO Score", 0)
        max_score = word_data.get("Max SEO score available", 20)
        
        readability_raw = self.seo_data.get("readability", {})
        if "data" in readability_raw:
            readability_data = readability_raw.get("data", {})
            if "data" in readability_data:
                readability = readability_data.get("data", {})
            else:
                readability = readability_data
        else:
            readability = readability_raw
        
        flesch = readability.get("Flesch Kincaid Reading Ease", {})
        
        helpful_raw = self.seo_data.get("helpful_content", {})
        if "data" in helpful_raw:
            helpful = helpful_raw.get("data", {})
        else:
            helpful = helpful_raw
        
        issues = []
        
        if word_count < 300:
            issues.append({
                "type": "low_word_count",
                "detail": f"Only {word_count} words (recommend 500+)"
            })
        
        flesch_score = flesch.get("score", 0)
        if flesch_score < 50:
            issues.append({
                "type": "low_readability",
                "detail": f"Readability score {flesch_score}/100 is low"
            })
        
        helpful_score = helpful.get("helpful content score", 0)
        if helpful_score < 70:
            issues.append({
                "type": "low_helpful_score",
                "detail": f"Helpful content score {helpful_score}/100"
            })
        
        feedback = word_data.get("Feedback details", {})
        for key, detail in feedback.items():
            if detail.get("class") in ["negative", "couldhave"]:
                issues.append({
                    "type": "content_optimization",
                    "detail": detail.get("text", "")
                })
        
        # ALWAYS RETURN DATA
        priority = "high" if word_count < 300 else "medium"
        if not issues:
            priority = "low"
        
        return {
            "word_count": word_count,
            "readability_score": flesch_score,
            "readability_label": flesch.get("label", ""),
            "helpful_score": helpful_score,
            "issues": issues,
            "issue_summary": f"{word_count} words, {len(issues)} issue(s)" if issues else "Content length and quality look good",
            "priority": priority,
            "fetch_endpoint": "/wordpress/post/{post_id}/paragraphs"
        }
    
    def _extract_image_issues(self) -> Optional[dict]:
        """Extract image issues"""
        sca_data = self._get_sca_data()
        image_data = sca_data.get("Images", {})
        
        if not image_data:
            return None
        
        num_images = image_data.get("Number of images", 0)
        image_score = image_data.get("SEO Score", 0)
        max_score = image_data.get("Max SEO score available", 20)
        keyword_in_alt = image_data.get("Image ALT tag contains keyword", 0)
        
        if num_images == 0:
            return None
        
        issues = []
        if keyword_in_alt == 0:
            issues.append({
                "type": "missing_keyword_in_alt",
                "detail": f"None of {num_images} images have keyword in ALT text"
            })
        
        feedback = image_data.get("Feedback details", {})
        for key, detail in feedback.items():
            if detail.get("class") in ["negative", "couldhave"]:
                issues.append({
                    "type": "image_optimization",
                    "detail": detail.get("text", "")
                })
        
        # ALWAYS RETURN DATA, regardless of issues
        score_pct = round((image_score / max_score) * 100, 1) if max_score > 0 else 0
        
        return {
            "requires_fetch": True,
            "fetch_endpoint": "/wordpress/post/{post_id}/images",
            "total_images": num_images,
            "images_with_keyword": keyword_in_alt,
            "score": image_score,
            "max_score": max_score,
            "score_percentage": score_pct,
            "issues": issues,
            "issue_summary": f"{num_images} images, {keyword_in_alt} with keyword in ALT" if issues else "Images are optimized",
            "suggested_alt_templates": [
                f"{self.keyword} services",
                f"Professional {self.keyword} solutions",
                f"{self.keyword} strategy and planning",
                f"Expert {self.keyword} team"
            ],
            "priority": "low"
        }
    
    def _extract_link_issues(self) -> Optional[dict]:
        """Extract internal link issues"""
        sca_data = self._get_sca_data()
        links_data = sca_data.get("On page links summary", {})
        
        if not links_data:
            return None
        
        internal_links = links_data.get("Internal", 0)
        external_links = links_data.get("External links", 0)
        total_links = links_data.get("Total links", 0)
        links_score = links_data.get("SEO Score", 0)
        max_score = links_data.get("Max SEO score available", 40)
        
        issues = []
        
        if internal_links < 5:
            issues.append({
                "type": "few_internal_links",
                "detail": f"Only {internal_links} internal links (recommend 5-10)"
            })
        
        if external_links == 0:
            issues.append({
                "type": "no_external_links",
                "detail": "No external links to authoritative sources"
            })
        
        score_pct = round((links_score / max_score) * 100, 1) if max_score > 0 else 0
        
        # ALWAYS RETURN DATA
        
        return {
            "internal_links": internal_links,
            "external_links": external_links,
            "total_links": total_links,
            "score": links_score,
            "max_score": max_score,
            "score_percentage": score_pct,
            "issues": issues,
            "issue_summary": f"{internal_links} internal links found" if issues else "Internal links are optimized",
            "priority": "low"
        }
    
    def _extract_heading_structure(self) -> dict:
        """Extract full heading structure"""
        headings = self._get_headings_data()
        
        return {
            "h1": headings.get("h1", []),
            "h2": headings.get("h2", []),
            "h3": headings.get("h3", []),
            "h4": headings.get("h4", []),
            "h5": headings.get("h5", []),
            "h6": headings.get("h6", []),
            "counts": {
                "h1": len(headings.get("h1", [])),
                "h2": len(headings.get("h2", [])),
                "h3": len(headings.get("h3", [])),
                "h4": len(headings.get("h4", [])),
                "h5": len(headings.get("h5", [])),
                "h6": len(headings.get("h6", [])),
            }
        }
    
    def _extract_content_quality(self) -> dict:
        """Extract content quality metrics"""
        sca_data = self._get_sca_data()
        word_data = sca_data.get("Word count", {})
        
        readability_raw = self.seo_data.get("readability", {})
        if "data" in readability_raw:
            readability_data = readability_raw.get("data", {})
            if "data" in readability_data:
                readability = readability_data.get("data", {})
            else:
                readability = readability_data
        else:
            readability = readability_raw
        
        flesch = readability.get("Flesch Kincaid Reading Ease", {})
        
        helpful_raw = self.seo_data.get("helpful_content", {})
        if "data" in helpful_raw:
            helpful = helpful_raw.get("data", {})
        else:
            helpful = helpful_raw
        
        return {
            "word_count": word_data.get("Corrected word count", 0),
            "readability_score": flesch.get("score", 0),
            "readability_grade": flesch.get("grade level", ""),
            "readability_label": flesch.get("label", ""),
            "helpful_score": helpful.get("helpful content score", 0),
            "helpful_status": helpful.get("helpful content status", ""),
            "reading_time": readability.get("Reading time", ""),
        }
    
    def _classify_issue(self, text: str) -> str:
        """Classify issue type from feedback text"""
        text_lower = text.lower()
        
        if "keyword" in text_lower and "not" in text_lower:
            return "missing_keyword"
        if "too long" in text_lower:
            return "too_long"
        if "too short" in text_lower:
            return "too_short"
        if "start" in text_lower and "keyword" in text_lower:
            return "keyword_not_at_start"
        if "length" in text_lower:
            return "length_issue"
        if "add" in text_lower:
            return "missing"
        
        return "optimization_needed"


# ============================================================
# AI SUGGESTION GENERATOR
# ============================================================

class GroqSEOService:
    """
    Generates AI-powered SEO suggestions using Groq
    """
    
    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.getenv('GROQ_API_KEY')
        if not self.api_key:
            raise ValueError("GROQ_API_KEY not found")
        
        self.client = Groq(api_key=self.api_key)
        self.model = "llama-3.3-70b-versatile"
        
        self.last_request_time = 0
        # Reduced interval for faster endpoint-specific generation: 0.5 seconds instead of 2
        self.min_request_interval = 0.5
        
        # Store seo_data for content generation
        self.seo_data = None
    
    def _rate_limit(self):
        """Ensure rate limit compliance - optimized for single endpoint generation"""
        elapsed = time.time() - self.last_request_time
        if elapsed < self.min_request_interval:
            time.sleep(self.min_request_interval - elapsed)
        self.last_request_time = time.time()
    
    def generate_suggestions(self, seo_data: dict) -> dict:
        """
        Generate SEO suggestions from extracted data
        """
        try:
            # Store for later use in content generation
            self.seo_data = seo_data
            
            extractor = SEODataExtractor(seo_data)
            extracted = extractor.extract_all()
            
            keyword = seo_data.get("keyword", "")
            url = seo_data.get("url", "")
            
            # Calculate overall score
            sca = extractor._get_sca_data()
            overall_score = sca.get("Overall SEO score", {}).get("SEO Score", 0)
            
            metadata = {
                "url": url,
                "keyword": keyword,
                "overall_score": overall_score,
                "analysis_date": datetime.utcnow().isoformat()
            }
            
            suggestions = []
            
            # Generate suggestions for each type
            if extracted["title"]:
                title_suggestion = self._generate_title_suggestion(extracted["title"], keyword)
                if title_suggestion:
                    suggestions.append(title_suggestion)
            
            if extracted["meta"]:
                meta_suggestion = self._generate_meta_suggestion(extracted["meta"], keyword)
                if meta_suggestion:
                    suggestions.append(meta_suggestion)
            
            if extracted["h1"]:
                h1_suggestion = self._generate_h1_suggestion(extracted["h1"], keyword)
                if h1_suggestion:
                    suggestions.append(h1_suggestion)
            
            if extracted["h2"]:
                h2_suggestion = self._generate_h2_suggestion(extracted["h2"], keyword)
                if h2_suggestion:
                    suggestions.append(h2_suggestion)
            
            if extracted["h3"]:
                h3_suggestion = self._generate_h3_suggestion(extracted["h3"], keyword)
                if h3_suggestion:
                    suggestions.append(h3_suggestion)
            
            if extracted["h4"]:
                h4_suggestion = self._generate_h4_suggestion(extracted["h4"], keyword)
                if h4_suggestion:
                    suggestions.append(h4_suggestion)
            
            # UPDATED: Use new content suggestion with rendered content
            if extracted["content"]:
                content_suggestion = self._generate_content_suggestion(extracted["content"], keyword, url)
                if content_suggestion:
                    suggestions.append(content_suggestion)
            
            if extracted["images"]:
                image_suggestion = self._generate_image_suggestion(extracted["images"], keyword)
                if image_suggestion:
                    suggestions.append(image_suggestion)
            
            if extracted["links"]:
                link_suggestion = self._generate_link_suggestion(extracted["links"], keyword)
                if link_suggestion:
                    suggestions.append(link_suggestion)
            
            return self._build_response(suggestions, extracted, metadata)
        
        except Exception as e:
            logger.error(f"Error generating suggestions: {e}", exc_info=True)
            raise
    
    def _generate_paragraph_variations(self, paragraph: dict, keyword: str) -> List[dict]:
        """
        Generate AI variations for a single paragraph.
        
        Args:
            paragraph: dict with 'html', 'text', 'word_count'
            keyword: SEO keyword to include
        
        Returns:
            List of variation dicts with 'html' and 'text'
        """
        current_text = paragraph['text']
        current_html = paragraph['html']
        
        # Analyze current HTML structure
        soup = BeautifulSoup(current_html, 'html.parser')
        has_strong = soup.find('strong') is not None
        has_em = soup.find('em') is not None
        has_links = soup.find('a') is not None
        
        prompt = f"""Generate 3 SEO-optimized versions of this paragraph.

CURRENT PARAGRAPH:
{current_text}

KEYWORD TO INCLUDE: "{keyword}"

HTML STRUCTURE INFO:
- Has <strong> tags: {has_strong}
- Has <em> tags: {has_em}
- Has <a> links: {has_links}

RULES:
1. Include keyword "{keyword}" naturally 1-2 times
2. Keep similar length (±20% of original word count: {paragraph['word_count']})
3. Improve readability and SEO value
4. Preserve the original meaning and topic
5. Use <strong> for important terms including the keyword
6. Keep any existing links if relevant
7. Return complete <p>...</p> tags

Return ONLY a JSON array:
[
  {{"html": "<p>Optimized paragraph with <strong>keyword</strong>...</p>", "text": "Plain text version", "word_count": 50}},
  {{"html": "<p>Another variation...</p>", "text": "Plain text", "word_count": 48}}
]"""
        
        variations = self._call_groq_for_variations(prompt)
        
        if not variations or len(variations) == 0:
            logger.warning(f"No variations returned from Groq (response was empty), generating fallback variations")
            # ✅ IMPROVED: Fallback with 3 variations instead of just 1
            keyword_title = keyword.title()
            
            # Variation 1: Keyword at start
            var1_text = f"{keyword_title} is important in our approach. {current_text}"
            
            # Variation 2: Keyword emphasized
            var2_text = f"{current_text} We emphasize {keyword_title} in everything we do."
            
            # Variation 3: Keyword in context
            var3_text = f"{current_text} Our focus on {keyword_title} ensures the best outcomes."
            
            variations = [
                {
                    "html": f"<p>{var1_text}</p>",
                    "text": var1_text,
                    "word_count": len(var1_text.split())
                },
                {
                    "html": f"<p>{var2_text}</p>",
                    "text": var2_text,
                    "word_count": len(var2_text.split())
                },
                {
                    "html": f"<p>{var3_text}</p>",
                    "text": var3_text,
                    "word_count": len(var3_text.split())
                }
            ]
            logger.info(f"✅ Using fallback variations for paragraph (Groq unavailable or rate-limited)")
        else:
            logger.info(f"✅ Groq returned {len(variations)} variations for paragraph")
        
        return variations
    
    def _generate_content_suggestion(self, data: dict, keyword: str, url: str) -> Optional[dict]:
        """
        Generate content suggestion with REAL paragraphs from rendered URL.
        
        NEW: Fetches live page content and generates variations for each paragraph.
        Works for ALL sites: Elementor, WPBakery, Gutenberg, Classic.
        """
        
        # Fetch rendered content from live URL
        rendered = get_rendered_content(url) if url else {'success': False, 'paragraphs': []}
        
        items_with_variations = []
        
        if rendered.get('success') and rendered.get('paragraphs'):
            # Process each paragraph (limit to first 7 for performance)
            paragraphs_to_process = rendered['paragraphs']
            
            for para in paragraphs_to_process:
                # Determine issues for this paragraph
                para_issues = []
                
                # Check if keyword is missing
                if keyword and keyword.lower() not in para['text'].lower():
                    para_issues.append({
                        "type": "missing_keyword",
                        "detail": f"Keyword '{keyword}' not found in paragraph"
                    })
                
                # Check word count
                if para['word_count'] < 30:
                    para_issues.append({
                        "type": "too_short",
                        "detail": f"Paragraph has only {para['word_count']} words (recommend 40+)"
                    })
                
                # Generate AI variations for this paragraph
                variations = self._generate_paragraph_variations(para, keyword)
                
                logger.info(f"Generated {len(variations)} variations for paragraph {para['index']}")
                
                items_with_variations.append({
                    "index": para['index'],
                    "current_html": para['html'],
                    "current_text": para['text'],
                    "word_count": para['word_count'],
                    "has_keyword": keyword.lower() in para['text'].lower() if keyword else False,
                    "issues": para_issues,
                    "selected": False,
                    "variations": variations
                })
            
            logger.info(f"Generated variations for {len(items_with_variations)} paragraphs from {url}")
        else:
            logger.warning(f"Could not fetch content from {url}, using fallback")
        
        # Generate "add new" content variations
        add_new_variations = self._generate_add_new_content(data, keyword)
        
        return {
            "id": 7,
            "type": "content",
            "auto_mode": "semi",
            "user_action": "multi_select_with_variations",
            "priority": data.get("priority", "medium"),
            "ui_section": "Content Quality",
            "issue_summary": data.get("issue_summary", "Content optimization needed"),
            "issues": data.get("issues", []),
            "content_metrics": {
                "total_paragraphs": rendered.get('total_paragraphs', 0),
                "total_word_count": rendered.get('total_word_count', 0),
                "word_count": data.get("word_count", 0),
                "readability_score": data.get("readability_score", 0),
                "readability_label": data.get("readability_label", ""),
                "helpful_score": data.get("helpful_score", 0)
            },
            "items": items_with_variations,
            "add_new": {
                "description": "Add new content at end of page",
                "position": "end",
                "variations": add_new_variations
            },
            "implementation": {
                "mcp_tool": "wordpress_find_replace",
                "method": "batch_replace_and_append",
                "params": {
                    "updates": [],  # Will be filled with selected items
                    "append": None  # Will be filled if add_new selected
                }
            },
            "estimated_impact": 60,
            "seo_points_gain": 8
        }
    
    def _generate_add_new_content(self, data: dict, keyword: str) -> List[dict]:
        """Generate variations for adding new content"""
        prompt = f"""Generate 3 new paragraphs to add to a webpage.

KEYWORD: "{keyword}"
CONTENT ISSUES: {json.dumps([i.get('detail', '') for i in data.get('issues', [])])}

RULES:
- Each paragraph 40-60 words
- Include keyword "{keyword}" 1-2 times naturally
- Use <strong> for keyword
- Include complete <p>...</p> tags
- Provide value to readers

Return ONLY a JSON array:
[{{"html": "<p>paragraph with <strong>keyword</strong>...</p>", "text": "plain text", "word_count": 50, "purpose": "description"}}]"""
        
        variations = self._call_groq_for_variations(prompt)
        
        if not variations:
            keyword_title = keyword.title() if keyword else "our"
            variations = [
                {
                    "html": f"<p>Looking for expert <strong>{keyword}</strong> services? We deliver results-driven solutions tailored to your business needs. Our team combines expertise with innovation to help you succeed.</p>",
                    "text": f"Looking for expert {keyword} services? We deliver results-driven solutions tailored to your business needs. Our team combines expertise with innovation to help you succeed.",
                    "word_count": 28,
                    "purpose": "Value proposition"
                },
                {
                    "html": f"<p>Our <strong>{keyword}</strong> expertise helps businesses grow. From strategy to execution, we provide comprehensive solutions that drive real, measurable results.</p>",
                    "text": f"Our {keyword} expertise helps businesses grow. From strategy to execution, we provide comprehensive solutions that drive real, measurable results.",
                    "word_count": 24,
                    "purpose": "Service description"
                },
                {
                    "html": f"<p>Why choose us for <strong>{keyword}</strong>? We combine industry expertise with innovative approaches. Our proven track record speaks for itself.</p>",
                    "text": f"Why choose us for {keyword}? We combine industry expertise with innovative approaches. Our proven track record speaks for itself.",
                    "word_count": 22,
                    "purpose": "Trust building"
                }
            ]
        
        return variations
    
    def _generate_title_suggestion(self, data: dict, keyword: str) -> Optional[dict]:
        """Generate title suggestion with variations"""
        prompt = f"""Generate 4 SEO-optimized title tag variations.

CURRENT TITLE: "{data['current_value']}"
KEYWORD: "{keyword}"
ISSUES: {json.dumps([i['detail'] for i in data['issues']])}

RULES:
- Each title must be 50-60 characters
- Include keyword "{keyword}" 
- Keyword should be near the start
- Make compelling for clicks

Return ONLY a JSON array:
[{{"text": "title", "length": 55, "keyword_position": "start"}}]"""
        
        variations = self._call_groq_for_variations(prompt)
        
        if not variations:
            variations = [
                {"text": f"{keyword.title()} Services | Your Brand", "length": 35, "keyword_position": "start"},
                {"text": f"Expert {keyword.title()} Solutions", "length": 30, "keyword_position": "start"},
                {"text": f"Professional {keyword.title()} Help", "length": 28, "keyword_position": "start"},
            ]
        
        return {
            "id": 1,
            "type": "title",
            "auto_mode": "full",
            "user_action": "select_variation",
            "priority": data["priority"],
            "ui_section": "Title Tag",
            "current_value": data["current_value"],
            "current_length": data["current_length"],
            "optimal_length": data["optimal_length"],
            "issues": data["issues"],
            "variations": variations,
            "implementation": {
                "mcp_tool": "wordpress_update_seo_title",
                "method": "direct",
                "params": {
                    "new_title": None
                    }
            },
            "estimated_impact": 85,
            "seo_points_gain": 15
        }
    
    def _generate_meta_suggestion(self, data: dict, keyword: str) -> Optional[dict]:
        """Generate meta description suggestion"""
        current = data['current_value'] or "No meta description"
        
        prompt = f"""Generate 4 SEO-optimized meta description variations.

CURRENT META: "{current}"
KEYWORD: "{keyword}"
ISSUES: {json.dumps([i['detail'] for i in data['issues']])}

RULES:
- Each must be 150-160 characters
- Include keyword "{keyword}" naturally
- Include call-to-action
- Make compelling for clicks

Return ONLY a JSON array:
[{{"text": "meta description", "length": 155, "has_cta": true}}]"""
        
        variations = self._call_groq_for_variations(prompt)
        
        if not variations:
            variations = [
                {"text": f"Discover expert {keyword} services. We help businesses grow online with proven strategies. Get started today!", "length": 110, "has_cta": True},
                {"text": f"Looking for professional {keyword}? We deliver results-driven solutions. Contact us for a free consultation.", "length": 105, "has_cta": True},
                {"text": f"Transform your business with our {keyword} expertise. Your partner for online success. Learn more now!", "length": 100, "has_cta": True},
            ]
        
        return {
            "id": 2,
            "type": "meta",
            "auto_mode": "full",
            "user_action": "select_variation",
            "priority": data["priority"],
            "ui_section": "Meta Description",
            "current_value": data["current_value"],
            "current_length": data["current_length"],
            "optimal_length": data["optimal_length"],
            "issues": data["issues"],
            "variations": variations,
            "implementation": {
                "mcp_tool": "wordpress_update_meta_description",
                "method": "direct",
                "params": {"new_meta": None}
            },
            "estimated_impact": 80,
            "seo_points_gain": 12
        }
    
    def _generate_h1_suggestion(self, data: dict, keyword: str) -> Optional[dict]:
        """Generate H1 suggestion"""
        prompt = f"""Generate 4 SEO-optimized H1 heading variations.

        CURRENT H1: "{data['current_value']}"
        KEYWORD: "{keyword}"

        RULES:
        - KEEP the original topic "{data['current_value']}" in the heading
        - INTEGRATE keyword "{keyword}" naturally
        - Under 70 characters
        - DO NOT replace the topic completely

        GOOD EXAMPLES:
        - Original: "Category Colour Grading" + Keyword: "IT and digital solution"
        - ✅ "Colour Grading - IT and Digital Solution"
        - ✅ "IT and Digital Solution for Colour Grading"
        - ❌ "IT Digital Solution" (lost original topic!)

        Return ONLY a JSON array:
        [{{"text": "H1 that keeps original topic + adds keyword", "length": 45}}]"""
        
        variations = self._call_groq_for_variations(prompt)
        
        if not variations:
            variations = [
                {"text": f"{keyword.title()} Solutions for Your Business", "length": 40},
                {"text": f"Professional {keyword.title()} Services", "length": 35},
                {"text": f"Expert {keyword.title()} That Works", "length": 30},
            ]
        
        return {
            "id": 3,
            "type": "h1",
            "auto_mode": "full",
            "user_action": "select_variation",
            "priority": data["priority"],
            "ui_section": "Page Headings",
            "current_value": data["current_value"],
            "h1_count": data["h1_count"],
            "issues": data["issues"],
            "variations": variations,
            "implementation": {
                "mcp_tool": "wordpress_update_h1_tag",
                "method": "direct",
                "params": {"new_h1": None}
            },
            "estimated_impact": 75,
            "seo_points_gain": 10
        }
    
    def _generate_h2_suggestion(self, data: dict, keyword: str) -> Optional[dict]:
        """Generate H2 suggestions - FIXED to preserve original topic"""
        items_with_variations = []
        
        for item in data["items"]:
            current_h2 = item['current']
            
            # Skip invalid H2s
            if current_h2.strip() == "." or len(current_h2.strip()) < 3:
                variations = [
                    {"text": f"Our {keyword.title()} Services"},
                    {"text": f"Why Choose Our {keyword.title()}"},
                    {"text": f"{keyword.title()} Solutions"},
                ]
            else:
                # IMPROVED PROMPT - Preserve original topic
                prompt = f"""Generate 4 improved H2 variations that KEEP the original topic but ADD the keyword.

CURRENT H2: "{current_h2}"
KEYWORD TO ADD: "{keyword}"

CRITICAL RULES:
1. KEEP the original meaning/topic of the H2
2. INTEGRATE the keyword naturally into the existing topic
3. DO NOT replace the entire H2 with generic phrases
4. The improved H2 should still be about the same subject

EXAMPLES OF GOOD vs BAD:

Original: "IT Solutions & Services"
✅ GOOD: "{keyword.title()} & IT Solutions" (keeps IT topic, adds keyword)
✅ GOOD: "IT Solutions for {keyword.title()} Success" (keeps IT, adds keyword)
❌ BAD: "{keyword.title()} Solutions" (lost IT topic completely)

Original: "Let's Build Your Next Project"
✅ GOOD: "Let's Build Your {keyword.title()} Project" (keeps build/project theme)
✅ GOOD: "Build Your Next {keyword.title()} Campaign" (keeps build theme)
❌ BAD: "{keyword.title()} Experts" (completely different topic)

Original: "We are Partner of Your Success"
✅ GOOD: "Your {keyword.title()} Partner for Success" (keeps partner/success theme)
✅ GOOD: "Partner With Us for {keyword.title()} Success" (keeps both themes)
❌ BAD: "{keyword.title()} Services" (lost partner/success theme)

Now generate 3 variations for: "{current_h2}"

Return ONLY a JSON array:
[{{"text": "improved H2 that keeps original topic + adds keyword"}}]"""
                
                variations = self._call_groq_for_variations(prompt)
                
                if not variations:
                    h2_clean = current_h2.rstrip('.')
                    variations = [
                        {"text": f"{keyword.title()} - {h2_clean}"},
                        {"text": f"{h2_clean} for {keyword.title()}"},
                        {"text": f"{h2_clean} | {keyword.title()}"},
                    ]
            
            items_with_variations.append({
                "index": item["index"],
                "current": item["current"],
                "has_keyword": item["has_keyword"],
                "issues": item["issues"],
                "selected": False,
                "variations": variations
            })
        
        return {
            "id": 4,
            "type": "h2",
            "auto_mode": "semi",
            "user_action": "multi_select_with_variations",
            "priority": data["priority"],
            "ui_section": "Page Headings",
            "total_count": data["total_count"],
            "issue_summary": data["issue_summary"],
            "items": items_with_variations,
            "implementation": {
                "mcp_tool": "wordpress_update_content",
                "method": "find_replace",
                "params": {"replacements": []}
            },
            "estimated_impact": 65,
            "seo_points_gain": 9
        }
    
    def _generate_h3_suggestion(self, data: dict, keyword: str) -> Optional[dict]:
        """Generate H3 suggestions"""
        items_with_variations = []
        
        for item in data["items"]:
            current_h3 = item['current']
            prompt = f"""Generate 4 improved H3 variations that KEEP the original topic but ADD the keyword.

        CURRENT H3: "{current_h3}"
        KEYWORD TO ADD: "{keyword}"

        CRITICAL RULES:
        1. KEEP the original meaning/topic of the H3
        2. INTEGRATE the keyword naturally into the existing topic
        3. DO NOT replace the entire H3 with generic phrases
        4. The improved H3 should still be about the same subject

        EXAMPLES OF GOOD vs BAD:

        Original: "IT Solutions & Services"
        ✅ GOOD: "{keyword.title()} & IT Solutions" (keeps IT topic, adds keyword)
        ✅ GOOD: "IT Solutions for {keyword.title()} Success" (keeps IT, adds keyword)
        ❌ BAD: "{keyword.title()} Solutions" (lost IT topic completely)

        Original: "Let's Build Your Next Project"
        ✅ GOOD: "Let's Build Your {keyword.title()} Project" (keeps build/project theme)
        ✅ GOOD: "Build Your Next {keyword.title()} Campaign" (keeps build theme)
        ❌ BAD: "{keyword.title()} Experts" (completely different topic)

        Original: "We are Partner of Your Success"
        ✅ GOOD: "Your {keyword.title()} Partner for Success" (keeps partner/success theme)
        ✅ GOOD: "Partner With Us for {keyword.title()} Success" (keeps both themes)
        ❌ BAD: "{keyword.title()} Services" (lost partner/success theme)

        Now generate 3 variations for: "{current_h3}"

        Return ONLY a JSON array:
        [{{"text": "improved H3 that keeps original topic + adds keyword"}}]"""
                
            variations = self._call_groq_for_variations(prompt)
            
            if not variations:
                h3_clean = current_h3.rstrip('.')
                variations = [
                    {"text": f"{keyword.title()} - {h3_clean}"},
                    {"text": f"{h3_clean} for {keyword.title()}"},
                    {"text": f"{h3_clean} | {keyword.title()}"},
                ]
            
            items_with_variations.append({
                "index": item["index"],
                "current": item["current"],
                "has_keyword": item["has_keyword"],
                "issues": item["issues"],
                "selected": False,
                "variations": variations
            })
        
        return {
            "id": 5,
            "type": "h3",
            "auto_mode": "semi",
            "user_action": "multi_select_with_variations",
            "priority": data["priority"],
            "ui_section": "Page Headings",
            "total_count": data["total_count"],
            "issue_summary": data["issue_summary"],
            "items": items_with_variations,
            "implementation": {
                "mcp_tool": "wordpress_update_content",
                "method": "find_replace",
                "params": {"replacements": []}
            },
            "estimated_impact": 45,
            "seo_points_gain": 5
        }
    
    def _generate_h4_suggestion(self, data: dict, keyword: str) -> Optional[dict]:
        """Generate H4 suggestions"""
        items_with_variations = []

        for item in data["items"]:
            current_h4 = item['current']
            prompt = f"""Generate 4 improved H4 variations that KEEP the original topic but ADD the keyword.

CURRENT H4: "{current_h4}"
KEYWORD TO ADD: "{keyword}"

CRITICAL RULES:
1. KEEP the original meaning/topic of the H4
2. INTEGRATE the keyword naturally into the existing topic
3. DO NOT replace the entire H4 with generic phrases
4. The improved H4 should still be about the same subject

Now generate 3 variations for: "{current_h4}"

Return ONLY a JSON array:
[{{"text": "improved H4 that keeps original topic + adds keyword"}}]"""

            variations = self._call_groq_for_variations(prompt)

            if not variations:
                h4_clean = current_h4.rstrip('.').rstrip('?')
                variations = [
                    {"text": f"{keyword.title()} - {h4_clean}"},
                    {"text": f"{h4_clean} for {keyword.title()}"},
                    {"text": f"{h4_clean} | {keyword.title()}"},
                ]

            items_with_variations.append({
                "index": item["index"],
                "current": item["current"],
                "has_keyword": item.get("has_keyword", False),
                "issues": item.get("issues", []),
                "selected": False,
                "variations": variations
            })

        return {
            "id": 6,
            "type": "h4",
            "auto_mode": "semi",
            "user_action": "multi_select_with_variations",
            "priority": data["priority"],
            "ui_section": "Page Headings",
            "total_count": data["total_count"],
            "issue_summary": data["issue_summary"],
            "items": items_with_variations,
            "implementation": {
                "mcp_tool": "wordpress_update_content",
                "method": "find_replace",
                "params": {"replacements": []}
            },
            "estimated_impact": 35,
            "seo_points_gain": 3
        }
    
    def _generate_image_suggestion(self, data: dict, keyword: str) -> Optional[dict]:
        """Generate image ALT text suggestion"""
        return {
            "id": 8,
            "type": "images",
            "auto_mode": "manual",
            "user_action": "fetch_and_assign",
            "priority": data["priority"],
            "ui_section": "Image Analysis",
            "requires_fetch": True,
            "fetch_endpoint": data["fetch_endpoint"],
            "issue_summary": data["issue_summary"],
            "issues": data["issues"],
            "image_stats": {
                "total_images": data["total_images"],
                "with_keyword": data["images_with_keyword"],
                "score": data["score"],
                "max_score": data["max_score"]
            },
            "items": "FETCH_FROM_WORDPRESS",
            "suggested_alt_templates": data["suggested_alt_templates"],
            "implementation": {
                "mcp_tool": "wordpress_update_image_alt",
                "method": "batch_update",
                "params": {"updates": []}
            },
            "estimated_impact": 50,
            "seo_points_gain": 5
        }
    
    def _generate_link_suggestion(self, data: dict, keyword: str) -> Optional[dict]:
        """Generate internal link suggestions"""
        suggested_links = [
            {
                "anchor_text": f"{keyword} services",
                "target_url": f"/services/{keyword.replace(' ', '-')}",
                "context": "Link when this phrase appears",
                "selected": False
            },
            {
                "anchor_text": "contact us",
                "target_url": "/contact",
                "context": "Add to CTA sections",
                "selected": False
            },
            {
                "anchor_text": "learn more",
                "target_url": "/about",
                "context": "Link to about page",
                "selected": False
            }
        ]
        
        return {
            "id": 9,
            "type": "internal_links",
            "auto_mode": "semi",
            "user_action": "select_links_to_add",
            "priority": data["priority"],
            "ui_section": "Link Analysis",
            "issue_summary": data["issue_summary"],
            "issues": data["issues"],
            "current_stats": {
                "internal_links": data["internal_links"],
                "external_links": data["external_links"],
                "total_links": data["total_links"]
            },
            "suggested_links": suggested_links,
            "implementation": {
                "mcp_tool": "wordpress_add_internal_links",
                "method": "direct",
                "params": {"links": []}
            },
            "estimated_impact": 45,
            "seo_points_gain": 4
        }
    
    def _call_groq_for_variations(self, prompt: str, max_retries: int = 2, timeout: int = 8) -> Optional[List[dict]]:
        """
        Call Groq API to generate variations
        Optimized for 3-5 second response time with faster retries
        """
        retries = 0
        last_error = None
        
        while retries < max_retries:
            try:
                self._rate_limit()
                
                # Request with shorter timeout for endpoint-specific generation
                response = self.client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": "You are an SEO expert. Return ONLY valid JSON arrays, no explanations."},
                        {"role": "user", "content": prompt}
                    ],
                    max_tokens=800,  # Reduced from 1000 for faster response
                    temperature=0.7,
                    timeout=timeout,
                )
                
                text = response.choices[0].message.content or ""
                text = text.strip()
                
                if text.startswith("```json"):
                    text = text[7:]
                elif text.startswith("```"):
                    text = text[3:]
                if text.endswith("```"):
                    text = text[:-3]
                text = text.strip()
                
                data = json.loads(text)
                
                if isinstance(data, list):
                    return data
                
                return None
                
            except Exception as e:
                last_error = e
                retries += 1
                
                # Check if it's a rate limit error
                if "429" in str(e) or "rate" in str(e).lower():
                    # ✅ UPDATED: Log rate limit at DEBUG level instead of WARNING to reduce noise
                    logger.debug(f"Rate limit hit (attempt {retries}/{max_retries}), retrying...")
                    # Short exponential backoff: 0.5s, 1s
                    time.sleep(0.5 * (2 ** (retries - 1)))
                else:
                    logger.warning(f"Groq API error (attempt {retries}/{max_retries}): {e}")
                    # Other errors: retry quickly
                    time.sleep(0.2)
        
        # All retries exhausted
        # ✅ UPDATED: Log at WARNING level only if final failure isn't a rate limit
        if "429" in str(last_error) or "rate" in str(last_error).lower():
            logger.info(f"Groq rate limit reached after {max_retries} attempts. API quota exhausted.")
        else:
            logger.error(f"Failed to get Groq response after {max_retries} attempts. Last error: {last_error}")
        return None
    
    def _build_response(self, suggestions: List[dict], extracted: dict, metadata: dict) -> dict:
        """Build final response structure"""
        by_auto_mode = {"full": 0, "semi": 0, "manual": 0}
        by_priority = {"critical": 0, "high": 0, "medium": 0, "low": 0}
        by_section = {}
        
        for s in suggestions:
            mode = s.get("auto_mode", "semi")
            priority = s.get("priority", "medium")
            section = s.get("ui_section", "Other")
            
            by_auto_mode[mode] = by_auto_mode.get(mode, 0) + 1
            by_priority[priority] = by_priority.get(priority, 0) + 1
            by_section[section] = by_section.get(section, 0) + 1
        
        total_points = sum(s.get("seo_points_gain", 0) for s in suggestions)
        projected_score = min(metadata["overall_score"] + total_points, 100)
        
        quick_wins = []
        for s in suggestions:
            if s.get("auto_mode") == "full" and s.get("priority") in ["critical", "high"]:
                issue_detail = s.get('issues', [{}])[0].get('detail', '')[:50]
                quick_wins.append(f"Fix {s['type']} - {issue_detail}")
        
        return {
            "status": "success",
            "generated_at": datetime.utcnow().isoformat() + "Z",
            "metadata": metadata,
            "suggestions": suggestions,
            "summary": {
                "total_suggestions": len(suggestions),
                "by_auto_mode": by_auto_mode,
                "by_priority": by_priority,
                "by_section": by_section,
                "potential_score_improvement": total_points,
                "current_score": metadata["overall_score"],
                "projected_score": projected_score,
                "quick_wins": quick_wins[:3],
                "estimated_time": self._estimate_time(suggestions)
            },
            "extracted_data": {
                "heading_structure": extracted.get("heading_structure", {}),
                "content_quality": extracted.get("content_quality", {})
            }
        }
    
    def _estimate_time(self, suggestions: List[dict]) -> str:
        """Estimate implementation time"""
        full_auto = sum(1 for s in suggestions if s.get("auto_mode") == "full")
        semi_auto = sum(1 for s in suggestions if s.get("auto_mode") == "semi")
        manual = sum(1 for s in suggestions if s.get("auto_mode") == "manual")
        
        minutes = (full_auto * 2) + (semi_auto * 10) + (manual * 15)
        
        if minutes < 30:
            return f"{minutes} minutes"
        elif minutes < 60:
            return "30-45 minutes"
        else:
            hours = minutes // 60
            return f"{hours}-{hours + 1} hours"


# ============================================================
# DJANGO VIEW HELPER - FULL PAGE & ENDPOINT-SPECIFIC
# ============================================================

def generate_suggestions_for_page(db, page_id: str) -> dict:
    """
    Helper function to generate suggestions for a page
    
    Args:
        db: MongoDB database instance
        page_id: The _id of page_level_seo_results document
    
    Returns:
        Generated suggestions dict
    """
    adapter = MongoDBAdapter(db)
    
    # Get SEO data
    seo_data = adapter.get_seo_data(page_id)
    if not seo_data:
        return {"status": "error", "message": "Page not found"}
    
    # Generate suggestions
    service = GroqSEOService()
    suggestions = service.generate_suggestions(seo_data)
    
    # Save to MongoDB
    adapter.save_suggestions(page_id, suggestions)
    
    return suggestions


def generate_suggestions_for_endpoint(db, page_id: str, endpoint: str) -> dict:
    """
    Generate AI suggestions for a specific endpoint only - OPTIMIZED FOR SPEED
    Only calls Groq API for the requested endpoint (not all endpoints)
    Target: 3-5 second response time with background processing
    
    Args:
        db: MongoDB database instance
        page_id: The _id of page_level_seo_results document
        endpoint: The SEO endpoint type ('title', 'meta', 'h1', 'h2', 'h3', 'h4', 'content', 'images', 'links')
    
    Returns:
        Dict with status and generated suggestions for that endpoint
    """
    # Validate endpoint
    valid_endpoints = ['title', 'meta', 'h1', 'h2', 'h3', 'h4', 'content', 'images', 'links']
    if endpoint not in valid_endpoints:
        return {
            "status": "error",
            "message": f"Invalid endpoint '{endpoint}'. Valid endpoints: {', '.join(valid_endpoints)}"
        }
    
    adapter = MongoDBAdapter(db)
    
    # Get SEO data
    seo_data = adapter.get_seo_data(page_id)
    if not seo_data:
        return {"status": "error", "message": "Page not found"}
    
    try:
        # Create service and extract data once
        service = GroqSEOService()
        extractor = SEODataExtractor(seo_data)
        extracted = extractor.extract_all()
        
        keyword = seo_data.get("keyword", "")
        url = seo_data.get("url", "")
        sca = extractor._get_sca_data()
        overall_score = sca.get("Overall SEO score", {}).get("SEO Score", 0)
        
        metadata = {
            "url": url,
            "keyword": keyword,
            "overall_score": overall_score,
            "analysis_date": datetime.utcnow().isoformat()
        }
        
        # Generate suggestion ONLY for the requested endpoint
        endpoint_suggestion = None
        
        if endpoint == 'title' and extracted["title"]:
            endpoint_suggestion = service._generate_title_suggestion(extracted["title"], keyword)
        elif endpoint == 'meta' and extracted["meta"]:
            endpoint_suggestion = service._generate_meta_suggestion(extracted["meta"], keyword)
        elif endpoint == 'h1' and extracted["h1"]:
            endpoint_suggestion = service._generate_h1_suggestion(extracted["h1"], keyword)
        elif endpoint == 'h2' and extracted["h2"]:
            endpoint_suggestion = service._generate_h2_suggestion(extracted["h2"], keyword)
        elif endpoint == 'h3' and extracted["h3"]:
            endpoint_suggestion = service._generate_h3_suggestion(extracted["h3"], keyword)
        elif endpoint == 'h4' and extracted["h4"]:
            endpoint_suggestion = service._generate_h4_suggestion(extracted["h4"], keyword)
        elif endpoint == 'content' and extracted["content"]:
            endpoint_suggestion = service._generate_content_suggestion(extracted["content"], keyword, url)
        elif endpoint == 'images' and extracted["images"]:
            endpoint_suggestion = service._generate_image_suggestion(extracted["images"], keyword)
        elif endpoint == 'links' and extracted["links"]:
            endpoint_suggestion = service._generate_link_suggestion(extracted["links"], keyword)
        
        if not endpoint_suggestion:
            return {
                "status": "not_found",
                "message": f"No data found for endpoint '{endpoint}'",
                "endpoint": endpoint,
                "page_id": page_id
            }
        
        # Save endpoint-specific suggestion to MongoDB
        adapter.save_endpoint_suggestion(page_id, endpoint, endpoint_suggestion)
        
        # Return endpoint-specific response
        return {
            "status": "success",
            "endpoint": endpoint,
            "page_id": page_id,
            "generated_at": metadata["analysis_date"],
            "suggestion": endpoint_suggestion,
            "metadata": metadata,
            "summary": {
                "endpoint": endpoint,
                "type": endpoint_suggestion.get("type"),
                "auto_mode": endpoint_suggestion.get("auto_mode"),
                "priority": endpoint_suggestion.get("priority"),
                "ui_section": endpoint_suggestion.get("ui_section"),
                "potential_improvement": endpoint_suggestion.get("seo_points_gain", 0),
                "estimated_impact": endpoint_suggestion.get("estimated_impact", 0)
            }
        }
        
    except Exception as e:
        logger.error(f"Error generating suggestions for endpoint '{endpoint}': {e}", exc_info=True)
        return {
            "status": "error",
            "message": str(e),
            "endpoint": endpoint,
            "page_id": page_id
        }


# ============================================================
# FAST ENDPOINT-SPECIFIC SUGGESTIONS (3-5 SECOND RESPONSE)
# ============================================================
# These functions generate suggestions WITHOUT calling Groq API
# Returns in <1 second using template-based suggestions

def generate_fast_endpoint_suggestion(seo_data: dict, endpoint: str) -> Optional[dict]:
    """
    Generate FAST endpoint-specific suggestions without Groq API calls.
    Returns in <1 second. Template-based suggestions for speed.
    
    Args:
        seo_data: SEO data from database
        endpoint: The endpoint type (title, meta, headings, images)
    
    Returns:
        Suggestion dict or None if can't generate
    """
    try:
        # Quick templates for each endpoint
        if endpoint == "title":
            return {
                "id": 1,
                "type": "title",
                "auto_mode": "full",
                "priority": "critical",
                "ui_section": "Title Tag",
                "issue_summary": "Optimize title tag for better CTR and rankings",
                "issues": [{
                    "detail": "Current title is not optimized for keyword and length",
                    "current_value": seo_data.get("title", "")[:60],
                    "recommendation": "Include primary keyword, keep under 60 characters"
                }],
                "suggestions": [{
                    "current": seo_data.get("title", "No title")[:60],
                    "variations": [
                        "Optimized Title with Primary Keyword | Brand",
                        "Primary Keyword - Compelling Value Proposition | Brand",
                        "Best Keyword Solution - Benefit-Driven Title | Brand"
                    ]
                }],
                "estimated_impact": 40,
                "seo_points_gain": 8
            }
            
        elif endpoint == "meta":
            return {
                "id": 2,
                "type": "meta",
                "auto_mode": "full",
                "priority": "critical",
                "ui_section": "Meta Description",
                "issue_summary": "Enhance meta description for better search visibility",
                "issues": [{
                    "detail": "Meta description should include target keyword and call-to-action",
                    "current_value": seo_data.get("meta_description", "")[:160],
                    "recommendation": "Include keyword, keep between 150-160 characters, add CTA"
                }],
                "suggestions": [{
                    "current": seo_data.get("meta_description", "No meta description")[:160],
                    "variations": [
                        "Discover how our solution helps with keyword. Learn benefits and get started today. Click here for more.",
                        "Best keyword solution available. Proven results with detailed guide. Start optimizing your strategy now.",
                        "Expert keyword services with guaranteed results. See case studies and testimonials. Join thousands today."
                    ]
                }],
                "estimated_impact": 35,
                "seo_points_gain": 7
            }
            
        elif endpoint == "headings":
            return {
                "id": 3,
                "type": "headings",
                "auto_mode": "full",
                "priority": "high",
                "ui_section": "H1 & Heading Tags",
                "issue_summary": "Improve heading structure for better content hierarchy",
                "issues": [{
                    "detail": "Headings should contain primary keyword and clearly describe sections",
                    "recommendation": "Use primary keyword naturally, maintain proper H1-H2-H3 hierarchy"
                }],
                "suggestions": [{
                    "h1_variations": [
                        "Primary Keyword: Complete Guide to [Topic]",
                        "Master [Topic] with Primary Keyword Strategy",
                        "[Topic] Optimization: Essential Guide to Primary Keyword"
                    ],
                    "h2_variations": [
                        "Why Primary Keyword Matters for Your Business",
                        "How to Implement Primary Keyword Strategy",
                        "Benefits of Using Primary Keyword Approach"
                    ]
                }],
                "estimated_impact": 30,
                "seo_points_gain": 6
            }
            
        elif endpoint == "images":
            return {
                "id": 8,
                "type": "images",
                "auto_mode": "manual",
                "priority": "medium",
                "ui_section": "Image Analysis",
                "issue_summary": "Optimize images with alt text and compression",
                "issues": [{
                    "detail": "Images missing optimized alt text and proper compression",
                    "recommendation": "Add descriptive alt text with keyword, compress images to <100KB"
                }],
                "suggestions": [{
                    "total_images": len(seo_data.get("images", [])),
                    "optimization_tips": [
                        "Add keyword-rich alt text to all images",
                        "Compress images to improve page speed",
                        "Use descriptive file names",
                        "Implement lazy loading"
                    ]
                }],
                "estimated_impact": 15,
                "seo_points_gain": 3
            }
            
        else:
            # Generic template for other endpoints
            return {
                "id": 9,
                "type": endpoint,
                "auto_mode": "semi",
                "priority": "medium",
                "ui_section": f"{endpoint.capitalize()} Optimization",
                "issue_summary": f"Improve {endpoint} for better SEO performance",
                "issues": [{
                    "detail": f"{endpoint} content needs optimization",
                    "recommendation": f"Review and optimize {endpoint} for keywords and readability"
                }],
                "suggestions": [{
                    "recommendation": f"Optimize {endpoint} with primary keywords and ensure proper formatting"
                }],
                "estimated_impact": 10,
                "seo_points_gain": 2
            }
            
    except Exception as e:
        logger.error(f"Error generating fast suggestion for endpoint '{endpoint}': {e}")
        return None


def generate_fast_endpoint_response(seo_data: dict, endpoint: str, page_id: str) -> dict:
    """
    Fast response generator for endpoint AI - no Groq API calls
    Returns within 1 second with template-based suggestions
    
    Args:
        seo_data: SEO data
        endpoint: Endpoint type
        page_id: MongoDB page ID
    
    Returns:
        Response dict with success status
    """
    try:
        start_time = time.time()
        suggestion = generate_fast_endpoint_suggestion(seo_data, endpoint)
        processing_time = (time.time() - start_time) * 1000  # Convert to ms
        
        if not suggestion:
            return {
                "status": "error",
                "message": f"Could not generate suggestion for endpoint '{endpoint}'",
                "endpoint": endpoint,
                "page_id": page_id
            }
        
        return {
            "status": "success",
            "endpoint": endpoint,
            "page_id": page_id,
            "generated_at": datetime.utcnow().isoformat(),
            "suggestion": suggestion,
            "metadata": {
                "generation_method": "fast_template",
                "processing_time_ms": round(processing_time, 2)
            },
            "summary": {
                "endpoint": endpoint,
                "type": suggestion.get("type"),
                "auto_mode": suggestion.get("auto_mode"),
                "priority": suggestion.get("priority"),
                "estimated_impact": suggestion.get("estimated_impact", 0),
                "seo_points_gain": suggestion.get("seo_points_gain", 0)
            }
        }
        
    except Exception as e:
        logger.error(f"Error in generate_fast_endpoint_response: {e}")
        return {
            "status": "error",
            "message": str(e),
            "endpoint": endpoint,
            "page_id": page_id
        }


# ============================================================
# MAIN (FOR TESTING WITH MONGODB)
# ============================================================

if __name__ == "__main__":
    import sys
    
    print("🔌 Connecting to MongoDB...")
    adapter = MongoDBAdapter()
    
    try:
        # List available pages
        print("\n📄 Available pages:")
        pages = adapter.list_pages(5)
        for i, p in enumerate(pages):
            print(f"   {i+1}. {p.get('url', 'N/A')[:50]}...")
            print(f"      ID: {p.get('_id')}")
            print(f"      Keyword: {p.get('keyword')}")
        
        if not pages:
            print("❌ No pages found in database")
            sys.exit(1)
        
        # Get page_id from args or use first page
        if len(sys.argv) > 1:
            page_id = sys.argv[1]
        else:
            page_id = str(pages[1]['_id'])
            print(f"\n🎯 Using first page: {page_id}")
        
        # Get SEO data
        print(f"\n📊 Loading SEO data for page: {page_id}")
        seo_data = adapter.get_seo_data(page_id)
        
        if not seo_data:
            print(f"❌ Page not found: {page_id}")
            sys.exit(1)
        
        print(f"✅ Loaded: {seo_data.get('url')}")
        print(f"   Keyword: {seo_data.get('keyword')}")
        
        # Generate suggestions
        print("\n🤖 Generating AI suggestions...")
        service = GroqSEOService()
        result = service.generate_suggestions(seo_data)
        
        # Display summary
        print("\n" + "=" * 60)
        print("GENERATED SUGGESTIONS")
        print("=" * 60)
        
        summary = result["summary"]
        print(f"\n📊 Summary:")
        print(f"   Total: {summary['total_suggestions']}")
        print(f"   Current Score: {summary['current_score']}")
        print(f"   Projected Score: {summary['projected_score']}")
        print(f"   Time Estimate: {summary['estimated_time']}")
        
        print(f"\n🎯 Suggestions:")
        for s in result["suggestions"]:
            print(f"\n   [{s['auto_mode'].upper()}] {s['type']}")
            print(f"   Priority: {s['priority']}")
            if s.get("items"):
                print(f"   Items: {len(s['items'])}")
            elif s.get("variations"):
                print(f"   Variations: {len(s['variations'])}")
        
        # Save to MongoDB
        print(f"\n💾 Saving suggestions to MongoDB...")
        saved = adapter.save_suggestions(page_id, result)
        if saved:
            print("✅ Saved successfully!")
        else:
            print("⚠️ Save failed")
        
        # Also save to local file
        output_file = "suggestions_output.json"
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(result, f, indent=2, ensure_ascii=False, default=str)
        print(f"📁 Also saved to: {output_file}")
        
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
    
    finally:
        adapter.close()
        print("\n🔌 MongoDB connection closed")