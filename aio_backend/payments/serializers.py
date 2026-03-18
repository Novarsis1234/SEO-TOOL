from rest_framework import serializers
import re
from .models import UserPlan, BillingHistory, Project, UserChatHistory ,ReportSettings




# ======================================================
# USER PLAN SERIALIZER (UNCHANGED EXCEPT FIELD FIX)
# ======================================================
class UserPlanSerializer(serializers.ModelSerializer):
    days_left = serializers.SerializerMethodField()

    class Meta:
        model = UserPlan
        fields = [
            'id',
            'plan_name',
            'amount',
            'billing_cycle',
            'purchase_date',
            'expiry_date',

            # model has credits_allowed, so we expose that
            'credits_allowed',
            'remaining_credits',

            'active',
            'auto_renew',
            'days_left',
        ]

    def get_days_left(self, obj):
        if obj.expiry_date:
            return (obj.expiry_date - obj.purchase_date).days
        return None



# ======================================================
# BILLING HISTORY SERIALIZER  (UNCHANGED)
# ======================================================
class BillingHistorySerializer(serializers.ModelSerializer):
    class Meta:
        model = BillingHistory
        fields = [
            'id',
            'payment_id',
            'invoice_id',
            'service',
            'paid_at',
            'amount',
            'invoice_file'
        ]



# ======================================================
# CREATE PROJECT SERIALIZER (UPDATED)
# ======================================================
class CreateProjectSerializer(serializers.Serializer):
    projectName = serializers.CharField()
    # Accept flexible URL input (users may omit scheme). Normalize in `validate_url`.
    url = serializers.CharField()
    keyword = serializers.CharField(required=False, allow_blank=True, allow_null=True)

    # Optional organization ID to associate project with an org
    org_id = serializers.IntegerField(required=False, allow_null=True)

    def validate_url(self, value):
        v = (value or "").strip()
        if not v:
            raise serializers.ValidationError("URL is required")

        # Normalize scheme in a case-insensitive way and remove duplicated schemes
        m = re.match(r'(?i)^(https?)://', v)
        if m:
            scheme = m.group(1).lower()
            # strip all leading scheme occurrences (handles weird inputs like https://Https://...)
            rest = re.sub(r'(?i)^(?:https?://)+', '', v)
            v = f"{scheme}://{rest}"
        else:
            # no scheme provided — default to https
            v = f"https://{v}"

        # Basic sanity check
        if " " in v:
            raise serializers.ValidationError("Invalid URL")

        return v



# ======================================================
# PROJECT SERIALIZER (UPDATED — BUT NO REMOVALS)
# ======================================================
class ProjectSerializer(serializers.ModelSerializer):
    class Meta:
        model = Project
        fields = "__all__"



# ======================================================
# CHAT SERIALIZER (UNCHANGED)
# ======================================================
class ChatMessageSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserChatHistory
        fields = "__all__"



class ReportSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReportSettings
        fields = [
            "report_frequency",
            "report_format",
            "auto_mail_reports",
        ]
from rest_framework import serializers
from .models import UserDevice,LoginHistory
# from payments.models_login_history import LoginHistory
from django.utils.timezone import localtime

class UserDeviceSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserDevice
        fields = "__all__"

from rest_framework import serializers
from django.utils.timezone import localtime

from payments.models import LoginHistory


class LoginHistorySerializer(serializers.ModelSerializer):
    formatted_time = serializers.SerializerMethodField()

    class Meta:
        model = LoginHistory
        fields = [
            "id",              # ⭐ REQUIRED (CRITICAL)
            "device_name",
            "ip_address",
            "status",
            "formatted_time",
        ]

    def get_formatted_time(self, obj):
        return localtime(obj.timestamp).strftime("%d-%m-%Y | %I:%M %p")
    
# change password

from rest_framework import serializers


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField()


class PasswordResetVerifySerializer(serializers.Serializer):
    email = serializers.EmailField()
    otp = serializers.CharField(max_length=6)


class PasswordResetConfirmSerializer(serializers.Serializer):
    email = serializers.EmailField()
    new_password = serializers.CharField(min_length=8)


class ChangePasswordSerializer(serializers.Serializer):
    """Serializer for changing password while logged in"""
    current_password = serializers.CharField(required=True)
    new_password = serializers.CharField(required=True, min_length=8)
    confirm_password = serializers.CharField(required=True)
    def validate(self, data):
        if data['new_password'] != data['confirm_password']:
            raise serializers.ValidationError("New passwords do not match")
        return data
