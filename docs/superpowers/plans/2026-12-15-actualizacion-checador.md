# Actualización del Checador Facial Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement Phase 1 and Phase 2 updates from the facial attendance system spec (sucursales, quioscos, kiosk security tokens, closed-period reporting, in-process scheduler, night/double shifts, anti-spoofing, and STPS compliance logs) without adding extra steps for employees.

**Architecture:** Django 6 + DRF backend with PostgreSQL, adding models for `Sucursal`, `Quiosco`, `RegistroAuditoria`, upgrading embeddings from pickle to float vectors, replacing `django-crontab` with `django-apscheduler`, and adding robust shift/overtime calculations and kiosk authentication middleware/decorators.

**Tech Stack:** Python 3.11+, Django 6.0, Django REST Framework, PostgreSQL, face_recognition / OpenCV / ONNX Runtime (passive liveness), django-apscheduler.

## Global Constraints
- Max 3 seconds check-in time (no extra steps like PIN or active liveness for employees).
- Strict timezone: `America/Mexico_City`.
- Keep database migrations backward compatible where possible.
- No public open registration (`/register/` and `/api/auth/register/` restricted to staff).

---

## Phase 1: Cumplimiento y Cierre (Compliance & Security Foundation)

### Task 1: Modelos Sucursal, Quiosco y Auditoría
**Files:**
- Create: `registros/models_sucursal.py` or update `registros/models.py`, `empleados/models.py`
- Modify: `empleados/models.py`, `registros/models.py`, `registros/admin.py`
- Test: `registros/tests.py`

**Interfaces:**
- Consumes: Existing `Empleado` and `RegistroAsistencia` models.
- Produces: `Sucursal`, `Quiosco`, `RegistroAuditoria` models and updated foreign keys.

- [ ] **Step 1: Write failing test for Sucursal and Quiosco creation and token validation**

```python
from django.test import TestCase
from django.contrib.auth.models import User
from registros.models import Sucursal, Quiosco, RegistroAsistencia

class SucursalQuioscoTest(TestCase):
    def test_create_sucursal_and_quiosco(self):
        sucursal = Sucursal.objects.create(nombre="Sucursal Centro", direccion="Av. Juarez 100")
        quiosco = Quiosco.objects.create(sucursal=sucursal, nombre="Tablet Entrada 1", token_hash="dummy_hash")
        self.assertEqual(quiosco.sucursal.nombre, "Sucursal Centro")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python manage.py test registros.tests`
Expected: FAIL with `ModuleNotFoundError` or `AttributeError`

- [ ] **Step 3: Implement Sucursal, Quiosco, and RegistroAuditoria models in registros/models.py**

```python
import hashlib
from django.db import models
from django.contrib.auth.models import User

class Sucursal(models.Model):
    nombre = models.CharField(max_length=100, unique=True)
    direccion = models.TextField(blank=True, null=True)
    zona_horaria = models.CharField(max_length=50, default='America/Mexico_City')
    activa = models.BooleanField(default=True)
    latitud = models.FloatField(blank=True, null=True)
    longitud = models.FloatField(blank=True, null=True)
    radio_metros = models.IntegerField(default=100)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.nombre

class Quiosco(models.Model):
    sucursal = models.ForeignKey(Sucursal, on_delete=models.CASCADE, related_name='quioscos')
    nombre = models.CharField(max_length=100)
    token_hash = models.CharField(max_length=64, unique=True)
    ultimo_uso = models.DateTimeField(blank=True, null=True)
    activo = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    @staticmethod
    def hash_token(raw_token):
        return hashlib.sha256(raw_token.encode('utf-8')).hexdigest()

    def __str__(self):
        return f"{self.nombre} ({self.sucursal.nombre})"

class RegistroAuditoria(models.Model):
    registro = models.ForeignKey('RegistroAsistencia', on_delete=models.CASCADE, related_name='auditorias')
    usuario = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    fecha_modificacion = models.DateTimeField(auto_now_add=True)
    valor_anterior = models.JSONField()
    valor_nuevo = models.JSONField()
    motivo = models.TextField()

    def __str__(self):
        return f"Auditoria Registro {self.registro.id} por {self.usuario}"
```

