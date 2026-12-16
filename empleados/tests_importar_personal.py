import os
import tempfile
from datetime import time
from io import StringIO

import openpyxl
from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase

from empleados.models import Empleado
from registros.models import Sucursal


def excel_horario():
    wb = openpyxl.Workbook()
    ws = wb.active
    filas = [
        ('HORARIO LABORAL',),
        ('MAXCLIN 1', 'ENTRADA', 'COMIDA 30MIN.', 'SALIDA', 'DESCANSO'),
        ('HORTENCIA ', time(7), time(11), time(15), 'DOMINGO'),
        (None, 'MARTES, MIÉRCOLES Y SÁBADO'),
        ('BEATRIZ ', time(8), '12 A 1', time(17), 'DOMINGO'),
        ('MAXCLIN 5 ', 'ENTRADA', 'COMIDA 1 HORA', 'SALIDA'),
        ('CLAUDIA GPE', time(12), time(16), time(20), 'DOMINGO'),
        ('ONTIME ', 'ENTRADA', 'COMIDA 1 HORA', 'SALIDA'),
        ('LORE', time(8), time(13), time(17), 'SÁBADO'),
    ]
    for f in filas:
        ws.append(list(f))
    fd, ruta = tempfile.mkstemp(suffix='.xlsx')
    os.close(fd)
    wb.save(ruta)
    return ruta


class ImportarPersonalTest(TestCase):
    def setUp(self):
        self.ruta = excel_horario()
        self.addCleanup(os.remove, self.ruta)

    def run_cmd(self, *args):
        out = StringIO()
        call_command('importar_personal', self.ruta, *args, stdout=out)
        return out.getvalue()

    def test_vista_previa_no_guarda(self):
        salida = self.run_cmd('--paso', 'usuarios')
        self.assertIn('claudia.gpe', salida)
        self.assertEqual(User.objects.count(), 0)

    def test_dos_pasos_crea_usuarios_y_los_liga(self):
        self.run_cmd('--paso', 'usuarios', '--aplicar')
        self.assertEqual(
            sorted(User.objects.values_list('username', flat=True)),
            ['beatriz', 'claudia.gpe', 'hortencia', 'lore'],
        )
        self.assertFalse(User.objects.get(username='lore').has_usable_password())
        self.assertEqual(Empleado.objects.count(), 0)

        self.run_cmd('--paso', 'empleados', '--aplicar')
        self.assertEqual(Empleado.objects.get(user__username='hortencia').codigo_empleado, 'MC1-001')
        self.assertEqual(Empleado.objects.get(user__username='beatriz').codigo_empleado, 'MC1-002')
        lore = Empleado.objects.get(user__username='lore')
        self.assertEqual((lore.codigo_empleado, lore.sucursal.nombre), ('ONT-001', 'ONTIME'))
        self.assertEqual(Sucursal.objects.count(), 3)

        # Correrlo otra vez no duplica nada
        self.run_cmd('--paso', 'usuarios', '--aplicar')
        self.run_cmd('--paso', 'empleados', '--aplicar')
        self.assertEqual(User.objects.count(), 4)
        self.assertEqual(Empleado.objects.count(), 4)

    def test_empleados_sin_usuario_avisa(self):
        salida = self.run_cmd('--paso', 'empleados', '--aplicar')
        self.assertIn('sin usuario', salida)
        self.assertEqual(Empleado.objects.count(), 0)
