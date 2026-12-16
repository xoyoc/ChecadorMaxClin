# Spec: actualización del checador facial

Dec 15, 2026 · @Tony

## Resumen y alcance

El checador ya reconoce rostros y calcula retardos, pero hoy cualquiera puede checar desde cualquier lugar y sin prueba de que la cámara ve a una persona real. Este spec propone cerrar esos huecos sin sumar un solo paso para el empleado, ordenar sucursales y turnos, y traer las mejoras de ChecadorSQLzc.

**Regla de diseño:** el checado debe seguir siendo "me paro frente a la tablet y listo", en menos de 3 segundos. Toda medida que pida al empleado un paso extra (PIN, parpadear a pedido, escanear QR) queda descartada o como opcional por sucursal.

**Fuera de alcance de esta versión:** nómina, app móvil nativa y cambios de proveedor de nube.

**Base:** el documento de contexto del proyecto (context.md). Nada de esto se ha verificado contra el código todavía; los puntos que dependen de eso están marcados como *Supuesto*.

## Estado actual del sistema

Django 6 + DRF con JWT, reconocimiento facial con face\_recognition (dlib, umbral 0.6), PostgreSQL y archivos en DigitalOcean Spaces, desplegado en DigitalOcean App Platform para SQ Transformaciones.

| Área | Cómo funciona hoy | Riesgo |
| --- | --- | --- |
| Checado | `/api/registros/marcar_entrada/` y `marcar_salida/` son públicos (AllowAny); la página `/` también | Cualquiera con la URL puede mandar fotos y checar |
| Registro de usuarios | `/api/auth/register/` y `/register/` públicos | Cuentas creadas por terceros |
| Identificación | Compara 1 a N contra todos los empleados activos | Más lento y más falsos positivos al crecer la plantilla |
| Prueba de vida | Solo calidad de imagen (brillo y desenfoque) | Una foto impresa o en otro celular puede pasar |
| Sucursal | Texto libre en `Empleado`; GPS opcional sin validar | No se sabe dónde se checkó ni si el lugar es válido |
| Registro diario | Uno por empleado por día (`unique_together empleado, fecha`) | Turnos nocturnos y dobles no caben |
| Embeddings | Guardados con `pickle` | Deserializar pickle de la BD es un riesgo si alguien la altera |
| Reportes | `django-crontab` viernes 11:30 y día 28 | *Supuesto:* no corre en App Platform porque no hay crontab del sistema (confirmado que usa django-crontab) |

## Diferencias frente a otros sistemas de asistencia

