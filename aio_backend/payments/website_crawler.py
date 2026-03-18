import requests
from urllib.parse import urljoin, urlparse, urldefrag
from bs4 import BeautifulSoup
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock
import time

logger = logging.getLogger(__name__)


class WebsiteCrawler:
    """
    Production-safe website crawler.
    Designed for WordPress / SaaS usage.
    """

    def __init__(self, base_url, max_pages=1000, timeout=20):
        self.base_url = self._normalize_url(base_url)
        self.domain = urlparse(self.base_url).netloc

        self.max_pages = max_pages
        self.timeout = timeout

        self.visited = set()
        self.discovered = set()
        self.lock = Lock()

        self.max_workers = 5
        self.session = requests.Session()

        # Strong browser-like headers (important!)
        self.session.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.5",
        })

    # --------------------------------------------------
    # HELPERS
    # --------------------------------------------------
    def _normalize_url(self, url):
        if not url.startswith(("http://", "https://")):
            url = "https://" + url
        url = url.rstrip("/")
        return url

    def _canonicalize(self, url):
        url, _ = urldefrag(url)        # remove #fragment
        parsed = urlparse(url)
        clean = parsed._replace(
            query=""                  # remove query params
        ).geturl()
        return clean.rstrip("/")

    def _is_same_domain(self, url):
        try:
            return urlparse(url).netloc == self.domain
        except Exception:
            return False

    def _should_exclude(self, url):
        """
        Check if the URL should be excluded from crawling (admin pages, login pages, etc.)
        """
        url_lower = url.lower()
        
        # WordPress specific admin and system paths
        wp_patterns = [
            'wp-admin', 'wp-login', 'wp-json', 'xmlrpc.php', 
            'wp-includes', 'wp-content/plugins', 'wp-content/themes',
            'admin-ajax.php'
        ]
        
        # Hosting and server management panels
        server_patterns = [
            'cpanel', 'webmail', 'whm', 'plesk', 'directadmin', 
            'phpmyadmin', 'cgi-bin'
        ]
        
        # General admin and sensitive patterns
        # Using more specific patterns for 'admin' and 'login' to avoid excluding 
        # legitimate user-facing pages like 'site-administration' if they exist,
        # but following user request to hide admin and credential pages.
        general_admin = [
            '/admin/', '/administrator/', '/login', '/logout', '/signin', '/signup',
            '/my-account', '/dashboard', 'account-login', 'user-login'
        ]
        
        all_patterns = wp_patterns + server_patterns + general_admin
        
        for pattern in all_patterns:
            if pattern in url_lower:
                return True
                
        # Exclude common non-HTML files just in case
        non_html_extensions = [
            '.pdf', '.zip', '.tar', '.gz', '.exe', '.dmg', 
            '.jpg', '.jpeg', '.png', '.gif', '.svg', '.webp',
            '.mp4', '.mp3', '.wav', '.css', '.js'
        ]
        for ext in non_html_extensions:
            if url_lower.endswith(ext):
                return True
                
        return False

    # --------------------------------------------------
    # FETCH PAGE
    # --------------------------------------------------
    def _fetch_page(self, url):
        try:
            resp = self.session.get(
                url,
                timeout=self.timeout,
                allow_redirects=True
            )

            if resp.status_code >= 400:
                logger.debug(f"HTTP {resp.status_code} for {url}")
                return None

            content_type = resp.headers.get("Content-Type", "")
            if "text/html" not in content_type:
                return None

            return resp.text

        except requests.RequestException as e:
            logger.debug(f"Fetch failed {url}: {e}")
            return None

    # --------------------------------------------------
    # EXTRACT LINKS
    # --------------------------------------------------
    def _extract_links(self, base_url, html):
        links = set()
        soup = BeautifulSoup(html, "html.parser")

        for a in soup.find_all("a", href=True):
            href = a.get("href").strip()
            if not href or href.startswith(("mailto:", "tel:", "javascript:")):
                continue

            absolute = urljoin(base_url, href)
            canonical = self._canonicalize(absolute)

            if self._is_same_domain(canonical) and not self._should_exclude(canonical):
                links.add(canonical)

        return links

    # --------------------------------------------------
    # CONCURRENT TASK
    # --------------------------------------------------
    def _fetch_and_extract(self, url):
        html = self._fetch_page(url)
        if not html:
            return set()
        return self._extract_links(url, html)

    # --------------------------------------------------
    # MAIN CRAWL
    # --------------------------------------------------
    def crawl(self, time_limit=25):
        logger.info(f"🚀 Starting crawl: {self.base_url} (time_limit={time_limit}s)")
        start_time = time.time()

        queue = [self.base_url]

        self.visited.add(self.base_url)
        self.discovered.add(self.base_url)

        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            while queue and len(self.discovered) < self.max_pages:
                # Check time limit
                if time.time() - start_time > time_limit:
                    logger.warning(f"⏰ Crawl time limit exceeded ({time_limit}s). Returning {len(self.discovered)} pages.")
                    break

                batch = queue[: self.max_workers]
                queue = queue[self.max_workers :]

                futures = {
                    executor.submit(self._fetch_and_extract, url): url
                    for url in batch
                }

                for future in as_completed(futures):
                    try:
                        links = future.result()
                        for link in links:
                            with self.lock:
                                if (
                                    link not in self.visited
                                    and len(self.discovered) < self.max_pages
                                ):
                                    self.visited.add(link)
                                    self.discovered.add(link)
                                    queue.append(link)
                    except Exception as e:
                        logger.warning(f"Crawl error: {e}")

                time.sleep(0.1)  # polite crawling

        logger.info(f"✅ Crawl finished | pages={len(self.discovered)}")
        return sorted(self.discovered)

    def get_page_count(self):
        return len(self.discovered)
