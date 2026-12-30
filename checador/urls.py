"""
URL configuration for checador project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from registros.frontend_views import facial_recognition_page
from checador import views

urlpatterns = [
    # Admin
    path('admin/', admin.site.urls),
    
    # Autenticación web
    path('login/', views.login_view, name='login'),
    path('register/', views.register_view, name='register'),
    path('logout/', views.logout_view, name='logout'),
    
    # Dashboard
    path('dashboard/', views.dashboard_view, name='dashboard'),
    
    # Vistas de empleados y registros (staff)
    path('empleados/', views.empleados_lista_view, name='empleados_lista'),
    path('empleados/crear/', views.crear_empleado_view, name='crear_empleado'),
    path('empleados/<int:empleado_id>/eliminar-rostro/', views.eliminar_rostro_view, name='eliminar_rostro'),
    path('registros/', views.registros_lista_view, name='registros_lista'),
    
    # Marcar asistencia
    path('marcar-asistencia/', views.marcar_asistencia_view, name='marcar_asistencia'),

    # Turnos CRUD
    path('turnos/', views.turnos_lista_view, name='turnos_lista'),
    path('turnos/crear/', views.turno_crear_view, name='turno_crear'),
    path('turnos/<int:turno_id>/editar/', views.turno_editar_view, name='turno_editar'),
    path('turnos/<int:turno_id>/eliminar/', views.turno_eliminar_view, name='turno_eliminar'),

    # Rol Mensual
    path('rol-mensual/', views.rol_mensual_view, name='rol_mensual'),
    path('api/guardar-asignacion/', views.guardar_asignacion_turno, name='guardar_asignacion'),
    path('api/guardar-rol-mensual/', views.guardar_rol_mensual, name='guardar_rol_mensual'),
    path('api/copiar-rol-empleado/', views.copiar_rol_empleado, name='copiar_rol_empleado'),

    # Exportar Excel
    path('registros/exportar-excel/', views.exportar_registros_excel, name='exportar_registros_excel'),
    
    # Página principal - Reconocimiento Facial
    path('', facial_recognition_page, name='home'),
    path('facial/', facial_recognition_page, name='facial_recognition'),
    
    # API de autenticación
    path('api/auth/', include('authentication.urls')),
    
    # APIs principales
    path('api/empleados/', include('empleados.urls')),
    path('api/horarios/', include('horarios.urls')),
    path('api/registros/', include('registros.urls')),
]

# Servir archivos media en desarrollo
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
