from django.test import TestCase
from datetime import date
from django.contrib.auth.models import User
from empleados.models import Empleado
from registros.services.reportes import generar_concentrado_periodo, calcular_faltas_empleado


class ReportesServiceTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="testemp", password="password", first_name="Ana", last_name="Gomez")
        self.empleado = Empleado.objects.create(
            user=self.user,
            codigo_empleado="EMP999",
            activo=True
        )

    def test_generar_concentrado_structure(self):
        data = generar_concentrado_periodo('2026-12-01', '2026-12-07')
        self.assertIn('empleados', data)
        self.assertIn('periodo', data)
        self.assertIn('estadisticas', data)
        self.assertEqual(data['periodo']['inicio'], date(2026, 12, 1))
        self.assertEqual(data['periodo']['fin'], date(2026, 12, 7))
        self.assertTrue(any(e['codigo'] == 'EMP999' for e in data['empleados']))

    def test_calcular_faltas_empleado(self):
        faltas = calcular_faltas_empleado(self.empleado, '2026-12-01', '2026-12-07')
        self.assertEqual(faltas, 0)