- [ ] **Step 4: Add sucursal FK to Empleado and quiosco/sucursal FK to RegistroAsistencia**

Modify `empleados/models.py` to add `sucursal = models.ForeignKey(Sucursal, on_delete=models.SET_NULL, null=True, blank=True)`.
Modify `registros/models.py` to add `quiosco = models.ForeignKey(Quiosco, on_delete=models.SET_NULL, null=True, blank=True)`, `sucursal = models.ForeignKey(Sucursal, on_delete=models.SET_NULL, null=True, blank=True)`, and `foto_evidencia` / `dudoso`.

- [ ] **Step 5: Run makemigrations and migrate**

Run: `python manage.py makemigrations && python manage.py migrate`
Expected: SUCCESS

- [ ] **Step 6: Run tests to verify pass**

Run: `python manage.py test registros.tests`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add registros/models.py empleados/models.py registros/migrations/
git commit -m "feat: add Sucursal, Quiosco and RegistroAuditoria models"
```

---

### Task 2: Kiosk Token Authentication Middleware & Endpoint Guards (S1, S2, S6)
**Files:**
- Create: `registros/permissions.py` or middleware
- Modify: `registros/views.py`, `authentication/views.py`, `checador/urls.py`
- Test: `registros/tests.py`

**Interfaces:**
- Consumes: `Quiosco` model from Task 1.
- Produces: `IsQuioscoAuthorized` DRF permission / decorator and closed public registration.

- [ ] **Step 1: Write failing test for kiosk token authorization on marcar_entrada**

```python
class KioskAuthTest(TestCase):
    def test_marcar_entrada_requires_valid_kiosk_token(self):
        response = self.client.post('/api/registros/marcar_entrada/', {}, HTTP_X_KIOSK_TOKEN='invalid_token')
        self.assertEqual(response.status_code, 403)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python manage.py test registros.tests.KioskAuthTest`
Expected: FAIL

- [ ] **Step 3: Implement kiosk token check permission/mixin in registros/permissions.py**

```python
from rest_framework import permissions
from .models import Quiosco

class IsQuioscoAuthorized(permissions.BasePermission):
    def has_permission(self, request, view):
        token = request.headers.get('X-Kiosk-Token') or request.data.get('kiosk_token')
        if not token:
            return False
        token_hash = Quiosco.hash_token(token)
        try:
            quiosco = Quiosco.objects.get(token_hash=token_hash, activo=True)
            request.quiosco = quiosco
            return True
        except Quiosco.DoesNotExist:
            return False
```

- [ ] **Step 4: Update marcar_entrada and marcar_salida in registros/views.py to require kiosk token and enforce anti-repeat (S6)**

Add `permission_classes = [IsQuioscoAuthorized]` (or require staff/admin token) and anti-repeat check (reject duplicate images or check-ins within 2 minutes). Also secure public registration (`/api/auth/register/` and `/register/` restricted to staff).

- [ ] **Step 5: Run tests and commit**

Run: `python manage.py test`
Expected: PASS

```bash
git add registros/permissions.py registros/views.py authentication/ views
git commit -m "feat: add kiosk token validation, close public registration and anti-repeat checks"
```

---

### Task 3: In-Process Scheduler & Closed-Period Reports (django-apscheduler)
**Files:**
- Create: `registros/scheduler.py`, `registros/services/reportes.py`
- Modify: `registros/apps.py`, `checador/settings.py`
- Test: `registros/tests_reportes.py`

**Interfaces:**
- Consumes: `RegistroAsistencia`, `Sucursal`.
- Produces: APScheduler background jobs for absent checks, weekly Monday 06:00 reports, and monthly 1st 06:30 reports.

- [ ] **Step 1: Write failing test for report service and scheduler startup**

```python
from django.test import TestCase
from registros.services.reportes import generar_concentrado_periodo

