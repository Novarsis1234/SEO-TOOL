from rest_framework.exceptions import ValidationError


class OrgScopedQuerysetMixin:
    """
    DEPRECATED: Organization functionality removed.
    This mixin is kept for backward compatibility only.
    """
    org_kwarg = "org_id"

    def get_org(self):
        raise ValidationError({"detail": "Organization functionality has been removed"})

    def filter_by_org(self, qs, field="organization_id"):
        # No organization filtering - return all user's projects
        return qs