Lo urgente no es una función de la competencia sino la ley: desde el 1 de enero de 2027 el patrón debe llevar un registro electrónico del inicio y fin de la jornada de cada trabajador y entregarlo a la STPS cuando lo pida, con multas de 250 a 5,000 UMA ([EY](https://www.ey.com/es_mx/technical/tax/boletines-fiscales/ey-law-flash-reduccion-jornada-laboral), [N+](https://www.nmas.com.mx/sociedad/checador-electronico-horas-extra-multas-cambios-ley-trabajo-enero-2027-mexico/)). La jornada máxima baja a 46 horas en 2027 y a 40 en 2030, con tope de 9 horas extra dobles por semana en 2027. El checador ya registra entrada y salida; le falta que ese registro sea confiable, inalterable y fácil de exportar para una inspección.

Comparado con sistemas comerciales comunes en México ([GeoVictoria](https://www.geovictoria.com/mx/), [Jibble](https://www.jibble.io/facial-recognition), relojes ZKTeco):

| Función | Sistemas comerciales | ChecadorMaxClin hoy | Propuesta |
| --- | --- | --- | --- |
| Registro para inspección STPS | Historial de entradas, salidas y retardos listo para inspección | Registros editables por staff, sin bitácora de cambios | Bitácora de cambios y reporte de jornada para STPS (Fase 1) |
| Horas extra | Calculadas por semana con topes y dobles/triples | No se calculan | Cálculo semanal con topes 2027 (Fase 2) |
| Sucursales | Catálogo, reportes por sucursal | Texto libre | Modelo `Sucursal` (Fase 1) |
| Ubicación | Checada geolocalizada desde móvil | GPS opcional sin validar | Quiosco ligado a sucursal; geocerca solo si se checa desde móvil (Fase 2) |
| Biometría | Rostro, huella o palma | Rostro | Se mantiene rostro |
| Antisuplantación | Alertas por rostro dudoso (Jibble); prueba de vida en equipos dedicados | Solo calidad de imagen | Prueba de vida pasiva y revisión de dudosos (Fase 1) |
| Turnos | Por turno, incluidos nocturnos | Un registro por día | Jornada que cruza medianoche y turnos dobles (Fase 2) |
| Incidencias | Permisos, vacaciones, justificantes | Solo flag `justificado` | Catálogo de incidencias (Fase 3) |
| Nómina | Exporta a CONTPAQi, Aspel NOI, SAP | Excel general | Layout de exportación a la nómina que usen (Fase 3) |
| Sin internet | Relojes guardan localmente y sincronizan | Requiere conexión | Cola local en el quiosco (Fase 3) |

**Ventajas que ya tiene y conviene conservar:** sin costo por empleado, rol mensual propio, cálculo de faltas contra el rol y datos en su propia infraestructura.

*Supuesto:* la nómina de SQ Transformaciones se calcula en otro sistema y solo necesita un archivo de exportación.

## Refuerzo de seguridad sin agregar tiempo al checado

Se adoptan las medidas que trabajan en segundo plano o con la misma foto que ya se toma; se descartan las que piden al empleado una acción extra. El objetivo es que el checado siga por debajo de 3 segundos desde que la persona se para frente a la tablet.

### Medidas que se adoptan

| # | Medida | Cómo funciona | Tiempo extra para el empleado |
| --- | --- | --- | --- |
| S1 | Clave por quiosco | El admin da de alta cada tablet y la liga a una sucursal; recibe un token largo que se guarda en el navegador. `marcar_entrada` y `marcar_salida` rechazan peticiones sin token válido. Se puede revocar si se pierde la tablet | Ninguno |
| S2 | Cerrar registro público | Se quitan `/register/` y `/api/auth/register/` del acceso público; solo staff crea usuarios | Ninguno |
| S3 | Prueba de vida pasiva | La cámara toma 3 cuadros en el mismo disparo (\~0.3 s) y el servidor revisa movimiento natural y un modelo antisuplantación ligero (tipo MiniFASNet en ONNX) contra fotos impresas o pantallas | *Supuesto:* 0.2 a 0.4 s de proceso, a medir |
| S4 | Búsqueda solo en la sucursal del quiosco | Compara contra los empleados de esa sucursal en lugar de toda la plantilla | Negativo: lo hace más rápido |
| S5 | Checadas dudosas a revisión | Si la confianza queda en zona gris o la prueba de vida duda, el registro se guarda pero se marca para revisión con su foto; el empleado no espera | Ninguno |
| S6 | Anti-repetición | Hora siempre del servidor, rechazo de imágenes idénticas ya usadas, límite de peticiones por quiosco y mensaje "ya checaste" si repite en menos de 2 minutos | Ninguno |
| S7 | Bitácora de cambios | Toda edición de un registro guarda quién, cuándo, valor anterior y motivo; necesario para STPS | Ninguno |
| S8 | Embeddings sin pickle | Guardar el vector como 128 flotantes (`np.frombuffer` o `ArrayField`) | Ninguno |

### Medidas que se descartan por agregar tiempo

| Medida | Por qué se descarta |
| --- | --- |
| PIN o número de empleado además del rostro | Suma 3 a 5 s y fila en horas pico |
| Prueba de vida activa (parpadear o girar la cabeza a pedido) | Suma 2 a 4 s y genera reintentos |
| QR dinámico que el empleado escanea con su celular | Obliga a sacar el celular y depender de su batería y datos |
| GPS obligatorio en el quiosco fijo | Obtener ubicación tarda y en interiores falla; la clave por quiosco (S1) ya ubica la checada |
| Doble biometría (rostro y huella) | Requiere lector y suma un paso |

### Para evaluar con datos

- **Bajar el umbral de 0.6 a \~0.5:** reduce falsos positivos pero puede causar reintentos. Medir con las checadas reales de dos semanas antes de decidir.
- **Geocerca para checar desde celular:** solo si alguna sucursal no tendrá tablet. Agrega el tiempo de obtener GPS, así que sería opción por sucursal.

## Huecos operativos: sucursales, reportes y turnos

### Catálogo de sucursales

Nuevo modelo `Sucursal` (nombre, dirección, zona horaria, activa, y opcionalmente latitud, longitud y radio en metros para checado móvil). `Empleado.sucursal` pasa de texto a llave foránea con una migración que crea una sucursal por cada valor distinto que hoy existe. Nuevo modelo `Quiosco` (sucursal, nombre, token con hash, último uso, activo) para la medida S1. `RegistroAsistencia` guarda el quiosco y la sucursal donde se checó, que puede ser distinta a la del empleado si cubre otra sede.

### Reportes automáticos

Confirmado en el código: `settings.py` usa `django-crontab` con tres trabajos (`verificar_ausencias` cada 5 minutos, reporte semanal viernes 11:30 y mensual día 28). Ese paquete escribe en el crontab del sistema, que no existe en el contenedor de App Platform, así que lo más probable es que ni las alertas ni los reportes estén saliendo. Se reemplaza por el scheduler en proceso que ya funciona en ChecadorSQLzc (ver la sección siguiente).

### Turnos nocturnos y dobles

El candado de un registro por empleado por día no deja checar a quien entra a las 22:00 y sale a las 06:00, ni a quien hace dos turnos el mismo día. Propuesta:

1. `RegistroAsistencia` guarda `entrada` y `salida` como fecha y hora completas, más `fecha_jornada` (el día del turno al que pertenece).
2. Se quita `unique_together (empleado, fecha)`; se permite más de una jornada por día siempre que no se traslapen.
3. Al marcar salida se cierra la jornada abierta más reciente del empleado aunque sea de ayer, con un límite de 16 horas para no cerrar jornadas olvidadas.
4. Jornadas sin salida pasadas 16 horas quedan como "salida faltante" para revisión.
5. Las horas extra se calculan por semana contra el tope legal vigente (46 horas de jornada y 9 horas extra dobles en 2027).

*Supuesto:* los datos históricos se migran tomando `fecha` + `hora_entrada` como inicio y, si `hora_salida` es menor que la entrada, la salida al día siguiente.

## Mejoras a traer de ChecadorSQLzc

ChecadorSQLzc parte del mismo código que este proyecto y tiene ya hechas tres mejoras que conviene traer: scheduler en proceso, reportes de periodo cerrado y un servicio único de reportes con concentrado por empleado. Revisé su código en `~/Developer/ChecadorSQLzc` y sus diseños en `docs/superpowers/specs/`.

| Mejora | Cómo funciona en ChecadorSQLzc | Qué cambia aquí | Fase |
| --- | --- | --- | --- |
| Scheduler en proceso | `django-apscheduler` con `DjangoJobStore`, arrancado en `RegistrosConfig.ready()` solo si `SCHEDULER_AUTOSTART=True` y el proceso es gunicorn (nunca en `migrate` o `test`). Historial de ejecuciones en el admin y limpieza a 7 días | Sustituye `django-crontab`. Hay que pasar gunicorn de `--workers 2` a `--workers 1` y dejar `instance_count: 1`, o los correos se duplican | 1 |
| Reportes de periodo cerrado | Semanal el lunes 06:00 con la semana lunes a domingo ya cerrada; mensual el día 1 a las 06:30 con el mes anterior completo | Hoy salen viernes 11:30 y día 28 con periodos incompletos | 1 |
| Servicio único de reportes | `registros/services/reportes.py` con funciones puras: periodos, faltas contra el rol, concentrado por empleado y Excel con hojas Concentrado y Detalle. La vista web y el comando lo usan | Quita la lógica duplicada entre `checador/views.py` y el comando; sirve de base al reporte para STPS | 1 |
| Reporte por rango de fechas | `enviar_reporte_semanal --tipo rango --fecha-inicio --fecha-fin` y descarga desde la web | Permite sacar cualquier periodo que pida una inspección | 1 |
| Concentrado en `/registros/` | Tabla por empleado con días trabajados, faltas, retardos, horas y promedio; por defecto muestra la semana pasada | Hoy la página solo muestra totales generales | 2 |
| Pruebas automáticas | `registros/tests_reportes.py` y pruebas del scheduler | Aquí los `tests.py` están vacíos | 1 |
| Cambio de cámara | Botón para alternar cámara frontal y trasera en el checado y en el alta de rostro | Útil si alguna tablet queda montada con la cámara trasera | 2 |
| Varias muestras por empleado | Recomendación de su análisis facial: registrar 3 a 5 fotos y promediar el vector | Mejora el reconocimiento sin agregar tiempo al checado, solo al alta del empleado | 2 |

**Lo que no se trae:** la alerta de entradas tardías de ChecadorSQLzc (cada 30 minutos). ChecadorMaxClin ya tiene la suya, `verificar_ausencias`, que revisa cada 5 minutos por turno y evita duplicados con el modelo `AlertaAusencia`. Solo se mueve al nuevo scheduler.

**Lo que ChecadorSQLzc tampoco resuelve:** tiene los mismos huecos de seguridad y turnos (checado público, sucursal en texto libre, un registro por día). Lo de las secciones anteriores aplicaría igual allá.

## Plan por fases, supuestos y preguntas abiertas

La Fase 1 debería estar en producción antes del 1 de enero de 2027, cuando empieza la obligación del registro electrónico de jornada.

| Fase | Contenido | Meta |
| --- | --- | --- |
| 1. Cumplimiento y cierre | S1 clave por quiosco, S2 cerrar registro, S6 anti-repetición, S7 bitácora, modelo `Sucursal` y `Quiosco`, scheduler, reportes de periodo cerrado, servicio de reportes y reporte por rango (de ChecadorSQLzc), reporte de jornada para STPS | Antes del 1 ene 2027 |
| 2. Confianza y turnos | S3 prueba de vida pasiva, S4 búsqueda por sucursal, S5 dudosos a revisión, S8 embeddings sin pickle, varias muestras por empleado, concentrado en /registros/, jornadas nocturnas y dobles, horas extra semanales | Enero 2027 |
| 3. Operación | Incidencias (permisos, vacaciones), exportación a nómina, cola sin internet en quiosco | Febrero 2027 |

### Supuestos

- El checado se hace en tablets fijas por sucursal con navegador, no en el celular de cada empleado.
- En el código de ChecadorMaxClin se confirmó: django-crontab, gunicorn con 2 workers, checado AllowAny y un registro por empleado por día. El resto sale del documento de contexto.
- Los lineamientos de la STPS para el registro electrónico aún no se revisaron; si piden un formato específico, el reporte de la Fase 1 se ajusta.

### Preguntas abiertas

- ¿Cuántas sucursales y empleados hay hoy, y alguna sucursal checa desde celular?
- ¿Los correos de reporte de viernes y día 28 sí están llegando?
- ¿Hay empleados con turno nocturno o doble turno?
- ¿Qué sistema de nómina usan?
- ¿Hay alguna mejora de ChecadorSQLzc que no esté en su código o en docs/superpowers y que quieras traer?

## Fuentes

- [EY Law Flash: reducción de la jornada laboral](https://www.ey.com/es_mx/technical/tax/boletines-fiscales/ey-law-flash-reduccion-jornada-laboral)
- [N+: checador electrónico, horas extra y multas desde enero 2027](https://www.nmas.com.mx/sociedad/checador-electronico-horas-extra-multas-cambios-ley-trabajo-enero-2027-mexico/)
- [GeoVictoria México](https://www.geovictoria.com/mx/)
- [Jibble: reconocimiento facial](https://www.jibble.io/facial-recognition)
