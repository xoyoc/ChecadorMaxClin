from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.management.base import BaseCommand
from django.template.loader import render_to_string
from django.utils import timezone

import smtplib
import time

from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from empleados.models import Empleado
from horarios.models import Turno, AsignacionTurno
from registros.models import RegistroAsistencia, AlertaAusencia, ReporteDestinatario

MEXICO_TZ = ZoneInfo('America/Mexico_City')

# Minutos después de la hora de entrada para disparar la alerta
ALERT_DELAY = getattr(settings, 'ATTENDANCE_ALERT_DELAY_MINUTES', 30)
# Ventana de tiempo en la que el cron puede detectar la alerta (debe ser >= frecuencia del cron)
ALERT_WINDOW = getattr(settings, 'ATTENDANCE_ALERT_WINDOW_MINUTES', 10)


class Command(BaseCommand):
    help = (
        f'Verifica ausencias {ALERT_DELAY} minutos después del horario de entrada de cada turno '
        'y envía alertas por correo a los destinatarios configurados.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--force',
            action='store_true',
            help='Envía la alerta aunque ya haya sido enviada hoy (útil para pruebas)',
        )
        parser.add_argument(
            '--turno',
            type=int,
            default=None,
            help='ID de turno específico a verificar (por defecto verifica todos)',
        )

    def handle(self, *args, **options):
        ahora_mexico = timezone.now().astimezone(MEXICO_TZ)
        ahora = ahora_mexico.time()
        hoy = ahora_mexico.date()

        self.stdout.write(f'[{ahora_mexico.strftime("%H:%M:%S")}] Verificando ausencias...')

        turnos = Turno.objects.filter(activo=True)
        if options['turno']:
            turnos = turnos.filter(pk=options['turno'])

        alertas_enviadas = 0

        for turno in turnos:
            # Calcular ventana de alerta: [hora_entrada + ALERT_DELAY, + ALERT_WINDOW]
            dt_base = datetime.combine(hoy, turno.hora_entrada)
            dt_alerta = dt_base + timedelta(minutes=ALERT_DELAY)
            dt_limite = dt_alerta + timedelta(minutes=ALERT_WINDOW)

            hora_alerta = dt_alerta.time()
            hora_limite = dt_limite.time()

            en_ventana = hora_alerta <= ahora < hora_limite

            if not en_ventana and not options['force']:
                continue

            # Evitar duplicados: ya procesado hoy
            ya_enviada = AlertaAusencia.objects.filter(turno=turno, fecha=hoy).exists()
            if ya_enviada and not options['force']:
                self.stdout.write(f'  Turno "{turno.nombre}": alerta ya enviada hoy, omitiendo.')
                continue

            # Buscar empleados asignados a este turno hoy (no descanso)
            asignaciones = AsignacionTurno.objects.filter(
                turno=turno,
                fecha=hoy,
                es_descanso=False,
            ).select_related('empleado__user')

            if not asignaciones.exists():
                self.stdout.write(f'  Turno "{turno.nombre}": sin empleados asignados hoy.')
                if not ya_enviada:
                    AlertaAusencia.objects.get_or_create(turno=turno, fecha=hoy, defaults={'empleados_ausentes': 0})
                continue

            # Detectar ausentes: asignados sin registro de entrada hoy
            ausentes = []
            for asig in asignaciones:
                tiene_entrada = RegistroAsistencia.objects.filter(
                    empleado=asig.empleado,
                    fecha=hoy,
                    hora_entrada__isnull=False,
                ).exists()
                if not tiene_entrada:
                    ausentes.append(asig.empleado)

            # Registrar el procesamiento (siempre, para no repetir)
            if not ya_enviada:
                AlertaAusencia.objects.get_or_create(
                    turno=turno,
                    fecha=hoy,
                    defaults={'empleados_ausentes': len(ausentes)},
                )

            if not ausentes:
                self.stdout.write(
                    self.style.SUCCESS(f'  Turno "{turno.nombre}": todos registraron entrada. ✓')
                )
                continue

            # Obtener destinatarios
            destinatarios = ReporteDestinatario.objects.filter(
                activo=True,
                tipo_reporte__in=['ausencias', 'ambos'],
            )
            if not destinatarios.exists():
                self.stdout.write(
                    self.style.WARNING(
                        f'  Turno "{turno.nombre}": {len(ausentes)} ausentes pero no hay '
                        'destinatarios configurados para alertas de ausencia.'
                    )
                )
                continue

            emails = [d.email for d in destinatarios]
            self._enviar_alerta(turno, hoy, ahora_mexico, ausentes, asignaciones.count(), emails)
            alertas_enviadas += 1

        if alertas_enviadas == 0:
            self.stdout.write('Sin alertas que enviar en este momento.')
        else:
            self.stdout.write(self.style.SUCCESS(f'{alertas_enviadas} alerta(s) enviadas.'))

    def _enviar_alerta(self, turno, fecha, ahora_mexico, ausentes, total_asignados, emails):
        context = {
            'turno_nombre': turno.nombre,
            'hora_entrada_str': turno.hora_entrada.strftime('%H:%M'),
            'tolerancia_minutos': turno.tolerancia_minutos,
            'fecha_str': fecha.strftime('%d/%m/%Y'),
            'hora_alerta_str': ahora_mexico.strftime('%H:%M'),
            'minutos_retraso': ALERT_DELAY,
            'ausentes': ausentes,
            'total_ausentes': len(ausentes),
            'total_asignados': total_asignados,
            'company_name': settings.COMPANY_NAME,
        }

        html_body = render_to_string('emails/alerta_ausencias.html', context)
        subject = (
            f'⚠️ Alerta de Ausencias — Turno {turno.nombre} '
            f'({len(ausentes)} sin registro) — {fecha.strftime("%d/%m/%Y")}'
        )

        if self._enviar_email(subject, html_body, emails):
            self.stdout.write(
                self.style.WARNING(
                    f'  Turno "{turno.nombre}": alerta enviada — '
                    f'{len(ausentes)}/{total_asignados} ausentes → {", ".join(emails)}'
                )
            )
        else:
            self.stdout.write(
                self.style.ERROR(f'  Turno "{turno.nombre}": falló el envío del email.')
            )

    def _enviar_email(self, subject, body, to_emails):
        msg = MIMEMultipart('alternative')
        msg['Subject'] = subject
        msg['From'] = settings.DEFAULT_FROM_EMAIL
        msg['To'] = ', '.join(to_emails)
        msg.attach(MIMEText(body, 'html', 'utf-8'))

        max_reintentos = 3
        for intento in range(max_reintentos):
            server = None
            try:
                server = smtplib.SMTP(settings.EMAIL_HOST, settings.EMAIL_PORT, timeout=10)
                server.ehlo()
                if settings.EMAIL_USE_TLS:
                    server.starttls()
                    server.ehlo()
                server.login(settings.EMAIL_HOST_USER, settings.EMAIL_HOST_PASSWORD)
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
                        f'    Error SMTP (intento {intento + 1}/{max_reintentos}), reintentando en {espera}s...'
                    ))
                    time.sleep(espera)
                else:
                    self.stdout.write(self.style.ERROR(f'    Error SMTP tras {max_reintentos} intentos: {e}'))
            except Exception as e:
                if server:
                    try:
                        server.quit()
                    except Exception:
                        pass
                self.stdout.write(self.style.ERROR(f'    Error inesperado al enviar email: {e}'))
                break

        return False
