"""Pruebas de las correcciones de la revisión del plan de actualización:
turnos nocturnos y dobles desde la API, dudosos, bitácora, quioscos en el
admin, búsqueda por sucursal con respaldo, periodos de reporte y horas extra
por semana."""
import base64
import os
from datetime import date, datetime, time, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

import numpy as np
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APITestCase

from empleados.models import Empleado
from registros.management.commands.enviar_reporte_semanal import (
    periodo_mes_anterior,
    periodo_semana_cerrada,
)
from registros.models import (
    Quiosco,
    RegistroAsistencia,
    RegistroAuditoria,
    Sucursal,
    marcar_salidas_faltantes,
)
from registros.services.facial_recognition import FacialRecognitionService
from registros.services.reportes import calcular_horas_extra_semana

MX = ZoneInfo('America/Mexico_City')
TINY_JPEG = base64.b64decode(
    b'/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////wgALCAABAAEBAREA/8QAFBABAAAAAAAAAAAAAAAAAAAAAP/aAAgBAQABPxA='
)


def foto(nombre='f.jpg'):
    return SimpleUploadedFile(nombre, TINY_JPEG + os.urandom(8), content_type='image/jpeg')


def en_mx(y, m, d, hh, mm=0):
    return datetime(y, m, d, hh, mm, tzinfo=MX)


@patch('registros.views.FacialRecognitionService.load_image_from_file', return_value='img')
class ChecadoTurnosApiTest(APITestCase):
    def setUp(self):
        self.sucursal = Sucursal.objects.create(nombre='Centro')
        self.token = 'tok-123'
        Quiosco.objects.create(sucursal=self.sucursal, nombre='Tablet', token_hash=Quiosco.hash_token(self.token))
        user = User.objects.create_user(username='ana', password='x', first_name='Ana')
        self.empleado = Empleado.objects.create(user=user, codigo_empleado='E1', sucursal=self.sucursal)

    def marcar(self, tipo, cuando, confianza=95.0):
        with patch('registros.views.FacialRecognitionService.recognize_employee',
                   return_value=(self.empleado, confianza, 'ok')), \
             patch('registros.views.timezone.now', return_value=cuando):
            return self.client.post(f'/api/registros/marcar_{tipo}/', {'foto': foto(), 'tipo': tipo},
                                    HTTP_X_KIOSK_TOKEN=self.token)

    def test_turno_nocturno_cierra_jornada_de_ayer(self, _load):
        self.assertEqual(self.marcar('entrada', en_mx(2027, 1, 4, 22)).status_code, 200)
        r = self.marcar('salida', en_mx(2027, 1, 5, 6))
        self.assertEqual(r.status_code, 200, r.json())
        reg = RegistroAsistencia.objects.get()
        self.assertEqual(reg.fecha_jornada, date(2027, 1, 4))
        self.assertEqual(reg.hora_salida, time(6, 0))
        self.assertAlmostEqual(reg.horas_trabajadas, 8.0)

    def test_doble_turno_mismo_dia(self, _load):
        self.marcar('entrada', en_mx(2027, 1, 4, 6))
        self.marcar('salida', en_mx(2027, 1, 4, 14))
        self.assertEqual(self.marcar('entrada', en_mx(2027, 1, 4, 15)).status_code, 200)
        self.assertEqual(self.marcar('salida', en_mx(2027, 1, 4, 22)).status_code, 200)
        self.assertEqual(RegistroAsistencia.objects.filter(fecha_jornada=date(2027, 1, 4)).count(), 2)

    def test_entrada_con_jornada_abierta_rechazada(self, _load):
        self.marcar('entrada', en_mx(2027, 1, 4, 8))
        r = self.marcar('entrada', en_mx(2027, 1, 4, 9))
        self.assertEqual(r.status_code, 400)
        self.assertIn('entrada abierta', r.json()['message'])

    def test_salida_despues_de_16h_no_cierra_y_marca_faltante(self, _load):
        self.marcar('entrada', en_mx(2027, 1, 4, 6))
        r = self.marcar('salida', en_mx(2027, 1, 5, 7))
        self.assertEqual(r.status_code, 400)
        reg = RegistroAsistencia.objects.get()
        self.assertIsNone(reg.hora_salida)
        self.assertTrue(reg.dudoso)
        self.assertIn('Salida faltante', reg.notas)

    def test_confianza_baja_se_guarda_como_dudosa(self, _load):
        r = self.marcar('entrada', en_mx(2027, 1, 4, 8), confianza=45.0)
        self.assertEqual(r.status_code, 200)
        reg = RegistroAsistencia.objects.get()
        self.assertTrue(reg.dudoso)
        self.assertIn('Confianza baja', reg.notas)

    def test_cuadros_estaticos_marcan_dudoso_sin_rechazar(self, _load):
        frames = [np.full((150, 150, 3), 120, np.uint8)] * 3
        with patch('registros.views.FacialRecognitionService.recognize_employee',
                   return_value=(self.empleado, 95.0, 'ok')), \
             patch('registros.views.timezone.now', return_value=en_mx(2027, 1, 4, 8)), \
             patch('registros.views.FacialRecognitionService.load_image_from_file', side_effect=frames), \
             patch('registros.views.FacialRecognitionService.validate_image_quality', return_value=(True, '')):
            r = self.client.post('/api/registros/marcar_entrada/',
                                 {'foto': foto(), 'tipo': 'entrada', 'frames': [foto('a.jpg'), foto('b.jpg')]},
                                 HTTP_X_KIOSK_TOKEN=self.token)
        self.assertEqual(r.status_code, 200, r.json())
        self.assertTrue(RegistroAsistencia.objects.get().dudoso)

    def test_editar_por_api_exige_motivo_y_deja_bitacora(self, _load):
        self.marcar('entrada', en_mx(2027, 1, 4, 8))
        reg = RegistroAsistencia.objects.get()
        staff = User.objects.create_user(username='jefe', password='x', is_staff=True)
        self.client.force_authenticate(staff)
        url = f'/api/registros/{reg.pk}/'
        self.assertEqual(self.client.patch(url, {'justificado': True}).status_code, 400)
        r = self.client.patch(url, {'justificado': True, 'motivo': 'Permiso médico'})
        self.assertEqual(r.status_code, 200, r.json())
        audit = RegistroAuditoria.objects.get()
        self.assertEqual(audit.usuario, staff)
        self.assertFalse(audit.valor_anterior['justificado'])
        self.assertTrue(audit.valor_nuevo['justificado'])
        self.assertEqual(self.client.delete(url).status_code, 403)


