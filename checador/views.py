from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import login, logout, authenticate
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from django.contrib.auth.models import User
from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone
from django.http import JsonResponse, HttpResponse
from django.views.decorators.http import require_POST
from datetime import datetime, timedelta, date
import calendar
import json
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from empleados.models import Empleado
from registros.models import RegistroAsistencia, Sucursal
from horarios.models import Turno, AsignacionTurno, Horario


def calcular_faltas(empleado, fecha_inicio, fecha_fin):
    """
    Calcula las faltas de un empleado en un período.
    Una falta ocurre cuando:
    - Hay una AsignacionTurno con turno asignado (no es descanso)
    - No existe RegistroAsistencia con hora_entrada para esa fecha
    """
    # Obtener días con turno asignado (no descanso)
    asignaciones = AsignacionTurno.objects.filter(
        empleado=empleado,
        fecha__gte=fecha_inicio,
        fecha__lte=fecha_fin,
        es_descanso=False,
        turno__isnull=False
    ).values_list('fecha', flat=True)
    
    # Obtener días con registro de entrada
    registros = RegistroAsistencia.objects.filter(
        empleado=empleado,
        fecha__gte=fecha_inicio,
        fecha__lte=fecha_fin,
        hora_entrada__isnull=False
    ).values_list('fecha', flat=True)
    
    fechas_con_turno = set(asignaciones)
    fechas_con_registro = set(registros)
    
    # Faltas = días con turno pero sin registro de entrada
    faltas = fechas_con_turno - fechas_con_registro
    
    return len(faltas)


def calcular_faltas_periodo(empleados, fecha_inicio, fecha_fin):
    """
    Calcula el total de faltas para un conjunto de empleados en un período.
    Retorna el total de faltas y un diccionario con faltas por empleado.
    """
    total_faltas = 0
    faltas_por_empleado = {}
    
    for empleado in empleados:
        faltas = calcular_faltas(empleado, fecha_inicio, fecha_fin)
        faltas_por_empleado[empleado.id] = faltas
        total_faltas += faltas
    
    return total_faltas, faltas_por_empleado


def login_view(request):
    """Vista de inicio de sesión"""
    if request.user.is_authenticated:
        return redirect('dashboard')
    
    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        
        user = authenticate(request, username=username, password=password)
        
        if user is not None:
            login(request, user)
            messages.success(request, f'¡Bienvenido, {user.get_full_name() or user.username}!')
            
            # Redirigir a la página solicitada o al dashboard
            next_url = request.GET.get('next', 'dashboard')
            return redirect(next_url)
        else:
            messages.error(request, 'Usuario o contraseña incorrectos.')
    
    return render(request, 'auth/login.html')


def register_view(request):
    """Vista de registro de nuevos usuarios (restringida a staff)"""
    if not request.user.is_authenticated or not request.user.is_staff:
        messages.error(request, 'Acceso restringido a personal autorizado.')
        return redirect('login')
    
    if request.method == 'POST':
        username = request.POST.get('username')
        email = request.POST.get('email')
        password = request.POST.get('password')
        password_confirm = request.POST.get('password_confirm')
        first_name = request.POST.get('first_name')
        last_name = request.POST.get('last_name')
        codigo_empleado = request.POST.get('codigo_empleado')
        departamento = request.POST.get('departamento')
        puesto = request.POST.get('puesto')
        
        # Validaciones
        if password != password_confirm:
            messages.error(request, 'Las contraseñas no coinciden.')
            return render(request, 'auth/register.html')
        
        if User.objects.filter(username=username).exists():
            messages.error(request, 'El nombre de usuario ya existe.')
            return render(request, 'auth/register.html')
        
        if User.objects.filter(email=email).exists():
            messages.error(request, 'El correo electrónico ya está registrado.')
            return render(request, 'auth/register.html')
        
        if Empleado.objects.filter(codigo_empleado=codigo_empleado).exists():
            messages.error(request, 'El código de empleado ya está en uso.')
            return render(request, 'auth/register.html')
        
        try:
            # Crear usuario
            user = User.objects.create_user(
                username=username,
                email=email,
                password=password,
                first_name=first_name,
                last_name=last_name
            )
            
            # Crear empleado
            empleado = Empleado.objects.create(
                user=user,
                codigo_empleado=codigo_empleado,
                departamento=departamento,
                puesto=puesto or ''
            )
            
            messages.success(request, '¡Registro exitoso! Ahora registra tu rostro para completar tu perfil.')
            
            # Iniciar sesión automáticamente
            login(request, user)
            
            # Redirigir al registro de rostro
            return redirect('empleados:register_face', empleado_id=empleado.pk)
            
        except Exception as e:
            messages.error(request, f'Error al crear la cuenta: {str(e)}')
    
    return render(request, 'auth/register.html')


