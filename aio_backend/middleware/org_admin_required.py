from django.http import JsonResponse
from django.utils.deprecation import MiddlewareMixin
from django.db import models


# ⚠️ DEPRECATED MIDDLEWARE - Organization functionality removed
# This middleware is no longer functional as organizations have been removed

class OrgAdminRequiredMiddleware(MiddlewareMixin):
    """
    DEPRECATED: This middleware is kept for backward compatibility but no longer enforces org-based access.
    All users must authenticate, and projects are accessed only by their creators.
    """

    RESTRICTED_KEYWORDS = [
        "billing",
        "change-plan",
        "transfer-ownership",
        "delete-org",
    ]

    def process_view(self, request, view_func, view_args, view_kwargs):
        # Organization-based access control has been removed
        # Only basic authentication is required
        return None

