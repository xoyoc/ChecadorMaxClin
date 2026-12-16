import os
import tempfile
from unittest import mock

from django.test import SimpleTestCase, TestCase, override_settings

from registros import scheduler as scheduler_module
from registros.scheduler import acquire_lock, build_scheduler, should_autostart
from registros.models import Sucursal, Quiosco


class SucursalQuioscoModelTest(TestCase):
    """Pruebas para los modelos Sucursal y Quiosco y hash de tokens."""

    def test_create_sucursal_and_quiosco(self):
        sucursal = Sucursal.objects.create(
            nombre="Sucursal Centro",
            direccion="Av. Juarez 100",
            zona_horaria="America/Mexico_City"
        )
        self.assertEqual(str(sucursal), "Sucursal Centro")

        raw_token = "secret-token-123"
        hashed = Quiosco.hash_token(raw_token)
        self.assertEqual(len(hashed), 64)

        quiosco = Quiosco.objects.create(
            sucursal=sucursal,
            nombre="Quiosco Entrada",
            token_hash=hashed
        )
        self.assertEqual(quiosco.sucursal, sucursal)
        self.assertEqual(str(quiosco), "Quiosco Entrada (Sucursal Centro)")


class SchedulerConfigurationTests(TestCase):
    """Los jobs quedan registrados con el trigger correcto (sin arrancar el
    scheduler en background)."""

    def _trigger(self, job_id):
        return str(build_scheduler().get_job(job_id).trigger)

    def test_registers_expected_job_ids(self):
        job_ids = {job.id for job in build_scheduler().get_jobs()}
        self.assertEqual(
            job_ids,
            {'verificar_ausencias', 'reporte_semanal', 'reporte_mensual', 'limpieza_job_executions'},
        )

    def test_verificar_ausencias_every_5_minutes(self):
        self.assertIn("minute='*/5'", self._trigger('verificar_ausencias'))

    def test_reporte_semanal_friday_1130(self):
        trigger = self._trigger('reporte_semanal')
        self.assertIn("day_of_week='fri'", trigger)
        self.assertIn("hour='11'", trigger)
        self.assertIn("minute='30'", trigger)

    def test_reporte_mensual_day_28_1130(self):
        trigger = self._trigger('reporte_mensual')
        self.assertIn("day='28'", trigger)
        self.assertIn("hour='11'", trigger)
        self.assertIn("minute='30'", trigger)

    def test_uses_mexico_city_timezone(self):
        self.assertEqual(str(build_scheduler().timezone), 'America/Mexico_City')


class SchedulerLockTests(SimpleTestCase):
    """Solo un proceso puede tener el candado: es lo que evita que varios
    workers de gunicorn arranquen cada uno su scheduler."""

    def test_second_acquire_fails_while_first_is_held(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'scheduler.lock')
            first = acquire_lock(path)
            self.assertIsNotNone(first)
            try:
                # Otro descriptor (como otro worker) no puede tomarlo.
                self.assertIsNone(acquire_lock(path))
            finally:
                first.close()
            # Al cerrarse (worker muerto) se puede volver a tomar.
            again = acquire_lock(path)
            self.assertIsNotNone(again)
            again.close()

    def test_start_does_not_run_scheduler_without_lock(self):
        with mock.patch.object(scheduler_module, '_scheduler', None), \
                mock.patch.object(scheduler_module, 'acquire_lock', return_value=None), \
                mock.patch.object(scheduler_module, 'build_scheduler') as build:
            self.assertIsNone(scheduler_module.start())
            build.assert_not_called()


class SchedulerAutostartGatingTests(SimpleTestCase):
    """should_autostart() solo es True en el proceso web real."""

    def _check(self, argv, env=None, autostart=True):
        with override_settings(SCHEDULER_AUTOSTART=autostart), \
                mock.patch.dict(os.environ, env or {}, clear=True), \
                mock.patch('sys.argv', argv):
            return should_autostart()

    def test_disabled_when_setting_is_false(self):
        self.assertFalse(self._check(['/venv/bin/gunicorn', 'checador.wsgi:application'], autostart=False))

    def test_enabled_for_gunicorn(self):
        self.assertTrue(self._check(['/venv/bin/gunicorn', 'checador.wsgi:application']))

    def test_disabled_for_migrate(self):
        self.assertFalse(self._check(['manage.py', 'migrate', '--noinput']))

    def test_disabled_for_manual_commands(self):
        self.assertFalse(self._check(['manage.py', 'verificar_ausencias']))

    def test_disabled_for_runserver_parent_process(self):
        self.assertFalse(self._check(['manage.py', 'runserver']))

    def test_enabled_for_runserver_after_autoreload(self):
        self.assertTrue(self._check(['manage.py', 'runserver'], env={'RUN_MAIN': 'true'}))

    def test_enabled_for_runserver_noreload(self):
        self.assertTrue(self._check(['manage.py', 'runserver', '--noreload']))