def logout_view(request):
    """Vista de cierre de sesión"""
    logout(request)
    messages.success(request, 'Has cerrado sesión exitosamente.')
    return redirect('login')


@login_required
def dashboard_view(request):
    """Dashboard principal"""
    context = {
        'today': timezone.now().date(),
    }
    
    # Obtener empleado del usuario actual
    try:
        empleado = request.user.empleado
        context['empleado'] = empleado
        
        # Obtener registro de hoy
        hoy = timezone.now().date()
        registro_hoy = RegistroAsistencia.objects.filter(
            empleado=empleado,
            fecha=hoy
        ).first()
        context['registro_hoy'] = registro_hoy
        
        # Estadísticas del mes actual
        primer_dia_mes = hoy.replace(day=1)
        registros_mes = RegistroAsistencia.objects.filter(
            empleado=empleado,
            fecha__gte=primer_dia_mes,
            fecha__lte=hoy
        )
        
        context['dias_trabajados'] = registros_mes.filter(hora_entrada__isnull=False).count()
        context['retardos_mes'] = registros_mes.filter(retardo=True).count()
        context['horas_totales'] = sum([r.horas_trabajadas for r in registros_mes])
        
        # Calcular faltas del mes basado en el rol
        context['faltas_mes'] = calcular_faltas(empleado, primer_dia_mes, hoy)
        
        # Últimos 7 registros
        context['ultimos_registros'] = RegistroAsistencia.objects.filter(
            empleado=empleado
        ).order_by('-fecha')[:7]
        
    except Empleado.DoesNotExist:
        context['empleado'] = None
        messages.warning(request, 'No tienes un perfil de empleado asociado.')
    
    # Estadísticas para staff
    if request.user.is_staff:
        hoy = timezone.now().date()
        context['total_empleados'] = Empleado.objects.filter(activo=True).count()
        context['registros_hoy'] = RegistroAsistencia.objects.filter(fecha=hoy).count()
        context['empleados_sin_rostro'] = Empleado.objects.filter(
            activo=True,
            embedding_vector__isnull=True
        ).count()
    
    return render(request, 'dashboard.html', context)


