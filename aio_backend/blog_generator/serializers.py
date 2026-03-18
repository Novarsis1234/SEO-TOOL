from rest_framework import serializers
from .models import ActionQueue


class ActionQueueSerializer(serializers.ModelSerializer):
    """Serializer for ActionQueue model"""
    
    project_id = serializers.IntegerField(source='project.id', read_only=True)
    
    class Meta:
        model = ActionQueue
        fields = [
            'id',
            'project_id',
            'action_type',
            'status',
            'payload',
            'wordpress_post_id',
            'wordpress_post_url',
            'error_message',
            'created_at',
            'started_at',
            'completed_at',
        ]
        read_only_fields = [
            'id',
            'created_at',
            'started_at',
            'completed_at',
        ]


class BlogGenerateRequestSerializer(serializers.Serializer):
    """Request serializer for blog generation"""
    
    topic = serializers.CharField(max_length=500)
    audience = serializers.CharField(max_length=100)
    goal = serializers.CharField(max_length=200)
    tone = serializers.CharField(max_length=50)
    length = serializers.ChoiceField(choices=['short', 'medium', 'long'])
    keywords = serializers.ListField(
        child=serializers.CharField(max_length=100),
        required=False,
        default=list
    )
    notes = serializers.CharField(required=False, allow_blank=True)


class ImageSearchRequestSerializer(serializers.Serializer):
    """Request serializer for image search"""
    
    keyword = serializers.CharField(max_length=200)
    count = serializers.IntegerField(default=10, min_value=1, max_value=20)


class CreateBlogActionRequestSerializer(serializers.Serializer):
    """Request serializer for creating blog action in queue"""
    
    project_id = serializers.IntegerField()
    payload = serializers.JSONField()
    action_type = serializers.ChoiceField(
        choices=['create_blog_post', 'update_blog_post', 'delete_blog_post'],
        default='create_blog_post'
    )


class MarkCompleteRequestSerializer(serializers.Serializer):
    """Request serializer from WordPress plugin to mark action complete"""
    
    action_id = serializers.IntegerField()
    success = serializers.BooleanField()
    wordpress_post_id = serializers.IntegerField(required=False, allow_null=True)
    wordpress_post_url = serializers.URLField(required=False, allow_blank=True)
    error_message = serializers.CharField(required=False, allow_blank=True)
