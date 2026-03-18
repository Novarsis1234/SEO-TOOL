import os
import uuid
import requests
import razorpay
import traceback
import logging
import time
import threading
from io import BytesIO
from datetime import timedelta, datetime, timezone as dt_timezone
from django.utils import timezone
from django.conf import settings
from django.core.files.base import ContentFile
from django.http import FileResponse
from django.db import transaction, IntegrityError
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.colors import HexColor
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlencode
from django.contrib.auth import get_user_model
from requests.exceptions import Timeout, ConnectionError, RequestException
from payments.permissions import TwoFAVerifiedPermission
from rest_framework.decorators import api_view, permission_classes, authentication_classes
from rest_framework.permissions import IsAuthenticated,AllowAny
from rest_framework.response import Response
from rest_framework import status
from rest_framework.views import APIView
# Firebase
from firebase_admin import auth, messaging

# Local
from .models import (
    UserPlan,
    BillingHistory,
    Project,
    # UserChatHistory,
    DeviceToken,
    InAppNotification,
    ReportSettings,
    GeneratedReport
)
from seo_results.models import WebsitePage
from .mongodb_models import DomainLevelSEOResult, PageLevelSEOResult
from .models import GooglePlaySubscription
from .google_play_service import GooglePlayService
import json
import base64

from .serializers import CreateProjectSerializer, ProjectSerializer,ReportSettingsSerializer

# If you have custom firebase auth middleware:
from aio_backend.middleware.firebase_auth import FirebaseAuthentication, firebase_auth_required

from dateutil.relativedelta import relativedelta
from .utils import generate_pdf_report, generate_excel_report, fetch_serp_rank
from payments.utils import send_in_app_and_fcm   # <-- ADD THIS
from payments.utils import send_report_via_email, get_location_name
from django.http import FileResponse, Http404, HttpResponse
from django.utils.encoding import smart_str

# ===============================
# CONSTANTS
# ===============================
SEO_REVIEW_API_KEY = os.getenv("SEO_REVIEW_API_KEY")
BASE_V1 = "https://api.seoreviewtools.com"
BASE_V2 = "https://api.seoreviewtools.com/v2"

# Updated timeout values (increased from 60 to 120 seconds)
TIMEOUT = 120
TIMEOUT_DOMAIN = 150  # Domain-level endpoints may take longer
TIMEOUT_PAGE = 120    # Page-level endpoints
MAX_WORKERS = 12

# Retry configuration
MAX_RETRIES = 3
RETRY_BACKOFF_FACTOR = 2  # exponential backoff: 1s, 2s, 4s
RETRY_DELAYS = [1, 3, 8]  # Explicit retry delays in seconds

# Logger for this module
logger = logging.getLogger(__name__)

# Global state for API key status
API_KEY_STATE = {"is_expired": False}

def _get_mock_fallback(endpoint_name, url):
    """Helper to retrieve mock data from stored responses."""
    try:
        from seo_results.mock_seo_responses import get_mock_domain_data, get_mock_page_data
        
        # Clean endpoint name (remove URL suffix if present)
        base_endpoint = endpoint_name.split(" (")[0].strip()
        
        if "novarsistech.in" not in str(url):
            return None
            
        # Try as domain level first
        data = get_mock_domain_data(base_endpoint)
        if data:
            return data
            
        # Try as page level
        data = get_mock_page_data(url, base_endpoint)
        return data
    except Exception as e:
        logger.error(f"Error getting mock fallback: {e}")
        return None


# New granular costs
COST_DOMAIN_LEVEL = 24   # domain-level endpoints cost (one-time per run) - includes 6 endpoints + robots.txt
COST_PAGE_LEVEL = 20     # per-page cost for page-level endpoints
COST_KEYWORD_CHECK = 5   # cost to check keyword ranking

# ===============================
# UTILITIES
# ===============================
User = get_user_model()
from bson import ObjectId

def oid_str(val):
    return str(val) if isinstance(val, ObjectId) else val

