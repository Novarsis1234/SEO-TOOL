from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from datetime import datetime
import logging

from payments.models import ReportSettings
from payments.utils import send_report_via_email

User = get_user_model()

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def schedule_user_reports():
    """
    Iterates through all users with auto_mail_reports enabled
    and schedules their reports based on their frequency settings
    """
    print("\n" + "="*70)
    print("📋 CHECKING FOR USERS WITH AUTO-MAIL REPORTS ENABLED")
    print("="*70)
    
    # Get all users with auto_mail_reports enabled
    report_settings = ReportSettings.objects.filter(auto_mail_reports=True)
    
    if not report_settings.exists():
        print("⚠️  No users with auto-mail reports enabled")
        return
    
    print(f"✅ Found {report_settings.count()} users with auto-mail enabled")
    
    for setting in report_settings:
        user = setting.user
        frequency = setting.report_frequency.lower()
        
        print(f"\n👤 User: {user.email}")
        print(f"   Frequency: {frequency}")
        print(f"   Format: {setting.report_format}")
        print(f"   Last Sent: {setting.last_sent}")


def send_daily_reports():
    """Send reports to users with DAILY frequency"""
    print("\n📅 [DAILY] Processing daily reports...")
    
    report_settings = ReportSettings.objects.filter(
        auto_mail_reports=True,
        report_frequency="Daily"
    )
    
    for setting in report_settings:
        try:
            print(f"📧 Sending daily report to {setting.user.email}...")
            send_report_via_email(setting.user)
        except Exception as e:
            logger.error(f"❌ Error sending daily report to {setting.user.email}: {e}")


def send_weekly_reports():
    """Send reports to users with WEEKLY frequency"""
    print("\n📅 [WEEKLY] Processing weekly reports...")
    
    report_settings = ReportSettings.objects.filter(
        auto_mail_reports=True,
        report_frequency="Weekly"
    )
    
    for setting in report_settings:
        try:
            print(f"📧 Sending weekly report to {setting.user.email}...")
            send_report_via_email(setting.user)
        except Exception as e:
            logger.error(f"❌ Error sending weekly report to {setting.user.email}: {e}")


def send_monthly_reports():
    """Send reports to users with MONTHLY frequency"""
    print("\n📅 [MONTHLY] Processing monthly reports...")
    
    report_settings = ReportSettings.objects.filter(
        auto_mail_reports=True,
        report_frequency="Monthly"
    )
    
    for setting in report_settings:
        try:
            print(f"📧 Sending monthly report to {setting.user.email}...")
            send_report_via_email(setting.user)
        except Exception as e:
            logger.error(f"❌ Error sending monthly report to {setting.user.email}: {e}")


class Command(BaseCommand):
    help = 'Start the APScheduler for sending automated reports'

    def handle(self, *args, **options):
        scheduler = BackgroundScheduler()
        
        try:
            print("\n" + "="*70)
            print("🚀 STARTING REPORT SCHEDULER")
            print("="*70)
            
            # Check if scheduler is already running
            if scheduler.running:
                print("⚠️  Scheduler is already running")
                return
            
            # ========================================================
            # DAILY REPORTS - Run at 9:00 AM every day
            # ========================================================
            scheduler.add_job(
                send_daily_reports,
                CronTrigger(hour=9, minute=0),
                id='daily_reports',
                name='Send Daily Reports',
                replace_existing=True,
                timezone='Asia/Kolkata'  # Change to your timezone
            )
            print("✅ Daily report job scheduled (09:00 AM)")
            
            # ========================================================
            # WEEKLY REPORTS - Run every Monday at 10:00 AM
            # ========================================================
            scheduler.add_job(
                send_weekly_reports,
                CronTrigger(day_of_week=0, hour=10, minute=0),  # 0 = Monday
                id='weekly_reports',
                name='Send Weekly Reports',
                replace_existing=True,
                timezone='Asia/Kolkata'
            )
            print("✅ Weekly report job scheduled (Monday 10:00 AM)")
            
            # ========================================================
            # MONTHLY REPORTS - Run on 1st of every month at 11:00 AM
            # ========================================================
            scheduler.add_job(
                send_monthly_reports,
                CronTrigger(day=1, hour=11, minute=0),
                id='monthly_reports',
                name='Send Monthly Reports',
                replace_existing=True,
                timezone='Asia/Kolkata'
            )
            print("✅ Monthly report job scheduled (1st of month 11:00 AM)")
            
            # ========================================================
            # CHECK SCHEDULER - Run every hour (for monitoring)
            # ========================================================
            scheduler.add_job(
                schedule_user_reports,
                CronTrigger(minute=0),  # Every hour
                id='check_reports',
                name='Check for users with auto-mail enabled',
                replace_existing=True,
                timezone='Asia/Kolkata'
            )
            print("✅ Monitoring job scheduled (Every hour)")
            
            # Start the scheduler
            scheduler.start()
            print("\n" + "="*70)
            print("🎯 ALL SCHEDULER JOBS STARTED SUCCESSFULLY!")
            print("="*70)
            print("\n📧 Report Scheduler is now running in background...")
            print("   Daily: 09:00 AM")
            print("   Weekly: Monday 10:00 AM")
            print("   Monthly: 1st day 11:00 AM")
            print("\n⚠️  Press CTRL+C to stop the scheduler\n")
            
            # Keep the scheduler running
            try:
                while True:
                    pass
            except KeyboardInterrupt:
                print("\n\n🛑 Stopping scheduler...")
                scheduler.shutdown()
                print("✅ Scheduler stopped")
        
        except Exception as e:
            logger.error(f"❌ Error starting scheduler: {e}")
            print(f"❌ Failed to start scheduler: {e}")
