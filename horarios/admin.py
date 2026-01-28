from django.contrib import admin
from .models import Turno, Horario, AsignacionTurno


@admin.register(Turno)
class TurnoAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'hora_entrada', 'hora_salida', 'tiempo_break', 'tolerancia_minutos', 'horas_turno', 'horas_efectivas', 'activo')
    list_filter = ('activo',)
    search_fields = ('nombre',)
    readonly_fields = ('fecha_creacion', 'fecha_actualizacion')


@admin.register(Horario)
class HorarioAdmin(admin.ModelAdmin):
    list_display = ('empleado', 'get_dia', 'hora_entrada', 'hora_salida', 'turno', 'horas_dia', 'activo')
    list_filter = ('dia_semana', 'activo', 'turno')
    search_fields = ('empleado__codigo_empleado', 'empleado__user__first_name', 'empleado__user__last_name')
    readonly_fields = ('fecha_creacion', 'fecha_actualizacion', 'horas_dia')

    fieldsets = (
        ('Empleado', {
            'fields': ('empleado',)
        }),
        ('Horario', {
            'fields': ('dia_semana', 'hora_entrada', 'hora_salida', 'tolerancia_minutos', 'turno')
        }),
        ('Estado', {
            'fields': ('activo', 'fecha_creacion', 'fecha_actualizacion')
        }),
    )

    def get_dia(self, obj):
        return obj.get_dia_semana_display()
    get_dia.short_description = 'Día'


@admin.register(AsignacionTurno)
class AsignacionTurnoAdmin(admin.ModelAdmin):
    list_display = ('empleado', 'fecha', 'turno', 'es_descanso')
    list_filter = ('fecha', 'turno', 'es_descanso')
    search_fields = ('empleado__codigo_empleado', 'empleado__user__first_name', 'empleado__user__last_name')
    date_hierarchy = 'fecha'
