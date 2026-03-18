from rest_framework import serializers
from .models import PluginConnection, ImplementationHistory, ImplementationTemplate, ActionQueue


class PluginConnectionSerializer(serializers.ModelSerializer):
    project_id = serializers.IntegerField(source='project.id', read_only=True)

    class Meta:
        model = PluginConnection
        fields = [
            'id',
            'project_id',
            'site_url',
            'site_id',
            'api_key',
            'first_connected_at',
            'last_accessed_at',
            'is_active',
        ]
        read_only_fields = [
            'site_url',
            'site_id',
            'api_key',
            'first_connected_at',
            'last_accessed_at',
        ]


class ImplementationHistorySerializer(serializers.ModelSerializer):
    project_id = serializers.IntegerField(source='project.id', read_only=True)

    class Meta:
        model = ImplementationHistory
        fields = [
            'id',
            'project_id',
            'page_id',
            'endpoint',
            'suggestion_index',
            'suggestion_text',
            'current_text',
            'implemented_text',
            'implementation_status',
            'implemented_at',
            'created_at',
            'updated_at',
        ]
        read_only_fields = [
            'created_at',
            'updated_at',
            'implemented_at',
        ]


class ImplementationTemplateSerializer(serializers.ModelSerializer):
    project_id = serializers.IntegerField(source='project.id', read_only=True)

    class Meta:
        model = ImplementationTemplate
        fields = [
            'id',
            'project_id',
            'endpoint',
            'source_text',
            'result_text',
            'success_count',
            'last_used_at',
            'created_at',
        ]
        read_only_fields = [
            'last_used_at',
            'created_at',
        ]
class ActionQueueSerializer(serializers.ModelSerializer):
    project_id = serializers.IntegerField(source='project.id', read_only=True)

    class Meta:
        model = ActionQueue
        fields = [
            'id',
            'project_id',
            'page_id',
            'action_type',
            'payload',
            'status',
            'execution_result',
            'created_at',
            'picked_up_at',
            'completed_at',
            'expires_at',
        ]


class WPActionMarkCompleteSerializer(serializers.Serializer):
    api_key = serializers.CharField()
    action_id = serializers.IntegerField()
    success = serializers.BooleanField()
    execution_result = serializers.JSONField(required=False, default=dict)
    error_message = serializers.CharField(required=False, allow_blank=True)
