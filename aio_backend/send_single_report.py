#!/usr/bin/env python
"""One-shot script to send SEO report to a single user by email.

Usage:
  python send_single_report.py prjamgade@gmail.com

This script will ensure the user's ReportSettings exist and set format to PDF
before calling `send_report_via_email(user)`.
"""
import os
import sys

# Ensure Django settings loaded
sys.path.insert(0, os.path.dirname(__file__))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'aio_backend.settings')

import django
django.setup()

from django.contrib.auth import get_user_model
from payments.models import ReportSettings
from payments.utils import send_report_via_email


def main():
    if len(sys.argv) < 2:
        print("Usage: python send_single_report.py user@example.com")
        return

    email = sys.argv[1].strip()
    User = get_user_model()
    user = User.objects.filter(email__iexact=email).first()

    if not user:
        print(f"❌ No user found with email: {email}")
        return

    # Ensure ReportSettings exists and set to PDF/Daily
    rs, created = ReportSettings.objects.get_or_create(user=user)
    rs.auto_mail_reports = True
    rs.report_format = 'PDF'
    rs.report_frequency = 'Daily'
    rs.save()

    print(f"Sending report to {email} (format=PDF, frequency=Daily)...")

    ok = send_report_via_email(user)
    if ok:
        print("✅ Done: Report sent")
    else:
        print("❌ Failed to send report; check logs")


if __name__ == '__main__':
    main()