def clean_object_ids(obj):
    if isinstance(obj, dict):
        return {k: clean_object_ids(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [clean_object_ids(i) for i in obj]
    if isinstance(obj, ObjectId):
        return str(obj)
    return obj


def can_edit_project(user, project):
    """
    Check if user can edit a project.
    - Only project creator can edit
    """
    # Users can only edit their own projects
    return project.user == user


def can_delete_project(user, project):
    """
    Check if user can delete a project.
    - Only project creator can delete
    """
    # Users can only delete their own projects
    return project.user == user


def fetch_seo_api_with_retry(api_url, params, timeout=TIMEOUT, endpoint_name="unknown"):
    """
    Fetch SEO API with automatic retry logic and improved error handling.
    """
    last_exception = None
    
    url_to_check = params.get('url', '') or params.get('domain', '')
    is_mock_target = "novarsistech.in" in str(url_to_check)
    
    # Check if we should use mock data immediately
    if (API_KEY_STATE["is_expired"] or not SEO_REVIEW_API_KEY) and is_mock_target:
        logger.info(f"⚡ [MOCK] Providing fallback SEO data for {endpoint_name} (API key expired/missing)")
        mock_data = _get_mock_fallback(endpoint_name, url_to_check)
        if mock_data:
            return mock_data, None

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            logger.info(f"[Attempt {attempt}/{MAX_RETRIES}] Fetching {endpoint_name} from {api_url}")
            
            response = requests.get(
                api_url,
                params=params,
                timeout=timeout,
                headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
            )
            response.raise_for_status()
            
            data = response.json()
            
            # Check for API key errors in response
            if isinstance(data, dict) and data.get("status") == "error":
                err_msg = str(data.get("error message", "") or data.get("error_message", "")).lower()
                if any(x in err_msg for x in ["api key", "expired", "invalid", "limit", "credits", "quota"]):
                    logger.warning(f"⚠️ SEO API Key issue detected: {err_msg}")
                    API_KEY_STATE["is_expired"] = True
                    if is_mock_target:
                        mock_data = _get_mock_fallback(endpoint_name, url_to_check)
                        if mock_data:
                            logger.info(f"⚡ [MOCK] Fallback triggered after API error for {endpoint_name}")
                            return mock_data, None

            logger.info(f"Successfully fetched {endpoint_name} (attempt {attempt})")
            return data, None
            
        except Timeout as e:
            last_exception = e
            logger.warning(f"Timeout fetching {endpoint_name} (attempt {attempt}/{MAX_RETRIES}): {str(e)}")
            if attempt < MAX_RETRIES:
                wait_time = RETRY_DELAYS[attempt - 1]
                logger.info(f"Retrying {endpoint_name} in {wait_time} seconds...")
                time.sleep(wait_time)

        except requests.exceptions.HTTPError as e:
            last_exception = e
            # Handle API key expiration/invalidity (401/403)
            if e.response is not None and e.response.status_code in [401, 403]:
                logger.warning(f"⚠️ SEO API Key unauthorized/expired (Status {e.response.status_code})")
                API_KEY_STATE["is_expired"] = True
                
                if is_mock_target:
                    mock_data = _get_mock_fallback(endpoint_name, url_to_check)
                    if mock_data:
                        logger.info(f"⚡ [MOCK] Fallback triggered after {e.response.status_code} error for {endpoint_name}")
                        return mock_data, None

            logger.warning(f"HTTP error fetching {endpoint_name} (attempt {attempt}/{MAX_RETRIES}): {str(e)}")
            if attempt < MAX_RETRIES:
                wait_time = RETRY_DELAYS[attempt - 1]
                logger.info(f"Retrying {endpoint_name} in {wait_time} seconds...")
                time.sleep(wait_time)

        except (ConnectionError, RequestException) as e:
            last_exception = e
            logger.warning(f"Connection error fetching {endpoint_name} (attempt {attempt}/{MAX_RETRIES}): {str(e)}")
            if attempt < MAX_RETRIES:
                wait_time = RETRY_DELAYS[attempt - 1]
                logger.info(f"Retrying {endpoint_name} in {wait_time} seconds...")
                time.sleep(wait_time)
        
        except Exception as e:
            last_exception = e
            logger.error(f"Unexpected error fetching {endpoint_name} (attempt {attempt}/{MAX_RETRIES}): {str(e)}")
            if attempt < MAX_RETRIES:
                wait_time = RETRY_DELAYS[attempt - 1]
                logger.info(f"Retrying {endpoint_name} in {wait_time} seconds...")
                time.sleep(wait_time)
    
    # All retries exhausted
    error_msg = f"Failed to fetch {endpoint_name} after {MAX_RETRIES} attempts: {str(last_exception)}"
    logger.error(error_msg)
    return None, {
        "endpoint": endpoint_name,
        "error": error_msg,
        "last_exception": str(last_exception)
    }


# ===============================
# CONSTANTS
# ===============================

class GetReportSettings(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        obj, _ = ReportSettings.objects.get_or_create(user=request.user)

        return Response({
            "report_format": obj.report_format,
            "report_frequency": obj.report_frequency,
            "auto_mail_reports": obj.auto_mail_reports,
            "last_sent": obj.last_sent,
            "next_report_date": obj.next_report_date,
            "is_scheduled": obj.is_scheduled,
        })


# =====================================================
# UPDATE REPORT SETTINGS
# =====================================================
class UpdateReportSettings(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        obj, _ = ReportSettings.objects.get_or_create(user=request.user)

        fmt = request.data.get("report_format")
        freq = request.data.get("report_frequency")
        mail = request.data.get("auto_mail_reports")

        if fmt:
            if fmt not in ['PDF', 'Excel']:
                return Response({
                    "error": "Invalid format. Must be PDF or Excel"
                }, status=400)
            obj.report_format = fmt

        if freq:
            if freq not in ['Daily', 'Weekly', 'Monthly']:
                return Response({
                    "error": "Invalid frequency. Must be Daily, Weekly, or Monthly"
                }, status=400)
            obj.report_frequency = freq

        if mail is not None:
            obj.auto_mail_reports = bool(mail)
            
            # If enabling auto-mail, compute next send datetime
            if mail:
                obj.is_scheduled = True
                obj.next_report_date = obj.compute_next_send_datetime()
            else:
                obj.is_scheduled = False

        obj.save()

        return Response({
            "message": "Settings updated successfully",
            "data": {
                "report_format": obj.report_format,
                "report_frequency": obj.report_frequency,
                "auto_mail_reports": obj.auto_mail_reports,
                "next_report_date": obj.next_report_date,
                "is_scheduled": obj.is_scheduled,
            }
        })


# =====================================================
# GENERATE REPORT (Heavy Task)
# =====================================================
class GenerateReportNow(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        print("=======================================")
        print("Generating report for:", user.email)

        try:
            settings_obj, _ = ReportSettings.objects.get_or_create(user=user)
            fmt = settings_obj.report_format.upper()

            print("Format Selected:", fmt)

            # ---- Generate PDF or Excel ----
            if fmt == "PDF":
                file_path = generate_pdf_report(user)
            else:
                file_path = generate_excel_report(user)

            # Store file path
            GeneratedReport.objects.update_or_create(
                user=user,
                defaults={
                    "file_path": file_path,
                    "format": fmt,
                }
            )

            print("Report generated at:", file_path)
            print("=======================================")

            return Response({"message": "Report generated successfully"})

        except Exception as e:
            error_message = f"Report generation failed: {str(e)}"
            print("Ã¢ÂÅ’ REPORT GENERATION ERROR:", error_message)
            print(traceback.format_exc())

            return Response({"error": error_message}, status=500)


# =====================================================
# CRON HTTP ENDPOINT (for external cron services)
# =====================================================
class CronSendReports(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        """
        Protected HTTP endpoint to trigger scheduled report sends.
        External cron services (GitHub Actions, cron-job.org, etc.) can POST to this
        endpoint with header `X-CRON-SECRET` or `secret` in body/query to authenticate.
        """
        # Authenticate using secret
        header_secret = request.headers.get("X-CRON-SECRET") or request.META.get('HTTP_X_CRON_SECRET')
        body_secret = request.data.get("secret") if hasattr(request, 'data') else None
        query_secret = request.GET.get("secret")

        provided = header_secret or body_secret or query_secret
        expected = getattr(settings, "CRON_SECRET", None)

        if not expected or provided != expected:
            return Response({"error": "Forbidden"}, status=403)

        now = timezone.now()
        weekday = now.weekday()  # Monday=0
        day = now.day

        report_settings_qs = ReportSettings.objects.filter(auto_mail_reports=True).select_related('user')
        results = []

        for rs in report_settings_qs:
            try:
                freq = (rs.report_frequency or "").strip()
                should_send = False

                if freq == "Daily":
                    should_send = True
                elif freq == "Weekly":
                    if weekday == 0:
                        should_send = True
                elif freq == "Monthly":
                    if day == 1:
                        should_send = True

                if should_send:
                    ok = send_report_via_email(rs.user)
                    results.append({"email": rs.user.email, "sent": bool(ok)})

            except Exception as e:
                results.append({"email": rs.user.email, "sent": False, "error": str(e)})

        return Response({"timestamp": now.isoformat(), "results": results}, status=200)


# =====================================================
# DOWNLOAD REPORT
# =====================================================
class DownloadReportView(APIView):
    authentication_classes = [FirebaseAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user
        print("=======================================")
        print("DOWNLOAD REQUEST FROM:", user.email)

        try:
            report = GeneratedReport.objects.get(user=user)
        except GeneratedReport.DoesNotExist:
            print("No generated report found!")
            return Response({"error": "Report not generated yet"}, status=400)

        file_path = report.file_path

        if not os.path.exists(file_path):
            print("File missing:", file_path)
            raise Http404("Report file not found")

        filename = os.path.basename(file_path)
        print("Ã°Å¸â€œâ€ž Sending file:", filename)
        print("=======================================")

        return FileResponse(
            open(file_path, "rb"),
            as_attachment=True,
            filename=filename
        )


# =====================================================
# GENERATE ENHANCED REPORT (with all projects)
# =====================================================
class GenerateReportEnhanced(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        print("=======================================")
        print("📊 Generating enhanced report for:", user.email)

        try:
            settings_obj, _ = ReportSettings.objects.get_or_create(user=user)
            fmt = settings_obj.report_format.upper()

            print("Format Selected:", fmt)

            # ---- Generate PDF with all domain + page scores from MongoDB ----
            if fmt == "PDF":
                from .pdf_generator_enhanced import EnhancedPDFGenerator
                file_path = EnhancedPDFGenerator.generate(user)
            else:
                # Excel reports still use legacy method
                from .utils import generate_excel_report_enhanced
                file_path = generate_excel_report_enhanced(user)

            # Store file path
            GeneratedReport.objects.update_or_create(
                user=user,
                defaults={
                    "file_path": file_path,
                    "format": fmt,
                }
            )

            print("Enhanced report generated at:", file_path)
            print("=======================================")

            return Response({"message": "Enhanced report generated successfully"})

        except Exception as e:
            error_message = f"Enhanced report generation failed: {str(e)}"
            print("❌ REPORT GENERATION ERROR:", error_message)
            print(traceback.format_exc())

            return Response({"error": error_message}, status=500)


# =====================================================
# DOWNLOAD ENHANCED REPORT (with all projects)
# =====================================================
class DownloadReportEnhanced(APIView):
    authentication_classes = [FirebaseAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user
        print("=======================================")
        print("📥 DOWNLOAD ENHANCED REQUEST FROM:", user.email)

        try:
            report = GeneratedReport.objects.get(user=user)
        except GeneratedReport.DoesNotExist:
            print("❌ No generated report found!")
            return Response({"error": "Report not generated yet"}, status=400)

        file_path = report.file_path

        if not os.path.exists(file_path):
            print("❌ File missing:", file_path)
            raise Http404("Report file not found")

        filename = os.path.basename(file_path)
        print("📄 Sending file:", filename)
        print("=======================================")

        return FileResponse(
            open(file_path, "rb"),
            as_attachment=True,
            filename=filename
        )


# =====================================================
# REPORT SETTINGS ENDPOINTS
# =====================================================
class ReportSettingsView(APIView):
    authentication_classes = [FirebaseAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request):
        """Get current report settings"""
        user = request.user
        
        try:
            settings_obj, created = ReportSettings.objects.get_or_create(user=user)
            
            return Response({
                "status": "success",
                "data": {
                    "report_frequency": settings_obj.report_frequency,
                    "report_format": settings_obj.report_format,
                    "auto_mail_reports": settings_obj.auto_mail_reports,
                    "last_sent": settings_obj.last_sent,
                    "next_report_date": settings_obj.next_report_date,
                }
            })
        except Exception as e:
            return Response({"error": str(e)}, status=500)

    def post(self, request):
        """Update report settings"""
        user = request.user
        
        try:
            settings_obj, _ = ReportSettings.objects.get_or_create(user=user)
            
            # Get data from request
            frequency = request.data.get('report_frequency')
            report_format = request.data.get('report_format')
            auto_mail = request.data.get('auto_mail_reports')
            
            # Validate frequency
            if frequency:
                if frequency not in ['Daily', 'Weekly', 'Monthly']:
                    return Response({
                        "error": "Invalid frequency. Must be Daily, Weekly, or Monthly"
                    }, status=400)
                settings_obj.report_frequency = frequency
            
            # Validate format
            if report_format:
                if report_format not in ['PDF', 'Excel']:
                    return Response({
                        "error": "Invalid format. Must be PDF or Excel"
                    }, status=400)
                settings_obj.report_format = report_format
            
            # Set auto-mail
            if auto_mail is not None:
                settings_obj.auto_mail_reports = bool(auto_mail)
                
                # If enabling auto-mail, compute next send date
                if auto_mail:
                    settings_obj.is_scheduled = True
                    settings_obj.next_report_date = settings_obj.compute_next_send_datetime()
                else:
                    settings_obj.is_scheduled = False
            
            settings_obj.save()
            
            return Response({
                "status": "success",
                "message": "Report settings updated successfully",
                "data": {
                    "report_frequency": settings_obj.report_frequency,
                    "report_format": settings_obj.report_format,
                    "auto_mail_reports": settings_obj.auto_mail_reports,
                    "next_report_date": settings_obj.next_report_date,
                }
            })
            
        except Exception as e:
            return Response({"error": str(e)}, status=500)

    def put(self, request):
        """Alias for POST"""
        return self.post(request)


class SendTestReportView(APIView):
    """
    Send a test report immediately to verify settings
    """
    authentication_classes = [FirebaseAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        """Send test report"""
        user = request.user
        
        try:
            from payments.utils import send_report_via_email
            
            # Send report immediately
            success = send_report_via_email(user)
            
            if success:
                return Response({
                    "status": "success",
                    "message": f"Test report sent to {user.email}"
                })
            else:
                return Response({
                    "status": "error",
                    "message": "Failed to send test report"
                }, status=500)
                
        except Exception as e:
            return Response({
                "status": "error",
                "message": str(e)
            }, status=500)


def get_timedelta(value, unit):
    """Convert interval to correct timedelta / relativedelta."""
    if not value or not unit:
        return None
    try:
        value = int(value)
    except Exception:
        return None

    if unit == "minutes":
        return timedelta(minutes=value)
    if unit == "hours":
        return timedelta(hours=value)
    if unit == "days":
        return timedelta(days=value)
    if unit == "weeks":
        return timedelta(weeks=value)
    if unit == "months":
        return relativedelta(months=value)
    if unit == "years":
        return relativedelta(years=value)
    return None


def safe_deduct_credits(user, cost):
    try:
        plan = UserPlan.objects.filter(user=user, active=True).latest("purchase_date")
    except UserPlan.DoesNotExist:
        return False, None, "NO_PLAN"

    # ✅ Check for credit unlock first (Move pending to allowed if 24h passed)
    plan.check_and_unlock_credits()

    if timezone.now() > plan.expiry_date:
        plan.active = False
        plan.save()
        return False, None, "PLAN_EXPIRED"

    remaining = plan.remaining_credits
    if remaining < cost:
        return False, remaining, "NO_CREDITS"

    plan.credits_used += cost
    remaining_after = plan.remaining_credits
    if remaining_after <= 0 and plan.pending_credits_24h == 0 and plan.pending_credits_48h == 0:
        plan.active = False
    plan.save()
    return True, remaining_after, None


def _get_project_for_user(request_user, project_id):
  
    user_id = getattr(request_user, 'id', None)
    user_email = getattr(request_user, 'email', None)
    user_is_auth = getattr(request_user, 'is_authenticated', False)
    
    logger.info(f"_get_project_for_user: checking access for user_id={user_id} user_email={user_email} is_auth={user_is_auth} project_id={project_id}")
    
    try:
        project = Project.objects.get(id=project_id)
    except Project.DoesNotExist:
        logger.info(f"project not found: id={project_id} user={user_email or user_id}")
        return None, Response({"error": "Project not found"}, status=404)

    logger.debug(f"project found: id={project_id} creator_id={project.user_id}")

    # Superusers get access
    is_superuser = getattr(request_user, 'is_superuser', False)
    logger.debug(f"is_superuser check: {is_superuser}")
    if is_superuser:
        logger.info(f"access granted: user {user_id} is superuser for project {project_id}")
        return project, None

    # Creator gets access (only access rule now)
    is_creator = project.user_id == user_id
    logger.debug(f"is_creator check: project.user_id={project.user_id} vs user_id={user_id} → {is_creator}")
    if is_creator:
        logger.info(f"access granted: user {user_id} is creator of project {project_id}")
        return project, None

    # No organization functionality - only creator has access
    logger.debug(f"no organization access for project {project_id} - only creator allowed")
    
    logger.warning(
        f"project access DENIED: project_id={project_id} project_creator={project.user_id} "
        f"user_id={user_id} user_email={user_email} is_auth={user_is_auth}"
    )
    reason = {
        "error": "Forbidden",
        "project_id": project_id,
        "project_creator_id": project.user_id,
        "requesting_user_id": user_id,
        "requesting_user_email": user_email,
        "requesting_user_is_authenticated": user_is_auth
    }
    return None, Response(reason, status=403)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def list_notifications(request):
    user = request.user

    notifications = InAppNotification.objects.filter(
        user=user
    ).order_by('-created_at')

    data = [
        {
            "id": n.id,
            "title": n.title,
            "body": n.body,
            "created_at": n.created_at.isoformat(),
            "is_read": n.is_read,
        }
        for n in notifications
    ]

    return Response(data, 200)


# ===============================
# RAZORPAY / BILLING
# ===============================

def get_exchange_rate_usd_to_inr():
    """
    ✅ Get LIVE current USD to INR exchange rate from API
    Falls back to 83 if API fails
    Uses exchangerate-api.com for real-time rates
    """
    try:
        response = requests.get(
            'https://api.exchangerate-api.com/v4/latest/USD',
            timeout=5
        )
        if response.status_code == 200:  # ✅ Fixed: status_code not statusCode
            data = response.json()
            rate = data.get('rates', {}).get('INR', 83.0)
            logger.info(f"✅ Live exchange rate fetched: 1 USD = ₹{rate}")
            return float(rate)
    except Exception as e:
        logger.warning(f"⚠️ Error fetching live exchange rate: {e}")
    logger.info(f"⚠️ Using fallback exchange rate: 1 USD = ₹83.0")
    return 83.0  # Fallback rate


# ✅ Internal helper for trial payment verification
def _verify_seo_trial_payment_internal(request, payment_id, order_id, signature, amount_usd, exchange_rate_used, project_id=None, page_url=None):
    """
    Internal helper to verify SEO trial payment
    Called from verify_payment when plan_name contains "trial"
    
    Stores all trial data on SEOTrial model including:
    - trial_page_url: The URL of the page being analyzed
    - payment_id: Razorpay payment ID
    - exchange_rate: USD to INR conversion rate used
    - completed_at: Timestamp when payment was verified
    """
    from .models import SEOTrial, Project
    
    try:
        # Verify payment signature
        client = razorpay.Client(
            auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET)
        )
        
        client.utility.verify_payment_signature({
            'razorpay_order_id': order_id,
            'razorpay_payment_id': payment_id,
            'razorpay_signature': signature
        })
        
        logger.info(f"✅ Trial payment signature verified: payment_id={payment_id}, order_id={order_id}")
        
        # Find and update trial record
        trial_record = SEOTrial.objects.filter(
            user=request.user,
            payment_id=order_id
        ).first()
        
        if trial_record:
            # ✅ Store all trial data
            # Mark payment as completed but NOT trial_used yet
            # trial_used will be set to True after analysis completes
            trial_record.trial_page_url = page_url  # Store the page URL being analyzed
            trial_record.payment_status = "completed"
            trial_record.completed_at = timezone.now()
            trial_record.amount = amount_usd  # Store USD amount
            # DO NOT set trial_used = True here - let user run analysis once
            trial_record.save()
            
            logger.info(
                f"✅ Trial payment verified and data stored: "
                f"trial_id={trial_record.id}, "
                f"trial_used=False (will be set after analysis), "
                f"page_url={page_url}, "
                f"amount_usd={amount_usd}, "
                f"exchange_rate={exchange_rate_used}"
            )
        else:
            logger.warning(f"⚠️ Trial record not found for order_id={order_id}, user={request.user.id}")
        
        # Create billing history for audit
        invoice_id = f"TRIAL_{order_id}"
        amount_inr = round(amount_usd * exchange_rate_used, 2)
        
        # ✅ Generate invoice PDF for trial
        invoice_buffer = _generate_invoice_pdf(
            user=request.user,
            invoice_id=invoice_id,
            plan_name="SEO Trial - $0.99",
            amount_inr=amount_inr,
            razorpay_payment_id=payment_id,
            new_plan_credits=0,
            carried_credits=0,
            final_credits_allowed=0,
            billing_cycle="one-time"
        )

        billing = BillingHistory.objects.create(
            user=request.user,
            payment_id=payment_id,
            invoice_id=invoice_id,
            service="SEO Trial - $0.99",
            amount_usd=amount_usd,
            amount_inr=amount_inr,
            credits=0,
            billing_cycle="one-time",
            exchange_rate=exchange_rate_used
        )
        
        # Save physical PDF file
        billing.invoice_file.save(
            f"{invoice_id}.pdf",
            ContentFile(invoice_buffer.getvalue())
        )
        invoice_buffer.close()
        
        logger.info(f"✅ Trial payment billing history created for user={request.user.id}")
        
        return Response({
            "status": "success",
            "message": "Trial payment verified successfully",
            "can_proceed_with_seo": True,
            "success": True,
            "trial_id": trial_record.id if trial_record else None,
        }, status=200)
        
    except Exception as e:
        logger.error(f"❌ Trial payment verification failed: {e}")
        return Response({
            "error": "Payment verification failed",
            "message": str(e)
        }, status=400)


@api_view(["POST"])
@permission_classes([AllowAny])   # PUBLIC ENDPOINT
def create_order(request):
    """
    Create Razorpay order with USD to INR conversion
    
    Request:
    {
        "amount": 75.00,  // USD amount
        "currency": "USD"
    }
    """

    amount_usd = request.data.get("amount")
    if not amount_usd:
        return Response({"error": "amount required"}, status=400)

    try:
        amount_usd = float(amount_usd)
    except (ValueError, TypeError):
        return Response({"error": "Invalid amount format"}, status=400)

    # ✅ Get current exchange rate
    exchange_rate = get_exchange_rate_usd_to_inr()
    amount_inr = round(amount_usd * exchange_rate, 2)

    client = razorpay.Client(
        auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET)
    )

    order = client.order.create({
        "amount": int(amount_inr * 100),  # Amount in paisa (paise)
        "currency": "INR",
        "payment_capture": 1,
    })

    return Response({
        "order_id": order["id"],
        "amount_usd": amount_usd,
        "amount_inr": amount_inr,
        "exchange_rate": exchange_rate,
        "razorpay_amount": order["amount"],
        "currency": order["currency"],
        "key": settings.RAZORPAY_KEY_ID,
    }, status=200)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
@transaction.atomic
def verify_payment(request):
    try:
        razorpay_payment_id = request.data.get("razorpay_payment_id")
        razorpay_order_id = request.data.get("razorpay_order_id")
        razorpay_signature = request.data.get("razorpay_signature")
        plan_name = request.data.get("plan_name")
        amount_usd = float(request.data.get("amount", 0))  # USD amount from frontend
        exchange_rate_used = float(request.data.get("exchange_rate", 83.0))  # Exchange rate used

        # ✅ NEW: Get trial-specific data if this is a trial payment
        trial_page_url = request.data.get("trial_page_url")  # Page URL for trial
        project_id = request.data.get("project_id")  # Project ID for trial

        # ✅ Route trial payments to trial verification endpoint
        if plan_name and "trial" in plan_name.lower():
            return _verify_seo_trial_payment_internal(
                request, razorpay_payment_id, razorpay_order_id, 
                razorpay_signature, amount_usd, exchange_rate_used,
                project_id=project_id,
                page_url=trial_page_url
            )

        if not razorpay_payment_id:
            return Response({"error": "Missing payment ID"}, status=400)

        # ✅ Calculate INR amount
        amount_inr = round(amount_usd * exchange_rate_used, 2)

        # Ã°Å¸â€Â Verify Razorpay signature
        client = razorpay.Client(
            auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET)
        )
        client.utility.verify_payment_signature({
            "razorpay_order_id": razorpay_order_id,
            "razorpay_payment_id": razorpay_payment_id,
            "razorpay_signature": razorpay_signature,
        })

        # Ã°Å¸â€Â Firebase auth
        token = request.headers.get("Authorization", "").replace("Bearer ", "").strip()
        decoded = auth.verify_id_token(token)
        uid = decoded.get("uid")
        email = decoded.get("email")

        user, _ = User.objects.get_or_create(
            username=uid, defaults={"email": email}
        )

        # Ã°Å¸â€œâ€  Billing cycle (determine based on USD amount)
        is_yearly = amount_usd in [144.0, 480.0, 960.0, 144, 480, 960]
        billing_cycle = "yearly" if is_yearly else "monthly"
        expiry_days = 365 if is_yearly else 30

        # 💰 Credit map (UPDATED)
        credit_map = {
            "lite monthly": 300,
            "standard monthly": 1250,
            "advanced monthly": 3000,
            "lite yearly": 3600,
            "standard yearly": 15000,
            "advanced yearly": 36000,
        }

        plan_key = f"{plan_name.strip().lower()} {billing_cycle}"
        new_plan_credits = credit_map.get(plan_key)

        if not new_plan_credits:
            return Response({"error": "Invalid plan selected"}, status=400)

        # ===============================
        # Ã°Å¸â€Â¥ CREDIT CARRY FORWARD LOGIC
        # ===============================
        old_plan = (
            UserPlan.objects
            .select_for_update()
            .filter(user=user, active=True)
            .order_by("-purchase_date")
            .first()
        )

        carried_credits = 0
        if old_plan:
            carried_credits = max(
                old_plan.credits_allowed - old_plan.credits_used, 0
            )
            old_plan.active = False
            old_plan.save(update_fields=["active"])

        final_credits_total = carried_credits + new_plan_credits
        
        # ✅ 3-STAGE CREDIT ALLOCATION SYSTEM
        # Stage 1 (0-24h): 100 credits immediately
        # Stage 2 (24-48h): 100 more credits
        # Stage 3 (48h+): All remaining credits
        
        purchase_time = timezone.now()
        
        if final_credits_total <= 100:
            # If total credits <= 100, give all immediately
            credits_allowed = final_credits_total
            pending_credits_24h = 0
            pending_credits_48h = 0
            unlock_at_24h = None
            unlock_at_48h = None
            is_locked = False
        elif final_credits_total <= 200:
            # If total credits <= 200, give 100 now, rest after 24h
            credits_allowed = 100
            pending_credits_24h = final_credits_total - 100
            pending_credits_48h = 0
            unlock_at_24h = purchase_time + timedelta(hours=24)
            unlock_at_48h = None
            is_locked = True
        else:
            # If total credits > 200, give 100 now, 100 after 24h, rest after 48h
            credits_allowed = 100
            pending_credits_24h = 100
            pending_credits_48h = final_credits_total - 200
            unlock_at_24h = purchase_time + timedelta(hours=24)
            unlock_at_48h = purchase_time + timedelta(hours=48)
            is_locked = True
        
        # Update legacy fields for backward compatibility
        pending_credits = pending_credits_24h + pending_credits_48h
        unlock_at = unlock_at_48h if unlock_at_48h else unlock_at_24h

        # ⚡ Create upgraded plan with 3-stage credit unlock
        new_plan = UserPlan.objects.create(
            user=user,
            plan_name=plan_name,
            amount_usd=amount_usd,  # ✅ Store USD
            amount_inr=amount_inr,  # ✅ Store INR
            amount=amount_inr,  # Keep for backward compatibility
            credits_allowed=credits_allowed,
            pending_credits_24h=pending_credits_24h,
            pending_credits_48h=pending_credits_48h,
            unlock_at_24h=unlock_at_24h,
            unlock_at_48h=unlock_at_48h,
            pending_credits=pending_credits,  # Legacy field
            unlock_at=unlock_at,  # Legacy field
            is_locked=is_locked,
            credits_used=0,
            purchase_date=purchase_time,
            expiry_date=purchase_time + timedelta(days=expiry_days),
            billing_cycle=billing_cycle,
            auto_renew=False,
            active=True,
            exchange_rate=exchange_rate_used,  # ✅ Store exchange rate
        )

        # ✅ GENERATE PDF USING HELPER
        invoice_id = f"INV-{uuid.uuid4().hex[:8].upper()}"
        invoice_buffer = _generate_invoice_pdf(
            user=user,
            invoice_id=invoice_id,
            plan_name=plan_name,
            amount_inr=amount_inr,
            razorpay_payment_id=razorpay_payment_id,
            new_plan_credits=new_plan_credits,
            carried_credits=carried_credits,
            final_credits_allowed=final_credits_total,
            billing_cycle=billing_cycle
        )

        billing = BillingHistory.objects.create(
            user=user,
            payment_id=razorpay_payment_id,
            invoice_id=invoice_id,
            service=plan_name,
            amount_usd=amount_usd,
            amount_inr=amount_inr,
            billing_cycle=billing_cycle,
            credits=new_plan_credits,
            exchange_rate=exchange_rate_used,
            paid_at=timezone.now(),
        )

        billing.invoice_file.save(
            f"{invoice_id}.pdf",
            ContentFile(invoice_buffer.getvalue())
        )
        invoice_buffer.close()

        # 🔥 SEND PLAN PURCHASE NOTIFICATION
        try:
            from .fcm_notifications import FCMNotificationService
            FCMNotificationService.send_plan_purchased_notification(
                user=user,
                plan_name=plan_name,
                billing_cycle=billing_cycle,
                credits=final_credits_total,
                purchase_date=timezone.now()
            )
        except Exception as e:
            logger.error(f"❌ Error sending plan purchase notification: {str(e)}")

        # Generate credit unlock messages
        credit_message_24h = None
        credit_message_48h = None
        
        if pending_credits_24h > 0:
            credit_message_24h = f"You will receive {pending_credits_24h} more credits after 24 hours from purchase."
        
        if pending_credits_48h > 0:
            credit_message_48h = f"You will receive {pending_credits_48h} more credits after 48 hours from purchase."
        
        return Response({
            "status": "success",
            "message": "Plan upgraded successfully",
            "plan_name": plan_name,
            "payment_id": razorpay_payment_id,  # ✅ Added for Flutter compatibility
            "previous_remaining_credits": carried_credits,
            "new_plan_credits": new_plan_credits,
            "total_credits": final_credits_total,
            "credits_available_now": credits_allowed,  # ✅ Credits available immediately
            "pending_credits_24h": pending_credits_24h,  # ✅ Credits unlocking after 24h
            "pending_credits_48h": pending_credits_48h,  # ✅ Credits unlocking after 48h
            "unlock_at_24h": unlock_at_24h.isoformat() if unlock_at_24h else None,
            "unlock_at_48h": unlock_at_48h.isoformat() if unlock_at_48h else None,
            "credit_message_24h": credit_message_24h,  # ✅ Message for 24h unlock
            "credit_message_48h": credit_message_48h,  # ✅ Message for 48h unlock
            "remaining_credits": credits_allowed,  # ✅ Currently usable credits
            "invoice_id": invoice_id,
        }, status=200)

    except Exception as e:
        return Response({"error": str(e)}, status=500)



# ===============================
# PLAN / CREDITS APIS
# ===============================
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def current_plan(request):
    try:
        plan = UserPlan.objects.filter(user=request.user, active=True).latest("purchase_date")
        
        # ✅ Auto-unlock credits if time has passed
        plan.check_and_unlock_credits()

        # Generate credit unlock messages
        credit_messages = []
        
        if plan.pending_credits_24h > 0:
            credit_messages.append(f"You will receive {plan.pending_credits_24h} more credits after 24 hours from purchase.")
        
        if plan.pending_credits_48h > 0:
            credit_messages.append(f"You will receive {plan.pending_credits_48h} more credits after 48 hours from purchase.")
        
        # Combined lock message
        lock_message = None
        if plan.is_locked:
            if len(credit_messages) > 0:
                lock_message = " ".join(credit_messages)
            else:
                lock_message = "For security reasons, credits are being unlocked in stages."

        return Response({
            "plan_name": plan.plan_name,
            "amount_usd": str(plan.amount_usd or 0),  # ✅ USD amount
            "amount_inr": str(plan.amount_inr or 0),  # ✅ INR amount
            "exchange_rate": str(plan.exchange_rate or 83.0),  # ✅ Exchange rate
            "total_credits": plan.credits_allowed + plan.pending_credits_24h + plan.pending_credits_48h,
            "credits_available_now": plan.credits_allowed - plan.credits_used,  # ✅ Currently usable
            "remaining_credits": plan.remaining_credits,  # ✅ Same as credits_available_now
            "pending_credits_24h": plan.pending_credits_24h,  # ✅ Unlocking after 24h
            "pending_credits_48h": plan.pending_credits_48h,  # ✅ Unlocking after 48h
            "unlock_at_24h": plan.unlock_at_24h.isoformat() if plan.unlock_at_24h else None,
            "unlock_at_48h": plan.unlock_at_48h.isoformat() if plan.unlock_at_48h else None,
            "is_locked": plan.is_locked,
            "lock_message": lock_message,  # ✅ Combined message
            "credit_message_24h": credit_messages[0] if len(credit_messages) > 0 and plan.pending_credits_24h > 0 else None,
            "credit_message_48h": credit_messages[-1] if len(credit_messages) > 0 and plan.pending_credits_48h > 0 else None,
            "purchase_date": plan.purchase_date.strftime("%d %B %Y"),
            "expiry_date": plan.expiry_date.strftime("%d %B %Y"),
            "billing_cycle": plan.billing_cycle,
            "auto_renew": plan.auto_renew,
        }, status=200)
    except UserPlan.DoesNotExist:
        # ✅ Check Google Play Subscriptions if no Razorpay plan exists
        try:
            gp_sub = GooglePlaySubscription.objects.filter(
                user=request.user, 
                status="ACTIVE"
            ).latest("updated_at")
            
            if gp_sub.is_active():
                return Response({
                    "plan_name": f"Google Play {gp_sub.subscription_id}",
                    "amount_usd": "0.00", # Price not stored in GP sub model yet
                    "amount_inr": "0.00",
                    "exchange_rate": "1.0",
                    "total_credits": 1000000, # Google Play might be unlimited or fixed
                    "remaining_credits": 1000000,
                    "purchase_date": gp_sub.created_at.strftime("%d %B %Y"),
                    "expiry_date": gp_sub.expiry_time.strftime("%d %B %Y") if gp_sub.expiry_time else "N/A",
                    "billing_cycle": "google_play",
                    "auto_renew": True, # Usually handled by GP
                }, status=200)
        except GooglePlaySubscription.DoesNotExist:
            pass

        return Response({"message": "No active plan"}, status=404)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def deduct_credits(request):
    try:
        cost = request.data.get("cost")
        if cost is None:
            return Response({"error": "Missing credit cost"}, status=400)
        try:
            cost = int(cost)
        except Exception:
            return Response({"error": "Invalid cost format"}, status=400)
        if cost <= 0:
            return Response({"error": "Cost must be > 0"}, status=400)

        ok, remaining_after, err = safe_deduct_credits(request.user, cost)
        if not ok:
            if err == "NO_PLAN":
                return Response({"error": "No active plan"}, status=404)
            if err == "PLAN_EXPIRED":
                return Response({"error": "Plan expired"}, status=403)
            if err == "NO_CREDITS":
                return Response({"error": "Not enough credits"}, status=403)
            return Response({"error": "Deduction failed"}, status=400)

        return Response({"message": "Credits deducted", "remaining_credits": remaining_after}, status=200)
    except Exception as e:
        return Response({"error": str(e)}, status=500)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def credit_balance(request):
    try:
        plan = UserPlan.objects.filter(user=request.user, active=True).latest("purchase_date")
        # ✅ Auto-unlock credits if time has passed
        plan.check_and_unlock_credits()
        
        expired = timezone.now() > plan.expiry_date
        return Response({
            "plan_name": plan.plan_name,
            "total_credits": plan.credits_allowed + plan.pending_credits_24h + plan.pending_credits_48h,
            "credits_available_now": plan.remaining_credits,
            "remaining_credits": plan.remaining_credits,
            "pending_credits_24h": plan.pending_credits_24h,
            "pending_credits_48h": plan.pending_credits_48h,
            "is_locked": plan.is_locked,
            "expiry_date": plan.expiry_date.strftime("%d %B %Y"),
            "expired": expired,
        }, status=200)
    except UserPlan.DoesNotExist:
        return Response({
            "plan_name": None,
            "total_credits": 0,
            "remaining_credits": 0,
            "expired": True,
        }, status=200)


@api_view(["GET"])
@firebase_auth_required
def get_billing_history(request):
    history = BillingHistory.objects.filter(user=request.user).order_by("-paid_at")

    data = []
    for h in history:
        data.append({
            "payment_id": h.payment_id,
            "invoice_id": h.invoice_id,
            "service": h.service,  # ✅ Service type (plan name)
            "billing_cycle": h.billing_cycle,  # ✅ Monthly or Yearly
            "credits": h.credits,  # ✅ Credits purchased
            "paid_at": h.paid_at.strftime("%d-%m-%Y"),
            "amount_usd": str(h.amount_usd or 0),  # ✅ USD amount
            "amount_inr": str(h.amount_inr or 0),  # ✅ INR amount
            "exchange_rate": str(h.exchange_rate or 83.0),  # ✅ Exchange rate used
            "invoice_url": request.build_absolute_uri(f"/api/download-invoice/{h.invoice_id}/") if h.invoice_file else None,
        })

    return Response({"billing_history": data})


def _generate_invoice_pdf(user, invoice_id, plan_name, amount_inr, razorpay_payment_id, new_plan_credits, carried_credits, final_credits_allowed, billing_cycle):
    """Internal helper to generate a professional PDF invoice buffer"""
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    
    # ✅ Get current time in proper timezone (IST/Asia/Kolkata)
    from django.utils.timezone import localtime
    current_time_utc = timezone.now()
    current_time = localtime(current_time_utc)
    payment_time = current_time.strftime('%d %B %Y')
    payment_time_full = current_time.strftime('%d %B %Y · %H:%M:%S')
    
    page_width, page_height = A4
    left_margin = 40
    right_margin = page_width - 40
    
    # ✅ HEADER
    pdf.setFillColor(HexColor("#008300"))
    pdf.rect(left_margin, page_height - 70, 120, 50, fill=1, stroke=0)
    pdf.setFont("Helvetica-Bold", 14)
    pdf.setFillColor(HexColor("#FFFFFF"))
    pdf.drawString(left_margin + 10, page_height - 45, "SEO UP RANK")
    pdf.setFont("Helvetica", 7)
    pdf.drawString(left_margin + 10, page_height - 55, "Official Invoice")
    
    pdf.setFont("Helvetica-Bold", 18)
    pdf.setFillColor(HexColor("#000000"))
    pdf.drawString(right_margin - 120, page_height - 50, "Invoice")
    
    pdf.setLineWidth(1)
    pdf.setStrokeColor(HexColor("#E0E0E0"))
    pdf.line(left_margin, page_height - 80, right_margin, page_height - 80)
    
    y_position = page_height - 100
    pdf.setFont("Helvetica", 10)
    pdf.setFillColor(HexColor("#333333"))
    pdf.drawString(left_margin, y_position, f"Invoice Number: {invoice_id}")
    pdf.drawString(right_margin - 200, y_position, f"Invoice Date: {payment_time}")
    
    y_position -= 35
    pdf.setFont("Helvetica-Bold", 11)
    pdf.drawString(left_margin, y_position, "Billed To")
    y_position -= 18
    pdf.setFont("Helvetica", 9)
    pdf.setFillColor(HexColor("#555555"))
    pdf.drawString(left_margin, y_position, f"Customer ID: {user.id}")
    y_position -= 12
    pdf.drawString(left_margin, y_position, f"Email Address: {user.email}")
    
    y_position -= 18
    pdf.setLineWidth(0.5)
    pdf.setStrokeColor(HexColor("#CCCCCC"))
    pdf.line(left_margin, y_position, right_margin, y_position)
    
    y_position -= 20
    pdf.setFont("Helvetica-Bold", 11)
    pdf.setFillColor(HexColor("#000000"))
    pdf.drawString(left_margin, y_position, "Thank You for Your Purchase!")
    y_position -= 14
    pdf.setFont("Helvetica", 9)
    pdf.setFillColor(HexColor("#666666"))
    pdf.drawString(left_margin, y_position, "Thank you for choosing SEO UP RANK. We're delighted to support your SEO")
    y_position -= 12
    pdf.drawString(left_margin, y_position, "and digital growth journey. Below are the details of your recent purchase.")
    
    # ✅ SUBSCRIPTION DETAILS
    y_position -= 25
    pdf.setFont("Helvetica-Bold", 10)
    pdf.setFillColor(HexColor("#000000"))
    pdf.drawString(left_margin, y_position, "Purchase Details")
    y_position -= 18
    pdf.setFont("Helvetica-Bold", 9)
    pdf.setFillColor(HexColor("#333333"))
    pdf.drawString(left_margin, y_position, "Item")
    pdf.drawString(left_margin + 220, y_position, "Description")
    y_position -= 8
    pdf.line(left_margin, y_position, right_margin, y_position)
    
    y_position -= 14
    pdf.setFont("Helvetica", 9)
    pdf.setFillColor(HexColor("#555555"))
    pdf.drawString(left_margin, y_position, "Plan/Service")
    pdf.drawString(left_margin + 220, y_position, plan_name)
    y_position -= 12
    pdf.drawString(left_margin, y_position, "Credits/Access")
    pdf.drawString(left_margin + 220, y_position, f"{new_plan_credits:,}" if new_plan_credits > 0 else "Analysis Access")
    y_position -= 12
    if carried_credits > 0:
        pdf.drawString(left_margin, y_position, "Carried-Over")
        pdf.drawString(left_margin + 220, y_position, f"{carried_credits:,}")
        y_position -= 12
    
    # ✅ PAYMENT INFO
    y_position -= 20
    pdf.setFont("Helvetica-Bold", 10)
    pdf.setFillColor(HexColor("#000000"))
    pdf.drawString(left_margin, y_position, "Payment Information")
    y_position -= 18
    pdf.setFont("Helvetica-Bold", 9)
    pdf.drawString(left_margin, y_position, "Item")
    pdf.drawString(left_margin + 220, y_position, "Description")
    y_position -= 8
    pdf.line(left_margin, y_position, right_margin, y_position)
    
    y_position -= 14
    pdf.setFont("Helvetica", 9)
    pdf.setFillColor(HexColor("#555555"))
    pdf.drawString(left_margin, y_position, "Total Paid (INR)")
    pdf.drawString(left_margin + 220, y_position, f"₹{amount_inr:.2f}")
    y_position -= 12
    pdf.drawString(left_margin, y_position, "Payment ID")
    pdf.drawString(left_margin + 220, y_position, razorpay_payment_id)
    y_position -= 12
    pdf.drawString(left_margin, y_position, "Date & Time")
    pdf.drawString(left_margin + 220, y_position, payment_time_full)
    
    # ✅ FOOTER INFO
    y_position -= 35
    pdf.setFont("Helvetica", 8)
    pdf.setFillColor(HexColor("#999999"))
    pdf.drawString(left_margin, y_position, f"Generated on: {payment_time_full}")
    y_position -= 10
    pdf.drawString(left_margin, y_position, "🌐 Website: https://novarsistech.in | 📧 Support: support@novarsis.ai")
    y_position -= 10
    pdf.setFont("Helvetica-Bold", 7)
    pdf.drawString(left_margin, y_position, "© SEO UP RANK — Empowering Smarter SEO Decisions...")
    
    pdf.save()
    return buffer

@api_view(["GET"])
@firebase_auth_required
def download_invoice(request, invoice_id):
    try:
        try:
            record = BillingHistory.objects.get(user=request.user, invoice_id=invoice_id)
        except BillingHistory.DoesNotExist:
            logger.warning(f"⚠️ Invoice record not found: {invoice_id} for user {request.user.email}")
            return Response({"error": f"Invoice record '{invoice_id}' not found in database"}, status=404)

        # Check if file actually exists in storage
        if not record.invoice_file or not record.invoice_file.storage.exists(record.invoice_file.name):
            logger.warning(f"⚠️ Physical invoice file missing, attempting on-the-fly regeneration for: {invoice_id}")
            try:
                # Attempt to regenerate using the helper
                # Note: carried_credits is not stored in history, so we use 0. 
                # Purchased credits are stored in h.credits
                invoice_buffer = _generate_invoice_pdf(
                    user=request.user,
                    invoice_id=invoice_id,
                    plan_name=record.service or "Subscription Plan",
                    amount_inr=float(record.amount_inr or 0),
                    razorpay_payment_id=record.payment_id or "N/A",
                    new_plan_credits=record.credits or 0,
                    carried_credits=0,
                    final_credits_allowed=record.credits or 0,
                    billing_cycle=record.billing_cycle or "monthly"
                )
                
                # Save the newly generated file back to the record
                record.invoice_file.save(
                    f"{invoice_id}.pdf",
                    ContentFile(invoice_buffer.getvalue()),
                    save=True
                )
                invoice_buffer.close()
                logger.info(f"✅ Successfully regenerated missing invoice file: {invoice_id}")
            except Exception as gen_err:
                logger.error(f"❌ Failed to regenerate missing invoice {invoice_id}: {str(gen_err)}")
                # If regeneration fails, show the original 404 with details
                return Response({
                    "error": "Physical invoice file missing on server",
                    "details": f"File '{record.invoice_file.name if record.invoice_file else 'N/A'}' not found and regeneration failed. Render storage is ephemeral.",
                    "path_checked": abs_path if 'abs_path' in locals() else "Unknown"
                }, status=404)

        try:
            # Use record.invoice_file.open() which is more robust than open(path)
            # After regeneration, record.invoice_file should now point to a valid file
            file_handle = record.invoice_file.open("rb")
            response = FileResponse(file_handle, as_attachment=True)
            response['Content-Disposition'] = f'attachment; filename="{invoice_id}.pdf"'
            return response
        except Exception as e:
            logger.error(f"❌ Failed to open invoice file {invoice_id}: {str(e)}")
            return Response({"error": f"Failed to open invoice file: {str(e)}"}, status=500)

    except Exception as e:
        logger.error(f"❌ Error downloading invoice {invoice_id}: {str(e)}", exc_info=True)
        return Response({"error": f"Server error: {str(e)}"}, status=500)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def toggle_auto_renew(request):
    try:
        plan = UserPlan.objects.filter(user=request.user, active=True).latest("purchase_date")
        plan.auto_renew = not plan.auto_renew
        plan.save()
        return Response({"message": "Auto-renew updated", "auto_renew": plan.auto_renew}, status=200)
    except UserPlan.DoesNotExist:
        return Response({"error": "No active plan found"}, status=404)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def update_billing_cycle(request):
    try:
        new_cycle = request.data.get("billing_cycle")
        if new_cycle not in ["monthly", "yearly"]:
            return Response({"error": "Invalid billing_cycle"}, status=400)

        plan = UserPlan.objects.filter(user=request.user, active=True).latest("purchase_date")

        if plan.billing_cycle == new_cycle:
            return Response({"message": "Already in this billing cycle"}, status=200)

        expiry_days = 365 if new_cycle == "yearly" else 30

        plan.active = False
        plan.save()

        credit_map = {
            "LITE monthly": 12000,
            "STANDARD monthly": 36000,
            "ADVANCED monthly": 72000,
            "LITE yearly": 144000,
            "STANDARD yearly": 432000,
            "ADVANCED yearly": 864000,
        }

        plan_key = f"{plan.plan_name.split()[0]} {new_cycle}".lower()
        credits = credit_map.get(plan_key, plan.credits_allowed)

        UserPlan.objects.create(
            user=request.user,
            plan_name=f"{plan.plan_name.split()[0]} {new_cycle.capitalize()}",
            amount=plan.amount,
            credits_allowed=credits,
            credits_used=0,
            purchase_date=timezone.now(),
            expiry_date=timezone.now() + timedelta(days=expiry_days),
            billing_cycle=new_cycle,
            auto_renew=False,
            active=True,
        )

        return Response({"message": "Billing cycle updated", "new_cycle": new_cycle}, status=200)
    except UserPlan.DoesNotExist:
        return Response({"error": "No active plan found"}, status=404)




# ===============================
# PROJECT CRUD + LIST
# ===============================

@api_view(["POST"])
@firebase_auth_required
@permission_classes([TwoFAVerifiedPermission])
def create_project(request):
    serializer = CreateProjectSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    # Normalize URL (avoid trailing slashes that would create duplicates)
    raw_url = data["url"]
    normalized_url = raw_url.rstrip("/") or raw_url
    endpoints_in = data.get("endpoints", []) or []

    # Enforce project limit: max 5 projects per user
    user_project_count = Project.objects.filter(user=request.user).count()
    if user_project_count >= 5:
        return Response({
            "status": "error",
            "message": "Project limit reached. You can create up to 5 projects only."
        }, status=status.HTTP_403_FORBIDDEN)

    # If a project with the same domain_url already exists for this user, merge endpoints instead of creating a duplicate
    existing = Project.objects.filter(user=request.user, domain_url=normalized_url).first()
    # 1) Create or update project
    if existing:
        merged_endpoints = sorted(set((existing.endpoints or []) + endpoints_in)) if endpoints_in else (existing.endpoints or [])
        existing.domain_name = data.get("projectName") or existing.domain_name
        existing.domain_url = normalized_url
        if data.get("keyword"):
            existing.keyword = data.get("keyword")
        if merged_endpoints:
            existing.endpoints = merged_endpoints
        # Note: interval_value and interval_unit were removed by migration 0007
        existing.save()
        return Response({
            "status": "success",
            "message": "Project updated",
            "project_id": existing.id,
            "endpoints_count": len(existing.endpoints or []),
        }, status=status.HTTP_200_OK)
    # Create new project when none exists
    project = Project.objects.create(
        user=request.user,
        domain_name=data["projectName"],
        domain_url=normalized_url,
        keyword=data.get("keyword"),
        endpoints=endpoints_in  # Store multiple endpoints
    )
    # Note: interval_value and interval_unit were removed by migration 0007
    project.save()
    
    # 🔥 SEND PROJECT CREATION NOTIFICATION
    try:
        from .fcm_notifications import FCMNotificationService
        FCMNotificationService.send_project_created_notification(
            user=request.user,
            project_name=data["projectName"],
            project_url=normalized_url
        )
    except Exception as e:
        logger.error(f"❌ Error sending project creation notification: {str(e)}")
    
    return Response({
        "status": "success",
        "message": "Project created",
        "project_id": project.id,
        "endpoints_count": len(endpoints_in),
    }, status=status.HTTP_201_CREATED)



@api_view(["GET"])
@authentication_classes([FirebaseAuthentication])
@permission_classes([TwoFAVerifiedPermission])
def list_projects(request):
    projects = Project.objects.filter(user=request.user).order_by("-id")
    # Get active plan for remaining credits
    try:
        plan = UserPlan.objects.filter(user=request.user, active=True).latest("purchase_date")
        remaining_credits = plan.credits_allowed - plan.credits_used
    except UserPlan.DoesNotExist:
        remaining_credits = 0
    response_projects = []
    for p in projects:
        response_projects.append({
            "project_id": p.id,
            "project_name": p.domain_name,
            "url": p.domain_url,
            "keyword": p.keyword,
            "created_at": p.created_at.strftime("%d-%m-%Y %H:%M:%S"),
            "remaining_credits": remaining_credits,
            "total_pages": p.website_pages.count(),
        })
    return Response({"status": "success", "count": len(response_projects), "projects": response_projects},
                    status=status.HTTP_200_OK)


@api_view(["GET"])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def project_extra_info(request, project_id):
    """
    Get extra information about a project (last_scanned, remaining_credits, interval settings).
    
    Endpoint: GET /api/project/{project_id}/extra-info/
    """
    try:
        project = Project.objects.get(id=project_id, user=request.user)
    except Project.DoesNotExist:
        return Response({"error": "Project not found"}, status=404)
    
    # Get remaining credits
    try:
        plan = UserPlan.objects.filter(user=request.user, active=True).latest("purchase_date")
        remaining_credits = plan.credits_allowed - plan.credits_used
    except UserPlan.DoesNotExist:
        remaining_credits = 0
    
    return Response({
        "url": project.domain_url,  # ✅ ADD: Project URL for auto_implementation page
        "last_scanned": project.created_at.isoformat() if project.created_at else None,
        "remaining_credits": remaining_credits,
    }, status=200)


@api_view(["DELETE"])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated, TwoFAVerifiedPermission])
def delete_project(request, project_id):
    try:
        project = Project.objects.get(id=project_id)
    except Project.DoesNotExist:
        return Response({"status": "error", "message": "Project not found"}, status=status.HTTP_404_NOT_FOUND)

    # 🔐 Only org owner/admin can delete
    if not can_delete_project(request.user, project):
        return Response(
            {"status": "error", "message": "You don't have permission to delete this project"},
            status=status.HTTP_403_FORBIDDEN
        )

    project.delete()
    return Response({"status": "success", "message": "Project deleted"}, status=status.HTTP_200_OK)


@api_view(["PUT"])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated, TwoFAVerifiedPermission])
def edit_project(request, project_id):
    try:
        project = Project.objects.get(id=project_id)
    except Project.DoesNotExist:
        return Response({"status": "error", "message": "Project not found"}, status=status.HTTP_404_NOT_FOUND)

    # 🔐 Only editors and above can edit (not viewers)
    if not can_edit_project(request.user, project):
        return Response(
            {"status": "error", "message": "You don't have permission to edit this project"},
            status=status.HTTP_403_FORBIDDEN
        )

    # 1) Update project name
    new_name = request.data.get("projectName")
    if new_name:
        project.domain_name = new_name.strip()

    # 2) Update keyword (optional)
    if "keyword" in request.data:
        project.keyword = (request.data.get("keyword") or "").strip()

    # Note: interval_value and interval_unit were removed by migration 0007

    project.save()

    return Response({
        "status": "success",
        "message": "Project updated successfully"
    }, status=status.HTTP_200_OK)


# ===============================
# DEVICE TOKENS + NOTIFICATIONS
# ===============================
@api_view(["POST"])
@firebase_auth_required
def save_device_token(request):
    """
    Save or update an FCM device token for this user.
    Body: { "token": "..." }
    """
    token = request.data.get("token")
    if not token:
        return Response({"error": "token required"}, status=400)

    # Ensure uniqueness; if token exists with another user, reassign to this user.
    try:
        obj, created = DeviceToken.objects.get_or_create(token=token, defaults={"user": request.user})
        if not created and obj.user_id != request.user.id:
            obj.user = request.user
            obj.save()
    except IntegrityError:
        # fallback: delete duplicates and recreate
        DeviceToken.objects.filter(token=token).delete()
        DeviceToken.objects.create(user=request.user, token=token)

    return Response({"message": "Token saved"})


# ===============================
# KEYWORD RANK CHECK MANUAL
# ===============================
@api_view(["POST"])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def check_keyword_ranking(request):
    """
    Manual button: deduct 5 credits, hit SERP, compare with last_rank,
    notify if changed, save next_check_time using project's schedule.
    Body: { "project_id": <id> }
    
    ✅ Allow checking if:
    1. User has active subscription (with sufficient credits)
    2. For users without plan, allow first check (free trial)
    """
    project_id = request.data.get("project_id")
    if not project_id:
        logger.warning(f"❌ check_keyword_ranking called without project_id")
        return Response({"error": "project_id required"}, status=400)

    logger.info(f"📋 Starting keyword ranking check for project {project_id}")

    try:
        project = Project.objects.get(id=project_id, user=request.user)
        logger.info(f"✅ Project found: {project.domain_name}")
    except Project.DoesNotExist:
        logger.error(f"❌ Project {project_id} not found for user {request.user.id}")
        return Response({"error": "Project not found"}, status=404)

    if not project.keyword:
        logger.error(f"❌ Project {project_id} has no keyword")
        return Response({"error": "No keyword in project"}, status=400)

    # ✅ Check if user has active plan with credits
    try:
        plan = UserPlan.objects.filter(user=request.user, active=True).latest("purchase_date")
        
        # Check if plan is expired
        if timezone.now() > plan.expiry_date:
            logger.warning(f"⚠️ User {request.user.id} plan expired")
            plan.active = False
            plan.save()
            plan = None
    except UserPlan.DoesNotExist:
        logger.info(f"ℹ️ User {request.user.id} has no active plan")
        plan = None

    if plan:
        # User has plan - check credits
        remaining = plan.credits_allowed - plan.credits_used
        if remaining < COST_KEYWORD_CHECK:
            logger.warning(f"⚠️ User {request.user.id} has insufficient credits: {remaining} < {COST_KEYWORD_CHECK}")
            return Response({
                "error": "NO_CREDITS",
                "remaining_credits": remaining,
                "needed_credits": COST_KEYWORD_CHECK
            }, status=403)
        
        # Deduct credits
        logger.info(f"💳 Deducting {COST_KEYWORD_CHECK} credits from user {request.user.id}")
        plan.credits_used += COST_KEYWORD_CHECK
        remaining_after = plan.credits_allowed - plan.credits_used
        if remaining_after <= 0:
            plan.active = False
        plan.save()
    else:
        # No plan - allow one free check only if last_rank is None (first check)
        if project.last_rank is not None:
            logger.warning(f"⚠️ User {request.user.id} attempted keyword check without plan and already checked once")
            return Response({
                "error": "NO_PLAN",
                "message": "You need an active subscription to check keyword rankings multiple times. Your first check was free."
            }, status=403)
        
        remaining_after = 0  # No remaining credits for free trial
        logger.info(f"ℹ️ User {request.user.id} using free keyword check for project {project_id}")

    # ✅ Perform the keyword rank check with error handling
    try:
        logger.info(f"🔍 Starting keyword rank check for project {project_id}")
        logger.info(f"   Keyword: '{project.keyword}'")
        logger.info(f"   Domain: {project.domain_url}")
        logger.info(f"   Location: {project.seo_analysis_location}, Language: {project.seo_analysis_language}")
        
        new_rank = fetch_serp_rank(
            project.keyword, 
            project.domain_url,
            location=project.seo_analysis_location,
            language=project.seo_analysis_language
        )
        
        logger.info(f"✅ Rank check completed. Result: {new_rank}")
        
    except Exception as e:
        logger.error(f"❌ Error during rank check: {e}", exc_info=True)
        return Response({
            "error": "RANK_CHECK_FAILED",
            "message": f"Failed to check keyword ranking: {str(e)}"
        }, status=500)
    
    old_rank = project.last_rank
    project.last_rank = new_rank
    project.next_check_time = project.compute_next_run()
    project.save()

    if old_rank is not None and new_rank is not None and new_rank != old_rank:
        message = f"Keyword '{project.keyword}' ranking changed from {old_rank} to {new_rank}."
        send_in_app_and_fcm(request.user, "Keyword Ranking Update", message)

    logger.info(f"✅ Keyword ranking check completed successfully. Old: {old_rank}, New: {new_rank}")

    # Build response message
    if new_rank is None:
        status_msg = "Domain not found in top 100 results"
    elif old_rank is None:
        status_msg = f"Keyword ranking established: #{new_rank}"
    elif new_rank < old_rank:
        status_msg = f"Ranking improved: #{old_rank} → #{new_rank} ⬆️"
    elif new_rank > old_rank:
        status_msg = f"Ranking declined: #{old_rank} → #{new_rank} ⬇️"
    else:
        status_msg = f"Ranking unchanged: #{new_rank}"

    return Response({
        "old_rank": old_rank,
        "new_rank": new_rank,
        "remaining_credits": remaining_after if plan else 0,
        "message": status_msg,
        "is_trial_check": plan is None
    })


# ===============================
# KEYWORD RANK CHECK Ã¢â‚¬â€ SCHEDULER
# ===============================
@api_view(["GET"])
def run_scheduler(request):
    """
    To be called by cron/worker periodically (e.g., every 15 mins).
    Finds projects whose next_check_time <= now, deducts 5 credits, checks rank,
    schedules next run, and notifies on change.
    """
    now = timezone.now()
    projects = Project.objects.filter(next_check_time__isnull=False, next_check_time__lte=now)

    processed = 0
    notified = 0
    skipped_no_credits = 0
    for project in projects:
        keyword = project.keyword
        if not keyword:
            # schedule next anyway to avoid stuck
            project.next_check_time = project.compute_next_run()
            project.save()
            continue

        user = project.user

        # Deduct credits
        ok, _, err = safe_deduct_credits(user, COST_KEYWORD_CHECK)
        if not ok:
            skipped_no_credits += 1
            # try to reschedule next time, so it won't hammer every call
            project.next_check_time = project.compute_next_run()
            project.save()
            continue

        # ✅ FIX: Pass location and language to fetch_serp_rank
        new_rank = fetch_serp_rank(
            keyword, 
            project.domain_url,
            location=project.seo_analysis_location,
            language=project.seo_analysis_language
        )
        old_rank = project.last_rank
        project.last_rank = new_rank

        # Schedule next run
        project.next_check_time = project.compute_next_run()
        project.save()

        processed += 1

        if old_rank is not None and new_rank is not None and old_rank != new_rank:
            notified += 1
            send_in_app_and_fcm(
                user,
                "Keyword Ranking Changed",
                f"'{keyword}' changed from {old_rank} Ã¢â€ â€™ {new_rank}"
            )

    return Response({
        "status": "scheduler executed",
        "processed": processed,
        "notified": notified,
        "skipped_no_credits": skipped_no_credits,
    })


# ===============================
# OPTIONAL: QUICK SCHEDULE SETTER
# ===============================
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def set_project_schedule(request, project_id):
    try:
        project = Project.objects.get(id=project_id, user=request.user)
    except Project.DoesNotExist:
        return Response({"error": "Project not found"}, status=404)

    value = request.data.get("interval_value")
    unit = request.data.get("interval_unit")

    if value is None or unit is None:
        return Response({"error": "interval_value and interval_unit are required"}, status=400)

    try:
        project.interval_value = int(value)
        project.interval_unit = unit
    except Exception:
        return Response({"error": "Invalid interval_value"}, status=400)

    project.next_check_time = project.compute_next_run()
    project.save()

    return Response({"message": "Schedule updated", "next_check_time": project.next_check_time})

@api_view(["GET"])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def get_notifications(request):
    """
    Fetch all in-app notifications for the logged-in user.
    Returns notifications in ISO format for proper timestamp handling in Flutter.
    Also returns count of unread notifications.
    """
    user = request.user
    notifs = InAppNotification.objects.filter(user=user).order_by("-created_at")
    unread_count = notifs.filter(is_read=False).count()

    return Response({
        "status": "success",
        "unread_count": unread_count,
        "total_count": notifs.count(),
        "notifications": [
            {
                "id": n.id,
                "title": n.title,
                "body": n.body,
                "created_at": n.created_at.isoformat(),  # ISO format for Flutter
                "is_read": n.is_read,
            }
            for n in notifs
        ]
    })

@api_view(["POST"])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def mark_notification_read(request, notif_id):
    """
    Mark a single notification as read.
    """
    user = request.user

    try:
        notif = InAppNotification.objects.get(id=notif_id, user=user)
    except InAppNotification.DoesNotExist:
        return Response({"error": "Notification not found"}, status=404)

    notif.is_read = True
    notif.save()

    return Response({"message": "Notification marked as read", "status": "success"})


@api_view(["POST"])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def crawl_website(request):
    from .website_crawler import WebsiteCrawler
    
    project_id = request.data.get("project_id")
    max_pages = request.data.get("max_pages", 500)
    
    logger.info(f"crawl_website called: request_user_id={getattr(request.user,'id',None)} project_id={project_id}")
    
    if not project_id:
        return Response({"error": "project_id required"}, status=400)
    
    project, err = _get_project_for_user(request.user, project_id)
    if err:
        return err
    
    # URL override from request, fallback to project.domain_url
    base_url = request.data.get("url") or project.domain_url
    
    if not base_url:
        return Response({"error": "No URL found for this project"}, status=400)

    # Log and clear old pages (Django ORM)
    try:
        pages_before = project.website_pages.count()
        project.website_pages.all().delete()
        logger.info(f"Deleted {pages_before} old pages for project={project_id}")
    except Exception as e:
        logger.warning(f"Failed to clear old pages for project={project_id}: {e}")
        pages_before = None
    
    logger.info(f"crawl_website called for project={project_id} domain={base_url} pages_before={pages_before}")
    
    # Crawl website
    try:
        # Cast max_pages to int just in case
        try:
            max_pages_int = int(max_pages)
        except (TypeError, ValueError):
            max_pages_int = 500

        crawler = WebsiteCrawler(
            base_url=base_url,
            max_pages=max_pages_int,
            timeout=10 # Individual page timeout
        )
        
        # Use a time limit (e.g. 22 seconds) to avoid Render's 30s gateway timeout
        logger.info(f"Starting crawl for {base_url} with 22s limit...")
        discovered_urls = crawler.crawl(time_limit=22)

        logger.info(f"Crawl finished for project={project_id}. Found {len(discovered_urls)} pages.")
        sample = discovered_urls[:50]
        logger.debug(f"Discovered sample (first 50) for project={project_id}: {sample}")

        pages_to_create = []
        for url in discovered_urls:
            if not url or not isinstance(url, str):
                continue
            
            # Ensure URL is within DB constraints (max_length=2048)
            safe_url = url[:2048]
            
            pages_to_create.append(
                WebsitePage(project_id=project.id, url=safe_url)
            )

        created_count = 0
        if not pages_to_create:
            logger.warning(f"No valid pages to create for project={project_id}")
        else:
            try:
                WebsitePage.objects.bulk_create(pages_to_create, batch_size=100)
                created_count = len(pages_to_create)
                logger.info(f"bulk_create successful: created {created_count} pages for project={project_id}")
            except Exception as e:
                logger.warning(f"bulk_create failed for project={project_id}, falling back to per-row insert: {e}")
                created = 0
                skipped = 0
                for wp in pages_to_create:
                    try:
                        # Use get_or_create to avoid unique constraint violations
                        obj, was_created = WebsitePage.objects.get_or_create(
                            project_id=project.id,
                            url=wp.url,
                        )
                        if was_created:
                            created += 1
                        else:
                            skipped += 1
                    except Exception as row_error:
                        logger.warning(f"Failed to create WebsitePage {wp.url}: {row_error}")
                        skipped += 1

                created_count = created
                logger.info(f"Fallback created {created} pages, skipped {skipped} duplicates/errors for project={project_id}")

        # ✅ Mark project as crawled
        project.has_been_crawled = True
        project.save()
        logger.info(f"✅ Project {project_id} marked as crawled (has_been_crawled=True)")

        return Response({
            "status": "success",
            "total_pages": created_count,
            "total_pages_found": len(discovered_urls),
            "total_pages_saved": created_count,
            "discovered_sample": sample,
            "message": f"Found {len(discovered_urls)} pages, saved {created_count}"
        }, status=200)
    
    except Exception as e:
        logger.exception(f"Exception during crawl_website for project {project_id}: {e}")
        return Response({
            "status": "error",
            "message": f"Internal error during crawling: {type(e).__name__} - {str(e)}"
        }, status=500)


@api_view(["GET"])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def get_project_crawl_status(request, project_id):
    """Check if a project has been crawled before to determine if we should show the recrawl dialog."""
    logger.info(f"get_project_crawl_status called: project_id={project_id} user_id={getattr(request.user,'id',None)}")
    
    project, err = _get_project_for_user(request.user, project_id)
    if err:
        return err
    
    return Response({
        "status": "success",
        "project_id": project_id,
        "has_been_crawled": project.has_been_crawled,
        "message": "Fresh project (no dialog)" if not project.has_been_crawled else "Previously crawled (show dialog)"
    }, status=200)


@api_view(["GET"])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def get_discovered_pages(request, project_id):
    logger.info(f"get_discovered_pages called: request_user_id={getattr(request.user,'id',None)} project_id={project_id} request_user_email={getattr(request.user,'email',None)}")
    project, err = _get_project_for_user(request.user, project_id)
    if err:
        # Log diagnostic payload returned by _get_project_for_user for easier debugging
        try:
            logger.warning(f"get_discovered_pages access denied: {err.data}")
        except Exception:
            logger.warning(f"get_discovered_pages access denied for project_id={project_id}")
        return err
    
    # Get pagination params
    page = int(request.query_params.get("page", 1))
    page_size = int(request.query_params.get("page_size", 20))
    
    # Get pages from Django ORM (WebsitePage is a Django model)
    all_pages = project.website_pages.all().order_by('-created_at')
    total_count = all_pages.count()
    
    # Paginate
    start = (page - 1) * page_size
    end = start + page_size
    
    pages = all_pages[start:end]
    
    # Serialize
    pages_data = [
        {
            "id": p.id,
            "url": p.url,
            "title": p.title if p.title else "",
            "meta_description": p.meta_description if p.meta_description else "",
            "selected_for_analysis": p.selected_for_analysis,
            "seo_analysis_status": p.seo_analysis_status,
        }
        for p in pages
    ]
    
    return Response({
        "status": "success",
        "total_count": total_count,
        "page": page,
        "page_size": page_size,
        "total_pages": (total_count + page_size - 1) // page_size,
        "pages": pages_data
    }, status=200)


@api_view(["POST"])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def select_pages_for_analysis(request):
    project_id = request.data.get("project_id")
    page_ids = request.data.get("page_ids", [])
    select_all = request.data.get("select_all", False)
    select_first_n = request.data.get("select_first_n")
    
    if not project_id:
        return Response({"error": "project_id required"}, status=400)
    
    project, err = _get_project_for_user(request.user, project_id)
    if err:
        return err
    
    # Reset all selections first (Django ORM)
    project.website_pages.all().update(selected_for_analysis=False)
    
    selected_count = 0
    
    if select_all:
        # Select all pages
        project.website_pages.all().update(selected_for_analysis=True)
        selected_count = project.website_pages.count()
    
    elif select_first_n:
        # Select first N pages
        try:
            n = int(select_first_n)
            pages_to_select = project.website_pages.all()[:n]
            for p in pages_to_select:
                p.selected_for_analysis = True
                p.save()
            selected_count = pages_to_select.count()
        except (ValueError, TypeError):
            return Response({"error": "Invalid select_first_n value"}, status=400)
    
    elif page_ids:
        # Select specific pages by their Django IDs
        selected = project.website_pages.filter(id__in=page_ids).update(selected_for_analysis=True)
        selected_count = selected
    
    return Response({
        "status": "success",
        "selected_count": selected_count,
        "domain_cost": COST_DOMAIN_LEVEL,
        "per_page_cost": COST_PAGE_LEVEL,
        "estimated_cost": (COST_DOMAIN_LEVEL + (selected_count * COST_PAGE_LEVEL))
    }, status=200)


def _perform_seo_analysis_in_background(
    user_id,
    project_id,
    run_id,
    keyword,
    location,
    language,
    is_trial_run=False
):
    """
    Performs SEO analysis in a background thread.
    is_trial_run: True if this is a trial run (no active subscription)
    """
    import logging
    logger = logging.getLogger(__name__)  # ✅ DEFINE ONCE

    try:
        from django.contrib.auth import get_user_model
        from payments.models import Project
        from payments.mongodb_models import (
            DomainLevelSEOResult,
            PageLevelSEOResult,
            SEOAnalysisProgress,
        )
        from .score_calculator import calculate_endpoint_score

        User = get_user_model()
        user = User.objects.get(id=user_id)
        project = Project.objects.get(id=project_id, user=user)

        logger.info(f"🚀 Starting background SEO analysis | run_id={run_id}")

        # -------------------- Progress: processing --------------------
        progress = SEOAnalysisProgress.objects(
            user_id=user_id,
            run_id=str(run_id)
        ).first()
        
        if progress:
            progress.mark_started(total_endpoints=0)


        # -------------------- Pages Selection --------------------
        selected_pages = project.website_pages.filter(selected_for_analysis=True)

        if not selected_pages.exists():
            raise RuntimeError("No pages selected for SEO analysis")

        first_page = selected_pages.first()
        first_page_url = first_page.url if first_page else project.domain_url

        domain = (
            first_page_url
            .replace("https://", "")
            .replace("http://", "")
            .split("/")[0]
        )

        # ================= DOMAIN LEVEL =================
        domain_level_results = {}
        domain_level_errors = []

        domain_endpoints = {
            "technical_audit": "technical-seo-audit",
            "domain_authority": "authority-score",
            "backlink_overview": "backlink-overview",
            "website_traffic": "traffic-by-country",
            "serp_data": "serp",
            "robots_txt": "robot-txt",
        }

        for name, path in domain_endpoints.items():
            try:
                if name == "website_traffic":
                    params = {"key": SEO_REVIEW_API_KEY, "url": domain}

                elif name == "serp_data":
                    location_name = get_location_name(location or "US")
                    language_name = (
                        language
                        if language and (len(language) > 2 or " " in language)
                        else "English"
                    )
                    params = {
                        "key": SEO_REVIEW_API_KEY,
                        "keyword": keyword or project.keyword,
                        "hl": language_name,
                        "location": location_name,
                    }

                else:
                    params = {"key": SEO_REVIEW_API_KEY, "url": first_page_url}

                if name == "domain_authority":
                    params["metrics"] = "pa|da"

                data, error = fetch_seo_api_with_retry(
                    f"{BASE_V1}/{path}/",
                    params,
                    timeout=TIMEOUT_DOMAIN,
                    endpoint_name=name,
                )

                if error:
                    domain_level_errors.append(error)
                    domain_level_results[name] = {"error": error["error"]}
                else:
                    domain_level_results[name] = clean_object_ids(data)

            except Exception as e:
                logger.exception(f"❌ Domain endpoint failed: {name}")
                domain_level_errors.append({"error": str(e)})
                domain_level_results[name] = {"error": str(e)}

        # -------------------- Calculate Domain Scores --------------------
        domain_results_with_scores = {}
        for endpoint_name, endpoint_data in domain_level_results.items():
            if isinstance(endpoint_data, dict) and "error" not in endpoint_data:
                score = calculate_endpoint_score(endpoint_name, endpoint_data) or 0
                endpoint_data["score"] = score
                endpoint_data["overall_score"] = score
            domain_results_with_scores[endpoint_name] = endpoint_data

        # -------------------- Save Domain Results --------------------
        DomainLevelSEOResult(
            user_id=user_id,
            project_id=project.id,
            domain=domain,
            run_id=str(run_id),
            keyword=keyword or project.keyword or "",
            location=location,
            **domain_results_with_scores,
            status="completed" if not domain_level_errors else "failed",  # ✅ FIX
            error_message="; ".join(e["error"] for e in domain_level_errors)
            if domain_level_errors else None,
        ).save()

        # ================= PAGE LEVEL =================
        page_level_endpoints = {
            "seo_content_analysis": "seo-content-analysis-4-1",
            "readability_score": "readability-score",
            "canonical": "canonical",
            "headings": "headings",
            "helpful_content": "helpful-content-analysis",
            "keyword_suggestions": "keyword-suggestions",
            "keyword_density": "keyword-density",
            "pwa_audit": "pwa",
            "image_analysis": "image-alt-test",
            "meta_description": "meta-description-test",
            "word_count": "word-count-test",
            "internal_links": "link-analysis",
            "title_tag": "title-tag-test",
        }

        for idx, page in enumerate(selected_pages, start=1):
            page_results = {}
            page_errors = []

            for name, path in page_level_endpoints.items():
                try:
                    params = {"key": SEO_REVIEW_API_KEY, "url": page.url}

                    final_keyword = keyword if keyword not in (None, "") else project.keyword or ""
                    if final_keyword:
                        params["keyword"] = final_keyword

                    if name in ["seo_content_analysis", "keyword_density", "helpful_content"]:
                        params["hl"] = language or "en"
                        params["location"] = location or "US"

                    data, error = fetch_seo_api_with_retry(
                        f"{BASE_V1}/{path}/",
                        params,
                        timeout=TIMEOUT_PAGE,
                        endpoint_name=f"{name} ({page.url})",
                    )

                    if error:
                        page_errors.append(error)
                        page_results[name] = {"error": error["error"]}
                    else:
                        page_results[name] = clean_object_ids(data)

                except Exception as e:
                    logger.exception(f"❌ Page endpoint failed: {name} | {page.url}")
                    page_errors.append({"error": str(e)})
                    page_results[name] = {"error": str(e)}

            page_results_with_scores = {}
            for endpoint_name, endpoint_data in page_results.items():
                if isinstance(endpoint_data, dict) and "error" not in endpoint_data:
                    score = calculate_endpoint_score(endpoint_name, endpoint_data) or 0
                    endpoint_data["score"] = score
                    endpoint_data["overall_score"] = score
                page_results_with_scores[endpoint_name] = endpoint_data

            PageLevelSEOResult(
                user_id=user_id,
                project_id=project.id,
                website_page_id=str(page.id),
                url=page.url,
                title=page.title or "",
                run_id=str(run_id),
                keyword=keyword or project.keyword or "",
                location=location,
                **page_results_with_scores,
                status="completed" if not page_errors else "failed",  # ✅ FIX
                error_message="; ".join(e["error"] for e in page_errors)
                if page_errors else None,
            ).save()

            # progress update per page
            if progress:
                progress.progress_percentage = min(95, int((idx / selected_pages.count()) * 100))
                progress.save()

        # -------------------- Progress: completed --------------------
        if progress:
            progress.status = "completed"
            progress.progress_percentage = 100
            progress.save()

        # -------------------- Trial handling --------------------
        if is_trial_run:
            from .models import SEOTrial

            selected_pages.update(seo_analysis_status="completed")

            trial_record = SEOTrial.objects.filter(
                user=user,
                domain__iexact=project.domain_name  # ✅ Case-insensitive
            ).first()

            if trial_record:
                trial_record.trial_used = True
                trial_record.save()

        logger.info(f"✅ SEO analysis COMPLETED | run_id={run_id}")

    except Exception:
        logger.exception("🔥 Background SEO analysis FAILED")

        progress = SEOAnalysisProgress.objects(
            user_id=user_id,
            run_id=str(run_id)
        ).first()

        if progress:
            progress.status = "failed"
            progress.error_message = "SEO analysis crashed"
            progress.save()




# ===============================
# ✅ NEW: SUBSCRIPTION & TRIAL GATES
# ===============================

@api_view(["POST"])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def check_seo_eligibility(request):
    """
    Check if user is eligible to run SEO analysis.
    
    Flow:
    1. If user has ACTIVE SUBSCRIPTION → Allow (full_access=True)
    2. If NO subscription:
       a. Check if trial already used for ANY domain in this account
       b. If NOT used → Offer $0.99 trial (trial_eligible=True)
       c. If USED → Block (trial_used=True)
    
    Returns:
    {
        "has_subscription": bool,
        "trial_eligible": bool,
        "trial_used": bool,
        "message": str
    }
    """
    project_id = request.data.get("project_id")
    
    if not project_id:
        return Response({"error": "project_id required"}, status=400)
    
    project, err = _get_project_for_user(request.user, project_id)
    if err:
        return err
    
    # 1. Check if user has active subscription (Razorpay or Google Play)
    active_plan = UserPlan.objects.filter(user=request.user, active=True).first()
    
    # Check Google Play Subscription too
    has_gp_sub = False
    try:
        gp_sub = GooglePlaySubscription.objects.filter(user=request.user, status="ACTIVE").latest("updated_at")
        if gp_sub.is_active():
            has_gp_sub = True
    except GooglePlaySubscription.DoesNotExist:
        pass

    if active_plan or has_gp_sub:
        return Response({
            "status": "success",
            "has_subscription": True,
            "trial_eligible": False,
            "trial_used": False,
            "message": "User has active subscription - full access"
        }, status=200)
    
    # 2. No subscription - check trial eligibility
    from .models import SEOTrial
    
    domain = project.domain_name
    
    # ✅ FIX: Check if trial has EVER been used on this account (any domain)
    any_trial_used = SEOTrial.objects.filter(
        user=request.user,
        trial_used=True
    ).exists()

    if any_trial_used:
        logger.info(f"🚫 User {request.user.id} already used a trial on this account.")
        return Response({
            "status": "success",
            "has_subscription": False,
            "trial_eligible": False,
            "trial_used": True,
            "message": "Trial already used for this account"
        }, status=200)
    
    # Check if a trial record exists for THIS domain (even if not used yet)
    trial_record = SEOTrial.objects.filter(
        user=request.user,
        domain__iexact=domain
    ).first()
    
    logger.info(f"🔍 Trial record for '{domain}': {trial_record}")
    
    # Trial not used yet on this account
    return Response({
        "status": "success",
        "has_subscription": False,
        "trial_eligible": True,
        "trial_used": False,
        "message": "User eligible for free trial"
    }, status=200)


@api_view(["POST"])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def initiate_seo_trial_payment(request):
    """
    Initiate $0.99 trial payment for SEO analysis.
    
    This endpoint creates a Razorpay order for the trial.
    
    Request:
    {
        "project_id": int,
        "page_id": int (optional - the specific page to analyze in trial)
    }
    
    Response:
    {
        "order_id": str,
        "amount": 0.99,
        "currency": "USD",
        "message": "Trial payment initiated"
    }
    """
    project_id = request.data.get("project_id")
    page_id = request.data.get("page_id")
    
    if not project_id:
        return Response({"error": "project_id required"}, status=400)
    
    project, err = _get_project_for_user(request.user, project_id)
    if err:
        return err
    
    from .models import SEOTrial
    
    domain = project.domain_name
    
    # ✅ Check if trial already used ANYWHERE on this account
    any_trial_used = SEOTrial.objects.filter(
        user=request.user,
        trial_used=True
    ).exists()
    
    if any_trial_used:
        return Response({
            "error": "Trial already used for this account",
            "error_code": "TRIAL_ALREADY_USED"
        }, status=403)
    
    # Check if trial record exists for this domain (payment retry scenario)
    trial_record = SEOTrial.objects.filter(
        user=request.user,
        domain__iexact=domain
    ).first()
    
    # If trial record exists (but not used yet), reuse it; otherwise create new
    if not trial_record:
        # Create new trial record with normalized domain
        trial_record = SEOTrial.objects.create(
            user=request.user,
            domain=domain,
            project=project,
            trial_page_id=page_id,
            payment_status="pending",
            amount=0.99,
        )
        logger.info(f"✅ Created new trial record: trial_id={trial_record.id}, domain={domain}")
    else:
        # Update existing trial record (payment retry scenario)
        trial_record.trial_page_id = page_id
        trial_record.payment_status = "pending"
        trial_record.save()
        logger.info(f"✅ Updated existing trial record: trial_id={trial_record.id}, domain={domain}")
    
    try:
        # Create Razorpay order for $0.99 trial
        client = razorpay.Client(
            auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET)
        )
        
        # ✅ Get exchange rate for conversion
        exchange_rate = get_exchange_rate_usd_to_inr()
        amount_usd = 0.99
        amount_inr = round(amount_usd * exchange_rate, 2)
        amount_paise = int(amount_inr * 100)  # Convert INR to paise
        
        order_data = {
            "amount": amount_paise,
            "currency": "INR",  # ✅ Must use INR for Indian payments
            "receipt": f"trial_{trial_record.id}_{int(timezone.now().timestamp())}",
            "payment_capture": 1,
            "notes": {
                "trial_id": str(trial_record.id),
                "user_id": str(request.user.id),
                "project_id": str(project_id),
                "domain": domain,
                "page_id": str(page_id) if page_id else "not_specified",
            }
        }
        
        order = client.order.create(data=order_data)
        
        trial_record.payment_id = order["id"]
        trial_record.payment_status = "pending"
        trial_record.save()
        
        logger.info(f"Created Razorpay order for trial: trial_id={trial_record.id}, order_id={order['id']}")
        
        return Response({
            "status": "success",
            "order_id": order["id"],
            "amount": amount_usd,  # ✅ Return USD amount
            "amount_inr": amount_inr,  # ✅ Return INR amount
            "exchange_rate": exchange_rate,  # ✅ Return exchange rate
            "currency": "USD",
            "razorpay_amount": order["amount"],
            "key": settings.RAZORPAY_KEY_ID,
            "message": "Trial payment initiated - proceed to payment"
        }, status=200)
        
    except Exception as e:
        logger.error(f"Error creating trial payment order: {e}")
        return Response({
            "error": f"Failed to create payment order: {str(e)}",
            "error_code": "PAYMENT_ORDER_CREATION_FAILED"
        }, status=500)


@api_view(["POST"])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def verify_seo_trial_payment(request):
    """
    Verify and complete SEO trial payment.
    
    Called after successful Razorpay payment.
    Marks trial as paid and allows SEO analysis to proceed.
    
    Request:
    {
        "order_id": str,
        "payment_id": str,
        "signature": str,
        "project_id": int,
        "amount": float (USD amount),
        "exchange_rate": float (USD to INR rate used)
    }
    """
    order_id = request.data.get("order_id")
    payment_id = request.data.get("payment_id")
    signature = request.data.get("signature")
    project_id = request.data.get("project_id")
    amount_usd = float(request.data.get("amount", 0.99))
    exchange_rate_used = float(request.data.get("exchange_rate", 83.0))
    
    if not all([order_id, payment_id, signature, project_id]):
        return Response({
            "error": "order_id, payment_id, signature, and project_id required"
        }, status=400)
    
    # ✅ NEW: Route through internal verification function for consistency
    return _verify_seo_trial_payment_internal(
        request,
        payment_id=payment_id,
        order_id=order_id,
        signature=signature,
        amount_usd=amount_usd,
        exchange_rate_used=exchange_rate_used,
        project_id=project_id,
        page_url=None  # Frontend can optionally pass trial_page_url
    )


@api_view(["POST"])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def run_seo_analysis(request):
    """
    Starts SEO analysis in the background.
    Returns immediately with a 202 Accepted status and run_id.
    The actual analysis happens asynchronously in a background thread.
    
    ✅ NEW: Applies trial restrictions
    - Trial users can only analyze 1 page
    - Trial users can only analyze the specific trial page
    - Subscription users can analyze multiple pages
    """
    project_id = request.data.get("project_id")
    keyword = request.data.get("keyword", "")
    location = request.data.get("location", "US")
    language = request.data.get("language", "en")

    if not project_id:
        return Response({"error": "project_id required"}, status=400)

    project, err = _get_project_for_user(request.user, project_id)
    if err:
        return err
    
    # ✅ VALIDATION: Ensure a keyword is provided (either in request or in project)
    if not keyword or keyword.strip() == "":
        keyword = project.keyword or ""
    
    if not keyword or keyword.strip() == "":
        return Response(
            {
                "status": "error",
                "error_code": "NO_KEYWORD",
                "message": "A keyword must be provided either in the request or set in the project settings"
            },
            status=400
        )

    selected_pages = project.website_pages.filter(selected_for_analysis=True)
    selected_count = selected_pages.count()

    if selected_count == 0:
        return Response(
            {"status": "error", "message": "No pages selected for analysis"},
            status=400,
        )

    # ✅ NEW: Check subscription & apply trial restrictions
    from .models import SEOTrial
    
    active_plan = UserPlan.objects.filter(user=request.user, active=True).first()
    
    if not active_plan:
        # No subscription - check trial
        # ✅ FIX: Check if trial was already USED ANYWHERE in this account
        any_trial_used = SEOTrial.objects.filter(
            user=request.user,
            trial_used=True
        ).exists()
        
        if any_trial_used:
            # Trial already used - cannot proceed
            return Response({
                "status": "error",
                "error_code": "TRIAL_ALREADY_USED",
                "message": "You've already used your one-time trial for this account. Please subscribe to continue.",
                "has_subscription": False,
                "trial_eligible": False,
                "trial_used": True
            }, status=403)
        
        # Trial not yet used - restrict to 1 page
        if selected_count > 1:
            return Response({
                "status": "error",
                "error_code": "TRIAL_PAGE_LIMIT",
                "message": f"Trial allows analysis of only 1 page. You selected {selected_count} pages.",
                "max_pages_for_trial": 1,
                "selected_pages": selected_count
            }, status=400)
        
        # ✅ Ensure SEOTrial record exists for this domain so we can mark it used later
        domain = project.domain_name
        trial_record, created = SEOTrial.objects.get_or_create(
            user=request.user,
            domain__iexact=domain,
            defaults={
                'domain': domain,
                'project': project,
                'trial_used': False,
                'payment_status': 'completed', # Mark as completed since it's free
                'amount': 0.00
            }
        )
        if not created and not trial_record.trial_used:
             trial_record.payment_status = 'completed'
             trial_record.amount = 0.00
             trial_record.save()
    
    # ✅ Deduct credits for subscription users, trial users don't consume credits
    if active_plan:
        total_cost = COST_DOMAIN_LEVEL + (selected_count * COST_PAGE_LEVEL)
        ok, remaining, err = safe_deduct_credits(request.user, total_cost)

        if not ok:
            return Response(
                {
                    "status": "error",
                    "error_code": err,
                    "message": f"Not enough credits. Need {total_cost}, have {remaining}",
                },
                status=403,
            )
    else:
        # Trial user - no credit deduction
        total_cost = 0
        remaining = 0

    # Generate unique run_id for this analysis run
    run_id = str(uuid.uuid4())

    # Create progress tracker in MongoDB
    try:
        from payments.mongodb_models import SEOAnalysisProgress
        # NOTE: SEOAnalysisProgress does not have 'keyword'/'location' fields; only create with supported fields
        progress = SEOAnalysisProgress(
            user_id=request.user.id,
            project_id=project.id,
            run_id=run_id,
            status="queued",
            total_endpoints=14 + (8 * selected_count),  # 6 domain + 8*pages
            pending_results=[],
            is_trial_run=not bool(active_plan),  # ✅ Mark if this is a trial run
        )
        progress.save()
        logger.info(f"Created progress tracker for run_id={run_id}")
    except Exception as e:
        logger.warning(f"Could not create progress tracker: {e}")
        # Attempt a minimal fallback so the frontend polling endpoint does not immediately return 404
        try:
            fallback = SEOAnalysisProgress(
                user_id=request.user.id,
                project_id=project.id,
                run_id=run_id,
                status='queued',
                total_endpoints=14 + (8 * selected_count),
            )
            fallback.save()
            logger.info(f"Created fallback progress tracker for run_id={run_id}")
        except Exception as e2:
            logger.error(f"Failed to create fallback progress tracker: {e2}")

    # Spawn background thread to perform analysis (don't wait for it)
    analysis_thread = threading.Thread(
        target=_perform_seo_analysis_in_background,
        args=(request.user.id, project_id, run_id, keyword, location, language, not bool(active_plan)),
        daemon=True,
    )
    analysis_thread.start()
    logger.info(f"Spawned background analysis thread for run_id={run_id}")

    # Return immediately with run_id (202 Accepted)
    return Response(
        {
            "status": "accepted",
            "run_id": run_id,
            "project_id": str(project.id),
            "keyword": keyword or project.keyword or "",
            "location": location,
            "pages_to_analyze": selected_count,
            "domain_cost": COST_DOMAIN_LEVEL,
            "per_page_cost": COST_PAGE_LEVEL,
            "total_cost": total_cost,
            "remaining_credits": remaining,
            "message": "Analysis started in background. Check progress via polling endpoint.",
        },
        status=202,
    )


@api_view(["GET"])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def get_analysis_progress(request, run_id):
    """
    Get the progress of an ongoing SEO analysis by run_id.
    """

    try:
        from payments.mongodb_models import (
            SEOAnalysisProgress,
            DomainLevelSEOResult,
            PageLevelSEOResult,
        )

        run_id = str(run_id)  # 🔥 CRITICAL FIX

        # -------------------------------
        # Progress tracker
        # -------------------------------
        progress = SEOAnalysisProgress.objects(
            user_id=request.user.id,
            run_id=run_id
        ).first()

        # ⛔ Do NOT return 404 — analysis may still be starting
        if not progress:
            return Response(
                {
                    "status": "queued",
                    "run_id": run_id,
                    "progress_percentage": 0,
                    "total_endpoints": 0,
                    "completed_endpoints": 0,
                },
                status=200,
            )

        response_data = {
            "run_id": run_id,
            "status": progress.status,
            "progress_percentage": progress.progress_percentage,
            "total_endpoints": progress.total_endpoints,
            "completed_endpoints": progress.completed_endpoints,
            "error_message": progress.error_message or "",
        }

        # -------------------------------
        # Domain-level results
        # -------------------------------
        domain_result = DomainLevelSEOResult.objects(
            user_id=request.user.id,
            run_id=run_id
        ).first()

        if domain_result:
            response_data["domain_level_results"] = {
                "technical_audit": domain_result.technical_audit or {},
                "domain_authority": domain_result.domain_authority or {},
                "backlink_overview": domain_result.backlink_overview or {},
                "website_traffic": domain_result.website_traffic or {},
                "serp_data": domain_result.serp_data or {},
                "robots_txt": domain_result.robots_txt or {},
            }
        else:
            response_data["domain_level_results"] = {}

        # -------------------------------
        # Page-level results (lightweight)
        # -------------------------------
        page_results = PageLevelSEOResult.objects(
            user_id=request.user.id,
            run_id=run_id
        )

        response_data["page_results"] = [
            {
                "page_id": p.website_page_id,
                "url": p.url,
                "status": p.status,
            }
            for p in page_results
        ]

        return Response(response_data, status=200)

    except Exception as e:
        logger.error(f"Error getting analysis progress: {e}")
        return Response(
            {
                "status": "error",
                "message": "Failed to fetch analysis progress",
            },
            status=500,
        )


@api_view(["GET"])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def get_domain_level_seo_results(request, project_id):
    """
    Fetch latest domain-level SEO results for a project.
    """

    project, err = _get_project_for_user(request.user, project_id)
    if err:
        return err

    try:
        domain_result = DomainLevelSEOResult.objects(
            user_id=request.user.id,
            project_id=project.id
        ).order_by("-created_at").first()
    except Exception as e:
        logger.error(f"Error fetching domain-level results: {e}")
        return Response(
            {
                "status": "error",
                "message": "Failed to fetch domain-level SEO results",
            },
            status=500,
        )

    if not domain_result:
        return Response(
            {
                "status": "error",
                "message": "Domain-level SEO results not found. Run analysis first.",
            },
            status=404,
        )

    # Helper to ensure frontend-safe fields
    def safe_field(value):
        return value if value is not None else {"status": "pending"}

    return Response(
        {
            "status": "success",
            "project_id": str(project.id),
            "domain": domain_result.domain,
            "analysis_status": domain_result.status,
            "domain_level_results": {
                "technical_audit": safe_field(domain_result.technical_audit),
                "domain_authority": safe_field(domain_result.domain_authority),
                "backlink_overview": safe_field(domain_result.backlink_overview),
                "website_traffic": safe_field(domain_result.website_traffic),
                "serp_data": safe_field(domain_result.serp_data),
                "robots_txt": safe_field(domain_result.robots_txt),
            },
            "created_at": domain_result.created_at.isoformat()
            if domain_result.created_at
            else None,
            "updated_at": domain_result.updated_at.isoformat()
            if domain_result.updated_at
            else None,
        },
        status=200,
    )



@api_view(["GET"])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def get_seo_analysis_results_combined(request, project_id):
    """
    Get combined domain-level + paginated page-level SEO results.
    
    Query parameters:
    - page: Page number (default: 1)
    - page_size: Items per page (default: 10, max: 50)
    - page_id: Optional filter for specific page ID (website_page_id)
    - website_page_id: Optional filter for specific page ID (alternative parameter name)
    """

    project, err = _get_project_for_user(request.user, project_id)
    if err:
        return err

    # ----------------------------
    # Pagination params (SAFE)
    # ----------------------------
    try:
        page = max(1, int(request.query_params.get("page", 1)))
        page_size = max(1, min(50, int(request.query_params.get("page_size", 10))))
    except ValueError:
        return Response(
            {"status": "error", "message": "Invalid pagination parameters"},
            status=400,
        )

    # ----------------------------
    # Optional page filter
    # ----------------------------
    filter_page_id = request.query_params.get("page_id") or request.query_params.get("website_page_id")
    
    # Ignore "null" string that might be passed from frontend
    if filter_page_id == "null" or filter_page_id == "None" or not filter_page_id:
        filter_page_id = None
    
    if filter_page_id:
        logger.info(f"Filtering page-level results for page_id: {filter_page_id}")

    # ----------------------------
    # Domain-level results (LATEST)
    # ----------------------------
    domain_level_results = {}

    try:
        domain_result = (
            DomainLevelSEOResult.objects(
                user_id=request.user.id,
                project_id=project.id,
            )
            .order_by("-created_at")
            .first()
        )

        def safe_field(value):
            return value if value is not None else {"status": "pending"}

        if domain_result:
            domain_level_results = {
                "technical_audit": safe_field(domain_result.technical_audit),
                "domain_authority": safe_field(domain_result.domain_authority),
                "backlink_overview": safe_field(domain_result.backlink_overview),
                "website_traffic": safe_field(domain_result.website_traffic),
                "serp_data": safe_field(domain_result.serp_data),
                "robots_txt": safe_field(domain_result.robots_txt),
            }

    except Exception as e:
        logger.warning(f"Error fetching domain-level results: {e}")
        domain_level_results = {}

    # ----------------------------
    # Page-level results (PAGINATED)
    # ----------------------------
    try:
        # Build the query
        query_filters = {
            "project_id": project.id,
            "user_id": request.user.id,
        }
        
        # Add page_id filter if provided
        if filter_page_id:
            # Try to match by website_page_id (converting to string for comparison)
            query_filters["website_page_id"] = str(filter_page_id)
        
        page_results_query = (
            PageLevelSEOResult.objects(**query_filters)
            .order_by("-updated_at")
        )

        total_count = page_results_query.count()

        # If filtering by page_id, don't paginate - return all matching results
        if filter_page_id:
            page_results_data = page_results_query
            page = 1
            page_size = total_count if total_count > 0 else 10
        else:
            start = (page - 1) * page_size
            page_results_data = page_results_query.skip(start).limit(page_size)

        page_results = []
        for page_result in page_results_data:
            page_results.append(
                {
                    "page_id": page_result.website_page_id,
                    "mongodb_id": str(page_result.id),  # for AI suggestions
                    "url": page_result.url,
                    "title": page_result.title or "N/A",
                    "page_level_results": {
                        "seo_content_analysis": page_result.seo_content_analysis,
                        "readability_score": page_result.readability_score,
                        "canonical": page_result.canonical,
                        "headings": page_result.headings,
                        "helpful_content": page_result.helpful_content,
                        "keyword_suggestions": page_result.keyword_suggestions,
                        "keyword_density": page_result.keyword_density,
                        "pwa_audit": page_result.pwa_audit,
                        "image_analysis": page_result.image_analysis,
                        "meta_description": page_result.meta_description,
                        "word_count": page_result.word_count,
                        "internal_links": page_result.internal_links,
                        "title_tag": page_result.title_tag,
                    },
                    "status": page_result.status,
                    "analyzed_at": (
                        page_result.updated_at.isoformat()
                        if page_result.updated_at
                        else None
                    ),
                }
            )

    except Exception as e:
        logger.warning(f"Error fetching page-level results: {e}")
        total_count = 0
        page_results = []

    # ----------------------------
    # Final response
    # ----------------------------
    return Response(
        {
            "status": "success",
            "project_id": str(project.id),
            "domain_level_results": domain_level_results,
            "page_results": page_results,
            "pagination": {
                "total_items": total_count,
                "current_page": page,
                "page_size": page_size,
                "total_pages": (total_count + page_size - 1) // page_size,
            },
            "filtered_by_page_id": filter_page_id,  # Indicate if results were filtered
        },
        status=200,
    )



@api_view(["GET"])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def get_individual_seo_result(request, project_id, endpoint):
    """
    Fetch a single SEO endpoint result (domain-level or page-level).
    """

    project, err = _get_project_for_user(request.user, project_id)
    if err:
        return err

    endpoint = endpoint.strip().lower()
    page_id = request.query_params.get("page_id")

    # ----------------------------
    # Endpoint registry
    # ----------------------------
    domain_endpoints = {
        "technical_audit",
        "domain_authority",
        "backlink_overview",
        "website_traffic",
        "serp_data",
        "robots_txt",
    }

    page_endpoints = {
        "seo_content_analysis",
        "readability_score",
        "canonical",
        "headings",
        "helpful_content",
        "keyword_suggestions",
        "keyword_density",
        "pwa_audit",
    }

    # ----------------------------
    # DOMAIN-LEVEL ENDPOINTS
    # ----------------------------
    if endpoint in domain_endpoints:
        try:
            domain_result = (
                DomainLevelSEOResult.objects(
                    user_id=request.user.id,
                    project_id=project.id,
                )
                .order_by("-created_at")
                .first()
            )
        except Exception as e:
            logger.error(f"DomainLevelSEOResult query failed: {e}")
            return Response(
                {
                    "status": "error",
                    "message": "Failed to fetch domain-level SEO results",
                },
                status=500,
            )

        if not domain_result:
            return Response(
                {
                    "status": "error",
                    "message": "Domain-level SEO results not found. Run analysis first.",
                },
                status=404,
            )

        endpoint_data = getattr(domain_result, endpoint, None)

        if endpoint_data is None:
            endpoint_data = {"status": "pending"}

        return Response(
            {
                "status": "success",
                "endpoint": endpoint,
                "scope": "domain",
                "domain": domain_result.domain,
                "data": endpoint_data,
                "analysis_status": domain_result.status,
            },
            status=200,
        )

    # ----------------------------
    # PAGE-LEVEL ENDPOINTS
    # ----------------------------
    if endpoint in page_endpoints:
        try:
            if page_id:
                page_result = PageLevelSEOResult.objects(
                    user_id=request.user.id,
                    project_id=project.id,
                    website_page_id=str(page_id),
                ).first()
            else:
                page_result = (
                    PageLevelSEOResult.objects(
                        user_id=request.user.id,
                        project_id=project.id,
                    )
                    .order_by("-updated_at")
                    .first()
                )
        except Exception as e:
            logger.error(f"PageLevelSEOResult query failed: {e}")
            return Response(
                {
                    "status": "error",
                    "message": "Failed to fetch page-level SEO results",
                },
                status=500,
            )

        if not page_result:
            return Response(
                {
                    "status": "error",
                    "message": (
                        f"Results not found for page {page_id}"
                        if page_id
                        else "No page-level SEO results found"
                    ),
                },
                status=404,
            )

        endpoint_data = getattr(page_result, endpoint, None)

        if endpoint_data is None:
            endpoint_data = {"status": "pending"}

        return Response(
            {
                "status": "success",
                "endpoint": endpoint,
                "scope": "page",
                "page_id": page_result.website_page_id,
                "url": page_result.url,
                "data": endpoint_data,
                "analysis_status": page_result.status,
            },
            status=200,
        )

    # ----------------------------
    # UNKNOWN ENDPOINT
    # ----------------------------
    return Response(
        {
            "status": "error",
            "message": f"Unknown endpoint: {endpoint}",
        },
        status=400,
    )



@api_view(["GET"])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def get_seo_analysis_results(request, project_id):
    project, err = _get_project_for_user(request.user, project_id)
    if err:
        return err

    try:
        page = max(1, int(request.query_params.get("page", 1)))
        page_size = max(1, min(50, int(request.query_params.get("page_size", 10))))
    except ValueError:
        return Response({"status": "error", "message": "Invalid pagination"}, status=400)

    analyzed_pages = project.website_pages.filter(
        seo_analysis_status="completed"
    ).order_by("-updated_at")

    total_count = analyzed_pages.count()

    start = (page - 1) * page_size
    pages = analyzed_pages[start : start + page_size]

    results = []
    for p in pages:
        result_data = p.seo_analysis_result or {}

        results.append({
            "page_id": str(p.id),
            "url": p.url,
            "title": p.title or "N/A",
            "overall_score": result_data.get("page_score", 0),
            "status": p.seo_analysis_status,
            "analyzed_at": p.updated_at.isoformat() if p.updated_at else None,
            "full_result": result_data,
        })

    return Response({
        "status": "success",
        "total_results": total_count,
        "page": page,
        "page_size": page_size,
        "total_pages": (total_count + page_size - 1) // page_size,
        "results": results,
    }, status=200)


@api_view(["GET"])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def get_seo_analysis_runs(request, project_id):
    project, err = _get_project_for_user(request.user, project_id)
    if err:
        return err

    try:
        page = max(1, int(request.query_params.get("page", 1)))
        page_size = max(1, min(50, int(request.query_params.get("page_size", 10))))
    except ValueError:
        return Response({"status": "error", "message": "Invalid pagination"}, status=400)

    run_id = request.query_params.get("run_id")
    if run_id:
        run_id = str(run_id)

    try:
        qs = DomainLevelSEOResult.objects(
            user_id=request.user.id,
            project_id=project.id,
            **({"run_id": run_id} if run_id else {})
        ).order_by("-created_at")

        total_runs = qs.count()
        runs_data = qs.skip((page - 1) * page_size).limit(page_size)

        runs = []
        for domain_run in runs_data:
            page_results = PageLevelSEOResult.objects(
                user_id=request.user.id,
                project_id=project.id,
                run_id=domain_run.run_id
            )

            statuses = list(page_results.distinct("status"))
            if "failed" in statuses:
                page_status = "partial" if "completed" in statuses else "failed"
            elif "partial" in statuses:
                page_status = "partial"
            else:
                page_status = "completed"

            runs.append({
                "run_id": domain_run.run_id,
                "created_at": domain_run.created_at.isoformat() if domain_run.created_at else None,
                "pages_analyzed": page_results.count(),
                "domain_level_status": domain_run.status,
                "page_level_status": page_status,
                "domain": domain_run.domain,
            })

        return Response({
            "status": "success",
            "project_id": str(project.id),
            "runs": runs,
            "total_runs": total_runs,
            "page": page,
            "page_size": page_size,
            "total_pages": (total_runs + page_size - 1) // page_size,
        }, status=200)

    except Exception as e:
        logger.error(f"Error fetching SEO runs: {e}")
        return Response({"status": "error", "message": "Failed to fetch SEO runs"}, status=500)


@api_view(["GET"])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def get_seo_run_details(request, project_id, run_id):
    project, err = _get_project_for_user(request.user, project_id)
    if err:
        return err

    run_id = str(run_id)

    try:
        page = max(1, int(request.query_params.get("page", 1)))
        page_size = max(1, min(50, int(request.query_params.get("page_size", 10))))
    except ValueError:
        return Response({"status": "error", "message": "Invalid pagination"}, status=400)

    try:
        domain_result = DomainLevelSEOResult.objects(
            user_id=request.user.id,
            project_id=project.id,
            run_id=run_id,
        ).first()

        if not domain_result:
            return Response({
                "status": "error",
                "message": f"No results found for run_id {run_id}",
            }, status=404)

        page_qs = PageLevelSEOResult.objects(
            user_id=request.user.id,
            project_id=project.id,
            run_id=run_id,
        ).order_by("-created_at")

        total_items = page_qs.count()
        page_data = page_qs.skip((page - 1) * page_size).limit(page_size)

        def safe(v):
            return v if v is not None else {"status": "pending"}

        page_results = [{
            "_id": str(p.id),
            "page_id": p.website_page_id,
            "url": p.url,
            "page_level_results": {
                "seo_content_analysis": safe(p.seo_content_analysis),
                "readability_score": safe(p.readability_score),
                "canonical": safe(p.canonical),
                "headings": safe(p.headings),
                "helpful_content": safe(p.helpful_content),
                "keyword_suggestions": safe(p.keyword_suggestions),
                "keyword_density": safe(p.keyword_density),
                "pwa_audit": safe(p.pwa_audit),
            },
            "status": p.status,
            "analyzed_at": p.created_at.isoformat() if p.created_at else None,
        } for p in page_data]

        return Response({
            "status": "success",
            "project_id": str(project.id),
            "run_id": run_id,
            "created_at": domain_result.created_at.isoformat() if domain_result.created_at else None,
            "domain_level_results": {
                "technical_audit": safe(domain_result.technical_audit),
                "domain_authority": safe(domain_result.domain_authority),
                "backlink_overview": safe(domain_result.backlink_overview),
                "website_traffic": safe(domain_result.website_traffic),
                "serp_data": safe(domain_result.serp_data),
                "robots_txt": safe(domain_result.robots_txt),
            },
            "page_results": page_results,
            "pagination": {
                "total_items": total_items,
                "current_page": page,
                "page_size": page_size,
                "total_pages": (total_items + page_size - 1) // page_size,
            },
        }, status=200)

    except Exception as e:
        logger.error(f"Error fetching run details: {e}")
        return Response({"status": "error", "message": "Failed to fetch run details"}, status=500)


# ============================================================
# ✅ NEW ENDPOINT: Get all previously selected pages with their stored results
# ============================================================
@api_view(["GET"])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def get_previous_selected_pages_with_results(request, project_id):
    """
    Retrieves all previously selected & analyzed pages with their stored results.
    Used by project tile arrow click to show previous analysis results.
    
    Returns:
        - List of pages with:
          - Page ID, URL, title
          - Domain-level SEO results (technical_audit, domain_authority, etc.)
          - Page-level SEO results (seo_content_analysis, headings, etc.)
    
    Example: GET /api/payments/projects/<project_id>/previous-pages-with-results/
    """
    try:
        project, err = _get_project_for_user(request.user, project_id)
        if err:
            return err
        
        # Get pagination params
        page = max(1, int(request.query_params.get("page", 1)))
        page_size = max(1, min(100, int(request.query_params.get("page_size", 10))))
        
        # Get all pages that have been selected for analysis or have results
        analyzed_pages = project.website_pages.filter(
            seo_analysis_status="completed"
        ).order_by("-updated_at")
        
        total_count = analyzed_pages.count()
        
        start = (page - 1) * page_size
        pages = analyzed_pages[start : start + page_size]
        
        pages_data = []
        for p in pages:
            page_data = {
                "page_id": str(p.id),
                "url": p.url,
                "title": p.title or "Untitled",
                "meta_description": p.meta_description or "",
                "seo_analysis_status": p.seo_analysis_status,
                "updated_at": p.updated_at.isoformat() if p.updated_at else None,
                
                # Domain-level results (shared across all pages in a run)
                "domain_level": {
                    "status": p.domain_level_status,
                    "results": p.domain_level_results or {}
                },
                
                # Page-level results (specific to this page)
                "page_level": {
                    "status": p.page_level_status,
                    "results": p.page_level_results or {}
                },
                
                # Legacy field for backward compatibility
                "legacy_result": p.seo_analysis_result or {}
            }
            pages_data.append(page_data)
        
        logger.info(
            f"✅ Retrieved {len(pages_data)} previous analyzed pages "
            f"for project_id={project_id}, page={page}, page_size={page_size}"
        )
        
        return Response({
            "status": "success",
            "project_id": project_id,
            "total_count": total_count,
            "page": page,
            "page_size": page_size,
            "total_pages": (total_count + page_size - 1) // page_size,
            "pages": pages_data,
        }, status=200)
    
    except Exception as e:
        logger.error(f"❌ Error retrieving previous pages: {e}")
        return Response({
            "status": "error",
            "message": f"Failed to retrieve previous pages: {str(e)}"
        }, status=500)


# ============================================================
# Get single page results by page ID
# ============================================================
@api_view(["GET"])
@authentication_classes([FirebaseAuthentication])
@permission_classes([IsAuthenticated])
def get_page_seo_results_by_id(request, project_id, page_id):
    """
    Retrieves SEO analysis results for a specific page by ID.
    
    Returns:
        - Page details with domain-level and page-level results
    
    Example: GET /api/payments/projects/<project_id>/pages/<page_id>/results/
    """
    try:
        project, err = _get_project_for_user(request.user, project_id)
        if err:
            return err
        
        # Get the page
        try:
            page = WebsitePage.objects.get(id=page_id, project=project)
        except WebsitePage.DoesNotExist:
            return Response({
                "status": "error",
                "message": f"Page with ID {page_id} not found"
            }, status=404)
        
        page_data = {
            "page_id": str(page.id),
            "url": page.url,
            "title": page.title or "Untitled",
            "meta_description": page.meta_description or "",
            "seo_analysis_status": page.seo_analysis_status,
            "updated_at": page.updated_at.isoformat() if page.updated_at else None,
            
            # Domain-level results
            "domain_level": {
                "status": page.domain_level_status,
                "results": page.domain_level_results or {}
            },
            
            # Page-level results
            "page_level": {
                "status": page.page_level_status,
                "results": page.page_level_results or {}
            },
            
            # Legacy field
            "legacy_result": page.seo_analysis_result or {}
        }
        
        logger.info(f"✅ Retrieved results for page_id={page_id}, project_id={project_id}")
        
        return Response({
            "status": "success",
            "page": page_data
        }, status=200)
    
    except Exception as e:
        logger.error(f"❌ Error retrieving page results: {e}")
        return Response({
            "status": "error",
            "message": f"Failed to retrieve page results: {str(e)}"
        }, status=500)


# =====================================================================
# ⭐ GOOGLE PLAY SUBSCRIPTION APIS (NEW FLOW)
# =====================================================================

class VerifyGooglePlaySubscriptionView(APIView):
    """
    POST /api/google-play/verify-subscription/
    Initial verification of a new Google Play subscription purchase in Flutter.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        package_name = request.data.get("packageName")
        subscription_id = request.data.get("subscriptionId")
        purchase_token = request.data.get("purchaseToken")

        if not all([package_name, subscription_id, purchase_token]):
            return Response({"error": "Missing required fields"}, status=400)

        logger.info(f"VerifyGP: User {request.user.email} verifying {subscription_id}")

        # Call Google Publisher API via helper service
        subscription_data, error = GooglePlayService.verify_subscription(
            package_name, subscription_id, purchase_token
        )

        if error:
            logger.error(f"VerifyGP Error: {error}")
            return Response({"error": f"Verification failed: {error}"}, status=400)

        # Basic verification: check expiry time
        # Google API returns expiryTimeMillis as a string
        expiry_time_ms = subscription_data.get("expiryTimeMillis")
        
        if not expiry_time_ms:
            # Check for payment state if expiry time is missing (might be a new purchase)
            payment_state = subscription_data.get("paymentState") # 1 = received
            if payment_state != 1:
                return Response({"error": "Subscription not in active payment state"}, status=400)
            
            # If we don't have an expiry yet, assume 30 days from now for safety,
            # but RTDN will update this shortly.
            expiry_date = timezone.now() + timedelta(days=30)
            is_active = True
        else:
            expiry_date = datetime.fromtimestamp(int(expiry_time_ms) / 1000.0, tz=dt_timezone.utc)
            is_active = expiry_date > timezone.now()

        # ✅ NEW: Acknowledge subscription if not already acknowledged
        # If acknowledgementState is 0, we MUST acknowledge it or it will be refunded.
        if is_active and subscription_data.get("acknowledgementState") == 0:
            logger.info(f"VerifyGP: Acknowledging subscription {subscription_id} for {request.user.email}")
            ack_ok, ack_err = GooglePlayService.acknowledge_subscription(
                package_name, subscription_id, purchase_token
            )
            if ack_err:
                logger.warning(f"VerifyGP: Acknowledgment failed (will retry on next verify or RTDN): {ack_err}")
            else:
                logger.info("VerifyGP: Acknowledgment successful.")

        # 🔄 Single Source of Truth: Store/Update GooglePlaySubscription record
        gp_sub, created = GooglePlaySubscription.objects.update_or_create(
            user=request.user,
            subscription_id=subscription_id,
            defaults={
                "purchase_token": purchase_token,
                "packageName": package_name,
                "status": "ACTIVE" if is_active else "INACTIVE",
                "expiry_time": expiry_date,
                "last_event": "INITIAL_VERIFICATION"
            }
        )

        if is_active:
            # Grant credits via UserPlan to ensure full feature access
            parts = subscription_id.lower().split('_')
            plan_name = parts[0].capitalize() # 'Lite'
            billing_cycle = parts[1] if len(parts) > 1 else "monthly"
            
            # Credit map (MUST match Razorpay flow)
            credit_map = {
                "lite monthly": 300,
                "standard monthly": 1250,
                "advanced monthly": 3000,
                "lite yearly": 3600,
                "standard yearly": 15000,
                "advanced yearly": 36000,
            }
            
            plan_key = f"{plan_name.lower()} {billing_cycle}"
            new_plan_credits = credit_map.get(plan_key, 300)
            
            # Carry over credits logic
            old_plan = UserPlan.objects.filter(user=request.user, active=True).order_by("-purchase_date").first()
            carried_credits = max(old_plan.credits_allowed - old_plan.credits_used, 0) if old_plan else 0
            if old_plan:
                old_plan.active = False
                old_plan.save()

            final_credits_total = carried_credits + new_plan_credits
            
            # ✅ 3-STAGE CREDIT ALLOCATION SYSTEM (Shared Logic)
            purchase_time = timezone.now()
            if final_credits_total <= 100:
                credits_allowed, pending_24h, pending_48h = final_credits_total, 0, 0
                unl_24h, unl_48h, is_locked = None, None, False
            elif final_credits_total <= 200:
                credits_allowed, pending_24h, pending_48h = 100, final_credits_total - 100, 0
                unl_24h, unl_48h, is_locked = purchase_time + timedelta(hours=24), None, True
            else:
                credits_allowed, pending_24h, pending_48h = 100, 100, final_credits_total - 200
                unl_24h, unl_48h = purchase_time + timedelta(hours=24), purchase_time + timedelta(hours=48)
                is_locked = True
            
            # Extract price if available from Google
            try:
                micros = int(subscription_data.get("priceAmountMicros", 0))
                amount_usd = micros / 1000000.0
                currency = subscription_data.get("priceCurrencyCode", "USD")
            except:
                amount_usd = 0
                currency = "USD"
            
            order_id = subscription_data.get("orderId", f"GPA.{uuid.uuid4().hex[:12].upper()}")
            exchange_rate = get_exchange_rate_usd_to_inr()
            amount_inr = round(amount_usd * exchange_rate if currency == "USD" else amount_usd, 2)

            # Create UserPlan
            new_plan = UserPlan.objects.create(
                user=request.user,
                plan_name=plan_name,
                credits_allowed=credits_allowed,
                pending_credits_24h=pending_24h,
                pending_credits_48h=pending_48h,
                unlock_at_24h=unl_24h,
                unlock_at_48h=unl_48h,
                is_locked=is_locked,
                credits_used=0,
                purchase_date=purchase_time,
                expiry_date=expiry_date,
                billing_cycle=billing_cycle,
                auto_renew=True,
                active=True,
                amount_usd=amount_usd,
                amount_inr=amount_inr,
                exchange_rate=exchange_rate
            )

            # Generate Invoice & Billing History
            invoice_id = f"INV-GP-{uuid.uuid4().hex[:8].upper()}"
            invoice_buffer = _generate_invoice_pdf(
                user=request.user,
                invoice_id=invoice_id,
                plan_name=plan_name,
                amount_inr=amount_inr,
                razorpay_payment_id=order_id, # Using orderId as reference
                new_plan_credits=new_plan_credits,
                carried_credits=carried_credits,
                final_credits_allowed=final_credits_total,
                billing_cycle=billing_cycle
            )

            billing = BillingHistory.objects.create(
                user=request.user,
                payment_id=order_id,
                invoice_id=invoice_id,
                service=f"Google Play: {plan_name}",
                amount_usd=amount_usd,
                amount_inr=amount_inr,
                billing_cycle=billing_cycle,
                credits=new_plan_credits,
                exchange_rate=exchange_rate,
                paid_at=timezone.now(),
            )
            billing.invoice_file.save(f"{invoice_id}.pdf", ContentFile(invoice_buffer.getvalue()))
            invoice_buffer.close()

            # 🔥 SEND PUSH NOTIFICATION
            try:
                from .fcm_notifications import FCMNotificationService
                FCMNotificationService.send_plan_purchased_notification(
                    user=request.user,
                    plan_name=plan_name,
                    billing_cycle=billing_cycle,
                    credits=final_credits_total,
                    purchase_date=timezone.now()
                )
            except Exception as e:
                logger.error(f"❌ Error sending GP purchase notification: {str(e)}")

            # Unlock messages
            msg24 = f"You will receive {pending_24h} more credits after 24h." if pending_24h > 0 else None
            msg48 = f"You will receive {pending_48h} more credits after 48h." if pending_48h > 0 else None

            logger.info(f"VerifyGP Success: status=ACTIVE, plan={plan_name}, order={order_id}")

            return Response({
                "status": "success",
                "is_active": True,
                "plan_name": plan_name,
                "amount": str(amount_usd),
                "total_credits": final_credits_total,
                "new_plan_credits": new_plan_credits,
                "previous_remaining_credits": carried_credits,
                "credits_available_now": credits_allowed,
                "remaining_credits": credits_allowed,
                "pending_credits_24h": pending_24h,
                "pending_credits_48h": pending_48h,
                "credit_message_24h": msg24,
                "credit_message_48h": msg48,
                "invoice_id": invoice_id,
                "expiry_time": expiry_date.isoformat(),
            })

        logger.info(f"VerifyGP: Subscription NOT active for {request.user.email} (expiry: {expiry_date})")
        return Response({
            "status": "success",
            "is_active": False,
            "expiry_time": expiry_date.isoformat(),
            "subscription_id": subscription_id
        })


class GooglePlayRTDNWebhookView(APIView):
    """
    POST /webhooks/google-play/rtdn/
    Receives Real-Time Developer Notifications (RTDN) from Google Pub/Sub PUSH subscription.
    """
    permission_classes = [AllowAny]

    def post(self, request):
        print("🔥 RTDN HIT 🔥")
        print("RAW DATA:", request.data)

        # 1. Extract payload
        message = request.data.get("message")
        if not message or "data" not in message:
            return Response({"error": "No data payload"}, status=400)

        try:
            decoded = base64.b64decode(message["data"]).decode("utf-8")
            payload = json.loads(decoded)
        except Exception as e:
            return Response({"error": f"Invalid payload: {str(e)}"}, status=400)

        # Check for test notification
        if "testNotification" in payload:
            print("✅ Received Test Notification")
            return Response({"status": "ok"})

        sub_notif = payload.get("subscriptionNotification")
        if not sub_notif:
            return Response({"status": "ignored", "reason": "No subscriptionNotification"}, status=200)

        notification_type = sub_notif.get("notificationType")
        purchase_token = sub_notif.get("purchaseToken")

        if not purchase_token:
            return Response({"status": "ignored", "reason": "No purchaseToken"}, status=200)

        print(f"🔔 RTDN Notification Type: {notification_type} for token {purchase_token[:10]}...")

        # 2. Logic based on Notification Type
        if notification_type == 4:  # REFUND
            self.revoke_access(purchase_token, "REFUNDED")
        elif notification_type == 12:  # REVOKED
            self.revoke_access(purchase_token, "REVOKED")
        elif notification_type in [3, 13]:  # CANCEL / EXPIRE
            self.deactivate_subscription(purchase_token, "CANCELED" if notification_type == 3 else "EXPIRED")
        elif notification_type == 5:  # ON_HOLD
            self.deactivate_subscription(purchase_token, "ON_HOLD")
        elif notification_type == 2:  # RENEW
            self.activate_subscription(purchase_token, "RENEWED")
        elif notification_type == 1:  # RECOVERED
            self.activate_subscription(purchase_token, "RECOVERED")

        return Response({"status": "ok"}, status=200)

    def revoke_access(self, token, reason):
        """Strict revocation: Inactive status + Zero Credits"""
        self._update_status(token, "INACTIVE", reason, strict=True)

    def deactivate_subscription(self, token, reason):
        """Mark inactive"""
        self._update_status(token, "INACTIVE", reason, strict=True)

    def activate_subscription(self, token, reason):
        """Mark active"""
        self._update_status(token, "ACTIVE", reason, strict=False)

    def _update_status(self, token, status, reason, strict=False):
        subscriptions = GooglePlaySubscription.objects.filter(purchase_token=token)
        if not subscriptions.exists():
            print(f"⚠️ RTDN: Subscription not found for token {token[:10]}...")
            return

        for sub in subscriptions:
            sub.status = status
            sub.last_event = reason
            sub.save()
            print(f"✅ GooglePlaySubscription {sub.subscription_id} updated to {status} ({reason})")

            # Update USER PLAN
            user = sub.user
            if status == "INACTIVE":
                # User instructions: subscription_active = false, api_access = false, credits = 0
                plans = UserPlan.objects.filter(user=user, active=True)
                for plan in plans:
                    plan.active = False
                    if strict:
                        # credits = 0 (set used = allowed)
                        plan.credits_used = plan.credits_allowed
                    plan.save()
                print(f"🚫 Access revoked for user {user.email}")
            
            elif status == "ACTIVE":
                # Find latest plan and reactivate
                plan = UserPlan.objects.filter(user=user).order_by('-purchase_date').first()
                if plan:
                    plan.active = True
                    plan.save()
                    print(f"🎉 Access restored for user {user.email}")


def delete_account_info(request):
    return HttpResponse(
        """
        <!DOCTYPE html>
        <html lang="en">
        <head>
            <meta charset="UTF-8">
            <title>Account Deletion</title>
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
        </head>
        <body style="font-family: Arial, sans-serif; padding: 24px; line-height: 1.6;">
            <h2>Account Deletion</h2>

            <p>
                This page explains how users can request deletion of their
                account and associated data for the SEO UP Rank app.
            </p>

            <h3>How to delete your account</h3>
            <ol>
                <li>Log in to the SEO UP Rank app</li>
                <li>Go to <strong>Profile → Delete Account</strong></li>
                <li>Confirm account deletion</li>
            </ol>

            <p>
                If you are unable to access the app, you may request account
                deletion by emailing us from your registered email address.
            </p>

            <p>
                <strong>Email:</strong> support@novarsis.ai
            </p>

            <p>
                Once verified, we will permanently delete your account and
                all associated personal data within <strong>7 days</strong>.
            </p>
        </body>
        </html>
        """,
        status=200
    )

