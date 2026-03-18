from django.db import models
from django.utils import timezone
from datetime import timedelta
from dateutil.relativedelta import relativedelta
from django.contrib.auth import get_user_model
import datetime
import logging

User = get_user_model()
import logging
from django.conf import settings

User = get_user_model()
logger = logging.getLogger(__name__)

# =====================================================================
# ⭐ ACCOUNT DELETION REQUEST MODEL
# =====================================================================
class AccountDeletionRequest(models.Model):
    user_email = models.EmailField()
    user_uuid = models.CharField(max_length=255, null=True, blank=True)
    reason = models.CharField(max_length=255, null=True, blank=True)
    other_feedback = models.TextField(null=True, blank=True)
    deleted_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Deletion Request - {self.user_email}"


# =====================================================================
# ⭐ 2FA MODEL
# =====================================================================
class UserTwoFactor(models.Model):
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="twofa",
        db_constraint=True,
    )

    two_factor_enabled = models.BooleanField(default=False)
    two_factor_code = models.CharField(max_length=6, blank=True, null=True)
    two_factor_expiry = models.DateTimeField(blank=True, null=True)

    last_verified = models.DateTimeField(null=True, blank=True)
    is_verified = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True, null=True)
    updated_at = models.DateTimeField(auto_now=True, null=True)

    def __str__(self):
        return f"{self.user.email} - 2FA {'Enabled' if self.two_factor_enabled else 'Disabled'}"

    def generate_code(self):
        import random
        code = f"{random.randint(100000, 999999)}"
        self.two_factor_code = code
        self.two_factor_expiry = timezone.now() + timedelta(minutes=5)
        self.save()
        return code

    def verify_code(self, code):
        if (
            self.two_factor_code == code
            and self.two_factor_expiry
            and timezone.now() <= self.two_factor_expiry
        ):
            self.last_verified = timezone.now()
            self.is_verified = True
            self.two_factor_code = None
            self.two_factor_expiry = None
            self.save()
            return True
        return False

    def is_code_expired(self):
        return not self.two_factor_expiry or timezone.now() > self.two_factor_expiry

    def reset_verification(self):
        self.is_verified = False
        self.last_verified = None
        self.two_factor_code = None
        self.two_factor_expiry = None
        self.save()


# =====================================================================
# ⭐ USER PLAN MODEL
# =====================================================================
class UserPlan(models.Model):
    BILLING_CHOICES = [
        ("monthly", "Monthly"),
        ("yearly", "Yearly"),
    ]

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="plans",
        db_constraint=True,
    )

    plan_name = models.CharField(max_length=100)
    amount_usd = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)  # ✅ USD amount
    amount_inr = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)  # ✅ INR amount
    amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)  # Keep for backward compatibility

    credits_allowed = models.IntegerField(default=0)
    credits_used = models.IntegerField(default=0)
    
    # ✅ 3-Stage Credit Unlock System (24h, 48h, after 48h)
    pending_credits_24h = models.IntegerField(default=0)  # Credits to unlock after 24h
    pending_credits_48h = models.IntegerField(default=0)  # Credits to unlock after 48h
    unlock_at_24h = models.DateTimeField(null=True, blank=True)  # When 24h credits unlock
    unlock_at_48h = models.DateTimeField(null=True, blank=True)  # When 48h credits unlock
    is_locked = models.BooleanField(default=False)  # Helper flag
    
    # Legacy fields for backward compatibility
    pending_credits = models.IntegerField(default=0)  # Deprecated, use pending_credits_48h
    unlock_at = models.DateTimeField(null=True, blank=True)  # Deprecated, use unlock_at_48h

    purchase_date = models.DateTimeField(default=timezone.now)
    expiry_date = models.DateTimeField(null=True, blank=True)
    billing_cycle = models.CharField(max_length=20, choices=BILLING_CHOICES, default="monthly")
    auto_renew = models.BooleanField(default=False)
    active = models.BooleanField(default=True)
    exchange_rate = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)  # ✅ Exchange rate used

    @property
    def remaining_credits(self):
        """Returns currently usable credits. Auto-calculates based on unlock stages."""
        # Check and unlock credits automatically
        self.check_and_unlock_credits()
        return max(self.credits_allowed - self.credits_used, 0)

    def check_and_unlock_credits(self):
        """
        Explicitly moves pending credits to allowed based on time stages.
        Stage 1 (0-24h): 100 credits
        Stage 2 (24-48h): 100 more credits
        Stage 3 (48h+): All remaining credits
        """
        now = timezone.now()
        updated = False
        
        # Check 24-hour unlock
        if self.pending_credits_24h > 0 and self.unlock_at_24h and now >= self.unlock_at_24h:
            self.credits_allowed += self.pending_credits_24h
            self.pending_credits_24h = 0
            updated = True
            logger.info(f"✅ 24h credits unlocked for user plan {self.id}")
        
        # Check 48-hour unlock
        if self.pending_credits_48h > 0 and self.unlock_at_48h and now >= self.unlock_at_48h:
            self.credits_allowed += self.pending_credits_48h
            self.pending_credits_48h = 0
            self.is_locked = False
            updated = True
            logger.info(f"✅ 48h credits unlocked for user plan {self.id}")
        
        # Update legacy pending_credits for backward compatibility
        self.pending_credits = self.pending_credits_24h + self.pending_credits_48h
        
        if updated:
            self.save(update_fields=['credits_allowed', 'pending_credits_24h', 'pending_credits_48h', 'pending_credits', 'is_locked'])
            return True
        return False

    def __str__(self):
        return f"{self.user.email} - {self.plan_name}"