@login_required
@user_passes_test(lambda u: u.is_staff)
def crear_empleado_view(request):
    """Vista para crear nuevo empleado y usuario (solo para staff)"""
    if request.method == 'POST':
        username = request.POST.get('username')
        email = request.POST.get('email')
        password = request.POST.get('password')
        password_confirm = request.POST.get('password_confirm')
        first_name = request.POST.get('first_name')
        last_name = request.POST.get('last_name')
        codigo_empleado = request.POST.get('codigo_empleado')
        departamento = request.POST.get('departamento')
        puesto = request.POST.get('puesto')
        sucursal_id = request.POST.get('sucursal')
        sucursal = Sucursal.objects.filter(pk=sucursal_id, activa=True).first() if sucursal_id else None
        horas_semana = request.POST.get('horas_semana', 40)
        fecha_ingreso = request.POST.get('fecha_ingreso')
        
        # Validaciones
        if password != password_confirm:
            messages.error(request, 'Las contraseñas no coinciden.')
            return render(request, 'empleados/crear.html', {'data': request.POST, 'sucursales': Sucursal.objects.filter(activa=True)})
        if User.objects.filter(username=username).exists():
            messages.error(request, 'El nombre de usuario ya existe.')
            return render(request, 'empleados/crear.html', {'data': request.POST, 'sucursales': Sucursal.objects.filter(activa=True)})
        
        if email and User.objects.filter(email=email).exists():
            messages.error(request, 'El correo electrónico ya está registrado.')
            return render(request, 'empleados/crear.html', {'data': request.POST, 'sucursales': Sucursal.objects.filter(activa=True)})
        
        if Empleado.objects.filter(codigo_empleado=codigo_empleado).exists():
            messages.error(request, 'El código de empleado ya está en uso.')
            return render(request, 'empleados/crear.html', {'data': request.POST, 'sucursales': Sucursal.objects.filter(activa=True)})
        
        try:
            # Crear usuario
            user = User.objects.create_user(
                username=username,
                email=email or '',
                password=password,
                first_name=first_name or '',
                last_name=last_name or ''
            )
            
            # Crear empleado
            empleado = Empleado.objects.create(
                user=user,
                codigo_empleado=codigo_empleado,
                departamento=departamento,
                puesto=puesto or '',
                sucursal=sucursal,
                horas_semana=int(horas_semana),
                fecha_ingreso=fecha_ingreso if fecha_ingreso else None
            )
            
            messages.success(request, f'Empleado {empleado.nombre_completo} creado exitosamente.')
            return redirect('empleados:register_face', empleado_id=empleado.pk)
            
        except Exception as e:
            messages.error(request, f'Error al crear el empleado: {str(e)}')
            return render(request, 'empleados/crear.html', {'data': request.POST, 'sucursales': Sucursal.objects.filter(activa=True)})
    
    return render(request, 'empleados/crear.html', {'sucursales': Sucursal.objects.filter(activa=True)})


@login_required
@user_passes_test(lambda u: u.is_staff)
def empleados_lista_view(request):
    """Lista de empleados (solo para staff)"""
    search = request.GET.get('search', '')
    departamento = request.GET.get('departamento', '')
    
    empleados = Empleado.objects.select_related('user').filter(activo=True)
    
    if search:
        empleados = empleados.filter(
            Q(codigo_empleado__icontains=search) |
            Q(user__first_name__icontains=search) |
            Q(user__last_name__icontains=search) |
            Q(user__username__icontains=search)
        )
    
    if departamento:
        empleados = empleados.filter(departamento__icontains=departamento)
    
    # Obtener lista de departamentos para el filtro
    departamentos = Empleado.objects.filter(activo=True).values_list('departamento', flat=True).distinct()
    
    context = {
        'empleados': empleados.order_by('codigo_empleado'),
        'departamentos': departamentos,
        'search': search,
        'departamento_selected': departamento,
    }
    
    return render(request, 'empleados/lista.html', context)


@login_required
@user_passes_test(lambda u: u.is_staff)
@require_POST
def eliminar_rostro_view(request, empleado_id):
    """Elimina el rostro registrado de un empleado para poder registrarlo de nuevo (solo staff)"""
    empleado = get_object_or_404(Empleado, pk=empleado_id)

    if not empleado.tiene_rostro_registrado:
        messages.info(request, f'{empleado.nombre_completo} no tiene un rostro registrado.')
    else:
        empleado.eliminar_rostro()
        messages.success(request, f'Se eliminó el rostro de {empleado.nombre_completo}. Ya puedes registrarlo de nuevo.')

    # Regresar a la lista con los mismos filtros
    url = reverse('empleados_lista')
    filtros = request.GET.urlencode()
    return redirect(f'{url}?{filtros}' if filtros else url)


