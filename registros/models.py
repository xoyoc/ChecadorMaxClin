from django.db import models
from django.utils import timezone
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from checador.storage_backends import MediaStorage
from empleados.models import Empleado

# Zona horaria de México
MEXICO_TZ = ZoneInfo('America/Mexico_City')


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
        ordering = ['-fecha', '-hora_entrada']
        unique_together = ['empleado', 'fecha']

    def __str__(self):
        return f"{self.empleado.codigo_empleado} - {self.fecha}"

    def _obtener_turno_asignado(self):
        """Busca el turno asignado: primero en AsignacionTurno, luego fallback a Horario"""
        from horarios.models import AsignacionTurno
        # 1. Buscar AsignacionTurno para empleado+fecha
        try:
            asignacion = AsignacionTurno.objects.select_related('turno').get(
                empleado=self.empleado, fecha=self.fecha
            )
            if asignacion.es_descanso:
                return None
            return asignacion.turno
        except AsignacionTurno.DoesNotExist:
            pass

        # 2. Fallback: buscar Horario con turno asociado
        dia_semana = self.fecha.isoweekday()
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
        # 1. Buscar AsignacionTurno
        try:
            asignacion = AsignacionTurno.objects.select_related('turno').get(
                empleado=self.empleado, fecha=self.fecha
            )
            if asignacion.es_descanso or not asignacion.turno:
                return None, None
            return asignacion.turno.hora_entrada, asignacion.turno.tolerancia_minutos
        except AsignacionTurno.DoesNotExist:
            pass

        # 2. Fallback: Horario por día de semana
        dia_semana = self.fecha.isoweekday()
        try:
            horario = self.empleado.horarios.get(dia_semana=dia_semana, activo=True)
            return horario.hora_entrada, horario.tolerancia_minutos
        except Exception:
            return None, None

    def calcular_horas_trabajadas(self):
        """Calcula las horas trabajadas si hay entrada y salida, restando break"""
        if self.hora_entrada and self.hora_salida:
            entrada = datetime.combine(self.fecha, self.hora_entrada)
            salida = datetime.combine(self.fecha, self.hora_salida)

            # Si la salida es antes que la entrada, asumir que es el día siguiente
            if salida < entrada:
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


class ReporteDestinatario(models.Model):
    """Modelo para configurar destinatarios de reportes automáticos"""

    TIPO_REPORTE_CHOICES = [
        ('semanal', 'Semanal'),
        ('mensual', 'Mensual'),
        ('ambos', 'Ambos'),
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
