from django.db import models
from django.contrib.auth import get_user_model
from payments.models import Project

User = get_user_model()


# =====================================================================
# ⭐ STORED SEO RESULTS
# =====================================================================
class SEOStoredResponse(models.Model):
    project = models.OneToOneField(
        Project,
        on_delete=models.CASCADE,
        db_constraint=True,
    )
    seo_results = models.JSONField(default=dict)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"SEO Results - {self.project.domain_name}"


# =====================================================================
# ⭐ WEBSITE PAGE MODEL - For discovered pages from crawling
# =====================================================================
class WebsitePage(models.Model):
    """
    Stores discovered pages from website crawling.
    Each page belongs to a project.
    """
    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="website_pages",
        db_constraint=True,
    )
    
    url = models.URLField(max_length=2048)
    title = models.CharField(max_length=500, null=True, blank=True)
    meta_description = models.TextField(null=True, blank=True)
    
    # WordPress post ID (for auto-implementation)
    wordpress_post_id = models.BigIntegerField(null=True, blank=True, help_text="WordPress post/page ID from REST API lookup")
    
    # For selection during analysis
    selected_for_analysis = models.BooleanField(default=False)
    
    # Domain-level SEO results (shared across all pages in a run)
    # Contains: technical_audit, domain_authority, backlink_overview, website_traffic, serp_data
    domain_level_results = models.JSONField(null=True, blank=True)
    domain_level_status = models.CharField(
        max_length=20,
        choices=[
            ("pending", "Pending"),
            ("in_progress", "In Progress"),
            ("completed", "Completed"),
            ("failed", "Failed"),
        ],
        default="pending"
    )

    page_level_results = models.JSONField(null=True, blank=True)
    page_level_status = models.CharField(
        max_length=20,
        choices=[
            ("pending", "Pending"),
            ("in_progress", "In Progress"),
            ("completed", "Completed"),
            ("failed", "Failed"),
        ],
        default="pending"
    )
    
    # Legacy field (keeping for backwards compatibility)
    seo_analysis_result = models.JSONField(null=True, blank=True)
    seo_analysis_status = models.CharField(
        max_length=20,
        choices=[
            ("pending", "Pending"),
            ("in_progress", "In Progress"),
            ("completed", "Completed"),
            ("failed", "Failed"),
        ],
        default="pending"
    )
    
    # Analysis parameters
    seo_analysis_keyword = models.CharField(max_length=255, null=True, blank=True)
    seo_analysis_location = models.CharField(max_length=10, default="US")
    seo_analysis_language = models.CharField(max_length=10, default="en")
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        unique_together = ('project', 'url')
        ordering = ['-created_at']
    
    def __str__(self):
        return f"{self.project.domain_name} - {self.url}"


# =====================================================================
# ⭐ SEO ANALYSIS RESULT MODEL - Store detailed analysis results
# =====================================================================
class SEOAnalysisResult(models.Model):
    """
    Stores detailed SEO analysis results for pages.
    """
    page = models.OneToOneField(
        WebsitePage,
        on_delete=models.CASCADE,
        related_name="seo_result",
        db_constraint=True,
    )
    
    # SEO Scores
    overall_score = models.IntegerField(default=0)
    
    # Technical SEO
    technical_score = models.IntegerField(default=0)
    
    # On-page SEO
    onpage_score = models.IntegerField(default=0)
    
    # Detailed results from API
    detailed_results = models.JSONField(default=dict)
    
    # Status
    is_analyzed = models.BooleanField(default=False)
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    def __str__(self):
        return f"SEO Analysis - {self.page.url}"