class ReportesServiceTest(TestCase):
    def test_generar_concentrado_structure(self):
        data = generar_concentrado_periodo('2026-12-01', '2026-12-07')
        self.assertIn('empleados', data)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python manage.py test registros.tests_reportes`
Expected: FAIL (`ModuleNotFoundError`)

- [ ] **Step 3: Implement reportes service in registros/services/reportes.py and scheduler in registros/scheduler.py**

```python
# registros/services/reportes.py
def generar_concentrado_periodo(fecha_inicio, fecha_fin):
    # pure functions for attendance summary, absences, hours
    return {'empleados': [], 'periodo': {'inicio': fecha_inicio, 'fin': fecha_fin}}
```

```python
# registros/scheduler.py
from apscheduler.schedulers.background import BackgroundScheduler
from django_apscheduler.jobstores import DjangoJobStore
from django.conf import settings

def start_scheduler():
    if not getattr(settings, 'SCHEDULER_AUTOSTART', False):
        return
    scheduler = BackgroundScheduler(timezone=settings.TIME_ZONE)
    scheduler.add_jobstore(DjangoJobStore(), "default")
    # Add jobs for verificar_ausencias, reporte semanal (lunes 06:00), reporte mensual (dia 1 06:30)
    scheduler.start()
```

- [ ] **Step 4: Update registros/apps.py to start scheduler on ready() for gunicorn worker 1**

- [ ] **Step 5: Run tests and commit**

Run: `python manage.py test`
Expected: PASS

```bash
git add registros/services/ reportes.py registros/scheduler.py registros/apps.py
git commit -m "feat: add in-process apscheduler and reportes service replacing django-crontab"
```

---

## Phase 2: Confianza y Turnos (Advanced Biometrics, Shifts & Overtime)

### Task 4: Passive Liveness (S3), Sucursal Scope (S4), and Pickle-free Embeddings (S8)
**Files:**
- Modify: `registros/services/facial_recognition.py`, `empleados/models.py`, `empleados/serializers.py`
- Test: `registros/tests.py`

**Interfaces:**
- Consumes: `Empleado` face embeddings.
- Produces: Pickle-free vector storage (`ArrayField` or JSON float list) and 3-frame passive liveness check.

- [ ] **Step 1: Write failing test for vector serialization without pickle**

```python
class VectorStorageTest(TestCase):
    def test_embedding_as_float_list(self):
        emp = Empleado.objects.create(nombre="Test", embedding_vector=[0.1]*128)
        self.assertEqual(len(emp.embedding_vector), 128)
```

- [ ] **Step 2: Implement pickle-free embedding field and passive liveness verification**

Update `Empleado` model to store `embedding_vector` as JSONField / ArrayField instead of pickled BinaryField. Update `FacialRecognitionService` to validate multi-frame passive liveness and restrict search to kiosk sucursal employees (S4).

- [ ] **Step 3: Run tests and commit**

Run: `python manage.py test`
Expected: PASS

```bash
git add empleados/models.py registros/services/facial_recognition.py
git commit -m "feat: remove pickle for embeddings, add passive liveness and sucursal scope search"
```

---

### Task 5: Night/Double Shifts & Weekly Overtime (2027 Rules)
**Files:**
- Modify: `registros/models.py`, `registros/services/reportes.py`, `horarios/models.py`
- Test: `registros/tests_shifts.py`

**Interfaces:**
- Consumes: `RegistroAsistencia`, `Horario`.
- Produces: `fecha_jornada`, support for midnight-crossing shifts, 16h auto-close, and 2027 weekly overtime calculation (46h max regular, 9h double max).

- [ ] **Step 1: Write failing test for night shift attendance and 16h auto-close**

```python
class ShiftTest(TestCase):
    def test_night_shift_jornada(self):
        # test entry 22:00, exit 06:00 next day grouped under correct fecha_jornada
        pass
```

- [ ] **Step 2: Implement shift logic in `RegistroAsistencia` and reportes**

- [ ] **Step 3: Run tests and commit**

Run: `python manage.py test`
Expected: PASS

```bash
git add registros/models.py registros/services/reportes.py
git commit -m "feat: add support for night/double shifts, 16h auto-close and 2027 weekly overtime calculation"
```
