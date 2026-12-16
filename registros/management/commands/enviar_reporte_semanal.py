from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.core.mail import EmailMessage, get_connection
from django.template.loader import render_to_string
from django.utils import timezone
from django.db.models import Sum, Count, Q, Avg
from datetime import date, timedelta
import io
import time
import smtplib

from empleados.models import Empleado
from registros.models import RegistroAsistencia, ReporteDestinatario
from horarios.models import AsignacionTurno


def periodo_semana_cerrada(hoy):
    """Lunes a domingo de la semana anterior a la de `hoy`."""
    inicio = hoy - timedelta(days=hoy.weekday() + 7)
    return inicio, inicio + timedelta(days=6)


def periodo_mes_anterior(hoy):
    """Primer y último día del mes anterior al de `hoy`."""
    fin = hoy.replace(day=1) - timedelta(days=1)
    return fin.replace(day=1), fin


class Command(BaseCommand):
    help = 'Envía reportes de asistencia por email (semanal o mensual)'

    def add_arguments(self, parser):
        parser.add_argument(
            '--tipo',
            type=str,
            default='semanal',
            choices=['semanal', 'mensual', 'rango'],
            help='semanal: semana lunes-domingo ya cerrada; mensual: mes anterior completo; rango: usar --fecha-inicio/--fecha-fin'
        )
        parser.add_argument('--fecha-inicio', type=str, help='YYYY-MM-DD (solo --tipo rango)')
        parser.add_argument('--fecha-fin', type=str, help='YYYY-MM-DD (solo --tipo rango)')

    def handle(self, *args, **options):
        tipo = options['tipo']
        hoy = timezone.localdate()  # America/Mexico_City

        if tipo == 'semanal':
            inicio, fin = periodo_semana_cerrada(hoy)
            self._enviar_semanal(inicio, fin)
        elif tipo == 'mensual':
            inicio, fin = periodo_mes_anterior(hoy)
            self._enviar_mensual(inicio, fin)
        else:
            if not options.get('fecha_inicio') or not options.get('fecha_fin'):
                raise CommandError('--tipo rango requiere --fecha-inicio y --fecha-fin (YYYY-MM-DD)')
            try:
                inicio = date.fromisoformat(options['fecha_inicio'])
                fin = date.fromisoformat(options['fecha_fin'])
            except ValueError:
                raise CommandError('Fechas inválidas; usa YYYY-MM-DD')
            if fin < inicio:
                raise CommandError('--fecha-fin debe ser igual o posterior a --fecha-inicio')
            self._enviar_semanal(inicio, fin, titulo='Reporte de Asistencias')
    
    def _enviar_email_directo(self, subject, body, to_emails, attachment=None, filename=None):
        """Envía email usando smtplib directamente para evitar problemas con Django SMTP backend"""
        from django.conf import settings
        from email.mime.multipart import MIMEMultipart
        from email.mime.text import MIMEText
        from email.mime.base import MIMEBase
        from email import encoders
        
        # Construir el mensaje
        msg = MIMEMultipart('alternative')
        msg['Subject'] = subject
        msg['From'] = settings.DEFAULT_FROM_EMAIL
        msg['To'] = ', '.join(to_emails)
        
        # Agregar el cuerpo HTML
        html_part = MIMEText(body, 'html', 'utf-8')
        msg.attach(html_part)
        
        # Agregar adjunto si existe
        if attachment and filename:
            part = MIMEBase('application', 'vnd.openxmlformats-officedocument.spreadsheetml.sheet')
            part.set_payload(attachment)
            encoders.encode_base64(part)
            part.add_header('Content-Disposition', f'attachment; filename={filename}')
            msg.attach(part)
        
        # Intentar enviar con reintentos
        max_reintentos = 3
        for intento in range(max_reintentos):
            server = None
            try:
                # Crear nueva conexión SMTP
                server = smtplib.SMTP(settings.EMAIL_HOST, settings.EMAIL_PORT, timeout=10)
                server.ehlo()
                
                if settings.EMAIL_USE_TLS:
                    server.starttls()
                    server.ehlo()
                
                server.login(settings.EMAIL_HOST_USER, settings.EMAIL_HOST_PASSWORD)
                
                # Enviar mensaje
                server.sendmail(settings.DEFAULT_FROM_EMAIL, to_emails, msg.as_string())
                server.quit()
                return True
                
            except (smtplib.SMTPServerDisconnected, ConnectionError) as e:
                if server:
                    try:
                        server.quit()
                    except Exception:
                        pass
                
                if intento < max_reintentos - 1:
                    espera = 2 ** intento
                    self.stdout.write(self.style.WARNING(
                        f'Error de conexión SMTP (intento {intento + 1}/{max_reintentos}). '
                        f'Reintentando en {espera}s...'
                    ))
                    time.sleep(espera)
                else:
                    self.stdout.write(self.style.ERROR(
                        f'Error al enviar email después de {max_reintentos} intentos: {e}'
                    ))
                    raise
            except Exception as e:
                if server:
                    try:
                        server.quit()
                    except Exception:
                        pass
                self.stdout.write(self.style.ERROR(f'Error inesperado al enviar email: {e}'))
                raise
        
        return False

    def _obtener_destinatarios(self, tipo):
        """Obtiene los destinatarios activos para el tipo de reporte"""
        if tipo == 'semanal':
            return ReporteDestinatario.objects.filter(
                activo=True,
                tipo_reporte__in=['semanal', 'ambos']
            )
        return ReporteDestinatario.objects.filter(
            activo=True,
            tipo_reporte__in=['mensual', 'ambos']
        )

    def _calcular_faltas_empleado(self, empleado, fecha_inicio, fecha_fin):
        """
        Calcula las faltas de un empleado en un período.
        Una falta ocurre cuando hay turno asignado (no descanso) pero no hay registro de entrada.
        """
        # Días con turno asignado (no descanso)
        asignaciones = AsignacionTurno.objects.filter(
            empleado=empleado,
            fecha__gte=fecha_inicio,
            fecha__lte=fecha_fin,
            es_descanso=False,
            turno__isnull=False
        ).values_list('fecha', flat=True)
        
        # Días con registro de entrada
        registros = RegistroAsistencia.objects.filter(
            empleado=empleado,
            fecha_jornada__gte=fecha_inicio,
            fecha_jornada__lte=fecha_fin,
            hora_entrada__isnull=False
        ).values_list('fecha_jornada', flat=True)
        
        fechas_con_turno = set(asignaciones)
        fechas_con_registro = set(registros)
        
        return len(fechas_con_turno - fechas_con_registro)

    def _calcular_estadisticas(self, registros, empleados_activos, fecha_inicio, fecha_fin):
        """Calcula las estadísticas comunes para ambos reportes"""
        total_empleados = empleados_activos.count()
        total_registros = registros.filter(hora_entrada__isnull=False).count()
        total_retardos = registros.filter(retardo=True).count()
        horas_totales = sum(r.horas_trabajadas for r in registros)

        # Calcular total de faltas basado en el rol
        total_faltas = 0
        for empleado in empleados_activos:
            total_faltas += self._calcular_faltas_empleado(empleado, fecha_inicio, fecha_fin)

        # Tasa de asistencia
        dias_laborales = registros.values('fecha_jornada').distinct().count()
        if dias_laborales > 0 and total_empleados > 0:
            esperados = dias_laborales * total_empleados
            tasa_asistencia = (total_registros / esperados) * 100 if esperados > 0 else 0
        else:
            tasa_asistencia = 0

        # Top 10 empleados con más retardos
        top_retardos = (
            registros.filter(retardo=True)
            .values('empleado__codigo_empleado', 'empleado__user__first_name', 'empleado__user__last_name')
            .annotate(total_retardos=Count('id'))
            .order_by('-total_retardos')[:10]
        )

        # Empleados con asistencia perfecta (sin retardos ni faltas)
        empleados_con_retardo = registros.filter(retardo=True).values_list('empleado_id', flat=True).distinct()
        empleados_con_registro = registros.filter(hora_entrada__isnull=False).values_list('empleado_id', flat=True).distinct()
        
        # Filtrar también los que tienen faltas
        empleados_con_faltas = [
            emp.id for emp in empleados_activos 
            if self._calcular_faltas_empleado(emp, fecha_inicio, fecha_fin) > 0
        ]
        
        asistencia_perfecta = Empleado.objects.filter(
            id__in=empleados_con_registro
        ).exclude(id__in=empleados_con_retardo).exclude(id__in=empleados_con_faltas).select_related('user')

        return {
            'total_empleados': total_empleados,
            'total_registros': total_registros,
            'total_retardos': total_retardos,
            'total_faltas': total_faltas,
            'horas_totales': round(horas_totales, 1),
            'tasa_asistencia': round(tasa_asistencia, 1),
            'top_retardos': list(top_retardos),
            'asistencia_perfecta': asistencia_perfecta,
        }

    def _enviar_semanal(self, inicio_semana, fin_semana, titulo='Reporte Semanal de Asistencias'):
        """Envía el reporte de un periodo (semana cerrada o rango)"""
        destinatarios = self._obtener_destinatarios('semanal')
        if not destinatarios.exists():
            self.stdout.write(self.style.WARNING('No hay destinatarios activos para reporte semanal.'))
            return

        empleados_activos = Empleado.objects.filter(activo=True)
        registros = RegistroAsistencia.objects.filter(
            fecha_jornada__gte=inicio_semana,
            fecha_jornada__lte=fin_semana,
            empleado__activo=True
        ).select_related('empleado', 'empleado__user')

        stats = self._calcular_estadisticas(registros, empleados_activos, inicio_semana, fin_semana)
        stats['inicio_semana'] = inicio_semana
        stats['fin_semana'] = fin_semana
        stats['company_name'] = settings.COMPANY_NAME

        html_content = render_to_string('emails/reporte_semanal.html', stats)

        # Generar Excel semanal
        excel_buffer = self._generar_excel_semanal(empleados_activos, registros, inicio_semana, fin_semana)

        emails = [d.email for d in destinatarios]
        subject = f'{titulo} ({inicio_semana.strftime("%d/%m")} - {fin_semana.strftime("%d/%m/%Y")})'
        filename = f'reporte_semanal_{inicio_semana.strftime("%Y_%m_%d")}.xlsx'
        
        if self._enviar_email_directo(subject, html_content, emails, excel_buffer.getvalue(), filename):
            self.stdout.write(self.style.SUCCESS(
                f'Reporte semanal enviado a {len(emails)} destinatario(s).'
            ))

    def _enviar_mensual(self, inicio_mes, fin_mes):
        """Envía el reporte mensual (mes anterior completo) con adjunto Excel"""
        destinatarios = self._obtener_destinatarios('mensual')
        if not destinatarios.exists():
            self.stdout.write(self.style.WARNING('No hay destinatarios activos para reporte mensual.'))
            return

        empleados_activos = Empleado.objects.filter(activo=True).select_related('user')
        registros = RegistroAsistencia.objects.filter(
            fecha_jornada__gte=inicio_mes,
            fecha_jornada__lte=fin_mes,
            empleado__activo=True
        ).select_related('empleado', 'empleado__user')

        stats = self._calcular_estadisticas(registros, empleados_activos, inicio_mes, fin_mes)
        stats['inicio_mes'] = inicio_mes
        stats['fin_mes'] = fin_mes
        meses = ['', 'Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio',
                 'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre']
        stats['nombre_mes'] = meses[inicio_mes.month]
        stats['company_name'] = settings.COMPANY_NAME

        html_content = render_to_string('emails/reporte_mensual.html', stats)

        # Generar Excel
        excel_buffer = self._generar_excel(empleados_activos, registros, inicio_mes, fin_mes)

        emails = [d.email for d in destinatarios]
        subject = f'Reporte Mensual de Asistencias - {stats["nombre_mes"]} {inicio_mes.year}'
        filename = f'reporte_asistencias_{inicio_mes.strftime("%Y_%m")}.xlsx'
        
        if self._enviar_email_directo(subject, html_content, emails, excel_buffer.getvalue(), filename):
            self.stdout.write(self.style.SUCCESS(
                f'Reporte mensual enviado a {len(emails)} destinatario(s).'
            ))

    def _generar_excel_semanal(self, empleados, registros, inicio, fin):
        """Genera un archivo Excel con concentrado y detalle de asistencias semanales"""
        import openpyxl
        from openpyxl.styles import Font, Alignment, PatternFill, Border, Side

        wb = openpyxl.Workbook()
        
        # === HOJA 1: CONCENTRADO ===
        ws_concentrado = wb.active
        ws_concentrado.title = 'Concentrado'
        
        # Título
        ws_concentrado.merge_cells('A1:F1')
        titulo = ws_concentrado['A1']
        titulo.value = f'CONCENTRADO SEMANAL DE ASISTENCIAS'
        titulo.font = Font(size=14, bold=True, color='FFFFFF')
        titulo.fill = PatternFill(start_color='1F4E79', end_color='1F4E79', fill_type='solid')
        titulo.alignment = Alignment(horizontal='center', vertical='center')
        ws_concentrado.row_dimensions[1].height = 25
        
        # Período
        ws_concentrado.merge_cells('A2:F2')
        periodo = ws_concentrado['A2']
        periodo.value = f'Del {inicio.strftime("%d/%m/%Y")} al {fin.strftime("%d/%m/%Y")}'
        periodo.font = Font(size=11, italic=True)
        periodo.alignment = Alignment(horizontal='center')
        ws_concentrado.row_dimensions[2].height = 20
        
        # Encabezados
        headers = ['Código', 'Nombre Completo', 'Departamento', 'Días Trabajados', 'Faltas', 'Retardos', 'Horas Totales']
        header_fill = PatternFill(start_color='4472C4', end_color='4472C4', fill_type='solid')
        header_font = Font(color='FFFFFF', bold=True)
        border = Border(
            left=Side(style='thin'),
            right=Side(style='thin'),
            top=Side(style='thin'),
            bottom=Side(style='thin')
        )
        
        for col, header in enumerate(headers, 1):
            cell = ws_concentrado.cell(row=4, column=col, value=header)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal='center', vertical='center')
            cell.border = border
        
        # Datos por empleado
        row = 5
        for emp in empleados.order_by('codigo_empleado'):
            regs = registros.filter(empleado=emp)
            dias_trabajados = regs.filter(hora_entrada__isnull=False).count()
            retardos = regs.filter(retardo=True).count()
            horas_totales = sum(r.horas_trabajadas for r in regs)
            
            # Calcular faltas basado en el rol
            faltas = self._calcular_faltas_empleado(emp, inicio, fin)
            
            ws_concentrado.cell(row=row, column=1, value=emp.codigo_empleado).border = border
            ws_concentrado.cell(row=row, column=2, value=emp.nombre_completo).border = border
            ws_concentrado.cell(row=row, column=3, value=emp.departamento or 'N/A').border = border
            ws_concentrado.cell(row=row, column=4, value=dias_trabajados).border = border
            ws_concentrado.cell(row=row, column=4).alignment = Alignment(horizontal='center')
            
            # Resaltar faltas
            cell_faltas = ws_concentrado.cell(row=row, column=5, value=faltas)
            cell_faltas.border = border
            cell_faltas.alignment = Alignment(horizontal='center')
            if faltas > 0:
                cell_faltas.font = Font(color='FF6600', bold=True)
            
            # Resaltar retardos
            cell_retardos = ws_concentrado.cell(row=row, column=6, value=retardos)
            cell_retardos.border = border
            cell_retardos.alignment = Alignment(horizontal='center')
            if retardos > 0:
                cell_retardos.font = Font(color='FF0000', bold=True)
            
            ws_concentrado.cell(row=row, column=7, value=round(horas_totales, 2)).border = border
            ws_concentrado.cell(row=row, column=7).alignment = Alignment(horizontal='center')
            
            row += 1
        
        # Ajustar anchos de columnas
        ws_concentrado.column_dimensions['A'].width = 12
        ws_concentrado.column_dimensions['B'].width = 30
        ws_concentrado.column_dimensions['C'].width = 20
        ws_concentrado.column_dimensions['D'].width = 16
        ws_concentrado.column_dimensions['E'].width = 10
        ws_concentrado.column_dimensions['F'].width = 12
        ws_concentrado.column_dimensions['G'].width = 14
        
        # === HOJA 2: DETALLE DE REGISTROS ===
        ws_detalle = wb.create_sheet(title='Detalle de Registros')
        
        # Título
        ws_detalle.merge_cells('A1:H1')
        titulo_det = ws_detalle['A1']
        titulo_det.value = f'DETALLE COMPLETO DE REGISTROS SEMANALES'
        titulo_det.font = Font(size=14, bold=True, color='FFFFFF')
        titulo_det.fill = PatternFill(start_color='1F4E79', end_color='1F4E79', fill_type='solid')
        titulo_det.alignment = Alignment(horizontal='center', vertical='center')
        ws_detalle.row_dimensions[1].height = 25
        
        # Encabezados detalle
        headers_detalle = ['Fecha', 'Código', 'Nombre', 'Hora Entrada', 'Hora Salida', 
                           'Horas Trabajadas', 'Retardo', 'Notas']
        for col, header in enumerate(headers_detalle, 1):
            cell = ws_detalle.cell(row=3, column=col, value=header)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal='center', vertical='center')
            cell.border = border
        
        # Datos de registros ordenados por fecha y empleado
        row_det = 4
        for reg in registros.order_by('fecha', 'empleado__codigo_empleado'):
            ws_detalle.cell(row=row_det, column=1, value=reg.fecha.strftime('%d/%m/%Y')).border = border
            ws_detalle.cell(row=row_det, column=2, value=reg.empleado.codigo_empleado).border = border
            ws_detalle.cell(row=row_det, column=3, value=reg.empleado.nombre_completo).border = border
            
            hora_entrada = reg.hora_entrada.strftime('%H:%M') if reg.hora_entrada else 'N/A'
            hora_salida = reg.hora_salida.strftime('%H:%M') if reg.hora_salida else 'N/A'
            
            ws_detalle.cell(row=row_det, column=4, value=hora_entrada).border = border
            ws_detalle.cell(row=row_det, column=5, value=hora_salida).border = border
            ws_detalle.cell(row=row_det, column=6, value=round(reg.horas_trabajadas, 2)).border = border
            
            # Retardo
            cell_retardo = ws_detalle.cell(row=row_det, column=7, value='SÍ' if reg.retardo else 'NO')
            cell_retardo.border = border
            cell_retardo.alignment = Alignment(horizontal='center')
            if reg.retardo:
                cell_retardo.font = Font(color='FF0000', bold=True)
            
            ws_detalle.cell(row=row_det, column=8, value=reg.notas or '').border = border
            
            row_det += 1
        
        # Ajustar anchos de columnas detalle
        ws_detalle.column_dimensions['A'].width = 12
        ws_detalle.column_dimensions['B'].width = 12
        ws_detalle.column_dimensions['C'].width = 30
        ws_detalle.column_dimensions['D'].width = 13
        ws_detalle.column_dimensions['E'].width = 13
        ws_detalle.column_dimensions['F'].width = 16
        ws_detalle.column_dimensions['G'].width = 10
        ws_detalle.column_dimensions['H'].width = 30
        
        # Guardar en buffer
        buffer = io.BytesIO()
        wb.save(buffer)
        buffer.seek(0)
        return buffer

    def _generar_excel(self, empleados, registros, inicio, fin):
        """Genera un archivo Excel con detalle de asistencias mensuales"""
        import openpyxl
        from openpyxl.styles import Font, Alignment, PatternFill

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = 'Reporte de Asistencias'

        # Encabezados
        headers = ['Código', 'Nombre', 'Departamento', 'Días Trabajados',
                    'Faltas', 'Retardos', 'Horas Totales', 'Promedio Horas/Día']
        header_fill = PatternFill(start_color='1F4E79', end_color='1F4E79', fill_type='solid')
        header_font = Font(color='FFFFFF', bold=True)

        for col, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col, value=header)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal='center')

        # Datos por empleado
        row = 2
        for emp in empleados:
            regs = registros.filter(empleado=emp)
            dias_trabajados = regs.filter(hora_entrada__isnull=False).count()
            retardos = regs.filter(retardo=True).count()
            horas_totales = sum(r.horas_trabajadas for r in regs)
            promedio = horas_totales / dias_trabajados if dias_trabajados > 0 else 0
            
            # Calcular faltas basado en el rol
            faltas = self._calcular_faltas_empleado(emp, inicio, fin)

            ws.cell(row=row, column=1, value=emp.codigo_empleado)
            ws.cell(row=row, column=2, value=emp.nombre_completo)
            ws.cell(row=row, column=3, value=emp.departamento)
            ws.cell(row=row, column=4, value=dias_trabajados)
            ws.cell(row=row, column=5, value=faltas)
            ws.cell(row=row, column=6, value=retardos)
            ws.cell(row=row, column=7, value=round(horas_totales, 1))
            ws.cell(row=row, column=8, value=round(promedio, 1))

            # Resaltar faltas en naranja
            if faltas > 0:
                ws.cell(row=row, column=5).font = Font(color='FF6600', bold=True)

            # Resaltar retardos en rojo
            if retardos > 3:
                ws.cell(row=row, column=6).font = Font(color='FF0000', bold=True)

            row += 1

        # Ajustar anchos
        for col in range(1, len(headers) + 1):
            ws.column_dimensions[openpyxl.utils.get_column_letter(col)].width = 18

        buffer = io.BytesIO()
        wb.save(buffer)
        buffer.seek(0)
        return buffer
