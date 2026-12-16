import hashlib
import time
from decimal import Decimal
from datetime import datetime, date, timedelta

from django.conf import settings
from django.core.cache import cache
from django.core.files import File
from django.db.models import Q
from rest_framework import viewsets, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated, AllowAny
from django.utils import timezone
from zoneinfo import ZoneInfo
from .models import RegistroAsistencia, instantanea_registro, registrar_auditoria
from .permissions import IsQuioscoAuthorized

# Zona horaria de México
MEXICO_TZ = ZoneInfo('America/Mexico_City')

# Una jornada abierta se puede cerrar hasta 16 h después de la entrada
VENTANA_JORNADA_HORAS = 16
ANTI_REPETICION_SEGUNDOS = 120
# Coincidencia válida (distancia <= 0.6, confianza >= 40%) pero por debajo de
# este valor se marca como dudosa para revisión (S5)
CONFIANZA_DUDOSA = 50.0
from empleados.models import Empleado
from .services import FacialRecognitionService
from rest_framework import serializers as rest_serializers


class RegistroAsistenciaSerializer(rest_serializers.ModelSerializer):
    """Serializer para registros de asistencia"""
    empleado_nombre = rest_serializers.CharField(source='empleado.nombre_completo', read_only=True)
    empleado_codigo = rest_serializers.CharField(source='empleado.codigo_empleado', read_only=True)
    esta_completo = rest_serializers.ReadOnlyField()
    tiempo_trabajado_str = rest_serializers.ReadOnlyField()
    
    class Meta:
        model = RegistroAsistencia
        fields = '__all__'
        read_only_fields = ('id', 'fecha_creacion', 'fecha_actualizacion', 'horas_trabajadas', 'retardo', 'foto_hash', 'foto_hash_salida')


class MarcarAsistenciaSerializer(rest_serializers.Serializer):
    """Serializer para marcar asistencia con reconocimiento facial"""
    foto = rest_serializers.ImageField(required=True)
    tipo = rest_serializers.ChoiceField(choices=['entrada', 'salida'], required=True)
    latitud = rest_serializers.DecimalField(max_digits=9, decimal_places=6, required=False, allow_null=True)
    longitud = rest_serializers.DecimalField(max_digits=9, decimal_places=6, required=False, allow_null=True)
    ubicacion = rest_serializers.CharField(required=False, allow_blank=True)


