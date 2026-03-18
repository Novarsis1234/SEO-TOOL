from django.urls import path
from . import views, streaming_endpoints
from .heading_issues_view import get_heading_issues_with_suggestions

urlpatterns = [
    # ⚠️ DEPRECATED: All SEO endpoints have been consolidated into the payments app
    # Please use the following endpoints instead:
    # - POST /api/payments/projects/crawl/ (was: /api/seo-results/projects/crawl/)
    # - GET /api/payments/projects/<id>/discovered-pages/ (was: /api/seo-results/projects/<id>/discovered-pages/)
    # - POST /api/payments/projects/select-pages/ (was: /api/seo-results/projects/select-pages/)
    # - POST /api/payments/projects/run-analysis/ (was: /api/seo-results/projects/run-analysis/)
    # - GET /api/payments/projects/<id>/seo-runs/ (NEW: Get all historical runs)
    # - GET /api/payments/projects/<id>/seo-runs/<run_id>/ (NEW: Get specific run details)
    
    # These legacy endpoints are kept for backwards compatibility but will be removed in future versions
    path("start-seo-check/", views.start_seo_check, name="start_seo_check"),
    path("project/<int:project_id>/seo-results/", views.get_full_seo_results, name="get_full_seo_results"),
    path("project/<int:project_id>/seo/<str:endpoint>/", views.get_seo_result, name="get_seo_result"),
    path("project/<int:project_id>/extra-info/", views.project_extra_info, name="project_extra_info"),
    
    # ✅ NEW STREAMING ENDPOINTS for progressive UI
    path("projects/<int:project_id>/start-analysis/", streaming_endpoints.start_seo_analysis, name="start_seo_analysis"),
    path("projects/<int:project_id>/page-result/<int:page_id>/", streaming_endpoints.get_page_result, name="get_page_result"),
    path("projects/<int:project_id>/page-results/", streaming_endpoints.get_page_results, name="get_page_results"),
    
    # ✅ AI SUGGESTIONS ENDPOINTS - FULL PAGE GENERATION
    path("ai-suggestions/generate/", views.generate_ai_suggestions, name="generate_ai_suggestions"),
    
    # ✅ AI SUGGESTIONS ENDPOINTS - ENDPOINT-SPECIFIC GENERATION & RETRIEVAL
    # NOTE: These patterns MUST come BEFORE the single-parameter patterns to avoid routing conflicts
    # Generation: POST /api/ai-suggestions/generate/{endpoint}/ (e.g., meta, title, h1, h2, h3, h4, content, images, links)
    path("ai-suggestions/generate/<str:endpoint>/", views.generate_ai_suggestions_for_endpoint, name="generate_ai_suggestions_for_endpoint"),
    # Retrieval: GET /api/ai-suggestions/{page_id}/{endpoint}/ 
    path("ai-suggestions/<str:page_id>/<str:endpoint>/", views.get_ai_suggestions_for_endpoint, name="get_ai_suggestions_for_endpoint"),
    
    # ✅ AI SUGGESTIONS ENDPOINTS - SINGLE PAGE ID PATTERNS (must come AFTER 2-parameter patterns)
    path("ai-suggestions/<str:page_id>/", views.get_ai_suggestions, name="get_ai_suggestions"),
    path("ai-issues/<str:page_id>/", views.get_ai_issues, name="get_ai_issues"),
    path("ai-suggestions-details/<str:page_id>/", views.get_ai_suggestions_details, name="get_ai_suggestions_details"),
    
    # ✅ HEADING ISSUES ENDPOINT - Get all heading items with issues and suggestions
    path("heading-issues/<str:page_id>/", get_heading_issues_with_suggestions, name="get_heading_issues_with_suggestions"),
    
    # ✅ TEST ENDPOINTS - Store & retrieve mock data without API keys
    path("test/store-website-traffic/", views.test_store_website_traffic, name="test_store_website_traffic"),
    path("test/store-serp-data/", views.test_store_serp_data, name="test_store_serp_data"),
    path("test/get-website-traffic/<int:project_id>/", views.test_get_website_traffic, name="test_get_website_traffic"),
    path("test/get-serp-data/<int:project_id>/", views.test_get_serp_data, name="test_get_serp_data"),
    
    # ✅ SEO SCORE CALCULATION ENDPOINTS
    # Page-level scores
    path("score/page/<int:project_id>/<int:page_id>/<str:endpoint>/", views.get_page_endpoint_score, name="get_page_endpoint_score"),
    path("score/page/<int:project_id>/<int:page_id>/all/", views.get_page_all_scores, name="get_page_all_scores"),
    
    # Domain-level scores
    path("score/domain/<int:project_id>/<str:endpoint>/", views.get_domain_endpoint_score, name="get_domain_endpoint_score"),
    path("score/domain/<int:project_id>/all/", views.get_domain_all_scores, name="get_domain_all_scores"),
]
