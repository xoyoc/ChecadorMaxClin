import logging

from django.apps import AppConfig

logger = logging.getLogger(__name__)


class RegistrosConfig(AppConfig):
    name = 'registros'

    def ready(self):
        from registros.scheduler import should_autostart, start

        if not should_autostart():
            return

        try:
            start()
        except Exception:
            logger.exception('No se pudo iniciar el scheduler de tareas programadas.')
