from django.db import models
from django.contrib.auth.models import User
import pickle
import numpy as np

from checador.storage_backends import MediaStorage

class Empleado(models.Model):
    """Modelo para representar a un empleado del sistema"""

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name='empleado',
        verbose_name='Usuario'
    )
    codigo_empleado = models.CharField(
        max_length=20,
        unique=True,
        verbose_name='Código de Empleado'
    )
    foto_rostro = models.ImageField(
        storage=MediaStorage(),
        upload_to='rostros/',
        null=True,
        blank=True,
        verbose_name='Foto de Rostro'
    )
    embedding_rostro = models.BinaryField(
        null=True,
        blank=True,
        verbose_name='Encoding Facial (Binary)'
    )  # Para almacenar el encoding facial legacy
    embedding_vector = models.JSONField(
        null=True,
        blank=True,
        verbose_name='Vector Facial'
    )  # Para almacenar el vector facial como lista JSON (sin pickle)

    # Información laboral
    sucursal = models.ForeignKey(
        'registros.Sucursal',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='empleados',
        verbose_name='Sucursal'
    )
    horas_semana = models.IntegerField(
        default=40,
        verbose_name='Horas por Semana'
    )
    departamento = models.CharField(
        max_length=100,
        verbose_name='Departamento'
    )
    puesto = models.CharField(
        max_length=100,
        verbose_name='Puesto',
        blank=True
    )
    fecha_ingreso = models.DateField(
        verbose_name='Fecha de Ingreso',
        null=True,
        blank=True
    )

    # Estatus
    activo = models.BooleanField(
        default=True,
        verbose_name='Activo'
    )

    # Metadatos
    fecha_creacion = models.DateTimeField(auto_now_add=True)
    fecha_actualizacion = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Empleado'
        verbose_name_plural = 'Empleados'
        ordering = ['codigo_empleado']

    def __str__(self):
        return f"{self.codigo_empleado} - {self.user.get_full_name() or self.user.username}"

    def set_face_encoding(self, encoding_array):
        """Guarda el encoding facial como lista JSON o bytes"""
        if encoding_array is not None:
            if isinstance(encoding_array, np.ndarray):
                self.embedding_vector = encoding_array.tolist()
            elif isinstance(encoding_array, list):
                self.embedding_vector = encoding_array
            else:
                self.embedding_vector = list(encoding_array)
            # Mantener respaldo binario opcional para compatibilidad
            try:
                self.embedding_rostro = pickle.dumps(encoding_array) if isinstance(encoding_array, np.ndarray) else None
            except Exception:
                pass

    def get_face_encoding(self):
        """Recupera el encoding facial como numpy array desde embedding_vector o embedding_rostro"""
        if self.embedding_vector:
            return np.array(self.embedding_vector, dtype=float)
        elif self.embedding_rostro:
            try:
                return pickle.loads(self.embedding_rostro)
            except Exception:
                return None
        return None

    @property
    def nombre_completo(self):
        """Retorna el nombre completo del empleado"""
        return self.user.get_full_name() or self.user.username

    @property
    def tiene_rostro_registrado(self):
        """Verifica si el empleado tiene un rostro registrado"""
        return bool(self.embedding_vector or self.embedding_rostro)
