import secrets

from django import forms
from django.contrib import admin, messages
from django.utils.html import format_html

from .models import (
    AlertaAusencia,
    Quiosco,
    RegistroAsistencia,
    RegistroAuditoria,
    ReporteDestinatario,
    Sucursal,
    instantanea_registro,
    registrar_auditoria,
)


@admin.register(Sucursal)
class SucursalAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'direccion', 'activa')
    list_filter = ('activa',)
    search_fields = ('nombre', 'direccion')


def _mensaje_token(request, quiosco, token):
    url = request.build_absolute_uri(f'/?kiosk={token}')
    messages.warning(
        request,
        format_html(
            'Token del quiosco <strong>{}</strong> (se muestra solo esta vez). '
            'Abre esta dirección UNA vez en la tablet para guardarlo: '
            '<code style="user-select:all">{}</code>',
            quiosco.nombre, url,
        ),
    )


@admin.register(Quiosco)
class QuioscoAdmin(admin.ModelAdmin):
    """S1: cada tablet recibe un token largo; en la BD solo se guarda su hash."""
    list_display = ('nombre', 'sucursal', 'activo', 'ultimo_uso', 'created_at')
    list_filter = ('activo', 'sucursal')
    search_fields = ('nombre', 'sucursal__nombre')
    exclude = ('token_hash',)
    readonly_fields = ('ultimo_uso', 'created_at')
    actions = ['regenerar_token', 'revocar']

    def save_model(self, request, obj, form, change):
        token = None
        if not obj.token_hash:
            token = secrets.token_urlsafe(32)
            obj.token_hash = Quiosco.hash_token(token)
        super().save_model(request, obj, form, change)
        if token:
            _mensaje_token(request, obj, token)

    @admin.action(description='Regenerar token (la tablet deberá configurarse de nuevo)')
    def regenerar_token(self, request, queryset):
        for quiosco in queryset:
            token = secrets.token_urlsafe(32)
            quiosco.token_hash = Quiosco.hash_token(token)
            quiosco.save(update_fields=['token_hash'])
            _mensaje_token(request, quiosco, token)

    @admin.action(description='Revocar (desactivar) quioscos seleccionados')
    def revocar(self, request, queryset):
        n = queryset.update(activo=False)
        messages.success(request, f'{n} quiosco(s) revocado(s).')


class RegistroAsistenciaAdminForm(forms.ModelForm):
    motivo_cambio = forms.CharField(
        label='Motivo del cambio',
        required=False,
        widget=forms.Textarea(attrs={'rows': 2}),
        help_text='Obligatorio al modificar un registro (bitácora para STPS).',
    )

    class Meta:
        model = RegistroAsistencia
        fields = '__all__'

    def clean(self):
        cleaned = super().clean()
        if self.instance.pk and self.has_changed() and not (cleaned.get('motivo_cambio') or '').strip():
            self.add_error('motivo_cambio', 'Indica el motivo del cambio.')
        return cleaned


class RegistroAuditoriaInline(admin.TabularInline):
    model = RegistroAuditoria
    extra = 0
    can_delete = False
    fields = ('fecha_modificacion', 'usuario', 'motivo', 'valor_anterior', 'valor_nuevo')
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(RegistroAsistencia)
class RegistroAsistenciaAdmin(admin.ModelAdmin):
    form = RegistroAsistenciaAdminForm
    list_display = ('empleado', 'fecha_jornada', 'hora_entrada', 'hora_salida', 'horas_trabajadas',
                    'retardo', 'dudoso', 'sucursal', 'quiosco')
    list_filter = ('dudoso', 'fecha_jornada', 'retardo', 'justificado', 'sucursal', 'reconocimiento_facial')
    search_fields = ('empleado__codigo_empleado', 'empleado__user__first_name', 'empleado__user__last_name')
    readonly_fields = ('fecha_creacion', 'fecha_actualizacion', 'esta_completo', 'tiempo_trabajado_str',
                       'horas_trabajadas', 'foto_hash', 'foto_hash_salida', 'quiosco', 'confianza_reconocimiento')
    date_hierarchy = 'fecha_jornada'
    inlines = [RegistroAuditoriaInline]

    fieldsets = (
        ('Empleado', {
            'fields': ('empleado', 'fecha', 'fecha_jornada', 'sucursal', 'quiosco')
        }),
        ('Horarios', {
            'fields': ('hora_entrada', 'hora_salida', 'horas_trabajadas', 'tiempo_trabajado_str')
        }),
        ('Reconocimiento Facial', {
            'fields': ('reconocimiento_facial', 'foto_registro', 'foto_evidencia', 'confianza_reconocimiento')
        }),
        ('Ubicación', {
            'fields': ('ubicacion', 'latitud', 'longitud'),
            'classes': ('collapse',)
        }),
        ('Estado', {
            'fields': ('retardo', 'justificado', 'dudoso', 'notas', 'esta_completo')
        }),
        ('Bitácora', {
            'fields': ('motivo_cambio',)
        }),
        ('Metadatos', {
            'fields': ('fecha_creacion', 'fecha_actualizacion', 'foto_hash', 'foto_hash_salida'),
            'classes': ('collapse',)
        }),
    )

    def save_model(self, request, obj, form, change):
        antes = None
        if change:
            antes = instantanea_registro(RegistroAsistencia.objects.get(pk=obj.pk))
        super().save_model(request, obj, form, change)
        if change:
            registrar_auditoria(obj, request.user, antes, form.cleaned_data.get('motivo_cambio', '').strip())

    def has_delete_permission(self, request, obj=None):
        # Los registros no se borran (STPS); se corrigen con motivo.
        return False


@admin.register(RegistroAuditoria)
class RegistroAuditoriaAdmin(admin.ModelAdmin):
    list_display = ('registro', 'usuario', 'fecha_modificacion', 'motivo')
    list_filter = ('fecha_modificacion',)
    search_fields = ('registro__empleado__codigo_empleado', 'motivo')
    readonly_fields = ('registro', 'usuario', 'fecha_modificacion', 'valor_anterior', 'valor_nuevo', 'motivo')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ReporteDestinatario)
class ReporteDestinatarioAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'email', 'tipo_reporte', 'activo')
    list_filter = ('tipo_reporte', 'activo')
    search_fields = ('nombre', 'email')


@admin.register(AlertaAusencia)
class AlertaAusenciaAdmin(admin.ModelAdmin):
    list_display = ('turno', 'fecha', 'empleados_ausentes', 'fecha_envio')
    list_filter = ('turno', 'fecha')
    date_hierarchy = 'fecha'
    readonly_fields = ('fecha_envio',)
