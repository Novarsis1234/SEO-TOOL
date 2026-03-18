from django.urls import path
from . import views
from .views import (
    create_project,
    list_projects,
    project_extra_info,
    delete_project,
    edit_project,
    credit_balance,
    save_device_token,
    check_keyword_ranking,
    run_scheduler,
    set_project_schedule,
    crawl_website,
    get_project_crawl_status,
    get_discovered_pages,
    select_pages_for_analysis,
    run_seo_analysis,
    get_analysis_progress,
    get_seo_analysis_results,
    get_domain_level_seo_results,
    get_seo_analysis_results_combined,
    get_individual_seo_result,
    get_seo_analysis_runs,
    get_seo_run_details,
    get_previous_selected_pages_with_results,
    get_page_seo_results_by_id,
    GetReportSettings,
    UpdateReportSettings,
    GenerateReportNow,
    CronSendReports,
    DownloadReportView,
    GenerateReportEnhanced,
    DownloadReportEnhanced,
    check_seo_eligibility,
    initiate_seo_trial_payment,
    verify_seo_trial_payment,
    VerifyGooglePlaySubscriptionView,
    GooglePlayRTDNWebhookView
)
# 15 dec changes(add views)
from payments.views_devices import (
    list_devices,
    remove_device,
    set_current_device,
    logout_device
)
from payments.views_login_history import(login_history,delete_login_history)
# Password reset views
from payments.views_forgot_password import (
    forgot_password_request,
    forgot_password_verify_otp,
    forgot_password_confirm,
)
# Change password view
from payments.views_changepassword import change_password
from payments.views_2fa import (
    send_2fa_code,
    verify_2fa_code,
    record_login,
    disable_2fa,
    get_2fa_status,
    send_enable_code,
    verify_enable_code,
    resend_code
)
# Profile management views
from payments.views_profile import (
    update_profile,
    update_profile,
    get_profile,
    delete_account
)
from payments import views_admin_tools

# Auth provider detection views
from payments.views_auth_provider import (
    store_auth_provider,
    get_auth_provider,
    check_login_method,
    can_reset_password
)


