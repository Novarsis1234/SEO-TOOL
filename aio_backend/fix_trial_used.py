#!/usr/bin/env python
import os
import sys
import django

# Setup Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'aio_backend.settings')
sys.path.insert(0, os.path.dirname(__file__))
django.setup()

from payments.models import SEOTrial

# Update existing trial record
trial = SEOTrial.objects.filter(domain='AJcrafts').first()
if trial:
    print(f"Before: trial_used={trial.trial_used}, payment_status={trial.payment_status}")
    trial.trial_used = True
    trial.save()
    print(f"After: trial_used={trial.trial_used}")
    print("✅ Trial record updated!")
else:
    print("❌ No trial record found")