class MarcarSalidasFaltantesTest(TestCase):
    def test_marca_solo_jornadas_viejas_y_una_vez(self):
        user = User.objects.create_user(username='b', password='x')
        emp = Empleado.objects.create(user=user, codigo_empleado='E2')
        viejo = RegistroAsistencia.objects.create(empleado=emp, fecha=date(2027, 1, 4),
                                                  fecha_jornada=date(2027, 1, 4), hora_entrada=time(6))
        nuevo = RegistroAsistencia.objects.create(empleado=emp, fecha=date(2027, 1, 5),
                                                  fecha_jornada=date(2027, 1, 5), hora_entrada=time(20))
        ahora = en_mx(2027, 1, 5, 23)
        self.assertEqual(marcar_salidas_faltantes(ahora), 1)
        self.assertEqual(marcar_salidas_faltantes(ahora), 0)
        viejo.refresh_from_db()
        nuevo.refresh_from_db()
        self.assertTrue(viejo.dudoso)
        self.assertFalse(nuevo.dudoso)


class QuioscoAdminTest(TestCase):
    def test_alta_genera_token_que_autoriza(self):
        admin = User.objects.create_superuser('admin', 'a@example.com', 'x')
        self.client.force_login(admin)
        suc = Sucursal.objects.create(nombre='Norte')
        r = self.client.post('/admin/registros/quiosco/add/',
                             {'sucursal': suc.pk, 'nombre': 'Tablet 1', 'activo': 'on'}, follow=True)
        self.assertEqual(r.status_code, 200)
        q = Quiosco.objects.get()
        self.assertEqual(len(q.token_hash), 64)
        texto = ''.join(str(m) for m in r.context['messages'])
        token = texto.split('?kiosk=')[1].split('<')[0]
        self.assertEqual(Quiosco.hash_token(token), q.token_hash)


class BusquedaSucursalTest(TestCase):
    def test_respaldo_fuera_de_sucursal(self):
        centro = Sucursal.objects.create(nombre='Centro')
        user = User.objects.create_user(username='c', password='x')
        emp = Empleado.objects.create(user=user, codigo_empleado='E3', sucursal=None,
                                      embedding_vector=[0.1] * 128)
        img = np.full((150, 150, 3), 120, np.uint8)
        with patch('registros.services.facial_recognition.FacialRecognitionService.extract_face_encoding',
                   return_value=(np.array([0.1] * 128), 'ok')):
            match, conf, _ = FacialRecognitionService.recognize_employee(img, sucursal=centro)
        self.assertEqual(match, emp)
        self.assertGreater(conf, 99)


class PeriodosReporteTest(TestCase):
    def test_semana_cerrada(self):
        self.assertEqual(periodo_semana_cerrada(date(2027, 1, 11)), (date(2027, 1, 4), date(2027, 1, 10)))

    def test_mes_anterior(self):
        self.assertEqual(periodo_mes_anterior(date(2027, 1, 1)), (date(2026, 12, 1), date(2026, 12, 31)))


class HorasExtraPorSemanaTest(TestCase):
    def test_tope_por_semana_no_por_periodo(self):
        user = User.objects.create_user(username='d', password='x')
        emp = Empleado.objects.create(user=user, codigo_empleado='E4')
        # Dos semanas de 6 días x 8 h = 48 h cada una: 2 h dobles por semana
        for semana in (date(2027, 1, 4), date(2027, 1, 11)):
            for i in range(6):
                d = semana + timedelta(days=i)
                RegistroAsistencia.objects.create(empleado=emp, fecha=d, fecha_jornada=d,
                                                  hora_entrada=time(8), hora_salida=time(16))
        extras = calcular_horas_extra_semana(emp, date(2027, 1, 4), date(2027, 1, 17))
        self.assertEqual(extras['horas_totales'], 96.0)
        self.assertEqual(extras['horas_dobles'], 4.0)
        self.assertEqual(extras['horas_triples'], 0.0)
