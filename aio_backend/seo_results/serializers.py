from rest_framework import serializers
from bson import ObjectId
from .models import WebsitePage, SEOAnalysisResult, SEOStoredResponse


# ======================================================
# CUSTOM OBJECT ID FIELD (CRITICAL)
# ======================================================
class ObjectIdField(serializers.Field):
    """
    Safely converts MongoDB ObjectId <-> string
    """

    def to_representation(self, value):
        if value is None:
            return None
        return str(value)

    def to_internal_value(self, data):
        if data in (None, "", "null"):
            return None
        try:
            return ObjectId(data)
        except Exception:
            raise serializers.ValidationError("Invalid ObjectId")


# ======================================================
# HELPER TO CLEAN NESTED OBJECT IDs (DICT / LIST)
# ======================================================
def clean_object_ids(obj):
    if isinstance(obj, dict):
        return {k: clean_object_ids(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [clean_object_ids(i) for i in obj]
    if isinstance(obj, ObjectId):
        return str(obj)
    return obj


# ======================================================
# WEBSITE PAGE SERIALIZER
# ======================================================
class WebsitePageSerializer(serializers.ModelSerializer):
    id = ObjectIdField(read_only=True)
    project = ObjectIdField()
    seo_analysis_result = ObjectIdField(allow_null=True)

    class Meta:
        model = WebsitePage
        fields = [
            'id',
            'project',
            'url',
            'title',
            'meta_description',
            'selected_for_analysis',
            'domain_level_results',
            'domain_level_status',
            'page_level_results',
            'page_level_status',
            'seo_analysis_result',
            'seo_analysis_status',
            'created_at',
            'updated_at'
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data['domain_level_results'] = clean_object_ids(
            data.get('domain_level_results')
        )
        data['page_level_results'] = clean_object_ids(
            data.get('page_level_results')
        )
        return data


# ======================================================
# SEO ANALYSIS RESULT SERIALIZER
# ======================================================
class SEOAnalysisResultSerializer(serializers.ModelSerializer):
    id = ObjectIdField(read_only=True)
    page = ObjectIdField()

    class Meta:
        model = SEOAnalysisResult
        fields = [
            'id',
            'page',
            'overall_score',
            'technical_score',
            'onpage_score',
            'detailed_results',
            'is_analyzed',
            'created_at',
            'updated_at'
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data['detailed_results'] = clean_object_ids(
            data.get('detailed_results')
        )
        return data


# ======================================================
# SEO STORED RESPONSE SERIALIZER
# ======================================================
class SEOStoredResponseSerializer(serializers.ModelSerializer):
    id = ObjectIdField(read_only=True)
    project = ObjectIdField()

    class Meta:
        model = SEOStoredResponse
        fields = [
            'id',
            'project',
            'seo_results',
            'updated_at'
        ]
        read_only_fields = ['id', 'updated_at']

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data['seo_results'] = clean_object_ids(
            data.get('seo_results')
        )
        return data
