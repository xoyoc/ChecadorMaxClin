import shutil
import tempfile
from unittest import mock

from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from empleados.models import Empleado
from registros.models import RegistroAsistencia


class EliminarRostroTests(TestCase):
    """Acción "Eliminar rostro" de la lista de empleados."""

    def setUp(self):
        # Las fotos van a una carpeta temporal, nunca al storage configurado.
        carpeta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, carpeta, ignore_errors=True)
        self.storage = FileSystemStorage(location=carpeta)
        for parche in (
            mock.patch.object(Empleado._meta.get_field('foto_rostro'), 'storage', self.storage),
            mock.patch('checador.storage_backends.delete_file_from_storage', side_effect=self.storage.delete),
        ):
            parche.start()
            self.addCleanup(parche.stop)

        self.staff = User.objects.create_user('jefa', password='x', is_staff=True)
        self.user = User.objects.create_user('emp01', password='x', first_name="Ana D'Arc")
        self.empleado = Empleado.objects.create(
            user=self.user, codigo_empleado='EMP01', departamento='MAXCLIN 1',
            embedding_vector=[0.1] * 128,
        )
        self.empleado.foto_rostro.save('rostro.jpg', ContentFile(b'foto'))
        self.foto = self.empleado.foto_rostro.name
        self.url = reverse('eliminar_rostro', args=[self.empleado.pk])
        self.lista = reverse('empleados_lista')

    def test_elimina_rostro_y_foto_sin_tocar_asistencias(self):
        RegistroAsistencia.objects.create(empleado=self.empleado, fecha=timezone.localdate())
        self.client.force_login(self.staff)

        resp = self.client.post(self.url + '?search=EMP', follow=True)

        self.assertRedirects(resp, self.lista + '?search=EMP')
        self.assertContains(resp, 'Sin registrar')
        self.assertContains(resp, reverse('empleados:register_face', args=[self.empleado.pk]))
        self.empleado.refresh_from_db()
        self.assertFalse(self.empleado.tiene_rostro_registrado)
        self.assertFalse(self.empleado.foto_rostro)
        self.assertFalse(self.storage.exists(self.foto))
        self.assertTrue(self.empleado.activo)
        self.assertEqual(RegistroAsistencia.objects.filter(empleado=self.empleado).count(), 1)
        # El reconocimiento facial y el dashboard filtran con isnull (NULL de SQL)
        self.assertTrue(Empleado.objects.filter(pk=self.empleado.pk, embedding_vector__isnull=True).exists())

    def test_boton_solo_en_empleados_con_rostro(self):
        self.client.force_login(self.staff)
        self.assertContains(self.client.get(self.lista), self.url)
        self.empleado.eliminar_rostro()
        self.assertNotContains(self.client.get(self.lista), self.url)

    def test_requiere_staff_post_y_csrf(self):
        self.assertEqual(self.client.post(self.url).status_code, 302)  # sin sesión
        self.client.force_login(self.user)
        self.assertEqual(self.client.post(self.url).status_code, 302)  # no es staff
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(self.url).status_code, 405)
        con_csrf = Client(enforce_csrf_checks=True)
        con_csrf.force_login(self.staff)
        self.assertEqual(con_csrf.post(self.url).status_code, 403)
        self.empleado.refresh_from_db()
        self.assertTrue(self.empleado.tiene_rostro_registrado)
