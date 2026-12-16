# Convierte Empleado.sucursal de texto libre a llave foránea a registros.Sucursal.
# Crea una Sucursal por cada valor de texto distinto que existía y liga a cada
# empleado con la suya, para no perder el dato al cambiar el tipo de columna.

import django.db.models.deletion
from django.db import migrations, models


def texto_a_sucursal(apps, schema_editor):
    Empleado = apps.get_model('empleados', 'Empleado')
    Sucursal = apps.get_model('registros', 'Sucursal')
    cache = {}
    for emp in Empleado.objects.exclude(sucursal_texto__isnull=True).exclude(sucursal_texto=''):
        nombre = emp.sucursal_texto.strip()
        if not nombre:
            continue
        clave = nombre.lower()
        if clave not in cache:
            sucursal = Sucursal.objects.filter(nombre__iexact=nombre).first()
            if sucursal is None:
                sucursal = Sucursal.objects.create(nombre=nombre[:100])
            cache[clave] = sucursal
        emp.sucursal = cache[clave]
        emp.save(update_fields=['sucursal'])


def sucursal_a_texto(apps, schema_editor):
    Empleado = apps.get_model('empleados', 'Empleado')
    for emp in Empleado.objects.exclude(sucursal__isnull=True).select_related('sucursal'):
        emp.sucursal_texto = emp.sucursal.nombre
        emp.save(update_fields=['sucursal_texto'])


class Migration(migrations.Migration):

    dependencies = [
        ('empleados', '0002_empleado_sucursal_alter_empleado_foto_rostro'),
        ('registros', '0005_quiosco_sucursal_registroasistencia_dudoso_and_more'),
    ]

    operations = [
        migrations.RenameField(
            model_name='empleado',
            old_name='sucursal',
            new_name='sucursal_texto',
        ),
        migrations.AddField(
            model_name='empleado',
            name='sucursal',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='empleados', to='registros.sucursal', verbose_name='Sucursal'),
        ),
        migrations.RunPython(texto_a_sucursal, sucursal_a_texto),
        migrations.RemoveField(
            model_name='empleado',
            name='sucursal_texto',
        ),
    ]
