import os
import tempfile
import base64
from unittest import mock
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APITestCase
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from datetime import timedelta
from empleados.models import Empleado
from registros.models import RegistroAsistencia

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


class KioskAuthApiTest(APITestCase):
    """Pruebas de autenticación por token de quiosco y anti-repetidos."""

    def setUp(self):
        self.sucursal = Sucursal.objects.create(
            nombre="Sucursal Test",
            direccion="Calle Falsa 123",
            zona_horaria="America/Mexico_City"
        )
        self.raw_token = "secret-kiosk-token-123"
        self.token_hash = Quiosco.hash_token(self.raw_token)
        self.quiosco = Quiosco.objects.create(
            sucursal=self.sucursal,
            nombre="Quiosco Test",
            token_hash=self.token_hash,
            activo=True
        )
        self.user = User.objects.create_user(username="emp1", password="password", first_name="Juan", last_name="Perez")
        self.empleado = Empleado.objects.create(
            user=self.user,
            codigo_empleado="EMP001",
            departamento="Ventas"
        )

    def _get_image(self, name="face.jpg"):
        tiny_jpeg = base64.b64decode(b'/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////wgALCAABAAEBAREA/8QAFBABAAAAAAAAAAAAAAAAAAAAAP/aAAgBAQABPxA=')
        return SimpleUploadedFile(name, tiny_jpeg, content_type="image/jpeg")

    def test_marcar_entrada_requires_valid_kiosk_token(self):
        """Sin token: 401/403. Token inválido: 401/403."""
        url = '/api/registros/marcar_entrada/'

        # Sin token
        response = self.client.post(url, {'foto': self._get_image(), 'tipo': 'entrada'})
        self.assertIn(response.status_code, [401, 403])

        # Token inválido en header
        response = self.client.post(
            url,
            {'foto': self._get_image(), 'tipo': 'entrada'},
            HTTP_X_KIOSK_TOKEN='wrong_token'
        )
        self.assertIn(response.status_code, [401, 403])

        # Token inválido en body (kiosk_token)
        response = self.client.post(
            url,
            {'foto': self._get_image(), 'tipo': 'entrada', 'kiosk_token': 'wrong_token'}
        )
        self.assertIn(response.status_code, [401, 403])

    @patch('registros.views.FacialRecognitionService.load_image_from_file')
    @patch('registros.views.FacialRecognitionService.recognize_employee')
    def test_marcar_entrada_with_valid_kiosk_token(self, mock_recognize, mock_load):
        """Token válido en header X-Kiosk-Token permite la operación."""
        mock_load.return_value = "dummy_image"
        mock_recognize.return_value = (self.empleado, 95.0, "Reconocido exitosamente")

        url = '/api/registros/marcar_entrada/'
        response = self.client.post(
            url,
            {'foto': self._get_image(), 'tipo': 'entrada'},
            HTTP_X_KIOSK_TOKEN=self.raw_token
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['success'])
        self.assertEqual(response.json()['empleado'], 'Juan Perez')

    @patch('registros.views.FacialRecognitionService.load_image_from_file')
    @patch('registros.views.FacialRecognitionService.recognize_employee')
    def test_marcar_entrada_with_kiosk_token_in_body(self, mock_recognize, mock_load):
        """Token válido en campo kiosk_token del body permite la operación."""
        mock_load.return_value = "dummy_image"
        mock_recognize.return_value = (self.empleado, 95.0, "Reconocido exitosamente")

        url = '/api/registros/marcar_entrada/'
        response = self.client.post(
            url,
            {'foto': self._get_image(), 'tipo': 'entrada', 'kiosk_token': self.raw_token}
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['success'])

    @patch('registros.views.FacialRecognitionService.load_image_from_file')
    @patch('registros.views.FacialRecognitionService.recognize_employee')
    def test_marcar_entrada_anti_repeat_within_2_minutes(self, mock_recognize, mock_load):
        """Segunda entrada del mismo empleado dentro de 2 minutos es rechazada."""
        mock_load.return_value = "dummy_image"
        mock_recognize.return_value = (self.empleado, 95.0, "Reconocido exitosamente")

        url = '/api/registros/marcar_entrada/'

        # Primera entrada
        r1 = self.client.post(
            url,
            {'foto': self._get_image(), 'tipo': 'entrada'},
            HTTP_X_KIOSK_TOKEN=self.raw_token
        )
        self.assertEqual(r1.status_code, 200)

        # Segunda entrada inmediatamente después
        r2 = self.client.post(
            url,
            {'foto': self._get_image(), 'tipo': 'entrada'},
            HTTP_X_KIOSK_TOKEN=self.raw_token
        )
        self.assertEqual(r2.status_code, 400)
        self.assertIn('2 minutos', r2.json()['message'])

    @patch('registros.views.FacialRecognitionService.load_image_from_file')
    @patch('registros.views.FacialRecognitionService.recognize_employee')
    def test_marcar_salida_anti_repeat_within_2_minutes(self, mock_recognize, mock_load):
        """Segunda salida del mismo empleado dentro de 2 minutos es rechazada."""
        mock_load.return_value = "dummy_image"
        mock_recognize.return_value = (self.empleado, 95.0, "Reconocido exitosamente")

        # Primero marcar entrada (crea registro)
        url_entrada = '/api/registros/marcar_entrada/'
        self.client.post(
            url_entrada,
            {'foto': self._get_image(), 'tipo': 'entrada'},
            HTTP_X_KIOSK_TOKEN=self.raw_token
        )

        # Marcar salida
        url_salida = '/api/registros/marcar_salida/'
        r1 = self.client.post(
            url_salida,
            {'foto': self._get_image(), 'tipo': 'salida'},
            HTTP_X_KIOSK_TOKEN=self.raw_token
        )
        self.assertEqual(r1.status_code, 200)

        # Segunda salida inmediatamente después
        r2 = self.client.post(
            url_salida,
            {'foto': self._get_image(), 'tipo': 'salida'},
            HTTP_X_KIOSK_TOKEN=self.raw_token
        )
        self.assertEqual(r2.status_code, 400)
        self.assertIn('2 minutos', r2.json()['message'])

    @patch('registros.views.FacialRecognitionService.load_image_from_file')
    @patch('registros.views.FacialRecognitionService.recognize_employee')
    def test_marcar_entrada_duplicate_image_rejected(self, mock_recognize, mock_load):
        """Test duplicate image rejection."""
        mock_load.return_value = "dummy_image"
        mock_recognize.return_value = (self.empleado, 95.0, "Reconocido exitosamente")

        url = '/api/registros/marcar_entrada/'
        img1 = self._get_image()
        img2 = self._get_image()

        r1 = self.client.post(
            url,
            {'foto': img1, 'tipo': 'entrada'},
            HTTP_X_KIOSK_TOKEN=self.raw_token
        )
        self.assertEqual(r1.status_code, 200)

        reg = RegistroAsistencia.objects.get(empleado=self.empleado)
        reg.hora_entrada = (timezone.now() - timedelta(minutes=3)).time()
        reg.save()

        r2 = self.client.post(
            url,
            {'foto': img2, 'tipo': 'entrada'},
            HTTP_X_KIOSK_TOKEN=self.raw_token
        )
        self.assertEqual(r2.status_code, 400)

    @patch('registros.views.FacialRecognitionService.load_image_from_file')
    @patch('registros.views.FacialRecognitionService.recognize_employee')
    def test_quiosco_sucursal_associated_with_registro(self, mock_recognize, mock_load):
        """El registro creado debe tener quiosco y sucursal asociados."""
        mock_load.return_value = "dummy_image"
        mock_recognize.return_value = (self.empleado, 95.0, "Reconocido exitosamente")

        url = '/api/registros/marcar_entrada/'
        response = self.client.post(
            url,
            {'foto': self._get_image(), 'tipo': 'entrada'},
            HTTP_X_KIOSK_TOKEN=self.raw_token
        )
        self.assertEqual(response.status_code, 200)

        registro = RegistroAsistencia.objects.get(empleado=self.empleado)
        self.assertEqual(registro.quiosco, self.quiosco)
        self.assertEqual(registro.sucursal, self.sucursal)
