import hashlib
from django.db import models
from django.utils import timezone
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError

from checador.storage_backends import MediaStorage
from empleados.models import Empleado

# Zona horaria de México
MEXICO_TZ = ZoneInfo('America/Mexico_City')


class Sucursal(models.Model):
    """Modelo para representar una sucursal del sistema"""
    nombre = models.CharField(max_length=100, unique=True, verbose_name='Nombre')
    direccion = models.TextField(blank=True, null=True, verbose_name='Dirección')
    zona_horaria = models.CharField(max_length=50, default='America/Mexico_City', verbose_name='Zona Horaria')
    activa = models.BooleanField(default=True, verbose_name='Activa')
    latitud = models.FloatField(blank=True, null=True, verbose_name='Latitud')
    longitud = models.FloatField(blank=True, null=True, verbose_name='Longitud')
    radio_metros = models.IntegerField(default=100, verbose_name='Radio en metros')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Fecha de creación')

    class Meta:
        verbose_name = 'Sucursal'
        verbose_name_plural = 'Sucursales'
        ordering = ['nombre']

    def __str__(self):
        return self.nombre


class Quiosco(models.Model):
    """Modelo para representar un quiosco de registro en una sucursal"""
    sucursal = models.ForeignKey(
        Sucursal,
        on_delete=models.CASCADE,
        related_name='quioscos',
        verbose_name='Sucursal'
    )
    nombre = models.CharField(max_length=100, verbose_name='Nombre')
    token_hash = models.CharField(max_length=64, unique=True, verbose_name='Hash del token')
    ultimo_uso = models.DateTimeField(blank=True, null=True, verbose_name='Último uso')
    activo = models.BooleanField(default=True, verbose_name='Activo')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Fecha de creación')

    class Meta:
        verbose_name = 'Quiosco'
        verbose_name_plural = 'Quioscos'
        ordering = ['sucursal', 'nombre']

    @staticmethod
    def hash_token(raw_token):
        """Genera hash SHA256 del token crudo"""
        return hashlib.sha256(raw_token.encode('utf-8')).hexdigest()

    def __str__(self):
        return f"{self.nombre} ({self.sucursal.nombre})"


class RegistroAuditoria(models.Model):
    """Modelo para auditoría de cambios en registros de asistencia"""
    registro = models.ForeignKey(
        'RegistroAsistencia',
        on_delete=models.CASCADE,
        related_name='auditorias',
        verbose_name='Registro de Asistencia'
    )
    usuario = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name='Usuario'
    )
    fecha_modificacion = models.DateTimeField(auto_now_add=True, verbose_name='Fecha de modificación')
    valor_anterior = models.JSONField(verbose_name='Valor anterior')
    valor_nuevo = models.JSONField(verbose_name='Valor nuevo')
    motivo = models.TextField(verbose_name='Motivo')

    class Meta:
        verbose_name = 'Registro de Auditoría'
        verbose_name_plural = 'Registros de Auditoría'
        ordering = ['-fecha_modificacion']

    def __str__(self):
        return f"Auditoría Registro {self.registro.id} por {self.usuario}"


# Campos de RegistroAsistencia que se guardan en la bitácora (S7)
CAMPOS_AUDITADOS = (
    'empleado_id', 'fecha', 'fecha_jornada', 'hora_entrada', 'hora_salida',
    'retardo', 'justificado', 'dudoso', 'notas', 'sucursal_id', 'quiosco_id',
)


def instantanea_registro(registro):
    """Devuelve un dict serializable con los campos auditados del registro."""
    datos = {}
    for campo in CAMPOS_AUDITADOS:
        valor = getattr(registro, campo, None)
        datos[campo] = valor.isoformat() if hasattr(valor, 'isoformat') else valor
    return datos


def registrar_auditoria(registro, usuario, valor_anterior, motivo):
    """Guarda en la bitácora un cambio a un registro si algún campo cambió."""
    valor_nuevo = instantanea_registro(registro)
    if valor_anterior == valor_nuevo:
        return None
    return RegistroAuditoria.objects.create(
        registro=registro,
        usuario=usuario if getattr(usuario, 'is_authenticated', False) else None,
        valor_anterior=valor_anterior,
        valor_nuevo=valor_nuevo,
        motivo=motivo,
    )


