from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('horarios', '0003_turno_seed_data'),
        ('registros', '0003_reportedestinatario'),
    ]

    operations = [
        migrations.CreateModel(
            name='AlertaAusencia',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('fecha', models.DateField(verbose_name='Fecha')),
                ('empleados_ausentes', models.IntegerField(default=0, verbose_name='Empleados Ausentes')),
                ('fecha_envio', models.DateTimeField(auto_now_add=True)),
                ('turno', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='alertas_ausencia',
                    to='horarios.turno',
                    verbose_name='Turno',
                )),
            ],
            options={
                'verbose_name': 'Alerta de Ausencia',
                'verbose_name_plural': 'Alertas de Ausencia',
                'ordering': ['-fecha'],
                'unique_together': {('turno', 'fecha')},
            },
        ),
        migrations.AlterField(
            model_name='reportedestinatario',
            name='tipo_reporte',
            field=models.CharField(
                choices=[
                    ('semanal', 'Semanal'),
                    ('mensual', 'Mensual'),
                    ('ausencias', 'Alertas de Ausencia'),
                    ('ambos', 'Todos (Semanal + Mensual + Ausencias)'),
                ],
                default='ambos',
                max_length=10,
                verbose_name='Tipo de Reporte',
            ),
        ),
    ]
