# ChecadorMaxClin — Contexto del Proyecto

## Descripción General

Sistema de Control de Asistencias con reconocimiento facial para la empresa SQ Transformaciones. Construido con Django 6.0 y Django REST Framework, usando `face_recognition` + OpenCV para autenticación biométrica.

**Stack principal:**
- Backend: Django 6.0, DRF 3.16, JWT (SimpleJWT)
- Base de datos: PostgreSQL (producción), SQLite (desarrollo)
- Reconocimiento facial: `face_recognition` (dlib), OpenCV, NumPy
- Almacenamiento de archivos: Local (dev) / DigitalOcean Spaces S3-compatible (prod)
- Servidor estático: WhiteNoise
- Email: SendGrid vía SMTP (puerto 2525)
- Tareas programadas: `django-apscheduler` (scheduler dentro del proceso web, `registros/scheduler.py`)
- Exportación: openpyxl (Excel), reportlab (PDF)

---

## Estructura de Apps Django

```
checador/          → Configuración del proyecto (settings, urls, views web, storage_backends)
authentication/    → Auth JWT: registro, login, logout, cambio de contraseña
empleados/         → CRUD de empleados + registro facial
horarios/          → Turnos, Horarios por día y Rol Mensual (AsignacionTurno)
registros/         → Registros de asistencia + servicio de reconocimiento facial
```

---

## Modelos Clave

### `Empleado` (empleados/models.py)
| Campo | Tipo | Notas |
|---|---|---|
| `user` | OneToOne → User | Vincula al usuario Django |
| `codigo_empleado` | CharField (unique) | Identificador único |
| `foto_rostro` | ImageField | Almacenado en `rostros/` |
| `embedding_rostro` | BinaryField | Numpy array serializado con `pickle` |
| `sucursal` | CharField | Ubicación/sede |
| `departamento` | CharField | Área de trabajo |
| `puesto` | CharField | Cargo |
| `horas_semana` | IntegerField | Default 40 |
| `activo` | BooleanField | Soft delete |

Métodos importantes:
- `set_face_encoding(array)` / `get_face_encoding()` → serializa/deserializa el embedding
- `nombre_completo` (property) → `first_name + last_name`
- `tiene_rostro_registrado` (property) → bool

### `Turno` (horarios/models.py)
Define plantillas de turno reutilizables: nombre, hora_entrada, hora_salida, tolerancia_minutos, tiempo_break.

### `Horario` (horarios/models.py)
Asigna un horario por día de semana (1=Lunes … 7=Domingo) a un empleado. Puede referenciar un `Turno`. `unique_together = ['empleado', 'dia_semana']`.

### `AsignacionTurno` (horarios/models.py)
Asigna un turno específico a un empleado en una **fecha concreta** (rol mensual). Tiene flag `es_descanso`. `unique_together = ['empleado', 'fecha']`. Tiene prioridad sobre `Horario` al calcular retardos/horas.

### `RegistroAsistencia` (registros/models.py)
| Campo | Tipo | Notas |
|---|---|---|
| `empleado` | FK → Empleado | |
| `fecha` | DateField | Default: hoy en México |
| `hora_entrada` | TimeField | nullable |
| `hora_salida` | TimeField | nullable |
| `horas_trabajadas` | FloatField | Calculado en `save()` |
| `reconocimiento_facial` | BooleanField | Si usó biometría |
| `foto_registro` | ImageField | En `asistencias/` |
| `confianza_reconocimiento` | FloatField | % de confianza |
| `latitud` / `longitud` | DecimalField | GPS opcional |
| `retardo` | BooleanField | Calculado en `save()` |
| `justificado` | BooleanField | Manual |
| `notas` | TextField | |

`unique_together = ['empleado', 'fecha']` → un registro por empleado por día.

Lógica en `save()`:
1. Si hay hora_entrada y hora_salida → calcula `horas_trabajadas` restando el `tiempo_break` del turno.
2. Si hay hora_entrada → verifica retardo comparando con el turno (primero busca `AsignacionTurno`, luego `Horario`).

### `ReporteDestinatario` (registros/models.py)
Configura destinatarios de correo para reportes automáticos (semanal / mensual / ambos).

---

## Servicio de Reconocimiento Facial

**Archivo:** `registros/services/facial_recognition.py`