# =====================================================================
# ⭐ BILLING HISTORY
# =====================================================================
class BillingHistory(models.Model):
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="billing_history",
        db_constraint=True,
    )

    payment_id = models.CharField(max_length=255, unique=True)
    invoice_id = models.CharField(max_length=255)
    service = models.CharField(max_length=100)  # ✅ Plan name or service type
    paid_at = models.DateTimeField(default=timezone.now)
    amount_usd = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)  # ✅ USD amount
    amount_inr = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)  # ✅ INR amount
    amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)  # Keep for backward compatibility
    billing_cycle = models.CharField(max_length=20, blank=True, null=True)  # ✅ monthly/yearly
    credits = models.IntegerField(null=True, blank=True)  # ✅ Credits purchased
    exchange_rate = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)  # ✅ Exchange rate used
    invoice_file = models.FileField(upload_to="invoices/", null=True, blank=True)

    def __str__(self):
        return f"{self.user.email} - {self.invoice_id}"


# =====================================================================
# ⭐ PROJECT MODEL (CRITICAL FIX)
# =====================================================================
class Project(models.Model):
    # organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="projects", null=True, blank=True)
    user = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True)
    domain_name = models.CharField(max_length=255)
    domain_url = models.URLField()
    keyword = models.CharField(max_length=255, null=True, blank=True)
    endpoints = models.JSONField(default=list, blank=True)  # Store multiple endpoint paths like ["/about", "/contact"]
    seo_json = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    # SEO Analysis parameters for keyword ranking checks
    seo_analysis_location = models.CharField(max_length=10, default="US")
    seo_analysis_language = models.CharField(max_length=10, default="en")
    has_been_crawled = models.BooleanField(default=False)  # ✅ Track if project has been crawled before
    
    def __str__(self):
        return self.domain_name


# =====================================================================
# ⭐ CHAT HISTORY
# =====================================================================
class UserChatHistory(models.Model):
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="chat_history",
        db_constraint=True,
    )
    history = models.JSONField(default=list)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Chat history - {self.user.email}"


# =====================================================================
# ⭐ NOTIFICATIONS
# =====================================================================
class DeviceToken(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, db_constraint=True)
    token = models.CharField(max_length=255, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)


class InAppNotification(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, db_constraint=True)
    title = models.CharField(max_length=200)
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    is_read = models.BooleanField(default=False)


