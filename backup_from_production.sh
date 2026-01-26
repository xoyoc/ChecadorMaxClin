#!/bin/bash

# Script para hacer respaldo desde App Platform de DigitalOcean
# Usa doctl apps console para ejecutar dumpdata en producción

APP_ID="3814b156-88a1-4da2-b6b4-cd772509f38f"
COMPONENT="checador"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
BACKUP_FILE="backup_produccion_${TIMESTAMP}.json"

echo "🔄 Conectando a la app en producción..."
echo "📦 Ejecutando dumpdata..."

# Crear archivo temporal para el comando
cat > /tmp/backup_cmd.sh << 'EOF'
python manage.py dumpdata \
  --indent 2 \
  --natural-foreign \
  --natural-primary \
  --exclude contenttypes \
  --exclude auth.permission \
  --exclude admin.logentry \
  --exclude sessions.session \
  --exclude token_blacklist.outstandingtoken \
  --exclude token_blacklist.blacklistedtoken
EOF

chmod +x /tmp/backup_cmd.sh

echo ""
echo "⚠️  INSTRUCCIONES:"
echo "1. Se abrirá una consola interactiva"
echo "2. Ejecuta: bash -c \"\$(cat /tmp/backup_cmd.sh)\""
echo "3. Copia TODO el JSON que aparezca"
echo "4. Pega el JSON en el archivo: ${BACKUP_FILE}"
echo "5. Sal de la consola con: exit"
echo ""
echo "Presiona ENTER para continuar..."
read

doctl apps console ${APP_ID} ${COMPONENT}