@login_required
@user_passes_test(lambda u: u.is_staff)
def registros_lista_view(request):
    """Lista de registros de asistencia (solo para staff)"""
    fecha_inicio = request.GET.get('fecha_inicio', '')
    fecha_fin = request.GET.get('fecha_fin', '')
    empleado_id = request.GET.get('empleado', '')
    
    # Por defecto, mostrar registros del mes actual
    if not fecha_inicio:
        fecha_inicio = timezone.now().date().replace(day=1)
    else:
        fecha_inicio = datetime.strptime(fecha_inicio, '%Y-%m-%d').date()
    
    if not fecha_fin:
        fecha_fin = timezone.now().date()
    else:
        fecha_fin = datetime.strptime(fecha_fin, '%Y-%m-%d').date()
    
    registros = RegistroAsistencia.objects.select_related('empleado__user').filter(
        fecha__gte=fecha_inicio,
        fecha__lte=fecha_fin
    )
    
    if empleado_id:
        registros = registros.filter(empleado_id=empleado_id)
    
    # Calcular faltas del período basado en el rol
    empleados = Empleado.objects.filter(activo=True).order_by('codigo_empleado')
    
    # Si hay un empleado específico seleccionado, calcular solo sus faltas
    if empleado_id:
        try:
            emp = Empleado.objects.get(pk=empleado_id)
            total_faltas = calcular_faltas(emp, fecha_inicio, fecha_fin)
        except Empleado.DoesNotExist:
            total_faltas = 0
    else:
        total_faltas, _ = calcular_faltas_periodo(empleados, fecha_inicio, fecha_fin)
    
    # Estadísticas
    stats = {
        'total_registros': registros.count(),
        'retardos': registros.filter(retardo=True).count(),
        'horas_totales': sum([r.horas_trabajadas for r in registros]),
        'registros_completos': registros.filter(hora_entrada__isnull=False, hora_salida__isnull=False).count(),
        'faltas': total_faltas,
    }
    
    context = {
        'registros': registros.order_by('-fecha', '-hora_entrada'),
        'empleados': empleados,
        'fecha_inicio': fecha_inicio.strftime('%Y-%m-%d'),
        'fecha_fin': fecha_fin.strftime('%Y-%m-%d'),
        'empleado_selected': empleado_id,
        'stats': stats,
    }
    
    return render(request, 'registros/lista.html', context)


@login_required
def marcar_asistencia_view(request):
    """Vista para marcar asistencia (redirige a facial recognition)"""
    return redirect('facial_recognition')


# === TURNOS CRUD ===

@login_required
@user_passes_test(lambda u: u.is_staff)
def turnos_lista_view(request):
    """Lista de turnos"""
    turnos = Turno.objects.all()
    return render(request, 'turnos/lista.html', {'turnos': turnos})


@login_required
@user_passes_test(lambda u: u.is_staff)
def turno_crear_view(request):
    """Crear turno"""
    if request.method == 'POST':
        nombre = request.POST.get('nombre')
        hora_entrada = request.POST.get('hora_entrada')
        hora_salida = request.POST.get('hora_salida')
        tolerancia_minutos = request.POST.get('tolerancia_minutos', 10)
        tiempo_break = request.POST.get('tiempo_break', 0)

        if Turno.objects.filter(nombre=nombre).exists():
            messages.error(request, 'Ya existe un turno con ese nombre.')
            return render(request, 'turnos/crear.html', {'data': request.POST})

        Turno.objects.create(
            nombre=nombre,
            hora_entrada=hora_entrada,
            hora_salida=hora_salida,
            tolerancia_minutos=int(tolerancia_minutos),
            tiempo_break=int(tiempo_break),
        )
        messages.success(request, f'Turno "{nombre}" creado exitosamente.')
        return redirect('turnos_lista')

    return render(request, 'turnos/crear.html')


@login_required
@user_passes_test(lambda u: u.is_staff)
def turno_editar_view(request, turno_id):
    """Editar turno"""
    turno = get_object_or_404(Turno, pk=turno_id)

    if request.method == 'POST':
        turno.nombre = request.POST.get('nombre')
        turno.hora_entrada = request.POST.get('hora_entrada')
        turno.hora_salida = request.POST.get('hora_salida')
        turno.tolerancia_minutos = int(request.POST.get('tolerancia_minutos', 10))
        turno.tiempo_break = int(request.POST.get('tiempo_break', 0))
        turno.save()
        messages.success(request, f'Turno "{turno.nombre}" actualizado exitosamente.')
        return redirect('turnos_lista')

    return render(request, 'turnos/editar.html', {'turno': turno})


