"""
WordPress SEO Service - Direct REST API integration with ai-seo-tool plugin
Matches exact parameter names from ai-seo-tool plugin class-api-handler.php

PRODUCTION SAFE:
- No virtual homepage objects
- resolve_url NEVER fakes post_id
- Backend decides what is allowed
"""

import requests
import logging
from typing import Dict, List, Optional, Any
from dataclasses import dataclass
from urllib.parse import urlparse

logger = logging.getLogger(__name__)


# ============================================================
# EXCEPTION
# ============================================================

class WordPressAPIError(Exception):
    """Single exception for all WordPress API errors"""
    def __init__(self, message: str, error_code: str = None, status_code: int = None):
        self.message = message
        self.error_code = error_code
        self.status_code = status_code
        super().__init__(self.message)


# ============================================================
# DATA CLASSES
# ============================================================

@dataclass
class ResolvedUrl:
    post_id: int
    post_title: str
    post_type: str
    permalink: str


@dataclass
class PostInfo:
    post_id: int
    post_title: str
    post_type: str
    page_builder: str
    editor_type: str
    content_editable: bool
    auto_implement: List[str]
    manual_only: List[str]


# ============================================================
# WORDPRESS SERVICE
# ============================================================
class WordPressService:
    def __init__(self, site_url: str, api_key: str, timeout: int = 30):
        self.site_url = site_url.rstrip('/')
        self.base_url = f"{self.site_url}/wp-json/ai-seo-tool/v1"
        self.api_key = api_key
        self.timeout = timeout

        self.headers = {
            "X-API-Key": api_key,
            "Content-Type": "application/json"
        }

    # ============================================================
    # INTERNAL HELPERS
    # ============================================================

    def _normalize_url(self, url: str) -> str:
        url = url.strip()
        if not url.endswith('/'):
            url += '/'
        return url

    def _request(self, method: str, endpoint: str, data: dict = None, params: dict = None) -> dict:
        url = f"{self.base_url}{endpoint}"

        try:
            response = requests.request(
                method=method,
                url=url,
                headers=self.headers,
                json=data if method == "POST" else None,
                params=params,
                timeout=self.timeout
            )

            try:
                result = response.json()
            except ValueError:
                result = {"message": response.text}

            if response.status_code == 401:
                raise WordPressAPIError("Invalid API key", "auth_error", 401)

            if response.status_code == 404:
                raise WordPressAPIError("Endpoint not found", "not_found", 404)

            if response.status_code == 400:
                raise WordPressAPIError(
                    result.get("message", "Bad request"),
                    result.get("code", "bad_request"),
                    400
                )

            if response.status_code >= 500:
                raise WordPressAPIError(
                    result.get("message", "Server error"),
                    "server_error",
                    response.status_code
                )

            return result

        except requests.RequestException as e:
            logger.error(f"WordPress API request failed: {e}")
            raise WordPressAPIError(
                "Unable to connect to WordPress site",
                "connection_error"
            )

    def _get(self, endpoint: str, params: dict = None) -> dict:
        return self._request("GET", endpoint, params=params)

    def _post(self, endpoint: str, data: dict) -> dict:
        return self._request("POST", endpoint, data=data)

    # ============================================================
    # STATUS
    # ============================================================

    def get_status(self) -> dict:
        return self._get("/status")

    # ============================================================
    # CHECK EDITABILITY
    # ============================================================

    def check_sections(self, post_id: int, search_text: Optional[str] = None) -> dict:
        """
        Check which sections are editable for a post.
        Args:
            post_id: WordPress post/page/category ID
            search_text: Optional specific text to check editability
        Returns:
            {
                'title': bool,
                'meta_description': bool,
                'h1': bool,
                'headings': bool,
                'paragraphs': bool,
                'editable': bool (only if search_text provided),
                'reason': str,
                'page_builder': str
            }
        """
        payload = {"post_id": post_id}
        if search_text:
            payload["search_text"] = search_text
            
        return self._post("/check-sections", payload)

    # ============================================================
    # URL RESOLUTION (Parse URL and find post by slug)
    # ============================================================
    
    def resolve_url(self, url: str) -> Optional[ResolvedUrl]:
        """
        GET /resolve-url?url=... - Convert URL to post_id using AI SEO Tool plugin
        
        Uses the plugin's dedicated /resolve-url endpoint which handles:
        - Exact URL matching
        - Slug-based lookup
        - Various permalink structures
        
        Returns:
            ResolvedUrl: URL resolved to post information
            None: If URL cannot be resolved to any post
        """
        try:
            logger.info(f"🔍 Resolving URL via plugin: {url}")
            result = self._get("/resolve-url", params={"url": url})

            if result.get("success"):
                logger.info(f"✅ URL resolved: {url} → post_id={result.get('post_id')}")
                return ResolvedUrl(
                    post_id=result.get("post_id"),
                    post_title=result.get("post_title", ""),
                    post_type=result.get("post_type", "post"),
                    permalink=result.get("permalink", "")
                )
            else:
                logger.warning(f"❌ Plugin returned success=false for URL: {url}")
                return None

        except WordPressAPIError as e:
            logger.warning(f"⚠️ Plugin API error during URL resolution: {e.message}")
            return None

        except Exception as e:
            logger.error(f"❌ Unexpected error resolving URL: {e}")
            return None

    # ============================================================
    # POSTS & STATUS
    # ============================================================

    def get_posts(self, post_type: str = None, per_page: int = 50) -> dict:
        """GET /posts"""
        params = {"per_page": per_page}
        if post_type:
            params["post_type"] = post_type
        return self._get("/posts", params=params)

    def get_post(self, post_id: int) -> dict:
        """GET /post/{id}"""
        return self._get(f"/post/{post_id}")

    # ============================================================
    # HELPERS
    # ============================================================

    # ============================================================
    # CONTENT INFO
    # ============================================================

    def get_post_info(self, post_id: int) -> PostInfo:
        result = self._get(f"/post/{post_id}/info")

        return PostInfo(
            post_id=result.get("post_id"),
            post_title=result.get("post_title", ""),
            post_type=result.get("post_type", "post"),
            page_builder=result.get("page_builder", "none"),
            editor_type=result.get("editor_type", "classic"),
            content_editable=result.get("content_editable", True),
            auto_implement=result.get("auto_implement", []),
            manual_only=result.get("manual_only", [])
        )

    def is_content_editable(self, post_id: int) -> bool:
        return self.get_post_info(post_id).content_editable

    # ============================================================
    # PARAGRAPHS
    # ============================================================

    def get_paragraphs(self, post_id: int) -> List[Dict[str, Any]]:
        result = self._get(f"/post/{post_id}/paragraphs")
        if isinstance(result, dict):
            return result.get("paragraphs", [])
        return result if isinstance(result, list) else []

    # ============================================================
    # CONTENT MANIPULATION
    # ============================================================

    def update_content(self, post_id: int, new_content: str) -> dict:
        """
        POST /update-content
        Params: post_id, new_content
        """
        return self._post("/update-content", {
            "post_id": post_id,
            "new_content": new_content
        })

    def append_content(self, post_id: int, content: str, position: str = "end") -> dict:
        """
        POST /append-content
        Params: post_id, content, position ('start' or 'end')
        """
        return self._post("/append-content", {
            "post_id": post_id,
            "content": content,
            "position": position
        })

    def get_images(self, post_id: int) -> dict:
        """GET /post/{id}/images"""
        return self._get(f"/post/{post_id}/images")

    # ============================================================
    # SEO UPDATES
    # ============================================================

    def update_title(self, post_id: int, new_title: str) -> dict:
        return self._post("/update-title", {
            "post_id": post_id,
            "new_title": new_title
        })

    def get_title(self, post_id: int) -> str:
        """
        Get current SEO title for a post.
        """
        result = self._get(f"/post/{post_id}")
        if result and result.get('success'):
            return result.get('seo', {}).get('title', '')
        return ""

    def get_meta(self, post_id: int) -> str:
        """
        Get current SEO meta description for a post.
        """
        result = self._get(f"/post/{post_id}")
        if result and result.get('success'):
            return result.get('seo', {}).get('meta_description', '')
        return ""

    def update_meta(self, post_id: int, new_meta_description: str) -> dict:
        return self._post("/update-meta", {
            "post_id": post_id,
            "new_meta_description": new_meta_description
        })

    def update_h1(self, post_id: int, new_h1: str) -> dict:
        return self._post("/update-h1", {
            "post_id": post_id,
            "new_h1": new_h1
        })

    def find_replace(self, post_id: int, replacements: List[Dict[str, str]]) -> dict:
        return self._post("/find-replace", {
            "post_id": post_id,
            "replacements": replacements
        })

    def replace_heading(self, post_id: int, tag: str, find: str, replace: str) -> dict:
        return self.find_replace(post_id, [{
            "find": find,
            "replace": replace,
            "tag": tag
        }])

    def replace_paragraph(self, post_id: int, find: str, replace: str) -> dict:
        """
        Replace paragraph content.
        The plugin handlers (tag='p') typically replace the inner content 
        of a matching <p> tag. Wrapping in another <p> causes nesting bugs.
        """
        return self.find_replace(post_id, [{
            "find": find,
            "replace": replace,
            "tag": "p"
        }])

    # ============================================================
    # ROLLBACK
    # ============================================================

    def rollback(self, backup_id: int) -> dict:
        return self._post("/rollback", {
            "backup_id": backup_id
        })


    # ============================================================
    # CACHE
    # ============================================================

    def get_cache_info(self) -> dict:
        """GET /cache-info - Get cache plugins info"""
        return self._get("/cache-info")

    def clear_cache(self, post_id: int = None) -> dict:
        """POST /clear-cache - Clear WordPress cache"""
        payload = {}
        if post_id:
            payload["post_id"] = post_id
        return self._post("/clear-cache", payload)

    # ============================================================
    # ALIASES FOR CLEANER API
    # ============================================================

    def update_seo_title(self, post_id: int, new_title: str) -> dict:
        """Alias for update_title"""
        return self.update_title(post_id, new_title)

    def update_meta_description(self, post_id: int, new_meta_description: str) -> dict:
        """Alias for update_meta"""
        return self.update_meta(post_id, new_meta_description)


# ============================================================
# HELPER FUNCTION: Get or create WordPress service
# ============================================================

def get_wordpress_service(project_id: int) -> Optional[WordPressService]:
    """
    Get a WordPress service instance for a project.
    Retrieves site_url and api_key from PluginConnection model.

    Returns:
        WordPressService instance or None if not connected
    """
    from .models import PluginConnection

    try:
        connection = PluginConnection.objects.get(project_id=project_id, is_active=True)

        if hasattr(connection, 'site_url') and hasattr(connection, 'api_key'):
            return WordPressService(connection.site_url, connection.api_key)

        return None

    except PluginConnection.DoesNotExist:
        logger.warning(f"No active plugin connection for project {project_id}")
        return None
