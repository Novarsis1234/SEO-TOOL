# aio_backend/urls.py
from django.contrib import admin
from django.urls import path, include, re_path
from django.views.static import serve
from django.conf import settings
from django.conf.urls.static import static

from payments.views_forgot_password import web_password_reset_view
from payments.views import delete_account_info
# ✅ WordPress plugin posts to /api/wp/mark-complete (top-level URL)
from blog_generator.views import mark_action_complete as blog_mark_complete_view

urlpatterns = [
    path('admin/', admin.site.urls),
    # ✅ WEB VIEW for Password Reset (Browser fallback)
    path('reset-password/', web_password_reset_view),
    # ✅ WEB VIEW for Account Deletion (Public)
    path('delete-account', delete_account_info),
    
    # ✅ Primary API endpoints - all routes from payments.urls are available under /api/
    path('api/', include('payments.urls')),
    # Backward compatibility - payments routes also available under /api/payments/
    path('api/payments/', include('payments.urls')), 
    path('api/chatbot/', include('chatbot.urls')),
    # SEO results routes
    path('api/', include('seo_results.urls')),
    path('api/auto-implementation/', include('auto_implementation.urls')),
    path('api/support/', include('support.urls')),
    # Account/Profile routes (backward compatibility)
    path('api/account/', include('payments.urls')),
    path('api/blog/', include('blog_generator.urls')),
    
    # ✅ WordPress plugin calls /api/wp/mark-complete (top-level, see class-action-queue.php line 531)
    path('api/wp/mark-complete', blog_mark_complete_view),
    path('api/wp/mark-complete/', blog_mark_complete_view),
    
    # ✅ Manually serve media files (Required for Render as DEBUG=False)
    re_path(r'^media/(?P<path>.*)$', serve, {'document_root': settings.MEDIA_ROOT}),
]

if settings.DEBUG:
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)