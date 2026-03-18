from django.db import models
from payments.models import Project


# ============================================================
# PLUGIN CONNECTION
# ============================================================

class PluginConnection(models.Model):
    """
    Stores WordPress plugin connection for a single project.
    One project can connect to only one WordPress site.
    """

    project = models.OneToOneField(
        Project,
        on_delete=models.CASCADE,
        related_name='plugin_connection'
    )
    site_url = models.URLField(max_length=500)
    site_id = models.IntegerField(
        null=True,
        blank=True,
        help_text="WordPress blog ID (from get_current_blog_id())"
    )
    api_key = models.CharField(max_length=255)

    first_connected_at = models.DateTimeField(auto_now_add=True)
    last_accessed_at = models.DateTimeField(auto_now=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'auto_implementation_plugin_connection'
        ordering = ['-first_connected_at']
        verbose_name = 'Plugin Connection'
        verbose_name_plural = 'Plugin Connections'

    def __str__(self):
        return f"Project {self.project.id} → {self.site_url}"

# ============================================================
# IMPLEMENTATION HISTORY
# ============================================================

class ImplementationHistory(models.Model):
    """
    Stores every SEO suggestion implementation attempt.
    Used for audit, rollback tracking, and analytics.
    """

    ENDPOINT_CHOICES = [
        ('title', 'SEO Title'),
        ('meta', 'Meta Description'),
        ('h1', 'H1 Heading'),
        ('headings', 'H2–H6 Headings'),   # 🔧 aligned with views
        ('content', 'Paragraph Content'),
        ('image_alt', 'Image Alt Text'),
    ]

    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('success', 'Success'),
        ('failed', 'Failed'),
        ('rolled_back', 'Rolled Back'),
    ]

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name='implementation_histories'
    )

    # WordPress post/page ID
    page_id = models.BigIntegerField()

    endpoint = models.CharField(
        max_length=50,
        choices=ENDPOINT_CHOICES
    )

    suggestion_index = models.IntegerField(
        help_text="Index of suggestion in AI response"
    )

    suggestion_text = models.TextField()
    current_text = models.TextField()
    implemented_text = models.TextField(null=True, blank=True)

    implementation_status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='pending'
    )

    # Used for rollback mapping with WordPress
    backup_id = models.BigIntegerField(
        null=True,
        blank=True,
        help_text="Backup ID returned by WordPress before modification"
    )

    implemented_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'auto_implementation_history'
        ordering = ['-implemented_at', '-created_at']
        indexes = [
            models.Index(fields=['project', 'page_id']),
            models.Index(fields=['project', 'endpoint']),
            models.Index(fields=['project', 'implementation_status']),
        ]
        verbose_name = 'Implementation History'
        verbose_name_plural = 'Implementation Histories'

    def __str__(self):
        return f"{self.endpoint} | Project {self.project.id} | {self.implementation_status}"

# ============================================================
# IMPLEMENTATION TEMPLATE
# ============================================================

class ImplementationTemplate(models.Model):
    """
    Stores successful implementation patterns for reuse.
    Helps AI learn what works best per project.
    """

    project = models.ForeignKey(Project, on_delete=models.CASCADE)


    endpoint = models.CharField(
        max_length=50,
        choices=ImplementationHistory.ENDPOINT_CHOICES
    )

    source_text = models.TextField()
    result_text = models.TextField()

    success_count = models.PositiveIntegerField(default=1)
    last_used_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'auto_implementation_template'
        ordering = ['-success_count', '-last_used_at']
        verbose_name = 'Implementation Template'
        verbose_name_plural = 'Implementation Templates'
        unique_together = ('project', 'endpoint', 'source_text')

    def __str__(self):
        return f"{self.endpoint} | Project {self.project.id} | Used {self.success_count}x"

# ============================================================
# ACTION QUEUE
# ============================================================

class ActionQueue(models.Model):
    """
    Stores pending actions queued for WordPress plugin execution.
    WordPress plugin pulls these actions and executes them locally.
    """

    ACTION_TYPE_CHOICES = [
        ('update_title', 'Update Title'),
        ('update_meta', 'Update Meta Description'),
        ('update_h1', 'Update H1'),
        ('update_h2', 'Update H2'),
        ('update_h3', 'Update H3'),
        ('replace_content', 'Replace Content'),
        ('update_image_alt', 'Update Image Alt'),
        ('append_content', 'Append Content'),
        ('replace_content_advanced', 'Replace Content (Advanced)'),
    ]

    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('processing', 'Processing'),
        ('completed', 'Completed'),
        ('failed', 'Failed'),
        ('expired', 'Expired'),
    ]

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name='action_queues'
    )

    page_id = models.IntegerField(
        db_index=True,
        help_text='WordPress page/post ID'
    )

    action_type = models.CharField(
        max_length=50,
        choices=ACTION_TYPE_CHOICES,
        help_text='Type of action to perform'
    )

    payload = models.JSONField(
        default=dict,
        help_text='Action data (suggestion, current_text, find, replace, etc.)'
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='pending',
        db_index=True
    )

    execution_result = models.JSONField(
        default=dict,
        blank=True,
        help_text='Result from WordPress plugin execution'
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        db_index=True
    )

    picked_up_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text='When WordPress plugin pulled this action'
    )

    completed_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text='When action was completed'
    )

    expires_at = models.DateTimeField(
        db_index=True,
        help_text='Action expires if not picked up by this time'
    )

    class Meta:
        db_table = 'auto_implementation_action_queue'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['project', 'status'], name='auto_implem_project_status_idx'),
            models.Index(fields=['status', 'expires_at'], name='auto_implem_status_expires_idx'),
            models.Index(fields=['project', 'page_id'], name='auto_implem_project_page_idx'),
        ]
        verbose_name = 'Action Queue'
        verbose_name_plural = 'Action Queues'

    def __str__(self):
        return f"Action {self.id} | Type: {self.action_type} | Status: {self.status}"
