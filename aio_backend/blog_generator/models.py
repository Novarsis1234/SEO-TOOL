from django.db import models
from payments.models import Project


class ActionQueue(models.Model):

    ACTION_TYPES = [
        ('create_blog_post', 'Create Blog Post'),
        ('update_blog_post', 'Update Blog Post'),
        ('delete_blog_post', 'Delete Blog Post'),
    ]

    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('in_progress', 'In Progress'),
        ('completed', 'Completed'),
        ('failed', 'Failed'),
    ]

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name='blog_actions'
    )

    action_type = models.CharField(
        max_length=50,
        choices=ACTION_TYPES,
        default='create_blog_post'
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='pending'
    )

    # Blog data payload (JSON)
    payload = models.JSONField(
        help_text="Contains title, content, seo_title, meta_description, categories, tags, etc."
    )

    # WordPress response data
    wordpress_post_id = models.BigIntegerField(null=True, blank=True)
    wordpress_post_url = models.URLField(max_length=500, null=True, blank=True)
    error_message = models.TextField(null=True, blank=True)

    # Timestamps
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'blog_generator_action_queue'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['project', 'status']),
            models.Index(fields=['status', 'created_at']),
        ]
        verbose_name = 'Blog Action Queue'
        verbose_name_plural = 'Blog Action Queues'

    def __str__(self):
        return f"{self.action_type} | Project {self.project.id} | {self.status}"
