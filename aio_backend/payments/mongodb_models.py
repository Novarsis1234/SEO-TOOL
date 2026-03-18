"""
MongoDB Models for SEO Results

Uses mongoengine to store domain-level and page-level SEO analysis results.
This replaces the Django ORM models for better document-oriented storage.
"""

from mongoengine import (
    Document,
    StringField,
    IntField,
    DictField,
    DateTimeField,
    BooleanField,
    ReferenceField,
    ListField,
)
from django.contrib.auth import get_user_model
from datetime import datetime
import logging
import uuid

User = get_user_model()
logger = logging.getLogger(__name__)


class DomainLevelSEOResult(Document):
    """
    MongoDB document for storing domain-level SEO analysis results.
    
    Stores 6 domain-level endpoint results:
    - technical_audit: Technical SEO audit results
    - domain_authority: Authority score (PA/DA metrics)
    - backlink_overview: Backlink profile information
    - website_traffic: Traffic estimates and trends
    - serp_data: Search engine ranking data
    - robots_txt: Robots.txt and crawlability analysis
    
    Supports multiple runs per project - each run creates a new document with unique run_id.
    """
    
    # Relations
    user_id = IntField(required=True)  # Django User ID
    project_id = IntField(required=True)  # Django Project ID
    domain = StringField(required=True, max_length=255)
    run_id = StringField(required=True, max_length=255)  # Unique ID for this analysis run (allows multiple runs)
    keyword = StringField(max_length=255, null=True, blank=True)  # Keyword used for this SEO analysis
    location = StringField(max_length=255, default='US')  # Location for geo-specific results (default: US)
    
    # Domain-level endpoint results (6 endpoints)
    technical_audit = DictField(null=True, blank=True)
    domain_authority = DictField(null=True, blank=True)
    backlink_overview = DictField(null=True, blank=True)
    website_traffic = DictField(null=True, blank=True)
    serp_data = DictField(null=True, blank=True)
    robots_txt = DictField(null=True, blank=True)
    
    # Status tracking
    status = StringField(
        choices=['pending', 'in_progress', 'completed', 'failed'],
        default='pending',
        max_length=20
    )
    error_message = StringField(null=True, blank=True)
    
    # Timestamps
    created_at = DateTimeField(default=datetime.utcnow)  # When this analysis was created
    updated_at = DateTimeField(default=datetime.utcnow)  # When this analysis was last updated
    run_date = DateTimeField(default=datetime.utcnow)  # The date this analysis run was triggered (for grouping)
    
    meta = {
        'collection': 'domain_level_seo_results',
        'indexes': [
            ('project_id', 'user_id', '-created_at'),  # Fast lookups for specific project/user, sorted by date
            ('project_id', 'user_id', 'run_id'),  # Find result by project/user/run
            ('project_id', 'user_id', '-run_date'),  # Fast lookups by run date
            'domain',  # Fast domain searches
            'status',  # Filter by status
            ('user_id', 'project_id', '-created_at'),  # Reverse index with date
        ],
        'strict': False,  # Allow extra fields for flexibility
    }
    
    def __str__(self):
        return f"Domain SEO Results - {self.domain} (User: {self.user_id}, Run: {self.run_id})"
    
    def save(self, *args, **kwargs):
        """Override save to update timestamp"""
        self.updated_at = datetime.utcnow()
        if not self.run_id:
            self.run_id = str(uuid.uuid4())
        return super().save(*args, **kwargs)
    
    def to_dict(self):
        """Convert to dictionary"""
        return {
            'id': str(self.id),
            'user_id': self.user_id,
            'project_id': self.project_id,
            'domain': self.domain,
            'run_id': self.run_id,
            'keyword': self.keyword,
            'location': self.location,
            'technical_audit': self.technical_audit,
            'domain_authority': self.domain_authority,
            'backlink_overview': self.backlink_overview,
            'website_traffic': self.website_traffic,
            'serp_data': self.serp_data,
            'robots_txt': self.robots_txt,
            'status': self.status,
            'error_message': self.error_message,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


class PageLevelSEOResult(Document):
    """
    MongoDB document for storing page-level SEO analysis results.
    
    Stores 8 page-level endpoint results:
    - seo_content_analysis: On-page SEO content metrics
    - readability_score: Content readability analysis
    - canonical: Canonical tag analysis
    - headings: Heading structure and hierarchy
    - helpful_content: Google helpful content assessment
    - keyword_suggestions: Recommended keywords for the page
    - keyword_density: Keyword density and distribution
    - pwa_audit: Progressive Web App compliance
    
    Note: robots_txt moved to domain-level SEO results (DomainLevelSEOResult)
    
    Supports multiple runs per project - each run creates a new document per page with unique run_id.
    """
    
    # Relations
    user_id = IntField(required=True)  # Django User ID
    website_page_id = StringField(required=True)  # WebsitePage ID (stored as string to support ObjectId)
    project_id = IntField(required=True)  # Django Project ID
    url = StringField(required=True, max_length=2048)  # Page URL for reference
    title = StringField(max_length=500, null=True, blank=True)  # Page title for reference
    run_id = StringField(required=True, max_length=255)  # Unique ID for this analysis run (allows multiple runs)
    keyword = StringField(max_length=255, null=True, blank=True)  # Keyword used for this SEO analysis
    location = StringField(max_length=255, default='US')  # Location for geo-specific results (default: US)
    
    # Page-level endpoint results (13 endpoints total)
    seo_content_analysis = DictField(null=True, blank=True)
    readability_score = DictField(null=True, blank=True)
    canonical = DictField(null=True, blank=True)
    headings = DictField(null=True, blank=True)
    helpful_content = DictField(null=True, blank=True)
    keyword_suggestions = DictField(null=True, blank=True)
    keyword_density = DictField(null=True, blank=True)
    pwa_audit = DictField(null=True, blank=True)
    image_analysis = DictField(null=True, blank=True)
    meta_description = DictField(null=True, blank=True)
    word_count = DictField(null=True, blank=True)
    internal_links = DictField(null=True, blank=True)
    title_tag = DictField(null=True, blank=True)
    
    # Status tracking
    status = StringField(
        choices=['pending', 'in_progress', 'completed', 'failed'],
        default='pending',
        max_length=20
    )
    error_message = StringField(null=True, blank=True)
    
    # Timestamps
    created_at = DateTimeField(default=datetime.utcnow)  # When this analysis was created
    updated_at = DateTimeField(default=datetime.utcnow)  # When this analysis was last updated
    run_date = DateTimeField(default=datetime.utcnow)  # The date this analysis run was triggered (for grouping)
    
    meta = {
        'collection': 'page_level_seo_results',
        'indexes': [
            ('website_page_id', 'user_id', 'run_id', '-created_at'),  # Fast lookups for specific page/user/run
            ('project_id', 'user_id', 'run_id', '-created_at'),  # Fast project queries by run
            ('project_id', 'user_id', '-created_at'),  # Fast project queries sorted by date
            ('project_id', 'user_id', '-run_date'),  # Fast lookups by run date
            'status',  # Filter by status
            'url',  # Fast URL searches
        ],
        'strict': False,  # Allow extra fields for flexibility
    }
    
    def __str__(self):
        return f"Page SEO Results - {self.url} (User: {self.user_id}, Run: {self.run_id})"
    
    def save(self, *args, **kwargs):
        """Override save to update timestamp"""
        self.updated_at = datetime.utcnow()
        if not self.run_id:
            self.run_id = str(uuid.uuid4())
        return super().save(*args, **kwargs)
    
    def to_dict(self):
        """Convert to dictionary"""
        return {
            'id': str(self.id),
            'user_id': self.user_id,
            'website_page_id': self.website_page_id,
            'project_id': self.project_id,
            'url': self.url,
            'title': self.title,
            'run_id': self.run_id,
            'keyword': self.keyword,
            'location': self.location,
            'seo_content_analysis': self.seo_content_analysis,
            'readability_score': self.readability_score,
            'canonical': self.canonical,
            'headings': self.headings,
            'helpful_content': self.helpful_content,
            'keyword_suggestions': self.keyword_suggestions,
            'keyword_density': self.keyword_density,
            'pwa_audit': self.pwa_audit,
            'image_analysis': self.image_analysis,
            'meta_description': self.meta_description,
            'word_count': self.word_count,
            'internal_links': self.internal_links,
            'title_tag': self.title_tag,
            'status': self.status,
            'error_message': self.error_message,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }

class SEOAnalysisProgress(Document):
    """
    MongoDB document for tracking SEO analysis progress in real-time.
    """

    # --------------------
    # Relations
    # --------------------
    user_id = IntField(required=True)
    project_id = IntField(required=True)
    run_id = StringField(required=True, unique=True, max_length=255)

    # --------------------
    # Trial flag
    # --------------------
    is_trial_run = BooleanField(default=False)

    # --------------------
    # Progress tracking
    # --------------------
    status = StringField(
        choices=("queued", "processing", "completed", "failed"),
        default="queued",
        max_length=20,
    )

    progress_percentage = IntField(default=0, min_value=0, max_value=100)

    total_endpoints = IntField(default=0, min_value=0)
    completed_endpoints = IntField(default=0, min_value=0)

    # --------------------
    # Results tracking
    # --------------------
    completed_results = DictField(default=dict)
    pending_results = ListField(StringField(), default=list)
    failed_endpoints = DictField(default=dict)

    error_message = StringField()

    # --------------------
    # Timestamps
    # --------------------
    created_at = DateTimeField(default=datetime.utcnow)
    started_at = DateTimeField()
    completed_at = DateTimeField()

    # --------------------
    # Mongo settings
    # --------------------
    meta = {
        "collection": "seo_analysis_progress",
        "indexes": [
            "run_id",
            "status",
            ("project_id", "user_id", "-created_at"),
        ],
        "strict": False,
    }

    # --------------------
    # String representation
    # --------------------
    def __str__(self):
        return (
            f"SEOAnalysisProgress("
            f"project_id={self.project_id}, "
            f"run_id={self.run_id}, "
            f"status={self.status})"
        )

    # --------------------
    # Lifecycle helpers (USE THESE, NOT MANUAL STATUS SETS)
    # --------------------
    def mark_started(self, total_endpoints: int = 0):
        self.status = "processing"
        self.total_endpoints = total_endpoints
        self.completed_endpoints = 0
        self.progress_percentage = 0
        self.started_at = datetime.utcnow()
        self.save()

    def update_progress(
        self,
        completed_count: int,
        total_count: int,
        new_results: dict | None = None,
    ):
        self.completed_endpoints = completed_count
        self.total_endpoints = total_count

        if total_count > 0:
            self.progress_percentage = min(
                100, int((completed_count / total_count) * 100)
            )
        else:
            self.progress_percentage = 0

        if new_results:
            self.completed_results.update(new_results)

        self.save()

    def mark_completed(self):
        self.status = "completed"
        self.progress_percentage = 100
        self.completed_at = datetime.utcnow()
        self.pending_results = []
        self.save()

    def mark_failed(self, error_message: str):
        self.status = "failed"
        self.error_message = error_message
        self.completed_at = datetime.utcnow()
        self.save()

    # --------------------
    # Serialization
    # --------------------
    def to_dict(self):
        return {
            "run_id": self.run_id,
            "project_id": self.project_id,
            "user_id": self.user_id,
            "status": self.status,
            "progress_percentage": self.progress_percentage,
            "completed_endpoints": self.completed_endpoints,
            "total_endpoints": self.total_endpoints,
            "completed_results": self.completed_results,
            "pending_results": self.pending_results,
            "failed_endpoints": self.failed_endpoints,
            "error_message": self.error_message,
            "is_trial_run": self.is_trial_run,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
        }