class RegistroAsistenciaViewSet(viewsets.ModelViewSet):
    """ViewSet para registros de asistencia"""
    queryset = RegistroAsistencia.objects.all().select_related('empleado', 'empleado__user')
    permission_classes = [IsAuthenticated]
    serializer_class = RegistroAsistenciaSerializer
    
    def get_queryset(self):
        queryset = super().get_queryset()
        
        # Filtrar por empleado
        empleado_id = self.request.query_params.get('empleado', None)
        if empleado_id:
            queryset = queryset.filter(empleado_id=empleado_id)
        
        # Filtrar por fecha
        fecha = self.request.query_params.get('fecha', None)
        if fecha:
            queryset = queryset.filter(fecha=fecha)
        
        # Filtrar por rango de fechas
        fecha_inicio = self.request.query_params.get('fecha_inicio', None)
        fecha_fin = self.request.query_params.get('fecha_fin', None)
        if fecha_inicio and fecha_fin:
            queryset = queryset.filter(fecha__range=[fecha_inicio, fecha_fin])
        
        return queryset.order_by('-fecha', '-hora_entrada')
    
    @action(detail=False, methods=['post'], permission_classes=[IsQuioscoAuthorized], authentication_classes=[])
    def marcar_entrada(self, request):
        """Marcar entrada con reconocimiento facial - requiere token de quiosco válido"""
        return self._marcar_asistencia(request, 'entrada')

    @action(detail=False, methods=['post'], permission_classes=[IsQuioscoAuthorized], authentication_classes=[])
    def marcar_salida(self, request):
        """Marcar salida con reconocimiento facial - requiere token de quiosco válido"""
        return self._marcar_asistencia(request, 'salida')

    def perform_update(self, serializer):
        """S7: toda edición por API queda en la bitácora con motivo obligatorio."""
        motivo = (self.request.data.get('motivo') or '').strip()
        if not motivo:
            raise rest_serializers.ValidationError({'motivo': 'Indica el motivo del cambio (bitácora STPS).'})
        antes = instantanea_registro(serializer.instance)
        registro = serializer.save()
        registrar_auditoria(registro, self.request.user, antes, motivo)

    def perform_destroy(self, instance):
        raise PermissionDenied('Los registros de asistencia no se borran; corrígelos con un motivo.')

    def _marcar_asistencia(self, request, tipo):
        """Marca entrada o salida con reconocimiento facial.

        - Hora siempre del servidor (America/Mexico_City).
        - Entrada: abre una jornada nueva; se permiten varias por día (turnos
          dobles) mientras no haya otra abierta.
        - Salida: cierra la jornada abierta más reciente aunque haya empezado
          ayer (turno nocturno), con límite de VENTANA_JORNADA_HORAS.
        - Anti-repetición (S6): foto idéntica ya usada, mismo tipo en < 2 min y
          límite de peticiones por quiosco.
        - Dudosos (S5): confianza en zona gris o prueba de vida dudosa se
          guardan pero quedan marcados para revisión.
        """
        serializer = MarcarAsistenciaSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        foto = serializer.validated_data['foto']
        latitud = serializer.validated_data.get('latitud')
        longitud = serializer.validated_data.get('longitud')
        ubicacion = serializer.validated_data.get('ubicacion', '')

        quiosco = getattr(request, 'quiosco', None)
        sucursal = quiosco.sucursal if quiosco else None

        if quiosco and not _permitir_peticion_quiosco(quiosco):
            return Response({
                'success': False,
                'message': 'Demasiadas peticiones desde este quiosco. Espera un momento.'
            }, status=status.HTTP_429_TOO_MANY_REQUESTS)

        # S6: imagen idéntica ya usada (se revisa antes del reconocimiento: es barato)
        foto.seek(0)
        foto_hash = hashlib.sha256(foto.read()).hexdigest()
        foto.seek(0)
        if RegistroAsistencia.objects.filter(Q(foto_hash=foto_hash) | Q(foto_hash_salida=foto_hash)).exists():
            return Response({
                'success': False,
                'message': 'Registro duplicado: esta misma fotografía ya fue utilizada'
            }, status=status.HTTP_400_BAD_REQUEST)

        image = FacialRecognitionService.load_image_from_file(foto)
        if image is None:
            return Response({
                'success': False,
                'message': 'No se pudo cargar la imagen'
            }, status=status.HTTP_400_BAD_REQUEST)

        # S3: prueba de vida pasiva con los cuadros extra que manda la tablet.
        motivos_dudoso = []
        cuadros_extra = request.FILES.getlist('frames')
        if cuadros_extra:
            cuadros = []
            for f in cuadros_extra[:4]:
                img = FacialRecognitionService.load_image_from_file(f)
                if img is not None:
                    cuadros.append(img)
            cuadros.append(image)
            try:
                vivo, msg_vida = FacialRecognitionService.validate_passive_liveness(cuadros)
            except Exception:
                vivo, msg_vida = False, 'Prueba de vida no evaluable'
            if not vivo:
                motivos_dudoso.append(msg_vida)

        empleado, confianza, mensaje = FacialRecognitionService.recognize_employee(image, sucursal=sucursal)
        if not empleado:
            return Response({
                'success': False,
                'message': mensaje
            }, status=status.HTTP_400_BAD_REQUEST)

        if confianza < CONFIANZA_DUDOSA:
            motivos_dudoso.append(f'Confianza baja ({confianza:.1f}%)')

        ahora_mexico = timezone.now().astimezone(MEXICO_TZ)
        hoy = ahora_mexico.date()

        recientes = list(RegistroAsistencia.objects.filter(
            empleado=empleado,
            fecha__gte=hoy - timedelta(days=1),
            hora_entrada__isnull=False,
        ).order_by('-fecha', '-hora_entrada'))

        # S6: "ya checaste" si repite el mismo tipo en menos de 2 minutos
        for r in recientes:
            entrada_dt, salida_dt = _momentos_registro(r)
            ultimo = entrada_dt if tipo == 'entrada' else salida_dt
            if ultimo and (ahora_mexico - ultimo).total_seconds() < ANTI_REPETICION_SEGUNDOS:
                return Response({
                    'success': False,
                    'message': f'Ya checaste {tipo} hace menos de 2 minutos'
                }, status=status.HTTP_400_BAD_REQUEST)

        # Jornada abierta más reciente dentro de la ventana; las más viejas se
        # marcan como "salida faltante" para revisión.
        abierto = None
        for r in recientes:
            if r.hora_salida:
                continue
            entrada_dt, _ = _momentos_registro(r)
            if (ahora_mexico - entrada_dt) <= timedelta(hours=VENTANA_JORNADA_HORAS):
                if abierto is None:
                    abierto = r
            else:
                r.verificar_autocierre(ahora=ahora_mexico)

        if tipo == 'entrada':
            if abierto:
                return Response({
                    'success': False,
                    'message': f'Ya tienes una entrada abierta desde las {abierto.hora_entrada.strftime("%H:%M")}; marca tu salida primero'
                }, status=status.HTTP_400_BAD_REQUEST)
            registro = RegistroAsistencia(
                empleado=empleado,
                fecha=hoy,
                fecha_jornada=hoy,
                hora_entrada=ahora_mexico.time(),
                latitud=latitud if latitud is not None else _decimal_o_none(sucursal and sucursal.latitud),
                longitud=longitud if longitud is not None else _decimal_o_none(sucursal and sucursal.longitud),
                ubicacion=ubicacion or (sucursal.direccion if sucursal and sucursal.direccion else ''),
                quiosco=quiosco,
                sucursal=sucursal,
                foto_hash=foto_hash,
            )
            registro.foto_registro = foto
        else:
            if not abierto:
                return Response({
                    'success': False,
                    'message': f'No hay entrada abierta en las últimas {VENTANA_JORNADA_HORAS} horas para marcar salida'
                }, status=status.HTTP_400_BAD_REQUEST)
            registro = abierto
            registro.hora_salida = ahora_mexico.time()
            registro.foto_hash_salida = foto_hash
            if not registro.foto_registro:
                registro.foto_registro = foto
            if not registro.quiosco and quiosco:
                registro.quiosco = quiosco
            if not registro.sucursal and sucursal:
                registro.sucursal = sucursal

        registro.reconocimiento_facial = True
        registro.confianza_reconocimiento = confianza
        if motivos_dudoso:
            registro.dudoso = True
            nota = f'Revisar {tipo}: ' + '; '.join(motivos_dudoso)
            registro.notas = (registro.notas + '\n' if registro.notas else '') + nota
            if not registro.foto_evidencia:
                foto.seek(0)
                registro.foto_evidencia.save(f'{tipo}_{foto_hash[:16]}.jpg', File(foto), save=False)
        registro.save()

        return Response({
            'success': True,
            'message': f'{tipo.capitalize()} registrada exitosamente',
            'empleado': empleado.nombre_completo,
            'codigo': empleado.codigo_empleado,
            'confianza': f'{confianza:.1f}%',
            'hora': ahora_mexico.strftime('%H:%M:%S'),
            'registro': RegistroAsistenciaSerializer(registro).data
        }, status=status.HTTP_200_OK)


def _momentos_registro(registro):
    """(entrada, salida) como datetimes con zona de México. La salida se
    pasa al día siguiente si es menor o igual que la entrada (turno nocturno)."""
    entrada_dt = datetime.combine(registro.fecha, registro.hora_entrada, tzinfo=MEXICO_TZ)
    salida_dt = None
    if registro.hora_salida:
        salida_dt = datetime.combine(registro.fecha, registro.hora_salida, tzinfo=MEXICO_TZ)
        if salida_dt <= entrada_dt:
            salida_dt += timedelta(days=1)
    return entrada_dt, salida_dt


def _decimal_o_none(valor):
    if valor is None or valor == '':
        return None
    return Decimal(str(valor)).quantize(Decimal('0.000001'))


def _permitir_peticion_quiosco(quiosco):
    """Límite simple por quiosco y minuto (caché de Django)."""
    limite = getattr(settings, 'KIOSK_RATE_LIMIT_PER_MINUTE', 30)
    clave = f'kiosk-rate:{quiosco.pk}:{int(time.time() // 60)}'
    if cache.add(clave, 1, timeout=90):
        return True
    try:
        return cache.incr(clave) <= limite
    except ValueError:
        cache.set(clave, 1, timeout=90)
        return True
