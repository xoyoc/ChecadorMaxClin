from django.db import models
from django.core.exceptions import ValidationError
from empleados.models import Empleado


class Turno(models.Model):
    """Modelo para definir turnos de trabajo predefinidos"""

    nombre = models.CharField(
        max_length=100,
        unique=True,
        verbose_name='Nombre del Turno'
    )
    hora_entrada = models.TimeField(verbose_name='Hora de Entrada')
    hora_salida = models.TimeField(verbose_name='Hora de Salida')
    tolerancia_minutos = models.IntegerField(
        default=10,
        verbose_name='Tolerancia (minutos)',
        help_text='Minutos de tolerancia para entrada'
    )
    tiempo_break = models.IntegerField(
        default=0,
        verbose_name='Tiempo de Break (minutos)',
        help_text='Minutos de break que se descuentan de las horas trabajadas'
    )
    activo = models.BooleanField(
        default=True,
        verbose_name='Activo'
    )

    fecha_creacion = models.DateTimeField(auto_now_add=True)
    fecha_actualizacion = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Turno'
        verbose_name_plural = 'Turnos'
        ordering = ['nombre']

    def __str__(self):
        return f"{self.nombre} ({self.hora_entrada} - {self.hora_salida})"

    @property
    def horas_turno(self):
        """Calcula las horas totales del turno"""
        from datetime import datetime, timedelta
        entrada = datetime.combine(datetime.today(), self.hora_entrada)
        salida = datetime.combine(datetime.today(), self.hora_salida)
        if salida <= entrada:
            salida += timedelta(days=1)
        diferencia = salida - entrada
        return diferencia.total_seconds() / 3600

    @property
    def horas_efectivas(self):
        """Calcula las horas efectivas (restando break)"""
        return self.horas_turno - (self.tiempo_break / 60)


class Horario(models.Model):
    """Modelo para definir horarios de trabajo de empleados"""
    
    DIAS_SEMANA = [
        (1, 'Lunes'),
        (2, 'Martes'),
        (3, 'Miércoles'),
        (4, 'Jueves'),
        (5, 'Viernes'),
        (6, 'Sábado'),
        (7, 'Domingo'),
    ]
    
    empleado = models.ForeignKey(
        Empleado,
        on_delete=models.CASCADE,
        related_name='horarios',
        verbose_name='Empleado'
    )
    dia_semana = models.IntegerField(
        choices=DIAS_SEMANA,
        verbose_name='Día de la Semana'
    )
    hora_entrada = models.TimeField(verbose_name='Hora de Entrada')
    hora_salida = models.TimeField(verbose_name='Hora de Salida')
    
    # Configuración adicional
    tolerancia_minutos = models.IntegerField(
        default=10,
        verbose_name='Tolerancia (minutos)',
        help_text='Minutos de tolerancia para entrada'
    )
    turno = models.ForeignKey(
        Turno,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='horarios',
        verbose_name='Turno'
    )
    activo = models.BooleanField(
        default=True,
        verbose_name='Activo'
    )

    fecha_creacion = models.DateTimeField(auto_now_add=True)
    fecha_actualizacion = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Horario'
        verbose_name_plural = 'Horarios'
        ordering = ['empleado', 'dia_semana']
        unique_together = ['empleado', 'dia_semana']
    
    def __str__(self):
        return f"{self.empleado.codigo_empleado} - {self.get_dia_semana_display()}: {self.hora_entrada} - {self.hora_salida}"
    
    def clean(self):
        """Validación personalizada"""
        if self.hora_salida <= self.hora_entrada:
            raise ValidationError('La hora de salida debe ser posterior a la hora de entrada.')
    
    @property
    def horas_dia(self):
        """Calcula las horas de trabajo del día"""
        from datetime import datetime, timedelta
        entrada = datetime.combine(datetime.today(), self.hora_entrada)
        salida = datetime.combine(datetime.today(), self.hora_salida)
        diferencia = salida - entrada
        return diferencia.total_seconds() / 3600


class AsignacionTurno(models.Model):
    """Modelo para asignar turnos a empleados por día específico (Rol Mensual)"""

    empleado = models.ForeignKey(
        Empleado,
        on_delete=models.CASCADE,
        related_name='asignaciones_turno',
        verbose_name='Empleado'
    )
    fecha = models.DateField(verbose_name='Fecha')
    turno = models.ForeignKey(
        Turno,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='asignaciones',
        verbose_name='Turno'
    )
    es_descanso = models.BooleanField(
        default=False,
        verbose_name='Es Descanso'
    )

    fecha_creacion = models.DateTimeField(auto_now_add=True)
    fecha_actualizacion = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Asignación de Turno'
        verbose_name_plural = 'Asignaciones de Turno'
        ordering = ['fecha', 'empleado']
        unique_together = ['empleado', 'fecha']

    def __str__(self):
        if self.es_descanso:
            return f"{self.empleado.codigo_empleado} - {self.fecha} - Descanso"
        return f"{self.empleado.codigo_empleado} - {self.fecha} - {self.turno}"
