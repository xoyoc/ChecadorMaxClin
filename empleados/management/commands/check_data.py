from django.core.management.base import BaseCommand
from django.db import connection
from django.conf import settings


class Command(BaseCommand):
    help = 'Verifica si hay datos en la base de datos actual'

    def handle(self, *args, **options):
        db_config = settings.DATABASES['default']
        db_engine = db_config['ENGINE']
        
        self.stdout.write("\n" + "=" * 80)
        self.stdout.write(self.style.HTTP_INFO("  VERIFICACIÓN DE DATOS EN BASE DE DATOS"))
        self.stdout.write("=" * 80 + "\n")
        
        try:
            with connection.cursor() as cursor:
                # Obtener lista de tablas
                if 'postgresql' in db_engine:
                    cursor.execute("""
                        SELECT tablename 
                        FROM pg_catalog.pg_tables 
                        WHERE schemaname = 'public'
                        ORDER BY tablename;
                    """)
                    tables = [row[0] for row in cursor.fetchall()]
                    
                    if not tables:
                        self.stdout.write(self.style.WARNING("\n⚠️  La base de datos está VACÍA (no tiene tablas)"))
                        self.stdout.write(self.style.SUCCESS("\n✅ Es seguro aplicar migraciones - no hay datos que perder\n"))
                        return
                    
                    self.stdout.write(f"📊 Total de tablas encontradas: {self.style.SUCCESS(str(len(tables)))}\n")
                    
                    # Contar registros por tabla
                    self.stdout.write("📋 Conteo de registros por tabla:\n")
                    total_records = 0
                    tables_with_data = []
                    
                    for table in tables:
                        try:
                            cursor.execute(f'SELECT COUNT(*) FROM "{table}";')
                            count = cursor.fetchone()[0]
                            
                            if count > 0:
                                tables_with_data.append((table, count))
                                total_records += count
                                self.stdout.write(f"   • {table}: {self.style.WARNING(str(count))} registros")
                            else:
                                self.stdout.write(f"   • {table}: {self.style.SUCCESS('0')} registros")
                        except Exception as e:
                            self.stdout.write(f"   • {table}: {self.style.ERROR('Error: ' + str(e))}")
                    
                    self.stdout.write(f"\n📈 Total de registros en toda la BD: {self.style.WARNING(str(total_records))}")
                    
                    if tables_with_data:
                        self.stdout.write(self.style.ERROR("\n⚠️  ADVERTENCIA: Hay datos en la base de datos!"))
                        self.stdout.write(self.style.WARNING("\n📋 Tablas con datos:"))
                        for table, count in tables_with_data:
                            self.stdout.write(f"   • {table}: {count} registros")
                        
                        self.stdout.write(self.style.WARNING("\n💡 RECOMENDACIÓN:"))
                        self.stdout.write("   1. Haz un respaldo antes de aplicar migraciones:")
                        self.stdout.write(self.style.SUCCESS("      python manage.py dumpdata > backup_data.json"))
                        self.stdout.write("   2. O usa el script de respaldo:")
                        self.stdout.write(self.style.SUCCESS("      ./backup_db.sh"))
                    else:
                        self.stdout.write(self.style.SUCCESS("\n✅ Todas las tablas están vacías - Es seguro aplicar migraciones"))
                    
                elif 'sqlite' in db_engine:
                    cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
                    tables = [row[0] for row in cursor.fetchall()]
                    
                    if not tables:
                        self.stdout.write(self.style.WARNING("\n⚠️  La base de datos está VACÍA (no tiene tablas)"))
                        self.stdout.write(self.style.SUCCESS("\n✅ Es seguro aplicar migraciones - no hay datos que perder\n"))
                        return
                    
                    self.stdout.write(f"📊 Total de tablas encontradas: {self.style.SUCCESS(str(len(tables)))}\n")
                    
                    # Contar registros
                    self.stdout.write("📋 Conteo de registros por tabla:\n")
                    total_records = 0
                    
                    for table in tables:
                        try:
                            cursor.execute(f'SELECT COUNT(*) FROM "{table}";')
                            count = cursor.fetchone()[0]
                            total_records += count
                            
                            if count > 0:
                                self.stdout.write(f"   • {table}: {self.style.WARNING(str(count))} registros")
                            else:
                                self.stdout.write(f"   • {table}: {self.style.SUCCESS('0')} registros")
                        except Exception as e:
                            self.stdout.write(f"   • {table}: Error al contar")
                    
                    self.stdout.write(f"\n📈 Total de registros: {self.style.WARNING(str(total_records))}")
                    
        except Exception as e:
            self.stdout.write(self.style.ERROR(f"\n❌ Error: {str(e)}\n"))
            return
        
        self.stdout.write("\n" + "=" * 80)
        self.stdout.write(self.style.SUCCESS("✅ VERIFICACIÓN COMPLETADA"))
        self.stdout.write("=" * 80 + "\n")
