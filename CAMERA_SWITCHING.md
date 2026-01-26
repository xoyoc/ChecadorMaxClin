# Funcionalidad de Cambio de Cámara

## Descripción
Se ha agregado la funcionalidad para cambiar entre cámara frontal y trasera en todos los templates de captura facial.

## Cambios Realizados

### Templates Actualizados
1. **templates/register_face.html** - Registro de rostro desde admin
2. **templates/register_face_standalone.html** - Registro de rostro standalone (onboarding)
3. **templates/facial_recognition.html** - Marcado de asistencias

### Características

#### Botón de Cambio de Cámara
- Aparece automáticamente cuando la cámara está activa
- Permite alternar entre:
  - **Cámara Frontal** (`facingMode: 'user'`) - Por defecto
  - **Cámara Trasera** (`facingMode: 'environment'`) - Al hacer clic

#### Indicador Visual
El estatus de la cámara ahora muestra qué tipo de cámara está activa:
- "Cámara Frontal activa" 
- "Cámara Trasera activa"

#### Funcionalidad
```javascript
// Variable para rastrear cámara actual
let currentFacingMode = 'user'; // 'user' = frontal, 'environment' = trasera

// Función para iniciar cámara con modo específico
async function startCameraWithMode(facingMode) {
    // Detiene stream anterior si existe
    // Inicia nueva cámara con el facingMode especificado
    // Actualiza UI con el tipo de cámara activa
}

// Al hacer clic en "Cambiar Cámara"
currentFacingMode = currentFacingMode === 'user' ? 'environment' : 'user';
await startCameraWithMode(currentFacingMode);
```

## Casos de Uso

### Desktop/Laptop
- Generalmente solo tienen cámara frontal
- El botón seguirá funcionando pero puede mostrar la misma cámara

### Dispositivos Móviles
- **Smartphones/Tablets**: Cambia entre cámara selfie y cámara principal
- Útil para:
  - Tomar fotos con mejor calidad (cámara trasera)
  - Mejor iluminación
  - Mayor resolución

### Tablets en Punto de Registro
- Pueden usar cámara trasera para mejor captura
- Evita el efecto espejo confuso
- Mayor comodidad para el usuario

## Comportamiento

### Inicio de Sesión
- Por defecto: Cámara frontal (`user`)
- El usuario puede cambiar a trasera en cualquier momento

### Al Cambiar de Cámara
1. Detiene el stream actual
2. Solicita acceso a la nueva cámara
3. Actualiza el indicador visual
4. Resetea cualquier captura previa (en modo registro)
5. Mantiene los botones habilitados

### Al Detener la Cámara
- Oculta el botón "Cambiar Cámara"
- Resetea a cámara frontal para la próxima sesión

## Compatibilidad

### Navegadores Compatibles
- ✅ Chrome/Edge (Android/iOS/Desktop)
- ✅ Safari (iOS/macOS)
- ✅ Firefox (Android/Desktop)
- ✅ Opera

### API Utilizada
```javascript
navigator.mediaDevices.getUserMedia({
    video: {
        width: { ideal: 1280 },
        height: { ideal: 720 },
        facingMode: 'user' | 'environment'
    }
})
```

## Notas Técnicas

### facingMode Values
- `'user'`: Cámara que mira hacia el usuario (frontal/selfie)
- `'environment'`: Cámara que mira hacia el entorno (trasera/principal)

### Permissions
- Requiere permiso de cámara del navegador
- Solo pide permiso una vez por sesión
- El cambio entre cámaras no requiere nuevo permiso

### Video Mirroring
- La cámara frontal se muestra espejada (`transform: scaleX(-1)`)
- La imagen capturada se guarda correctamente sin espejo
- La cámara trasera NO se espeja (comportamiento esperado)

## Testing

### Para Probar en Desktop
```bash
# Iniciar servidor
python manage.py runserver

# Navegar a:
# - http://localhost:8000/empleados/X/registrar-rostro/
# - http://localhost:8000/
```

### Para Probar en Móvil
1. Asegurarse que el servidor sea accesible en la red local
2. Usar HTTPS o `localhost` (requerido para getUserMedia)
3. Abrir en navegador móvil
4. Probar cambio entre cámaras

### Expected Behavior
- ✅ Botón "Cambiar Cámara" aparece solo cuando cámara está activa
- ✅ Cambia entre frontal/trasera sin errores
- ✅ Indicador muestra tipo de cámara activa
- ✅ Funciona en dispositivos con múltiples cámaras

## Mejoras Futuras Posibles
- Selector dropdown con todas las cámaras disponibles
- Recordar preferencia de cámara del usuario
- Auto-detectar mejor cámara disponible
- Ajuste automático de espejo según cámara seleccionada
