# payments/views_devices.py

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status

from django.utils import timezone
from django.utils.timezone import localtime  # convert UTC → IST automatically

from payments.models import UserDevice


# =====================================================================
# ⭐ GET ALL DEVICES (Sorted: Current → Active → Last Login)
# =====================================================================
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def list_devices(request):

    devices = (
        UserDevice.objects
        .filter(user=request.user)
        .order_by("-is_current", "-is_active", "-last_login_at")
    )

    result = []
    for d in devices:

        # Convert UTC → local (IST) before sending to Flutter
        last_login = None
        if d.last_login_at:
            last_login = localtime(d.last_login_at).strftime("%d-%m-%Y %H:%M")

        result.append({
            "id": d.id,
            "device_name": d.device_name,
            "device_type": d.device_type,
            "is_current": d.is_current,
            "is_active": d.is_active,
            "last_login_at": last_login,
        })

    return Response(result, status=200)


# =====================================================================
# ⭐ REMOVE DEVICE (Not allowed for current device)
# =====================================================================
@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def remove_device(request, device_id):
    try:
        device = UserDevice.objects.get(id=device_id, user=request.user)

        if device.is_current:
            return Response(
                {"error": "Cannot remove the current device."},
                status=400
            )

        device.delete()
        return Response({"message": "Device removed successfully."}, status=200)

    except UserDevice.DoesNotExist:
        return Response({"error": "Device not found."}, status=404)


# =====================================================================
# ⭐ SET CURRENT DEVICE (Mark selected device → current)
# =====================================================================
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def set_current_device(request, device_id):
    try:
        device = UserDevice.objects.get(id=device_id, user=request.user)

        # Mark all other devices as NOT current
        UserDevice.objects.filter(user=request.user).update(is_current=False)

        # Activate this one
        device.is_current = True
        device.is_active = True
        device.last_login_at = timezone.now()  # saves in UTC but correct
        device.save()

        return Response({"message": "Device set as current."}, status=200)

    except UserDevice.DoesNotExist:
        return Response({"error": "Device not found."}, status=404)


# =====================================================================
# ⭐ LOGOUT DEVICE (Deactivate)
# =====================================================================
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def logout_device(request, device_id):
    try:
        device = UserDevice.objects.get(id=device_id, user=request.user)

        if device.is_current:
            return Response(
                {"error": "Cannot logout the current device."},
                status=400
            )

        device.is_active = False
        device.save()

        return Response({"message": "Device logged out successfully."}, status=200)

    except UserDevice.DoesNotExist:
        return Response({"error": "Device not found."}, status=404)