@login_required
@user_passes_test(lambda u: u.is_staff)
def turno_eliminar_view(request, turno_id):
    """Desactivar turno (soft delete)"""
    turno = get_object_or_404(Turno, pk=turno_id)
    turno.activo = False
    turno.save()
    messages.success(request, f'Turno "{turno.nombre}" desactivado.')
    return redirect('turnos_lista')


# === ROL MENSUAL ===

@login_required
@user_passes_test(lambda u: u.is_staff)
def rol_mensual_view(request):
    """Vista grid tipo Excel para asignar turnos por día del mes"""
    # Obtener mes y año de los parámetros o usar actual
    hoy = timezone.now().date()
    year = int(request.GET.get('year', hoy.year))
    month = int(request.GET.get('month', hoy.month))
    sucursal = request.GET.get('sucursal', '')
    departamento = request.GET.get('departamento', '')

    # Calcular días del mes
    num_dias = calendar.monthrange(year, month)[1]
    dias = list(range(1, num_dias + 1))

    # Navegación
    if month == 1:
        prev_month, prev_year = 12, year - 1
    else:
        prev_month, prev_year = month - 1, year

    if month == 12:
        next_month, next_year = 1, year + 1
    else:
        next_month, next_year = month + 1, year

    # Nombre del mes
    meses = ['', 'Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio',
             'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre']
    nombre_mes = meses[month]

    # Filtrar empleados
    empleados = Empleado.objects.filter(activo=True).select_related('user')
    if sucursal.isdigit():
        empleados = empleados.filter(sucursal_id=int(sucursal))
    if departamento:
        empleados = empleados.filter(departamento__icontains=departamento)
    empleados = empleados.order_by('codigo_empleado')

    # Obtener asignaciones del mes
    fecha_inicio = date(year, month, 1)
    fecha_fin = date(year, month, num_dias)
    asignaciones = AsignacionTurno.objects.filter(
        fecha__gte=fecha_inicio,
        fecha__lte=fecha_fin,
        empleado__in=empleados
    ).select_related('turno', 'empleado')

    # Crear dict de asignaciones: {(empleado_id, dia): asignacion}
    asignaciones_dict = {}
    for a in asignaciones:
        asignaciones_dict[(a.empleado_id, a.fecha.day)] = a

    # Construir grid data
    grid = []
    for emp in empleados:
        row = {
            'empleado': emp,
            'celdas': []
        }
        for dia in dias:
            asig = asignaciones_dict.get((emp.id, dia))
            row['celdas'].append({
                'dia': dia,
                'turno_id': asig.turno_id if asig and not asig.es_descanso else None,
                'es_descanso': asig.es_descanso if asig else False,
            })
        grid.append(row)

    turnos = Turno.objects.filter(activo=True)
    sucursales = Sucursal.objects.filter(activa=True)
    departamentos = Empleado.objects.filter(activo=True).values_list('departamento', flat=True).distinct()

    context = {
        'grid': grid,
        'dias': dias,
        'turnos': turnos,
        'year': year,
        'month': month,
        'nombre_mes': nombre_mes,
        'prev_month': prev_month,
        'prev_year': prev_year,
        'next_month': next_month,
        'next_year': next_year,
        'sucursales': sucursales,
        'departamentos': departamentos,
        'sucursal_selected': sucursal,
        'departamento_selected': departamento,
    }
    return render(request, 'rol_mensual.html', context)


@login_required
@user_passes_test(lambda u: u.is_staff)
@require_POST
def guardar_asignacion_turno(request):
    """Guardar una asignación individual via AJAX"""
    try:
        data = json.loads(request.body)
        empleado_id = data.get('empleado_id')
        fecha_str = data.get('fecha')
        turno_id = data.get('turno_id')
        es_descanso = data.get('es_descanso', False)

        fecha = datetime.strptime(fecha_str, '%Y-%m-%d').date()

        if es_descanso:
            asig, _ = AsignacionTurno.objects.update_or_create(
                empleado_id=empleado_id,
                fecha=fecha,
                defaults={'turno': None, 'es_descanso': True}
            )
        elif turno_id:
            turno = Turno.objects.get(pk=turno_id)
            asig, _ = AsignacionTurno.objects.update_or_create(
                empleado_id=empleado_id,
                fecha=fecha,
                defaults={'turno': turno, 'es_descanso': False}
            )
        else:
            # Sin turno ni descanso: eliminar asignación
            AsignacionTurno.objects.filter(empleado_id=empleado_id, fecha=fecha).delete()

        return JsonResponse({'status': 'ok'})
    except Exception as e:
        return JsonResponse({'status': 'error', 'message': str(e)}, status=400)


