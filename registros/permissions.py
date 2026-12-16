from rest_framework import permissions
from django.utils import timezone
from .models import Quiosco


class IsQuioscoAuthorized(permissions.BasePermission):
    """
    Permiso para validar que la solicitud proviene de un quiosco autorizado
    mediante el encabezado X-Kiosk-Token o el campo kiosk_token en los datos.
    """
    def has_permission(self, request, view):
        token = request.headers.get('X-Kiosk-Token') or request.data.get('kiosk_token')
        if not token:
            return False

        token_hash = Quiosco.hash_token(token)
        try:
            quiosco = Quiosco.objects.get(token_hash=token_hash, activo=True)
            quiosco.ultimo_uso = timezone.now()
            quiosco.save(update_fields=['ultimo_uso'])
            request.quiosco = quiosco
            return True
        except Quiosco.DoesNotExist:
            return False
