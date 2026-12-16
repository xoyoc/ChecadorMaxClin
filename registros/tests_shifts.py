from django.test import TestCase
from datetime import date, time, datetime, timedelta
from django.utils import timezone
from zoneinfo import ZoneInfo
from django.contrib.auth.models import User
from empleados.models import Empleado
from registros.models import RegistroAsistencia, MEXICO_TZ
from registros.services.reportes import calcular_horas_extra_semana, generar_concentrado_periodo


class ShiftsAndOvertimeTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="shiftemp", password="password", first_name="Carlos", last_name="Ruiz")
        self.empleado = Empleado.objects.create(
            user=self.user,
            codigo_empleado="EMP001",
            activo=True
        )

    def test_night_shift_jornada(self):
        """Test night shift crossing midnight (22:00 to 06:00 next day)"""
        jornada_date = date(2026, 12, 16)
        registro = RegistroAsistencia.objects.create(
            empleado=self.empleado,
            fecha=jornada_date,
            fecha_jornada=jornada_date,
            hora_entrada=time(22, 0),
            hora_salida=time(6, 0)
        )
        self.assertEqual(registro.fecha_jornada, jornada_date)
        self.assertEqual(registro.horas_trabajadas, 8.0)
        self.assertTrue(registro.esta_completo)

    def test_sixteen_hour_autoclose(self):
        """Test 16-hour auto-close for unclosed shifts"""
        jornada_date = date(2026, 12, 10)
        registro = RegistroAsistencia.objects.create(
            empleado=self.empleado,
            fecha=jornada_date,
            fecha_jornada=jornada_date,
            hora_entrada=time(8, 0),
            hora_salida=None
        )
        # Simulate check 17 hours after entry
        past_time = datetime(2026, 12, 11, 2, 0, tzinfo=MEXICO_TZ)
        autocosed = registro.verificar_autocierre(ahora=past_time)
        self.assertTrue(autocosed)
        registro.refresh_from_db()
        self.assertTrue(registro.dudoso)
        self.assertIn("Salida faltante", registro.notas)

    def test_weekly_overtime_2027_rules(self):
        """Test 2027 weekly overtime rules: 46h regular, 9h double max, rest triple"""
        inicio = date(2026, 12, 14) # Monday

        # Create shifts totaling 60 hours in the week (e.g. 10 hours per day for 6 days)
        for i in range(6):
            d = inicio + timedelta(days=i)
            RegistroAsistencia.objects.create(
                empleado=self.empleado,
                fecha=d,
                fecha_jornada=d,
                hora_entrada=time(8, 0),
                hora_salida=time(18, 0), # 10 hours each day = 60 hours total
                horas_trabajadas=10.0
            )

        fin = inicio + timedelta(days=6)
        extras = calcular_horas_extra_semana(self.empleado, inicio, fin)

        self.assertEqual(extras['horas_totales'], 60.0)
        self.assertEqual(extras['horas_normales'], 46.0)
        self.assertEqual(extras['horas_dobles'], 9.0)
        self.assertEqual(extras['horas_triples'], 5.0) # 60 - 46 - 9 = 5
