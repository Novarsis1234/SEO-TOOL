#!/usr/bin/env python
"""
Test MongoDB data availability
"""

import os
import sys
import django

# Setup Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'aio_backend.settings')
django.setup()

from django.contrib.auth import get_user_model
from payments.models import Project
from payments.mongodb_models import DomainLevelSEOResult, PageLevelSEOResult

User = get_user_model()

# Get user and projects
user = User.objects.filter(email='prjamgade@gmail.com').first()

if not user:
    print("❌ User not found!")
    sys.exit(1)

print(f"✅ Found user: {user.email}")

# Check projects
projects = Project.objects.filter(user=user)
print(f"\n📁 Found {projects.count()} projects:")

for project in projects:
    print(f"\n  Project ID: {project.id}")
    print(f"  Domain: {project.domain_name}")
    
    # Check MongoDB domain results
    domain_results = DomainLevelSEOResult.objects(project_id=project.id).count()
    print(f"  Domain results: {domain_results}")
    
    if domain_results > 0:
        first_domain = DomainLevelSEOResult.objects(project_id=project.id).first()
        print(f"    - Created: {first_domain.created_at}")
        print(f"    - Has technical_audit: {first_domain.technical_audit is not None}")
        print(f"    - Has domain_authority: {first_domain.domain_authority is not None}")
        print(f"    - Has backlink_overview: {first_domain.backlink_overview is not None}")
        print(f"    - Has website_traffic: {first_domain.website_traffic is not None}")
        print(f"    - Has serp_data: {first_domain.serp_data is not None}")
        print(f"    - Has robots_txt: {first_domain.robots_txt is not None}")
    
    # Check MongoDB page results
    page_results = PageLevelSEOResult.objects(project_id=project.id).count()
    print(f"  Page results: {page_results}")
    
    if page_results > 0:
        first_page = PageLevelSEOResult.objects(project_id=project.id).first()
        print(f"    - Created: {first_page.created_at}")
        print(f"    - Has seo_content_analysis: {first_page.seo_content_analysis is not None}")
        print(f"    - Has readability_score: {first_page.readability_score is not None}")
        print(f"    - Has canonical: {first_page.canonical is not None}")
        print(f"    - Has headings: {first_page.headings is not None}")
        print(f"    - Has helpful_content: {first_page.helpful_content is not None}")
        print(f"    - Has keyword_suggestions: {first_page.keyword_suggestions is not None}")
        print(f"    - Has keyword_density: {first_page.keyword_density is not None}")
        print(f"    - Has pwa_audit: {first_page.pwa_audit is not None}")
