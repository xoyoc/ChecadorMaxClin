#!/bin/bash
# Script para hacer respaldo de la base de datos PostgreSQL
# Uso: ./backup_db.sh

# Cargar variables del .env
export $(grep -v '^#' .env | xargs)

# Crear directorio de respaldos si no existe
mkdir -p backups

# Nombre del archivo de respaldo con timestamp
BACKUP_FILE="backups/backup_$(date +%Y%m%d_%H%M%S).sql"

echo "=================================================="
echo "  RESPALDO DE BASE DE DATOS"
echo "=================================================="
echo ""
echo "📦 Base de datos: $DB_NAME"
echo "🌐 Host: $DB_HOST"
echo "💾 Archivo: $BACKUP_FILE"
echo ""

# Verificar si hay tablas primero
echo "🔍 Verificando contenido de la base de datos..."
PGPASSWORD=$DB_PASSWORD psql -h $DB_HOST -p $DB_PORT -U $DB_USER -d $DB_NAME -c "\dt" | tee /tmp/tables_check.txt

if grep -q "Did not find any relations" /tmp/tables_check.txt; then
    echo ""
    echo "⚠️  La base de datos está VACÍA (no hay tablas)"
    echo "✅ No es necesario hacer respaldo"
    echo ""
else
    echo ""
    echo "📊 Contando registros por tabla..."
    
    # Contar registros en cada tabla
    PGPASSWORD=$DB_PASSWORD psql -h $DB_HOST -p $DB_PORT -U $DB_USER -d $DB_NAME << EOF
SELECT 
    schemaname,
    tablename,
    (xpath('/row/cnt/text()', xml_count))[1]::text::int as row_count
FROM (
    SELECT 
        schemaname, 
        tablename, 
        query_to_xml(format('SELECT COUNT(*) AS cnt FROM %I.%I', schemaname, tablename), false, true, '') AS xml_count
    FROM pg_tables
    WHERE schemaname = 'public'
) t
ORDER BY row_count DESC;
EOF

    echo ""
    echo "💾 Creando respaldo completo..."
    
    # Hacer respaldo completo
    PGPASSWORD=$DB_PASSWORD pg_dump -h $DB_HOST -p $DB_PORT -U $DB_USER -d $DB_NAME -F p -f $BACKUP_FILE
    
    if [ $? -eq 0 ]; then
        BACKUP_SIZE=$(du -h $BACKUP_FILE | cut -f1)
        echo "✅ Respaldo creado exitosamente: $BACKUP_FILE ($BACKUP_SIZE)"
        echo ""
        echo "📋 Para restaurar este respaldo:"
        echo "   PGPASSWORD=\$DB_PASSWORD psql -h \$DB_HOST -p \$DB_PORT -U \$DB_USER -d \$DB_NAME -f $BACKUP_FILE"
    else
        echo "❌ Error al crear el respaldo"
        exit 1
    fi
fi

echo ""
echo "=================================================="
echo "✅ VERIFICACIÓN COMPLETADA"
echo "=================================================="