urlpatterns = [

    # ----------------------------------------------------
    # PAYMENT + BILLING
    # ----------------------------------------------------
    path("create-order/", views.create_order),
    path("verify-payment/", views.verify_payment),
    path("current-plan/", views.current_plan),
    path("billing-history/", views.get_billing_history),
    path("download-invoice/<str:invoice_id>/", views.download_invoice),


    # ----------------------------------------------------
    # CREDITS
    # ----------------------------------------------------
    path("deduct-credits/", views.deduct_credits),
    path("toggle-auto-renew/", views.toggle_auto_renew),
    path("update-billing-cycle/", views.update_billing_cycle),
    path("credit-balance/", credit_balance, name="credit_balance"),


    # ----------------------------------------------------
    # PROJECT CRUD
    # ----------------------------------------------------
    path("projects/", create_project),
    path("projects/list/", list_projects),
    path("project/<int:project_id>/extra-info/", project_extra_info),
    path("projects/delete/<int:project_id>/", delete_project),
    path("projects/edit/<int:project_id>/", edit_project),



    # ----------------------------------------------------
    # KEYWORD RANKING (New Feature)
    # ----------------------------------------------------
    # Manual keyword check (button click → 5 credits)
    path("keyword/check/", check_keyword_ranking),
    # Scheduler (cron job)
    path("scheduler/run/", run_scheduler),
    # Update project schedule
    path("project/<int:project_id>/schedule/", set_project_schedule),
    
    # -------- WEBSITE CRAWLER & SEO ANALYSIS FLOW --------
    path("projects/crawl/", crawl_website),
    path("projects/<int:project_id>/crawl-status/", get_project_crawl_status),
    path("projects/<int:project_id>/discovered-pages/", get_discovered_pages),
    path("projects/select-pages/", select_pages_for_analysis),
    
    # ✅ NEW: SEO SUBSCRIPTION & TRIAL GATES
    path("seo/check-eligibility/", check_seo_eligibility),
    path("seo/trial/initiate-payment/", initiate_seo_trial_payment),
    path("seo/trial/verify-payment/", verify_seo_trial_payment),
    
    path("projects/run-analysis/", run_seo_analysis),
    path("analysis-progress/<str:run_id>/", get_analysis_progress),
    path("projects/<int:project_id>/analysis-results/", get_seo_analysis_results),
    path("projects/<int:project_id>/analysis-results-combined/", get_seo_analysis_results_combined),
    path("projects/<int:project_id>/seo-runs/", get_seo_analysis_runs),
    path("projects/<int:project_id>/seo-runs/<str:run_id>/", get_seo_run_details),
    
    # ✅ NEW: Previous selected pages with results (for arrow click on project tile)
    path("projects/<int:project_id>/previous-pages-with-results/", get_previous_selected_pages_with_results),
    path("projects/<int:project_id>/pages/<int:page_id>/results/", get_page_seo_results_by_id),
    
    # ----------------------------------------------------
    # DEVICE TOKENS + IN-APP NOTIFICATIONS
    # ----------------------------------------------------
    path("device/save-token/", save_device_token),
    # Get notifications list
    path("notifications/", views.get_notifications),
    path("list-notifications/", views.get_notifications),  # ✅ Flutter compatibility
    # Mark notification as read
    path("notifications/read/<int:notif_id>/", views.mark_notification_read),
    path("get/", GetReportSettings.as_view(), name="get-report-settings"),
    path("update/", UpdateReportSettings.as_view(), name="update-report-settings"),
    # path("generate-now/", GenerateReportNow.as_view(), name="generate-report-now"),
    path("generate-report/", GenerateReportNow.as_view(), name="generate-report"),
    path("download/", DownloadReportView.as_view(), name="download-report"),
    path("generate-report-enhanced/", GenerateReportEnhanced.as_view(), name="generate-report-enhanced"),
    path("download-enhanced/", DownloadReportEnhanced.as_view(), name="download-report-enhanced"),
    path("send-test/", views.SendTestReportView.as_view(), name="send-test-report"),
    path("devices/", list_devices),
    path("devices/<int:device_id>/remove/", remove_device),
    path("devices/<int:device_id>/set-current/", set_current_device),
    path("devices/<int:device_id>/logout/", logout_device),
    # Login history (latest first)
    path("login-history/", login_history),
        # urls.py
    path(
        "login-history/delete/<int:history_id>/",delete_login_history,
    ),

    # ----------------------------------------------------
    # FORGOT PASSWORD
    # ----------------------------------------------------
    path("password/forgot/request/", forgot_password_request),
    path("password/forgot/verify/", forgot_password_verify_otp),
    path("password/forgot/confirm/", forgot_password_confirm),

    # ----------------------------------------------------
    # CHANGE PASSWORD (for logged-in users)
    # ----------------------------------------------------
    path("password/change/", change_password),

 
    path("2fa/send-enable/", send_enable_code),
    path("2fa/verify-enable/", verify_enable_code),
    path("2fa/send-login/", send_2fa_code),
    path("2fa/verify-login/", verify_2fa_code),
    path("2fa/record-login/", record_login),
    path("2fa/disable/", disable_2fa),
    path("2fa/status/", get_2fa_status),
    path("2fa/resend-code/", resend_code),

    # ----------------------------------------------------
    # PROFILE MANAGEMENT
    # ----------------------------------------------------
    path("profile/update/", update_profile),
    path("profile/get/", get_profile),
    path("profile/delete/", delete_account),
    # Legacy endpoint for backward compatibility
    path("create-profile/", update_profile),

    # ----------------------------------------------------
    # ADMIN TOOLS
    # ----------------------------------------------------
    path("admin/trigger-update/", views_admin_tools.trigger_update_notification),

    path("google-play/verify-subscription/", VerifyGooglePlaySubscriptionView.as_view()),
    path("google-play/rtdn/", GooglePlayRTDNWebhookView.as_view()),
    path("delete-account", views.delete_account_info),
    
    # ----------------------------------------------------
    # AUTH PROVIDER DETECTION (Google vs Email-Password)
    # ----------------------------------------------------
    path("auth/store-provider/", store_auth_provider),
    path("auth/get-provider/", get_auth_provider),
    path("auth/check-login-method/", check_login_method),
    path("auth/can-reset-password/", can_reset_password),
]


