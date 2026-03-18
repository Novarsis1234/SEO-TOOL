from django.contrib import admin
from .models import PluginConnection, ImplementationHistory, ImplementationTemplate


# ============================================================
# Plugin Connection Admin
# ============================================================'

#just for fun 
    




@admin.register(PluginConnection)
class PluginConnectionAdmin(admin.ModelAdmin):
    """Admin interface for PluginConnection"""

    list_display = (
        'project_id_display',
        'project',
        'api_key',
        'site_url',
        'is_active',
        'first_connected_at',
        'last_accessed_at',
    )

    list_filter = ('is_active', 'first_connected_at')
    search_fields = ('project__id', 'project__name', 'site_url','api_key')
    readonly_fields = ('first_connected_at', 'last_accessed_at')

    fieldsets = (
        ('Project Information', {
            'fields': ('project', 'site_url', 'api_key', 'is_active')
        }),
        ('Connection Timestamps', {
            'fields': ('first_connected_at', 'last_accessed_at'),
            'classes': ('collapse',)
        }),
    )

    @admin.display(description='Project ID')
    def project_id_display(self, obj):
        return obj.project.id


# ============================================================
# Implementation History Admin
# ============================================================

@admin.register(ImplementationHistory)
class ImplementationHistoryAdmin(admin.ModelAdmin):
    """Admin interface for ImplementationHistory"""

    list_display = (
        'project_id_display',
        'endpoint',
        'implementation_status',
        'implemented_at',
        'created_at',
    )

    list_filter = ('endpoint', 'implementation_status', 'created_at')
    search_fields = ('project__id', 'page_id', 'suggestion_text')
    readonly_fields = ('created_at', 'updated_at', 'implemented_at')

    fieldsets = (
        ('Project & Page Information', {
            'fields': ('project', 'page_id', 'endpoint', 'suggestion_index')
        }),
        ('Content', {
            'fields': ('suggestion_text', 'current_text', 'implemented_text'),
            'classes': ('collapse',)
        }),
        ('Implementation Status', {
            'fields': ('implementation_status', 'implemented_at')
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )

    @admin.display(description='Project ID')
    def project_id_display(self, obj):
        return obj.project.id


# ============================================================
# Implementation Template Admin
# ============================================================

@admin.register(ImplementationTemplate)
class ImplementationTemplateAdmin(admin.ModelAdmin):
    """Admin interface for ImplementationTemplate"""

    list_display = (
        'project_id_display',
        'endpoint',
        'success_count',
        'last_used_at',
        'created_at',
    )

    list_filter = ('endpoint', 'created_at')
    search_fields = ('project__id', 'source_text', 'result_text')
    readonly_fields = ('created_at', 'last_used_at')

    fieldsets = (
        ('Project & Endpoint', {
            'fields': ('project', 'endpoint', 'success_count')
        }),
        ('Template Content', {
            'fields': ('source_text', 'result_text'),
            'classes': ('collapse',)
        }),
        ('Timestamps', {
            'fields': ('created_at', 'last_used_at'),
            'classes': ('collapse',)
        }),
    )

    @admin.display(description='Project ID')
    def project_id_display(self, obj):
        return obj.project.id