# =====================================================================
# ⭐ REPORT SETTINGS
# =====================================================================
class ReportSettings(models.Model):
    FREQUENCY_CHOICES = [
        ("Daily", "Daily"),
        ("Weekly", "Weekly"),
        ("Monthly", "Monthly"),
    ]
    
    FORMAT_CHOICES = [
        ("PDF", "PDF"),
        ("Excel", "Excel"),
    ]

    user = models.OneToOneField(User, on_delete=models.CASCADE, db_constraint=True)

    report_frequency = models.CharField(
        max_length=20,
        choices=FREQUENCY_CHOICES,
        default="Weekly",
    )
    report_format = models.CharField(
        max_length=20,
        choices=FORMAT_CHOICES,
        default="PDF",
    )
    auto_mail_reports = models.BooleanField(default=False)
    last_sent = models.DateField(null=True, blank=True)
    
    # Scheduling
    is_scheduled = models.BooleanField(default=False)  # Is this user's report scheduled?
    next_report_date = models.DateTimeField(null=True, blank=True)  # When will next report be sent?
    
    # Tracking for frequency-based data
    daily_last_sent = models.DateField(null=True, blank=True)
    weekly_last_sent = models.DateField(null=True, blank=True)
    monthly_last_sent = models.DateField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True, null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True, null=True, blank=True)

    def __str__(self):
        return f"{self.user.email} - Report Settings ({self.report_frequency})"
    
    def should_send_report(self):
        """Check if report should be sent based on frequency"""
        from django.utils.timezone import now
        
        today = now().date()
        
        if self.report_frequency == "Daily":
            return self.daily_last_sent != today
        elif self.report_frequency == "Weekly":
            # Send on Monday (weekday 0)
            if today.weekday() == 0:
                week_start = today - timedelta(days=today.weekday())
                return self.weekly_last_sent != week_start
            return False
        elif self.report_frequency == "Monthly":
            # Send on 1st of month
            if today.day == 1:
                month_start = today.replace(day=1)
                return self.monthly_last_sent != month_start
            return False
        return False
    
    def mark_report_sent(self):
        """Mark that report was sent for this frequency"""
        today = timezone.now().date()
        
        if self.report_frequency == "Daily":
            self.daily_last_sent = today
        elif self.report_frequency == "Weekly":
            week_start = today - timedelta(days=today.weekday())
            self.weekly_last_sent = week_start
        elif self.report_frequency == "Monthly":
            month_start = today.replace(day=1)
            self.monthly_last_sent = month_start
        
        self.last_sent = today
        self.save()
    
    def compute_next_send_datetime(self):
        """Calculate when next report should be sent"""
        from django.utils.timezone import now
        
        current = now()
        
        if self.report_frequency == "Daily":
            # Next report at 9 AM tomorrow
            next_dt = current.replace(hour=9, minute=0, second=0, microsecond=0)
            if next_dt <= current:
                next_dt += timedelta(days=1)
            return next_dt
            
        elif self.report_frequency == "Weekly":
            # Next Monday at 9 AM
            days_until_monday = (7 - current.weekday()) % 7
            if days_until_monday == 0:
                days_until_monday = 7
            next_dt = current + timedelta(days=days_until_monday)
            next_dt = next_dt.replace(hour=9, minute=0, second=0, microsecond=0)
            return next_dt
            
        elif self.report_frequency == "Monthly":
            # Next 1st of month at 9 AM
            next_dt = (current.replace(day=1) + timedelta(days=32)).replace(day=1)
            next_dt = next_dt.replace(hour=9, minute=0, second=0, microsecond=0)
            return next_dt
        
        return None


# =====================================================================
# ⭐ GENERATED REPORT
# =====================================================================
class GeneratedReport(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, db_constraint=True)
    file_path = models.CharField(max_length=500)
    format = models.CharField(max_length=10)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Report - {self.user.email}"


# =====================================================================
# ⭐ DEVICE MODEL
# =====================================================================
class UserDevice(models.Model):
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="devices",
        db_constraint=True,
    )
    device_name = models.CharField(max_length=255)
    device_type = models.CharField(max_length=50, default="mobile")
    last_login_at = models.DateTimeField(auto_now=True)
    is_active = models.BooleanField(default=True)
    is_current = models.BooleanField(default=False)
    device_identifier = models.CharField(max_length=255, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.device_name} - {self.user.email}"


# =====================================================================
# ⭐ LOGIN HISTORY
# =====================================================================
class LoginHistory(models.Model):
    class Status(models.TextChoices):
        SUCCESS = "success", "Success"
        FAILED = "failed", "Failed"

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="login_history",
        db_constraint=True,
    )
    device_name = models.CharField(max_length=255)
    ip_address = models.CharField(max_length=100)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.SUCCESS)
    timestamp = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f"{self.user.email} - {self.device_name}"


# =====================================================================
# ⭐ PASSWORD RESET OTP
# =====================================================================
class PasswordResetOTP(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, db_constraint=True)
    otp = models.CharField(max_length=6)
    is_verified = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def is_expired(self):
        return timezone.now() > self.created_at + datetime.timedelta(minutes=10)

    def __str__(self):
        return f"{self.user.email} - OTP"