@login_required
@user_passes_test(lambda u: u.is_staff)
@require_POST
def guardar_rol_mensual(request):
    """Guardar todo el rol mensual (bulk) via AJAX"""
    try:
        data = json.loads(request.body)
        asignaciones = data.get('asignaciones', [])

        for item in asignaciones:
            empleado_id = item['empleado_id']
            fecha = datetime.strptime(item['fecha'], '%Y-%m-%d').date()
            turno_id = item.get('turno_id')
            es_descanso = item.get('es_descanso', False)

            if es_descanso:
                AsignacionTurno.objects.update_or_create(
                    empleado_id=empleado_id,
                    fecha=fecha,
                    defaults={'turno': None, 'es_descanso': True}
                )
            elif turno_id:
                AsignacionTurno.objects.update_or_create(
                    empleado_id=empleado_id,
                    fecha=fecha,
                    defaults={'turno_id': turno_id, 'es_descanso': False}
                )
            else:
                AsignacionTurno.objects.filter(empleado_id=empleado_id, fecha=fecha).delete()

        return JsonResponse({'status': 'ok', 'message': f'{len(asignaciones)} asignaciones guardadas.'})
    except Exception as e:
        return JsonResponse({'status': 'error', 'message': str(e)}, status=400)


@login_required
@user_passes_test(lambda u: u.is_staff)
@require_POST
def copiar_rol_empleado(request):
    """Copia todas las asignaciones de turno de un empleado a otro para un mes dado"""
    try:
        data = json.loads(request.body)
        empleado_origen_id = data.get('empleado_origen_id')
        empleado_destino_id = data.get('empleado_destino_id')
        year = int(data.get('year'))
        month = int(data.get('month'))

        if not empleado_origen_id or not empleado_destino_id:
            return JsonResponse({'status': 'error', 'message': 'Faltan datos de empleados.'}, status=400)

        if empleado_origen_id == empleado_destino_id:
            return JsonResponse({'status': 'error', 'message': 'El empleado origen y destino deben ser diferentes.'}, status=400)

        origen = get_object_or_404(Empleado, pk=empleado_origen_id)
        destino = get_object_or_404(Empleado, pk=empleado_destino_id)

        num_dias = calendar.monthrange(year, month)[1]
        fecha_inicio = date(year, month, 1)
        fecha_fin = date(year, month, num_dias)

        # Obtener asignaciones del empleado origen
        asignaciones_origen = AsignacionTurno.objects.filter(
            empleado=origen,
            fecha__gte=fecha_inicio,
            fecha__lte=fecha_fin
        )

        # Eliminar asignaciones existentes del destino en ese mes
        AsignacionTurno.objects.filter(
            empleado=destino,
            fecha__gte=fecha_inicio,
            fecha__lte=fecha_fin
        ).delete()

        # Copiar
        nuevas = []
        for asig in asignaciones_origen:
            nuevas.append(AsignacionTurno(
                empleado=destino,
                fecha=asig.fecha,
                turno=asig.turno,
                es_descanso=asig.es_descanso,
            ))
        AsignacionTurno.objects.bulk_create(nuevas)

        return JsonResponse({
            'status': 'ok',
            'message': f'{len(nuevas)} asignaciones copiadas de {origen.nombre_completo} a {destino.nombre_completo}.'
        })
    except Exception as e:
        return JsonResponse({'status': 'error', 'message': str(e)}, status=400)


