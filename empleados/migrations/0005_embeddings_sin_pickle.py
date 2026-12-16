# Convierte los encodings faciales guardados con pickle (embedding_rostro) a
# una lista de 128 flotantes en embedding_vector y borra el binario.
#
# Es la ÚNICA vez que se lee pickle de la base de datos, y se hace con un
# Unpickler restringido que solo permite reconstruir arreglos de numpy: un
# valor alterado que intente cargar cualquier otra clase falla y se deja sin
# convertir (ese empleado tendrá que registrar su rostro de nuevo).

import io
import pickle

from django.db import migrations

_PERMITIDOS = {
    ('numpy', 'ndarray'),
    ('numpy', 'dtype'),
    ('numpy.core.multiarray', '_reconstruct'),
    ('numpy.core.multiarray', 'scalar'),
    ('numpy._core.multiarray', '_reconstruct'),
    ('numpy._core.multiarray', 'scalar'),
}


class _NumpyUnpickler(pickle.Unpickler):
    def find_class(self, module, name):
        if (module, name) in _PERMITIDOS:
            return super().find_class(module, name)
        raise pickle.UnpicklingError(f'Clase no permitida: {module}.{name}')


def pickle_a_vector(apps, schema_editor):
    Empleado = apps.get_model('empleados', 'Empleado')
    convertidos = fallidos = 0
    for emp in Empleado.objects.filter(embedding_rostro__isnull=False):
        datos = bytes(emp.embedding_rostro or b'')
        if not datos:
            emp.embedding_rostro = None
            emp.save(update_fields=['embedding_rostro'])
            continue
        try:
            arr = _NumpyUnpickler(io.BytesIO(datos)).load()
            vector = [float(x) for x in arr]
            if len(vector) != 128:
                raise ValueError(f'longitud {len(vector)}')
        except Exception:
            fallidos += 1
            continue
        if not emp.embedding_vector:
            emp.embedding_vector = vector
        emp.embedding_rostro = None
        emp.save(update_fields=['embedding_vector', 'embedding_rostro'])
        convertidos += 1
    if convertidos or fallidos:
        print(f'\n  Embeddings convertidos: {convertidos}; sin convertir: {fallidos}')


class Migration(migrations.Migration):

    dependencies = [
        ('empleados', '0004_empleado_embedding_vector_and_more'),
    ]

    operations = [
        migrations.RunPython(pickle_a_vector, migrations.RunPython.noop),
    ]
