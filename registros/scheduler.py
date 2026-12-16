"""
Scheduler de tareas programadas (django-apscheduler).

Reemplaza a django-crontab: DigitalOcean App Platform no tiene cron del
sistema, así que los jobs corren en un BackgroundScheduler dentro del propio
proceso web (gunicorn).

Jobs (zona horaria settings.TIME_ZONE = America/Mexico_City):
- verificar_ausencias: cada 5 min. El comando decide por turno si ya toca
  alertar (hora_entrada + ATTENDANCE_ALERT_DELAY_MINUTES) y evita duplicados
  con AlertaAusencia.
- reporte_semanal: lunes 06:00, con la semana lunes-domingo ya cerrada.
- reporte_mensual: día 1 a las 06:30, con el mes anterior completo.
- marcar_salidas_faltantes: cada hora, marca como dudosas (salida faltante)
  las jornadas abiertas con más de 16 h.
- limpieza_job_executions: diario 00:00, purga el historial de
  DjangoJobExecution para que la tabla no crezca sin límite.

Evitar duplicados con varios workers de gunicorn
------------------------------------------------
Cada worker de gunicorn es un proceso que importa Django y ejecuta
AppConfig.ready(). Si cada uno arrancara su scheduler, cada correo saldría
N veces. Para evitarlo, antes de arrancar se toma un candado exclusivo de
archivo (fcntl.flock, no bloqueante). Solo el primer worker lo obtiene; los
demás siguen atendiendo peticiones sin scheduler. El sistema operativo
libera el candado si ese worker muere, y el worker de reemplazo que levanta
gunicorn lo vuelve a tomar.

El candado vive en el sistema de archivos del contenedor, así que protege
contra workers del mismo contenedor. Por eso app.yaml mantiene
instance_count: 1.
"""
import fcntl
import logging
import os
import sys
import tempfile

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from django.conf import settings
from django.core.management import call_command
from django_apscheduler.jobstores import DjangoJobStore
from django_apscheduler.models import DjangoJobExecution
from django_apscheduler.util import close_old_connections

logger = logging.getLogger(__name__)

JOB_EXECUTION_MAX_AGE_SECONDS = 7 * 24 * 60 * 60  # 7 días

# Referencias a nivel de módulo: mantienen vivo el candado y el scheduler
# mientras viva el proceso (si el archivo se cerrara, se liberaría el candado).
_lock_file = None
_scheduler = None


@close_old_connections
def _run_verificar_ausencias():
    call_command('verificar_ausencias')


@close_old_connections
def _run_reporte_semanal():
    call_command('enviar_reporte_semanal', '--tipo', 'semanal')


@close_old_connections
def _run_reporte_mensual():
    call_command('enviar_reporte_semanal', '--tipo', 'mensual')


@close_old_connections
def _run_marcar_salidas_faltantes():
    from registros.models import marcar_salidas_faltantes
    marcar_salidas_faltantes()


@close_old_connections
def _run_limpieza_job_executions():
    DjangoJobExecution.objects.delete_old_job_executions(JOB_EXECUTION_MAX_AGE_SECONDS)


def build_scheduler():
    """Construye el BackgroundScheduler con el DjangoJobStore y los jobs
    registrados, sin arrancarlo (así se puede probar en tests)."""
    scheduler = BackgroundScheduler(
        timezone=settings.TIME_ZONE,
        job_defaults={
            # Si se acumularon ejecuciones perdidas, correr solo una.
            'coalesce': True,
            'max_instances': 1,
            # Tolerancia si el job arranca tarde (p. ej. el anterior seguía
            # corriendo o el proceso estuvo ocupado).
            'misfire_grace_time': 5 * 60,
        },
    )
    scheduler.add_jobstore(DjangoJobStore(), 'default')

    scheduler.add_job(
        _run_verificar_ausencias,
        trigger=CronTrigger(minute='*/5'),
        id='verificar_ausencias',
        replace_existing=True,
        # Corre cada 5 min: si se retrasa más de 4 min, mejor esperar al siguiente.
        misfire_grace_time=4 * 60,
    )
    scheduler.add_job(
        _run_reporte_semanal,
        trigger=CronTrigger(day_of_week='mon', hour=6, minute=0),
        id='reporte_semanal',
        replace_existing=True,
        misfire_grace_time=60 * 60,
    )
    scheduler.add_job(
        _run_reporte_mensual,
        trigger=CronTrigger(day=1, hour=6, minute=30),
        id='reporte_mensual',
        replace_existing=True,
        misfire_grace_time=60 * 60,
    )
    scheduler.add_job(
        _run_marcar_salidas_faltantes,
        trigger=CronTrigger(minute=15),
        id='marcar_salidas_faltantes',
        replace_existing=True,
    )
    scheduler.add_job(
        _run_limpieza_job_executions,
        trigger=CronTrigger(hour=0, minute=0),
        id='limpieza_job_executions',
        replace_existing=True,
    )

    return scheduler


def _lock_path():
    return getattr(settings, 'SCHEDULER_LOCK_FILE', None) or os.path.join(
        tempfile.gettempdir(), 'checador-scheduler.lock'
    )


def acquire_lock(path=None):
    """Intenta tomar el candado exclusivo sin bloquear. Devuelve el archivo
    abierto si lo obtuvo (hay que mantenerlo abierto) o None si otro proceso
    ya lo tiene."""
    path = path or _lock_path()
    lock_file = open(path, 'a+')
    try:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lock_file.close()
        return None
    lock_file.seek(0)
    lock_file.truncate()
    lock_file.write(str(os.getpid()))
    lock_file.flush()
    return lock_file


def start():
    """Arranca el scheduler si este proceso obtiene el candado.
    Devuelve el scheduler, o None si otro worker ya lo está corriendo."""
    global _lock_file, _scheduler

    if _scheduler is not None:
        return _scheduler

    lock_file = acquire_lock()
    if lock_file is None:
        logger.info('Scheduler ya activo en otro worker (pid %s no lo arranca).', os.getpid())
        return None

    scheduler = build_scheduler()
    try:
        scheduler.start()
    except Exception:
        lock_file.close()
        raise

    _lock_file = lock_file
    _scheduler = scheduler
    logger.info(
        'Scheduler iniciado en pid %s con %d jobs.',
        os.getpid(),
        len(scheduler.get_jobs()),
    )
    return scheduler


def should_autostart() -> bool:
    """True solo cuando este proceso es el servidor web real.

    SCHEDULER_AUTOSTART=True se define en app.yaml, pero el contenedor corre
    `manage.py migrate` y gunicorn con el mismo entorno, así que también se
    revisa sys.argv:

    - `manage.py runserver`: solo en el proceso hijo del autoreload
      (RUN_MAIN=true) o con --noreload, para no arrancarlo dos veces.
    - Cualquier otro `manage.py <comando>` (migrate, test, collectstatic,
      shell, comandos manuales) nunca lo arranca.
    - Fuera de manage.py (gunicorn cargando la app WSGI): sí lo arranca.
    """
    if not getattr(settings, 'SCHEDULER_AUTOSTART', False):
        return False

    argv = sys.argv
    argv0 = os.path.basename(argv[0]) if argv else ''

    if argv0 == 'manage.py':
        if len(argv) < 2 or argv[1] != 'runserver':
            return False
        return os.environ.get('RUN_MAIN') == 'true' or '--noreload' in argv

    return True
