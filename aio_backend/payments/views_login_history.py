from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from django.core.paginator import Paginator, EmptyPage

from payments.models import LoginHistory
from payments.serializers import LoginHistorySerializer


from aio_backend.middleware.firebase_auth import firebase_auth_required

# ================================================================
# ⭐ GET LOGIN HISTORY (Latest First, Paginated)
# ================================================================
@api_view(["GET"])
@firebase_auth_required
def login_history(request):
    """
    GET /api/login-history/?page=&page_size=
    Returns login history for the authenticated user.
    """

    # -----------------------------
    # Pagination params (safe)
    # -----------------------------
    try:
        page = max(int(request.GET.get("page", 1)), 1)
    except Exception:
        page = 1

    try:
        page_size = min(max(int(request.GET.get("page_size", 20)), 1), 100)
    except Exception:
        page_size = 20

    # -----------------------------
    # Query (CRITICAL PART)
    # -----------------------------
    logs_qs = (
        LoginHistory.objects
        .select_related("user")
        .filter(user_id=request.user.id)
        .order_by("-timestamp")
    )

    # 🔎 DEBUG (keep for now, remove later)
    print("🧾 LOGIN HISTORY USER:", request.user.id, request.user.username)
    print("🧾 LOGIN HISTORY COUNT:", logs_qs.count())

    paginator = Paginator(logs_qs, page_size)

    try:
        page_obj = paginator.page(page)
    except EmptyPage:
        return Response({
            "results": [],
            "count": paginator.count,
            "has_next": False,
        }, status=200)

    serializer = LoginHistorySerializer(page_obj.object_list, many=True)

    return Response({
        "results": serializer.data,
        "count": paginator.count,
        "has_next": page_obj.has_next(),
    }, status=200)


# ================================================================
# ⭐ DELETE LOGIN HISTORY (User-Scoped)
# ================================================================
@api_view(["DELETE"])
@firebase_auth_required
def delete_login_history(request, history_id):
    """
    DELETE /api/login-history/delete/<history_id>/
    """

    try:
        login_entry = LoginHistory.objects.get(
            id=history_id,
            user_id=request.user.id
        )

        # Optional safety: prevent deleting current session
        if getattr(login_entry, "is_current", False):
            return Response(
                {"error": "Cannot delete the current login session."},
                status=400
            )

        login_entry.delete()

        return Response(
            {"message": "Login history deleted successfully."},
            status=200
        )

    except LoginHistory.DoesNotExist:
        return Response(
            {"error": "Login history not found."},
            status=404
        )
