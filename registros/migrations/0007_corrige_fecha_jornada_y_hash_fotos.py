# 0006 agregó fecha_jornada con default=fecha_mexico: Django llenó TODOS los
# registros históricos con la fecha del día en que corrió la migración. Aquí se
# corrige copiando fecha -> fecha_jornada (antes de esta versión no había
# turnos que cruzaran medianoche, así que la fecha del registro es la jornada).
# También agrega los hash de foto para el anti-repetición (S6).

from django.db import migrations, models
from django.db.models import F


def copiar_fecha_a_jornada(apps, schema_editor):
    RegistroAsistencia = apps.get_model('registros', 'RegistroAsistencia')
    RegistroAsistencia.objects.exclude(fecha_jornada=F('fecha')).update(fecha_jornada=F('fecha'))


class Migration(migrations.Migration):

    dependencies = [
        ('registros', '0006_alter_registroasistencia_options_and_more'),
    ]

    operations = [
        migrations.RunPython(copiar_fecha_a_jornada, migrations.RunPython.noop),
        migrations.AddField(
            model_name='registroasistencia',
            name='foto_hash',
            field=models.CharField(blank=True, db_index=True, default='', max_length=64),
        ),
        migrations.AddField(
            model_name='registroasistencia',
            name='foto_hash_salida',
            field=models.CharField(blank=True, db_index=True, default='', max_length=64),
        ),
        migrations.AlterField(
            model_name='registroasistencia',
            name='dudoso',
            field=models.BooleanField(default=False, help_text='Checada a revisar: confianza en zona gris, prueba de vida dudosa o salida faltante', verbose_name='Dudoso'),
        ),
    ]
