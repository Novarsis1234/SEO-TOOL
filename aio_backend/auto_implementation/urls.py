from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import (
    PluginConnectionViewSet,
    ImplementationHistoryViewSet,
    ImplementationTemplateViewSet,
    SuggestionImplementationViewSet,
)
# Import blog plugin views so the WP plugin can call /api/auto-implementation/wp/...
from blog_generator.views import get_pending_actions as blog_pending_actions
from blog_generator.views import mark_action_complete as blog_mark_complete

router = DefaultRouter()
router.register(r'plugin-connection', PluginConnectionViewSet, basename='plugin-connection')
router.register(r'history', ImplementationHistoryViewSet, basename='implementation-history')
router.register(r'template', ImplementationTemplateViewSet, basename='implementation-template')
router.register(r'suggestion-implementation', SuggestionImplementationViewSet, basename='suggestion-implementation')

urlpatterns = [
    path('', include(router.urls)),
    # ✅ WordPress plugin endpoints — plugin is configured to call /api/auto-implementation/wp/...
    path('wp/pending-actions/', blog_pending_actions, name='auto_impl_wp_pending_actions'),
    path('wp/mark-complete/', blog_mark_complete, name='auto_impl_wp_mark_complete'),
]
