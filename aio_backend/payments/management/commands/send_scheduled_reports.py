"""
Django management command to send scheduled reports to users.
Run periodically (daily) to send reports based on user frequency preferences.

Usage:
  python manage.py send_scheduled_reports      # Send all due reports
  python manage.py send_scheduled_reports --user=email@example.com  # Send for specific user
  python manage.py send_scheduled_reports --test  # Test without actually sending
  python manage.py send_scheduled_reports --force  # Force send all eligible reports
"""

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from django.conf import settings
from django.contrib.auth import get_user_model
from datetime import date, timedelta
import traceback

from payments.models import ReportSettings, GeneratedReport
from payments.utils import send_report_via_email

User = get_user_model()


def _is_due(report_settings, force=False) -> bool:
    """Check if report is due to be sent based on frequency"""
    if force:
        return True
    
    # Use the optimized should_send_report method from ReportSettings
    return report_settings.should_send_report()


class Command(BaseCommand):
    help = "Send scheduled reports to users who enabled auto-mail based on frequency"

    def add_arguments(self, parser):
        parser.add_argument(
            '--user',
            type=str,
            help='Send report for specific user email',
        )
        parser.add_argument(
            '--test',
            action='store_true',
            help='Test mode - do not actually send emails',
        )
        parser.add_argument(
            '--force',
            action='store_true',
            help='Force send reports regardless of frequency schedule',
        )

    def handle(self, *args, **options):
        test_mode = options.get('test', False)
        force_mode = options.get('force', False)
        specific_user = options.get('user', None)

        self.stdout.write(self.style.SUCCESS('📋 Starting Automated Report Scheduling System...'))
        self.stdout.write(f'⏰ Time: {timezone.now().strftime("%Y-%m-%d %H:%M:%S")}')
        self.stdout.write(f'🧪 Test Mode: {test_mode}')
        self.stdout.write(f'💥 Force Mode: {force_mode}')
        self.stdout.write('')

        # Get users with auto-mail enabled
        if specific_user:
            try:
                user = User.objects.get(email=specific_user)
                settings_qs = ReportSettings.objects.filter(user=user, auto_mail_reports=True)
            except User.DoesNotExist:
                raise CommandError(f'❌ User not found: {specific_user}')
        else:
            settings_qs = ReportSettings.objects.filter(auto_mail_reports=True).select_related('user')

        total = settings_qs.count()
        if total == 0:
            self.stdout.write(self.style.WARNING('⚠️ No users with auto-mail enabled'))
            return

        self.stdout.write(f'📧 Processing {total} users with auto-mail enabled\n')

        sent_count = 0
        skipped_count = 0
        failed_count = 0

        for rs in settings_qs:
            user = rs.user
            frequency = rs.report_frequency
            
            # Check if report should be sent
            should_send = _is_due(rs, force=force_mode)

            status_icon = '✅' if should_send else '⏭️'
            
            self.stdout.write(
                f'{status_icon} {user.email:40} | {frequency:8} | Last sent: {rs.last_sent or "Never":10}'
            )

            if not should_send:
                skipped_count += 1
                continue

            try:
                if test_mode:
                    self.stdout.write(self.style.SUCCESS(f'  🧪 [TEST] Would send {frequency} report'))
                    sent_count += 1
                else:
                    # Use send_report_via_email which handles everything
                    ok = send_report_via_email(user)
                    if ok:
                        self.stdout.write(self.style.SUCCESS(f'  ✅ Sent {frequency} report'))
                        sent_count += 1
                    else:
                        self.stdout.write(self.style.ERROR(f'  ❌ Failed to send report'))
                        failed_count += 1
            except Exception as e:
                self.stdout.write(self.style.ERROR(f'  ❌ Error: {str(e)}'))
                self.stderr.write(traceback.format_exc())
                failed_count += 1

        self.stdout.write('')
        self.stdout.write('=' * 80)
        self.stdout.write(self.style.SUCCESS('📊 Report Scheduling Summary:'))
        self.stdout.write(f'   ✅ Sent:    {sent_count}')
        self.stdout.write(f'   ⏭️  Skipped: {skipped_count}')
        self.stdout.write(f'   ❌ Failed:  {failed_count}')
        self.stdout.write('=' * 80)
        self.stdout.write(self.style.SUCCESS('✨ Automated reporting complete!'))