```
FacialRecognitionService
  FACE_TOLERANCE = 0.6       # umbral de distancia facial
  MIN_FACE_SIZE = (50, 50)   # píxeles mínimos
  MAX_FACES_ALLOWED = 1      # solo 1 rostro por imagen

  load_image_from_file()     → numpy array RGB
  validate_image_quality()   → verifica brillo (30-225), blur (Laplacian var > 100)
  detect_faces()             → face_recognition.face_locations()
  extract_face_encoding()    → encoding 128-dim o None
  compare_faces()            → (match bool, confianza %)
  recognize_employee()       → busca en todos los Empleados activos, retorna mejor match
  register_employee_face()   → guarda embedding en Empleado.embedding_rostro
```

Flujo de reconocimiento:
1. Cargar imagen → validar calidad → detectar rostro → extraer encoding
2. Comparar contra todos los `Empleado` activos con embedding
3. Retornar el que tenga mayor confianza y que pase el umbral 0.6

---

## API REST

Base: `/api/`

| Endpoint | Método | Auth | Descripción |
|---|---|---|---|
| `/api/auth/register/` | POST | AllowAny | Registro de usuario + JWT |
| `/api/auth/login/` | POST | AllowAny | Login JWT (SimpleJWT) |
| `/api/auth/logout/` | POST | JWT | Blacklist refresh token |
| `/api/auth/profile/` | GET/PUT | JWT | Perfil de usuario |
| `/api/auth/change-password/` | PUT | JWT | Cambiar contraseña |
| `/api/empleados/` | CRUD | JWT | Gestión de empleados |
| `/api/empleados/{id}/registrar-rostro/` | POST | JWT | Registrar/actualizar rostro |
| `/api/horarios/` | CRUD | JWT | Gestión de horarios |
| `/api/horarios/bulk-create/` | POST | JWT | Crear múltiples horarios |
| `/api/registros/` | CRUD | JWT | Registros de asistencia |
| `/api/registros/marcar_entrada/` | POST | AllowAny | Check-in facial |
| `/api/registros/marcar_salida/` | POST | AllowAny | Check-out facial |

Configuración DRF:
- Autenticación: JWT Bearer
- Permisos default: IsAuthenticated
- Paginación: 20 items por página

---

## Vistas Web (Templates)

| URL | View | Template | Auth |
|---|---|---|---|
| `/` | `facial_recognition_page` | `facial_recognition.html` | No |
| `/facial/` | `facial_recognition_page` | `facial_recognition.html` | No |
| `/login/` | `login_view` | `auth/login.html` | No |
| `/register/` | `register_view` | `auth/register.html` | No |
| `/logout/` | `logout_view` | — | Login |
| `/dashboard/` | `dashboard_view` | `dashboard.html` | Login |
| `/empleados/` | `empleados_lista_view` | `empleados/lista.html` | Staff |
| `/empleados/crear/` | `crear_empleado_view` | `empleados/crear.html` | Staff |
| `/registros/` | `registros_lista_view` | `registros/lista.html` | Staff |
| `/registros/exportar-excel/` | `exportar_registros_excel` | — | Staff |
| `/turnos/` | `turnos_lista_view` | `turnos/lista.html` | Staff |
| `/turnos/crear/` | `turno_crear_view` | `turnos/crear.html` | Staff |
| `/turnos/<id>/editar/` | `turno_editar_view` | `turnos/editar.html` | Staff |
| `/turnos/<id>/eliminar/` | `turno_eliminar_view` | — | Staff |
| `/rol-mensual/` | `rol_mensual_view` | `rol_mensual.html` | Staff |

**Endpoints AJAX (Rol Mensual):**
- `POST /api/guardar-asignacion/` → guarda una celda del rol
- `POST /api/guardar-rol-mensual/` → bulk save de todo el mes
- `POST /api/copiar-rol-empleado/` → copia asignaciones de un empleado a otro

---

## Lógica de Negocio: Faltas

Una **falta** ocurre cuando:
- Existe `AsignacionTurno` con turno asignado (`es_descanso=False`, `turno__isnull=False`)
- No existe `RegistroAsistencia` con `hora_entrada` para esa fecha

Calculada en `checador/views.py:calcular_faltas()` y replicada en el management command de reportes.

---

## Reportes Automáticos por Email

**Management command:** `registros/management/commands/enviar_reporte_semanal.py`