@login_required
@user_passes_test(lambda u: u.is_staff)
def exportar_registros_excel(request):
    """Exporta los registros de asistencia filtrados a un archivo Excel"""
    fecha_inicio = request.GET.get('fecha_inicio', '')
    fecha_fin = request.GET.get('fecha_fin', '')
    empleado_id = request.GET.get('empleado', '')

    if not fecha_inicio:
        fecha_inicio = timezone.now().date().replace(day=1)
    else:
        fecha_inicio = datetime.strptime(fecha_inicio, '%Y-%m-%d').date()

    if not fecha_fin:
        fecha_fin = timezone.now().date()
    else:
        fecha_fin = datetime.strptime(fecha_fin, '%Y-%m-%d').date()

    registros = RegistroAsistencia.objects.select_related('empleado__user').filter(
        fecha__gte=fecha_inicio,
        fecha__lte=fecha_fin
    )
    if empleado_id:
        registros = registros.filter(empleado_id=empleado_id)
    registros = registros.order_by('fecha', 'empleado__codigo_empleado')

    # Crear workbook
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Registros'

    # Estilos
    header_font = Font(bold=True, color='FFFFFF')
    header_fill = PatternFill(start_color='1D4ED8', end_color='1D4ED8', fill_type='solid')
    header_align = Alignment(horizontal='center', vertical='center')
    thin_border = Border(
        left=Side(style='thin'), right=Side(style='thin'),
        top=Side(style='thin'), bottom=Side(style='thin')
    )
    retardo_fill = PatternFill(start_color='FEE2E2', end_color='FEE2E2', fill_type='solid')
    ok_fill = PatternFill(start_color='DCFCE7', end_color='DCFCE7', fill_type='solid')

    # Título
    ws.merge_cells('A1:J1')
    titulo_cell = ws['A1']
    titulo_cell.value = f'Reporte de Asistencias — {fecha_inicio.strftime("%d/%m/%Y")} al {fecha_fin.strftime("%d/%m/%Y")}'
    titulo_cell.font = Font(bold=True, size=13)
    titulo_cell.alignment = Alignment(horizontal='center')

    # Encabezados
    headers = ['Fecha', 'Código', 'Empleado', 'Hora Entrada', 'Hora Salida',
               'Horas Trabajadas', 'Estado', 'Retardo', 'Reconocimiento Facial', 'Confianza (%)']
    for col, header in enumerate(headers, 1):
        cell = ws.cell(row=2, column=col, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_align
        cell.border = thin_border

    # Datos
    for row_num, reg in enumerate(registros, 3):
        estado = 'Retardo' if reg.retardo else ('Completo' if reg.hora_entrada and reg.hora_salida else 'Incompleto')
        row_data = [
            reg.fecha.strftime('%d/%m/%Y'),
            reg.empleado.codigo_empleado,
            reg.empleado.nombre_completo,
            reg.hora_entrada.strftime('%H:%M') if reg.hora_entrada else '',
            reg.hora_salida.strftime('%H:%M') if reg.hora_salida else '',
            round(reg.horas_trabajadas, 2) if reg.horas_trabajadas else 0,
            estado,
            'Sí' if reg.retardo else 'No',
            'Sí' if reg.reconocimiento_facial else 'No',
            round(reg.confianza_reconocimiento, 1) if reg.confianza_reconocimiento else '',
        ]
        row_fill = retardo_fill if reg.retardo else (ok_fill if reg.hora_entrada and reg.hora_salida else None)
        for col, value in enumerate(row_data, 1):
            cell = ws.cell(row=row_num, column=col, value=value)
            cell.border = thin_border
            cell.alignment = Alignment(horizontal='center')
            if row_fill:
                cell.fill = row_fill

    # Anchos de columna
    col_widths = [12, 10, 28, 14, 14, 16, 12, 10, 20, 14]
    for col, width in enumerate(col_widths, 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(col)].width = width

    # Respuesta HTTP
    nombre_archivo = f'asistencias_{fecha_inicio}_{fecha_fin}.xlsx'
    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = f'attachment; filename="{nombre_archivo}"'
    wb.save(response)
    return response
