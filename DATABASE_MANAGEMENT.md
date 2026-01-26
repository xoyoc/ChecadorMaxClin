# Gestión de Base de Datos

## Estado Actual

### Configuración Activa
- ✅ **PostgreSQL** en DigitalOcean
- 🌐 Host: `db-postgresql-sfo3-46973-do-user-32229516-0.k.db.ondigitalocean.com`
- 📦 Base de datos: `defaultdb`
- 🔒 SSL habilitado

### Estado de Datos
- ⚠️ Base de datos **VACÍA** (0 tablas)
- ✅ **Seguro** para aplicar migraciones

## Comandos Disponibles

### 1. Verificar Configuración y Conexión
```bash
python manage.py checkdb
```

**Muestra:**
- Tipo de base de datos (PostgreSQL/SQLite/MySQL)
- Credenciales y host
- Versión del motor
- Número de tablas
- Apps y modelos instalados

**Ejemplo de salida:**
```
================================================================================
  CONFIGURACIÓN DE BASE DE DATOS
================================================================================

🐘  Tipo de Base de Datos: PostgreSQL
🗄️   Base de datos: defaultdb
👤  Usuario: doadmin
🌐  Host: db-postgresql-sfo3-46973-do-user-32229516-0.k.db.ondigitalocean.com
🔌  Puerto: 25060
🔒  Opciones: {'sslmode': 'require'}

✅ Conexión exitosa a PostgreSQL
📌  Versión: PostgreSQL 18.1
📊  Tablas en schema 'public': 0
```

### 2. Verificar Datos Existentes
```bash
python manage.py check_data
```

**Muestra:**
- Total de tablas
- Conteo de registros por tabla
- Advertencias si hay datos
- Recomendaciones de respaldo

**Uso:**
- Ejecutar ANTES de aplicar migraciones
- Ejecutar ANTES de hacer cambios destructivos
- Para verificar si hay datos que respaldar

### 3. Hacer Respaldo (Script Bash)
```bash
./backup_db.sh
```

**Características:**
- Verifica si hay datos antes de respaldar
- Crea archivo SQL con timestamp
- Guarda en directorio `backups/`
- Muestra instrucciones de restauración

**Ejemplo de nombre de archivo:**
```
backups/backup_20260126_162959.sql
```

## Mensajes en Consola al Iniciar Django

Cada vez que inicies Django, verás uno de estos mensajes:

### PostgreSQL (desde .env)
```
✅ Conectando a PostgreSQL: defaultdb@db-postgresql-sfo3-46973-do-user-32229516-0.k.db.ondigitalocean.com
```

### SQLite (si no hay config en .env)
```
⚠️  Usando SQLite: /home/xoyoc/Developer/ChecadorSQLzc/db.sqlite3
```

## Flujo de Trabajo Recomendado

### Antes de Migraciones
```bash
# 1. Verificar conexión
python manage.py checkdb

# 2. Verificar si hay datos
python manage.py check_data

# 3. Si hay datos, hacer respaldo
./backup_db.sh
# O usando Django:
python manage.py dumpdata > backup_data.json

# 4. Aplicar migraciones
python manage.py migrate
```

### Restaurar desde Respaldo

#### Respaldo SQL (PostgreSQL)
```bash
# Cargar variables del .env
export $(grep -v '^#' .env | xargs)

# Restaurar
PGPASSWORD=$DB_PASSWORD psql -h $DB_HOST -p $DB_PORT -U $DB_USER -d $DB_NAME -f backups/backup_YYYYMMDD_HHMMSS.sql
```

#### Respaldo JSON (Django)
```bash
python manage.py loaddata backup_data.json
```

## Cambiar entre SQLite y PostgreSQL

### Usar PostgreSQL (Producción)
Asegúrate de que tu `.env` contenga:
```env
DB_ENGINE='django.db.backends.postgresql'
DB_NAME='defaultdb'
DB_USER='doadmin'
DB_PASSWORD='tu_password'
DB_HOST='tu-host.db.ondigitalocean.com'
DB_PORT=25060
```

### Usar SQLite (Desarrollo Local)
Comenta o elimina las variables de PostgreSQL del `.env`:
```env
# DB_ENGINE='django.db.backends.postgresql'
# DB_NAME='defaultdb'
...
```

El sistema automáticamente usará SQLite si no encuentra configuración de PostgreSQL.

## Migración de Datos entre Bases de Datos

### De SQLite a PostgreSQL
```bash
# 1. Conectado a SQLite, exportar datos
python manage.py dumpdata --natural-foreign --natural-primary \
  -e contenttypes -e auth.Permission -e sessions \
  > data_export.json

# 2. Cambiar .env para usar PostgreSQL

# 3. Aplicar migraciones en PostgreSQL
python manage.py migrate

# 4. Importar datos
python manage.py loaddata data_export.json
```

### De PostgreSQL a SQLite
```bash
# 1. Conectado a PostgreSQL, exportar datos
python manage.py dumpdata > data_export.json

# 2. Cambiar .env para usar SQLite (comentar variables DB_*)

# 3. Aplicar migraciones en SQLite
python manage.py migrate

# 4. Importar datos
python manage.py loaddata data_export.json
```

## Verificación Post-Migración

### Verificar Tablas Creadas
```bash
python manage.py checkdb
```

### Verificar Datos Importados
```bash
python manage.py check_data
```

### Verificar Modelos
```bash
python manage.py shell
```
```python
from empleados.models import Empleado
from horarios.models import Horario
from registros.models import RegistroAsistencia

# Contar registros
print(f"Empleados: {Empleado.objects.count()}")
print(f"Horarios: {Horario.objects.count()}")
print(f"Registros: {RegistroAsistencia.objects.count()}")
```

## Estado Actual del Proyecto

### Base de Datos PostgreSQL (DigitalOcean)
- ✅ **Conectada** y funcionando
- ⚠️ **Vacía** - Sin tablas ni datos
- 🔄 **Próximo paso**: Aplicar migraciones

### Próximos Pasos Sugeridos
1. ✅ Verificar conexión (ya hecho)
2. ✅ Confirmar que está vacía (ya hecho)
3. ⏭️ Aplicar migraciones: `python manage.py migrate`
4. ⏭️ Crear superusuario: `python manage.py createsuperuser`
5. ⏭️ Importar empleados: `python import_empleados.py`

## Troubleshooting

### Error: "connection refused"
- Verificar que el host y puerto sean correctos
- Verificar firewall/reglas de seguridad en DigitalOcean

### Error: "password authentication failed"
- Verificar password en .env
- Verificar que el usuario tiene permisos

### Error: "SSL required"
- Ya está configurado en settings.py con `sslmode: require`

### Ver logs de PostgreSQL en tiempo real
```bash
# Conectarse a la base de datos
PGPASSWORD=$DB_PASSWORD psql -h $DB_HOST -p $DB_PORT -U $DB_USER -d $DB_NAME

# Ver configuración actual
\conninfo

# Listar bases de datos
\l

# Listar tablas
\dt

# Salir
\q
```

## Notas Importantes

1. **Siempre verificar antes de migrar**: Usa `check_data` antes de cualquier migración
2. **Respaldos automáticos**: DigitalOcean hace respaldos diarios automáticos
3. **Desarrollo vs Producción**: 
   - Local: Puedes usar SQLite para desarrollo
   - Producción: Usa PostgreSQL (ya configurado)
4. **Seguridad**: No commitear el archivo `.env` con credenciales