Jobs definidos en `registros/scheduler.py` (django-apscheduler, zona America/Mexico_City):
```python
verificar_ausencias      CronTrigger(minute='*/5')                         # Alertas de ausencia por turno
reporte_semanal          CronTrigger(day_of_week='fri', hour=11, minute=30) # Viernes 11:30
reporte_mensual          CronTrigger(day=28, hour=11, minute=30)           # Día 28 11:30
limpieza_job_executions  CronTrigger(hour=0, minute=0)                     # Purga historial > 7 días
```
Se arranca desde `RegistrosConfig.ready()` solo si `SCHEDULER_AUTOSTART=True` y el proceso es gunicorn o `runserver`.
Con varios workers de gunicorn, un candado `fcntl.flock` en `/tmp/checador-scheduler.lock` hace que solo uno lo corra.
`instance_count` en app.yaml debe seguir en 1.

El reporte incluye:
- Estadísticas: total empleados, registros, retardos, faltas, horas, tasa de asistencia
- Top 10 empleados con más retardos
- Empleados con asistencia perfecta
- Adjunto Excel (concentrado + detalle de registros)
- Email vía smtplib directo (no Django backend) con reintentos exponenciales

Templates de email: `templates/emails/reporte_semanal.html`, `reporte_mensual.html`

---

## Configuración de Base de Datos

Prioridad de configuración:
1. `DATABASE_URL` (env var, producción): usa `dj-database-url`, soporta PostgreSQL y MySQL con SSL
2. `DB_ENGINE` + `DB_NAME` (env vars desde `.env`): PostgreSQL directo
3. Fallback: SQLite (`db.sqlite3`)

---

## Almacenamiento de Archivos

| Entorno | Estático | Media |
|---|---|---|
| Desarrollo | WhiteNoise local | `media/checador/` |
| Producción (`USE_SPACES=True`) | DigitalOcean Spaces | DigitalOcean Spaces |

Media subdirectorios:
- `rostros/` → fotos de registro de empleados
- `asistencias/` → fotos de check-in/check-out

---

## Variables de Entorno Clave

```
SECRET_KEY
DEBUG
ALLOWED_HOSTS

# Base de datos (producción)
DATABASE_URL
# O alternativamente:
DB_ENGINE, DB_NAME, DB_USER, DB_PASSWORD, DB_HOST, DB_PORT

# JWT
JWT_ACCESS_TOKEN_LIFETIME    (minutos, default 60)
JWT_REFRESH_TOKEN_LIFETIME   (minutos, default 1440)

# Email (SendGrid)
EMAIL_HOST_PASSWORD

# DigitalOcean Spaces
USE_SPACES=True
DO_SPACES_ACCESS_KEY
DO_SPACES_SECRET_KEY
DO_SPACES_BUCKET_NAME
DO_SPACES_ENDPOINT_URL
DO_SPACES_REGION
DO_SPACES_CDN_ENDPOINT       (opcional)

# App
DIGITALOCEAN_APP_DOMAIN
```

---

## Despliegue

- **Producción:** DigitalOcean App Platform
- **URL:** `https://checador-sq-app-7ssnh.ondigitalocean.app`
- **WSGI:** Gunicorn
- **Servidor de archivos estáticos:** WhiteNoise (o Spaces en prod)
- **Config files:** `app.yaml` (DO App Platform), `Procfile`, `Dockerfile`, `runtime.txt`
- **Build:** `build.sh`

---

## Comandos de Desarrollo

```bash
source .venvChecadorLoginco/bin/activate

python manage.py runserver
python manage.py makemigrations && python manage.py migrate
python manage.py createsuperuser
python manage.py collectstatic

# Tests por app
python manage.py test authentication
python manage.py test empleados
python manage.py test horarios
python manage.py test registros

# Tareas programadas (se ejecutan solas con SCHEDULER_AUTOSTART=True; manualmente:)
python manage.py verificar_ausencias
python manage.py enviar_reporte_semanal --tipo semanal
python manage.py enviar_reporte_semanal --tipo mensual
```

---

## Zona Horaria y Localización

- Zona horaria: `America/Mexico_City`
- Idioma: `es-mx`
- Toda la lógica de "hoy" y hora de registro usa `ZoneInfo('America/Mexico_City')` explícitamente para evitar problemas con `USE_TZ=True`
