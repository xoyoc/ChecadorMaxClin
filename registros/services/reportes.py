from datetime import datetime, date, timedelta
from django.db.models import Count, Sum
from empleados.models import Empleado
from registros.models import RegistroAsistencia
from horarios.models import AsignacionTurno


def calcular_faltas_empleado(empleado, fecha_inicio, fecha_fin):
    """Calcula las faltas de un empleado en un período.
    Una falta ocurre cuando hay turno asignado (no descanso) pero no hay registro de entrada.
    """
    if isinstance(fecha_inicio, str):
        fecha_inicio = datetime.strptime(fecha_inicio, '%Y-%m-%d').date()
    if isinstance(fecha_fin, str):
        fecha_fin = datetime.strptime(fecha_fin, '%Y-%m-%d').date()

    asignaciones = AsignacionTurno.objects.filter(
        empleado=empleado,
        fecha__gte=fecha_inicio,
        fecha__lte=fecha_fin,
        es_descanso=False,
        turno__isnull=False
    ).values_list('fecha', flat=True)

    registros = RegistroAsistencia.objects.filter(
        empleado=empleado,
        fecha_jornada__gte=fecha_inicio,
        fecha_jornada__lte=fecha_fin,
        hora_entrada__isnull=False
    ).values_list('fecha_jornada', flat=True)

    fechas_con_turno = set(asignaciones)
    fechas_con_registro = set(registros)

    return len(fechas_con_turno - fechas_con_registro)


def calcular_horas_extra_semana(empleado, fecha_inicio, fecha_fin):
    """Calcula horas normales, dobles y triples por semana (2027 rules: 46h regular, 9h double max)."""
    if isinstance(fecha_inicio, str):
        fecha_inicio = datetime.strptime(fecha_inicio, '%Y-%m-%d').date()
    if isinstance(fecha_fin, str):
        fecha_fin = datetime.strptime(fecha_fin, '%Y-%m-%d').date()

    registros = RegistroAsistencia.objects.filter(
        empleado=empleado,
        fecha_jornada__gte=fecha_inicio,
        fecha_jornada__lte=fecha_fin,
        hora_entrada__isnull=False,
        hora_salida__isnull=False
    )

    total_horas = sum(r.horas_trabajadas for r in registros)
    horas_normales = min(total_horas, 46.0)
    excedente = max(total_horas - 46.0, 0.0)
    horas_dobles = min(excedente, 9.0)
    horas_triples = max(excedente - 9.0, 0.0)

    return {
        'horas_totales': round(total_horas, 2),
        'horas_normales': round(horas_normales, 2),
        'horas_dobles': round(horas_dobles, 2),
        'horas_triples': round(horas_triples, 2),
    }


def calcular_estadisticas(registros, empleados_activos, fecha_inicio, fecha_fin):
    """Calcula las estadísticas comunes para ambos reportes."""
    if isinstance(fecha_inicio, str):
        fecha_inicio = datetime.strptime(fecha_inicio, '%Y-%m-%d').date()
    if isinstance(fecha_fin, str):
        fecha_fin = datetime.strptime(fecha_fin, '%Y-%m-%d').date()

    total_empleados = empleados_activos.count()
    total_registros = registros.filter(hora_entrada__isnull=False).count()
    total_retardos = registros.filter(retardo=True).count()
    horas_totales = sum(r.horas_trabajadas for r in registros)

    total_faltas = 0
    for empleado in empleados_activos:
        total_faltas += calcular_faltas_empleado(empleado, fecha_inicio, fecha_fin)

    dias_laborales = registros.values('fecha_jornada').distinct().count()
    if dias_laborales > 0 and total_empleados > 0:
        esperados = dias_laborales * total_empleados
        tasa_asistencia = (total_registros / esperados) * 100 if esperados > 0 else 0
    else:
        tasa_asistencia = 0

    return {
        'total_empleados': total_empleados,
        'total_registros': total_registros,
        'total_retardos': total_retardos,
        'total_faltas': total_faltas,
        'horas_totales': round(horas_totales, 1),
        'tasa_asistencia': round(tasa_asistencia, 1),
    }


def generar_concentrado_periodo(fecha_inicio, fecha_fin):
    """Genera el concentrado y estadísticas de asistencia para un período dado."""
    if isinstance(fecha_inicio, str):
        fecha_inicio = datetime.strptime(fecha_inicio, '%Y-%m-%d').date()
    if isinstance(fecha_fin, str):
        fecha_fin = datetime.strptime(fecha_fin, '%Y-%m-%d').date()

    empleados_activos = Empleado.objects.filter(activo=True).select_related('user')
    registros = RegistroAsistencia.objects.filter(
        fecha_jornada__gte=fecha_inicio,
        fecha_jornada__lte=fecha_fin,
        empleado__activo=True
    ).select_related('empleado', 'empleado__user')

    stats = calcular_estadisticas(registros, empleados_activos, fecha_inicio, fecha_fin)

    empleados_data = []
    for emp in empleados_activos.order_by('codigo_empleado'):
        regs = registros.filter(empleado=emp)
        dias_trabajados = regs.filter(hora_entrada__isnull=False).count()
        retardos = regs.filter(retardo=True).count()
        horas_totales = sum(r.horas_trabajadas for r in regs)
        faltas = calcular_faltas_empleado(emp, fecha_inicio, fecha_fin)
        extras = calcular_horas_extra_semana(emp, fecha_inicio, fecha_fin)

        empleados_data.append({
            'empleado': emp,
            'codigo': emp.codigo_empleado,
            'nombre': emp.nombre_completo,
            'departamento': emp.departamento or 'N/A',
            'dias_trabajados': dias_trabajados,
            'faltas': faltas,
            'retardos': retardos,
            'horas_totales': round(horas_totales, 2),
            'horas_normales': extras['horas_normales'],
            'horas_dobles': extras['horas_dobles'],
            'horas_triples': extras['horas_triples'],
        })

    return {
        'periodo': {
            'inicio': fecha_inicio,
            'fin': fecha_fin,
        },
        'estadisticas': stats,
        'empleados': empleados_data,
    }
