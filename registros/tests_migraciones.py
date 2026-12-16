"""Verifica que las migraciones de datos no pierdan información existente:
sucursal de texto a llave foránea, embeddings pickle a vector y
fecha_jornada del histórico."""
import pickle
from datetime import date

import numpy as np
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class MigracionesDeDatosTest(TransactionTestCase):
    antes = [('empleados', '0002_empleado_sucursal_alter_empleado_foto_rostro'),
             ('registros', '0004_alertaausencia_reportedestinatario_ausencias')]
    despues = [('empleados', '0005_embeddings_sin_pickle'),
               ('registros', '0007_corrige_fecha_jornada_y_hash_fotos')]

    def migrar(self, objetivo):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(objetivo)
        return executor.loader.project_state(objetivo).apps

    def test_datos_existentes_sobreviven(self):
        apps = self.migrar(self.antes)
        User = apps.get_model('auth', 'User')
        Empleado = apps.get_model('empleados', 'Empleado')
        Registro = apps.get_model('registros', 'RegistroAsistencia')
        vector = np.arange(128, dtype=float) / 1000
        malicioso = pickle.dumps(dict(a=1))  # no es un arreglo numpy
        e1 = Empleado.objects.create(user=User.objects.create(username='u1'), codigo_empleado='A',
                                     sucursal='Matriz', embedding_rostro=pickle.dumps(vector))
        e2 = Empleado.objects.create(user=User.objects.create(username='u2'), codigo_empleado='B',
                                     sucursal='matriz ', embedding_rostro=malicioso)
        Empleado.objects.create(user=User.objects.create(username='u3'), codigo_empleado='C', sucursal='Norte')
        Registro.objects.create(empleado=e1, fecha=date(2025, 3, 1))

        apps = self.migrar(self.despues)
        Empleado = apps.get_model('empleados', 'Empleado')
        Sucursal = apps.get_model('registros', 'Sucursal')
        Registro = apps.get_model('registros', 'RegistroAsistencia')

        self.assertEqual(sorted(Sucursal.objects.values_list('nombre', flat=True)), ['Matriz', 'Norte'])
        a, b = Empleado.objects.get(codigo_empleado='A'), Empleado.objects.get(codigo_empleado='B')
        self.assertEqual(a.sucursal.nombre, 'Matriz')
        self.assertEqual(b.sucursal_id, a.sucursal_id)
        self.assertEqual(len(a.embedding_vector), 128)
        self.assertAlmostEqual(a.embedding_vector[5], 0.005)
        self.assertIsNone(a.embedding_rostro)
        self.assertIsNone(b.embedding_vector)  # el pickle no-numpy no se carga
        self.assertEqual(Registro.objects.get().fecha_jornada, date(2025, 3, 1))