def fecha_mexico():
    """Retorna la fecha actual en zona horaria de México"""
    return timezone.now().astimezone(MEXICO_TZ).date()


class RegistroAsistencia(models.Model):
    """Modelo para registrar asistencias de empleados"""

    TIPO_REGISTRO_CHOICES = [
        ('entrada', 'Entrada'),
        ('salida', 'Salida'),
    ]

    empleado = models.ForeignKey(
        Empleado,
        on_delete=models.CASCADE,
        related_name='registros',
        verbose_name='Empleado'
    )
    fecha = models.DateField(
        default=fecha_mexico,
        verbose_name='Fecha'
    )
    fecha_jornada = models.DateField(
        default=fecha_mexico,
        verbose_name='Fecha de Jornada',
        db_index=True
    )
    hora_entrada = models.TimeField(
        null=True,
        blank=True,
        verbose_name='Hora de Entrada'
    )
    hora_salida = models.TimeField(
        null=True,
        blank=True,
        verbose_name='Hora de Salida'
    )
    horas_trabajadas = models.FloatField(
        default=0,
        verbose_name='Horas Trabajadas'
    )

    # Reconocimiento facial
    reconocimiento_facial = models.BooleanField(
        default=False,
        verbose_name='Reconocimiento Facial'
    )
    foto_registro = models.ImageField(
        storage=MediaStorage(),
        upload_to='asistencias/',
        null=True,
        blank=True,
        verbose_name='Foto de Registro'
    )
    confianza_reconocimiento = models.FloatField(
        null=True,
        blank=True,
        verbose_name='Confianza del Reconocimiento',
        help_text='Porcentaje de confianza del reconocimiento facial'
    )
    quiosco = models.ForeignKey(
        Quiosco,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='registros',
        verbose_name='Quiosco'
    )
    sucursal = models.ForeignKey(
        Sucursal,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='registros',
        verbose_name='Sucursal'
    )
    foto_evidencia = models.ImageField(
        storage=MediaStorage(),
        upload_to='asistencias/evidencia/',
        null=True,
        blank=True,
        verbose_name='Foto de Evidencia'
    )
    dudoso = models.BooleanField(
        default=False,
        verbose_name='Dudoso',
        help_text='Checada a revisar: confianza en zona gris, prueba de vida dudosa o salida faltante'
    )
    # SHA-256 de la foto de entrada y de salida (S6: rechazar imágenes ya usadas)
    foto_hash = models.CharField(max_length=64, blank=True, default='', db_index=True)
    foto_hash_salida = models.CharField(max_length=64, blank=True, default='', db_index=True)

    # Ubicación (opcional para GPS)
    ubicacion = models.CharField(
        max_length=255,
        blank=True,
        verbose_name='Ubicación'
    )
    latitud = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True,
        verbose_name='Latitud'
    )
    longitud = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True,
        verbose_name='Longitud'
    )

    # Validación y estado
    retardo = models.BooleanField(
        default=False,
        verbose_name='Retardo'
    )
    justificado = models.BooleanField(
        default=False,
        verbose_name='Justificado'
    )
    notas = models.TextField(
        blank=True,
        verbose_name='Notas'
    )

    fecha_creacion = models.DateTimeField(auto_now_add=True)
    fecha_actualizacion = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Registro de Asistencia'
        verbose_name_plural = 'Registros de Asistencia'
        ordering = ['-fecha_jornada', '-hora_entrada']
        # Removed unique_together to allow multiple shifts per day
        indexes = [
            models.Index(fields=['empleado', 'fecha_jornada']),
            models.Index(fields=['empleado', 'fecha', 'hora_entrada']),
        ]

    def __str__(self):
        return f"{self.empleado.codigo_empleado} - {self.fecha_jornada}"

    def _obtener_turno_asignado(self):
        """Busca el turno asignado: primero en AsignacionTurno, luego fallback a Horario"""
        from horarios.models import AsignacionTurno
        f_jornada = self.fecha_jornada or self.fecha
        # 1. Buscar AsignacionTurno para empleado+fecha_jornada
        try:
            asignacion = AsignacionTurno.objects.select_related('turno').get(
                empleado=self.empleado, fecha=f_jornada
            )
            if asignacion.es_descanso:
                return None
            return asignacion.turno
        except AsignacionTurno.DoesNotExist:
            pass

        # 2. Fallback: buscar Horario con turno asociado
        dia_semana = f_jornada.isoweekday()
        try:
            horario = self.empleado.horarios.select_related('turno').get(
                dia_semana=dia_semana, activo=True
            )
            return horario.turno
        except Exception:
            return None

    def _obtener_tiempo_break(self):
        """Obtiene el tiempo de break en minutos del turno asignado"""
        turno = self._obtener_turno_asignado()
        if turno:
            return turno.tiempo_break
        return 0

    def _obtener_horario_esperado(self):
        """Obtiene hora de entrada y tolerancia esperada: primero AsignacionTurno, luego Horario"""
        from horarios.models import AsignacionTurno
        f_jornada = self.fecha_jornada or self.fecha
        # 1. Buscar AsignacionTurno
        try:
            asignacion = AsignacionTurno.objects.select_related('turno').get(
                empleado=self.empleado, fecha=f_jornada
            )
            if asignacion.es_descanso or not asignacion.turno:
                return None, None
            return asignacion.turno.hora_entrada, asignacion.turno.tolerancia_minutos
        except AsignacionTurno.DoesNotExist:
            pass

        # 2. Fallback: Horario por día de semana
        dia_semana = f_jornada.isoweekday()
        try:
            horario = self.empleado.horarios.get(dia_semana=dia_semana, activo=True)
            return horario.hora_entrada, horario.tolerancia_minutos
        except Exception:
            return None, None

    def calcular_horas_trabajadas(self):
        """Calcula las horas trabajadas si hay entrada y salida, restando break"""
        if self.hora_entrada and self.hora_salida:
            f_jornada = self.fecha_jornada or self.fecha
            entrada = datetime.combine(f_jornada, self.hora_entrada)
            salida = datetime.combine(f_jornada, self.hora_salida)

            # Si la salida es antes o igual que la entrada, asumir que es el día siguiente
            if salida <= entrada:
                salida += timedelta(days=1)

            diferencia = salida - entrada
            horas = diferencia.total_seconds() / 3600

            # Restar tiempo de break
            tiempo_break = self._obtener_tiempo_break()
            if tiempo_break > 0:
                horas -= tiempo_break / 60

            self.horas_trabajadas = max(horas, 0)
            return self.horas_trabajadas
        return 0

    def clean(self):
        super().clean()
        if self.hora_entrada and self.hora_salida:
            f_jornada = self.fecha_jornada or self.fecha
            entrada_dt = datetime.combine(f_jornada, self.hora_entrada)
            salida_dt = datetime.combine(f_jornada, self.hora_salida)
            if salida_dt <= entrada_dt:
                salida_dt += timedelta(days=1)

            overlapping = RegistroAsistencia.objects.filter(
                empleado=self.empleado
            ).exclude(pk=self.pk)
            for r in overlapping:
                if r.hora_entrada:
                    r_jornada = r.fecha_jornada or r.fecha
                    r_ent = datetime.combine(r_jornada, r.hora_entrada)
                    r_sal = datetime.combine(r_jornada, r.hora_salida) if r.hora_salida else (r_ent + timedelta(hours=8))
                    if r_sal <= r_ent:
                        r_sal += timedelta(days=1)
                    if max(entrada_dt, r_ent) < min(salida_dt, r_sal):
                        raise ValidationError("Existe solapamiento con otro turno registrado para este empleado.")

    def verificar_autocierre(self, ahora=None):
        """Verifica si un turno abierto lleva más de 16 horas y lo marca como salida faltante"""
        if self.hora_entrada and not self.hora_salida:
            if not ahora:
                ahora = timezone.now().astimezone(MEXICO_TZ)
            # fecha = día calendario en que se marcó la entrada
            entrada_dt = datetime.combine(self.fecha or self.fecha_jornada, self.hora_entrada).replace(tzinfo=MEXICO_TZ)
            if (ahora - entrada_dt).total_seconds() > 16 * 3600:
                if self.dudoso and 'Salida faltante' in (self.notas or ''):
                    return False
                self.dudoso = True
                nota_autocierre = "Salida faltante: auto-cerrada por superar 16h sin salida."
                if nota_autocierre not in self.notas:
                    self.notas = (self.notas + "\n" if self.notas else "") + nota_autocierre
                self.save()
                return True
        return False

    def verificar_retardo(self):
        """Verifica si el empleado llegó tarde según su horario asignado"""
        if not self.hora_entrada:
            return False

        hora_esperada, tolerancia_min = self._obtener_horario_esperado()
        if hora_esperada is None:
            return False

        entrada_esperada = datetime.combine(self.fecha, hora_esperada)
        entrada_real = datetime.combine(self.fecha, self.hora_entrada)
        tolerancia = timedelta(minutes=tolerancia_min or 10)

        self.retardo = entrada_real > (entrada_esperada + tolerancia)
        return self.retardo

    def save(self, *args, **kwargs):
        """Override save para calcular campos automáticamente"""
        if self.hora_entrada and self.hora_salida:
            self.calcular_horas_trabajadas()
        if self.hora_entrada:
            self.verificar_retardo()
        super().save(*args, **kwargs)

    @property
    def esta_completo(self):
        """Verifica si el registro tiene entrada y salida"""
        return bool(self.hora_entrada and self.hora_salida)

    @property
    def tiempo_trabajado_str(self):
        """Retorna las horas trabajadas en formato legible"""
        if self.horas_trabajadas:
            horas = int(self.horas_trabajadas)
            minutos = int((self.horas_trabajadas - horas) * 60)
            return f"{horas}h {minutos}m"
        return "0h 0m"