# =====================================================================
# ⭐ SEO TRIAL TRACKING (NEW)
# =====================================================================
class SEOTrial(models.Model):
    """
    Tracks SEO trial usage per user per domain.
    Each user can use the $0.99 trial once per domain.
    Trial: 1 page only, one-time use
    """
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="seo_trials",
        db_constraint=True,
    )
    
    domain = models.CharField(max_length=255)  # Store domain name (e.g., "example.com")
    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="trial_records",
        null=True,
        blank=True,
    )
    
    trial_page_count = models.IntegerField(default=1)  # Number of pages analyzed in trial (always 1)
    trial_page_id = models.IntegerField(null=True, blank=True)  # The specific page ID analyzed
    trial_page_url = models.CharField(max_length=500, null=True, blank=True)  # ✅ NEW: URL of analyzed page
    
    trial_used = models.BooleanField(default=False)  # ✅ Tracks if trial is used
    trial_completed = models.BooleanField(default=False)
    
    payment_status = models.CharField(
        max_length=20,
        choices=[
            ("pending", "Pending"),
            ("completed", "Completed"),
            ("failed", "Failed"),
        ],
        default="pending"
    )
    
    payment_id = models.CharField(max_length=255, null=True, blank=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2, default=0.99)
    
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)  # ✅ When trial was completed
    
    class Meta:
        unique_together = ('user', 'domain')  # One trial per user per domain
        verbose_name = "SEO Trial"
        verbose_name_plural = "SEO Trials"
    
    def __str__(self):
        return f"{self.user.email} - Trial for {self.domain} ({'USED' if self.trial_used else 'AVAILABLE'})"


# =====================================================================
# ⭐ KEYWORD RANKING TRACKING MODEL
# =====================================================================
class KeywordRanking(models.Model):
    """
    Model to track keyword rankings and their historical changes.
    Used by the check_seo_ranks management command for periodic rank checking.
    """
    RANK_CHANGE_CHOICES = [
        ('UP', 'Improved'),
        ('DOWN', 'Declined'),
        ('UNCHANGED', 'No Change'),
        (None, 'First Check'),
    ]
    
    project = models.ForeignKey(
        'Project',
        on_delete=models.CASCADE,
        related_name='keyword_rankings'
    )
    keyword = models.CharField(max_length=255)
    rank = models.IntegerField(null=True, blank=True)  # Nullable for unranked keywords
    rank_change = models.CharField(
        max_length=20,
        choices=RANK_CHANGE_CHOICES,
        null=True,
        blank=True
    )
    
    # Additional SERP details
    location = models.CharField(max_length=100, default='US')
    language = models.CharField(max_length=50, default='English')
    url = models.URLField(null=True, blank=True)
    title = models.CharField(max_length=500, null=True, blank=True)
    description = models.TextField(null=True, blank=True)
    
    checked_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        ordering = ['-checked_at']
        indexes = [
            models.Index(fields=['project', '-checked_at']),
            models.Index(fields=['keyword', '-checked_at']),
            models.Index(fields=['project', 'keyword', '-checked_at']),
        ]
        verbose_name = "Keyword Ranking"
        verbose_name_plural = "Keyword Rankings"
    
    def __str__(self):
        rank_str = f"Rank #{self.rank}" if self.rank else "Unranked"
        return f"{self.project.domain_name} - {self.keyword}: {rank_str}"
    
    @classmethod
    def get_ranking_history(cls, project_id, keyword, days=30):
        """Get ranking history for a keyword in the last N days."""
        from django.utils import timezone
        from datetime import timedelta
        start_date = timezone.now() - timedelta(days=days)
        return cls.objects.filter(
            project_id=project_id,
            keyword=keyword,
            checked_at__gte=start_date
        ).order_by('-checked_at')
    
    @classmethod
    def get_latest_ranking(cls, project_id, keyword):
        """Get the most recent ranking for a keyword."""
        return cls.objects.filter(
            project_id=project_id,
            keyword=keyword
        ).first()


# =====================================================================
# ⭐ GOOGLE PLAY SUBSCRIPTION MODEL (NEW)
# =====================================================================
class GooglePlaySubscription(models.Model):
    STATUS_CHOICES = [
        ("ACTIVE", "Active"),
        ("INACTIVE", "Inactive"),
    ]

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="google_play_subscriptions",
        db_constraint=True,
    )
    
    subscription_id = models.CharField(max_length=255)  # e.g., 'premium_monthly'
    purchase_token = models.TextField()  # Unique token from Google
    packageName = models.CharField(max_length=255, default="com.example.aio") # Package name of the app
    
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="INACTIVE")
    expiry_time = models.DateTimeField(null=True, blank=True)
    
    last_event = models.CharField(max_length=255, null=True, blank=True) # e.g., 'RENEWAL', 'CANCELLATION'
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def is_active(self):
        return self.status == "ACTIVE" and (self.expiry_time is None or self.expiry_time > timezone.now())

    def __str__(self):
        return f"{self.user.email} - Google Play ({self.subscription_id}) - {self.status}"
