from django.core.management.base import BaseCommand
from payments.models import (
    UserPlan, BillingHistory, Project, SEOStoredResponse,
    UserChatHistory, DeviceToken, InAppNotification, ReportSettings, GeneratedReport
)

# ⚠️ DEPRECATED - Organization functionality removed
class Command(BaseCommand):
    help = "DEPRECATED: Organization backfill no longer needed - orgs removed"

    def handle(self, *args, **kwargs):
        self.stdout.write(self.style.WARNING('Organization functionality has been removed'))
                m.organization = org; m.save(); updated += 1

        for m in BillingHistory.objects.filter(organization__isnull=True, user__isnull=False):
            org = user_org(m.user)
            if org:
                m.organization = org; m.save(); updated += 1

        for m in Project.objects.filter(organization__isnull=True, user__isnull=False):
            org = user_org(m.user)
            if org:
                m.organization = org; m.save(); updated += 1

        # SEOStoredResponse points to Project -> already org-scoped via project

        for m in UserChatHistory.objects.filter(organization__isnull=True, user__isnull=False):
            org = user_org(m.user)
            if org:
                m.organization = org; m.save(); updated += 1

        for m in DeviceToken.objects.filter(organization__isnull=True, user__isnull=False):
            org = user_org(m.user)
            if org:
                m.organization = org; m.save(); updated += 1

        for m in InAppNotification.objects.filter(organization__isnull=True, user__isnull=False):
            org = user_org(m.user)
            if org:
                m.organization = org; m.save(); updated += 1

        for m in ReportSettings.objects.filter(organization__isnull=True, user__isnull=False):
            org = user_org(m.user)
            if org:
                m.organization = org; m.save(); updated += 1

        for m in GeneratedReport.objects.filter(organization__isnull=True, user__isnull=False):
            org = user_org(m.user)
            if org:
                m.organization = org; m.save(); updated += 1

        self.stdout.write(self.style.SUCCESS(f"Updated {updated} rows."))
