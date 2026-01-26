# Script de Importación de Empleados

## Descripción
Este script (`import_empleados.py`) permite importar empleados desde el archivo Excel `Psq.xlsx` al sistema de checador.

## Cambios Realizados

### 1. Nuevo Campo en el Modelo Empleado
Se agregó el campo `sucursal` al modelo `Empleado`:
```python
sucursal = models.CharField(
    max_length=100,
    verbose_name='Sucursal',
    blank=True,
    null=True
)
```

### 2. Script de Importación
El script `import_empleados.py` realiza las siguientes acciones:
- Lee el archivo Excel `Psq.xlsx`
- Crea usuarios y empleados automáticamente
- Genera usernames únicos (formato: `nombre.apellido`)
- Asigna códigos de empleado secuenciales
- Configura horarios de trabajo (Lunes a Viernes)
- Asigna la sucursal a cada empleado

## Uso

### Requisitos Previos
```bash
# Activar el entorno virtual
source .venvChecadorLoginco/bin/activate

# Instalar dependencias (si no están instaladas)
pip install pandas openpyxl
```

### Ejecutar el Script
```bash
# Desde el directorio raíz del proyecto
python import_empleados.py
```

### Formato del Excel
El archivo Excel debe contener las siguientes columnas:
- **Sucursal**: Nombre de la sucursal
- **Nombre del trabajador**: Nombre completo del empleado
- **Puesto**: Cargo o puesto del empleado
- **Hora de entrada**: Formato `10AM` o `6:00PM`
- **Hora de salida**: Formato `10AM` o `7:00PM`
- **BRAKE**: No se utiliza actualmente

## Credenciales
- **Username**: Se genera automáticamente (ej: `neftali.paz`, `victor.medina`)
- **Password por defecto**: `Checador2024!`
- **Email**: `{username}@checador.local`

## Características del Script

### Generación de Username
- Toma el primer nombre y apellido
- Convierte a minúsculas
- Remueve acentos
- Agrega número si ya existe (ej: `juan.perez1`, `juan.perez2`)

### Generación de Código de Empleado
- Secuencial numérico
- Comienza desde 1001 si no hay empleados
- Continúa con el último código + 1

### Horarios
- Se crean automáticamente para Lunes a Viernes
- Basados en las horas del Excel
- Tolerancia de 10 minutos para llegadas tarde

### Actualización vs Creación
- Si el usuario ya existe: actualiza datos
- Si el empleado ya existe: actualiza sucursal, puesto y horarios
- No duplica registros

## Verificación

### Verificar Importación en Django Shell
```bash
python manage.py shell
```

```python
from empleados.models import Empleado
from horarios.models import Horario

# Ver todos los empleados
for emp in Empleado.objects.all():
    print(f"{emp.codigo_empleado} - {emp.nombre_completo} - {emp.sucursal}")

# Ver horarios de un empleado
emp = Empleado.objects.first()
for h in emp.horarios.all():
    print(f"Día {h.dia_semana}: {h.hora_entrada} - {h.hora_salida}")
```

### Verificar en Admin Panel
1. Ir a `http://localhost:8000/admin`
2. Iniciar sesión como superusuario
3. Navegar a "Empleados" para ver los registros importados

## Solución de Problemas

### Error: ModuleNotFoundError: No module named 'pandas'
```bash
pip install pandas openpyxl
```

### Error: No such file or directory: 'Psq.xlsx'
Asegúrate de estar en el directorio raíz del proyecto donde está el archivo Excel.

### Usernames duplicados
El script maneja automáticamente usernames duplicados agregando números secuenciales.

### Actualizar Datos
Para actualizar datos de empleados existentes, simplemente ejecuta el script nuevamente. No creará duplicados.

## Notas Importantes

1. **Migraciones**: Ya se aplicaron las migraciones del campo `sucursal`
2. **Production**: Después de hacer push, DigitalOcean desplegará automáticamente los cambios
3. **CSRF**: Se agregó el nuevo dominio `https://checador-sq-app-7ssnh.ondigitalocean.app` a los orígenes confiables
4. **Passwords**: Recuerda cambiar el password por defecto en producción

## Migración a Producción

Una vez que DigitalOcean termine de desplegar:
1. Ejecutar las migraciones en producción (usualmente automático)
2. Subir el archivo `Psq.xlsx` al servidor
3. Ejecutar el script en el contenedor de DigitalOcean
4. Los empleados podrán iniciar sesión con el password por defecto

## Comandos Útiles

```bash
# Ver migraciones pendientes
python manage.py showmigrations

# Aplicar migraciones
python manage.py migrate

# Crear superusuario (si es necesario)
python manage.py createsuperuser

# Ejecutar servidor de desarrollo
python manage.py runserver
```
