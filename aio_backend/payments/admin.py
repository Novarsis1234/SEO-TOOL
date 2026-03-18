from django.contrib import admin
from django.utils import timezone
from . models import (
    UserPlan, BillingHistory, Project, UserChatHistory,
    DeviceToken, InAppNotification, ReportSettings, GeneratedReport,
    UserDevice, LoginHistory, UserTwoFactor,SEOTrial,GooglePlaySubscription, AccountDeletionRequest
)
admin.site.register(SEOTrial)
admin.site.register(AccountDeletionRequest)
# =====================================================================
# 2FA ADMIN CONFIGURATION
# =====================================================================
@admin.register(UserTwoFactor)
class UserTwoFactorAdmin(admin.ModelAdmin):
    """
    Admin interface for managing user 2FA settings.
    Allows admins to view, enable/disable, and monitor 2FA across users.
    """
    
    list_display = [
        'user',
        'two_factor_enabled_status',
        'is_verified_status',
        'last_verified',
        'created_at',
        'updated_at',
    ]
    
    list_filter = [
        'two_factor_enabled',
        'is_verified',
        'created_at',
        'updated_at',
    ]
    
    search_fields = [
        'user__email',
        'user__username',
        'user__first_name',
        'user__last_name',
    ]
    
    readonly_fields = [
        'user',
        'two_factor_code',
        'two_factor_expiry',
        'last_verified',
        'created_at',
        'updated_at',
    ]
    
    fieldsets = (
        ('User Information', {
            'fields': ('user',)
        }),
        ('2FA Configuration', {
            'fields': ('two_factor_enabled',)
        }),
        ('Current OTP', {
            'fields': ('two_factor_code', 'two_factor_expiry'),
            'description': 'Read-only. These are auto-generated when OTP is sent.'
        }),
        ('Verification Status', {
            'fields': ('is_verified', 'last_verified'),
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )
    
    def two_factor_enabled_status(self, obj):
        """Display 2FA status with color coding."""
        if obj.two_factor_enabled:
            return "✅ Enabled"
        return "❌ Disabled"
    two_factor_enabled_status.short_description = "2FA Status"
    
    def is_verified_status(self, obj):
        """Display verification status with color coding."""
        if obj.is_verified:
            return "✅ Verified"
        return "⏳ Pending"
    is_verified_status.short_description = "Verification Status"
    
    def has_delete_permission(self, request, obj=None):
        """Prevent deletion of 2FA records."""
        return False


# =====================================================================
# REGISTER OTHER MODELS
# =====================================================================
admin.site.register(UserPlan)
admin.site.register(BillingHistory)
admin.site.register(Project)
admin.site.register(UserChatHistory)
admin.site.register(DeviceToken)
admin.site.register(InAppNotification)
admin.site.register(ReportSettings)
admin.site.register(GeneratedReport)
admin.site.register(UserDevice)
admin.site.register(LoginHistory)
admin.site.register(GooglePlaySubscription)







# Register your models here.
