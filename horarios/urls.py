from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import TurnoViewSet, HorarioViewSet

app_name = 'horarios'

router = DefaultRouter()
router.register(r'turnos', TurnoViewSet, basename='turno')
router.register(r'', HorarioViewSet, basename='horario')

urlpatterns = [
    path('', include(router.urls)),
]