def marcar_salidas_faltantes(ahora=None):
    """Marca como dudosas ("salida faltante") las jornadas sin salida con más
    de 16 h desde la entrada. Devuelve cuántas marcó."""
    ahora = ahora or timezone.now().astimezone(MEXICO_TZ)
    hoy = ahora.date()
    abiertos = RegistroAsistencia.objects.filter(
        hora_entrada__isnull=False,
        hora_salida__isnull=True,
        fecha__gte=hoy - timedelta(days=3),
        fecha__lte=hoy,
    )
    return sum(1 for r in abiertos if r.verificar_autocierre(ahora=ahora))


class AlertaAusencia(models.Model):
    """Registro de alertas de ausencia enviadas, evita duplicados en el mismo día por turno"""

    turno = models.ForeignKey(
        'horarios.Turno',
        on_delete=models.CASCADE,
        related_name='alertas_ausencia',
        verbose_name='Turno'
    )
    fecha = models.DateField(verbose_name='Fecha')
    empleados_ausentes = models.IntegerField(default=0, verbose_name='Empleados Ausentes')
    fecha_envio = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Alerta de Ausencia'
        verbose_name_plural = 'Alertas de Ausencia'
        unique_together = ['turno', 'fecha']
        ordering = ['-fecha']

    def __str__(self):
        return f"Alerta {self.turno} — {self.fecha} ({self.empleados_ausentes} ausentes)"


class ReporteDestinatario(models.Model):
    """Modelo para configurar destinatarios de reportes automáticos"""

    TIPO_REPORTE_CHOICES = [
        ('semanal', 'Semanal'),
        ('mensual', 'Mensual'),
        ('ausencias', 'Alertas de Ausencia'),
        ('ambos', 'Todos (Semanal + Mensual + Ausencias)'),
    ]

    nombre = models.CharField(max_length=100, verbose_name='Nombre')
    email = models.EmailField(verbose_name='Correo Electrónico')
    tipo_reporte = models.CharField(
        max_length=10,
        choices=TIPO_REPORTE_CHOICES,
        default='ambos',
        verbose_name='Tipo de Reporte'
    )
    activo = models.BooleanField(default=True, verbose_name='Activo')

    fecha_creacion = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Destinatario de Reporte'
        verbose_name_plural = 'Destinatarios de Reportes'
        ordering = ['nombre']

    def __str__(self):
        return f"{self.nombre} ({self.email}) - {self.get_tipo_reporte_display()}"
