from django.core.management.base import BaseCommand
from django.db import connection
from django.conf import settings
import sys


class Command(BaseCommand):
    help = 'Verifica la conexión a la base de datos y muestra información de configuración'

    def handle(self, *args, **options):
        db_config = settings.DATABASES['default']
        db_engine = db_config['ENGINE']
        
        self.stdout.write("\n" + "=" * 80)
        self.stdout.write(self.style.HTTP_INFO("  CONFIGURACIÓN DE BASE DE DATOS"))
        self.stdout.write("=" * 80 + "\n")
        
        # Mostrar tipo de base de datos
        if 'sqlite' in db_engine:
            db_type = "SQLite"
            db_icon = "📁"
            color = self.style.WARNING
        elif 'postgresql' in db_engine:
            db_type = "PostgreSQL"
            db_icon = "🐘"
            color = self.style.SUCCESS
        elif 'mysql' in db_engine:
            db_type = "MySQL"
            db_icon = "🐬"
            color = self.style.SUCCESS
        else:
            db_type = db_engine.split('.')[-1]
            db_icon = "💾"
            color = self.style.NOTICE
        
        self.stdout.write(f"{db_icon}  Tipo de Base de Datos: " + color(db_type))
        
        # Mostrar configuración
        if 'sqlite' in db_engine:
            db_name = db_config.get('NAME')
            self.stdout.write(f"📂  Archivo: {color(str(db_name))}")
            
            # Verificar si existe el archivo
            import os
            if os.path.exists(db_name):
                size = os.path.getsize(db_name) / 1024  # KB
                self.stdout.write(f"📊  Tamaño: {size:.2f} KB")
            else:
                self.stdout.write(self.style.WARNING("⚠️   El archivo aún no existe (se creará al aplicar migraciones)"))
        else:
            # PostgreSQL/MySQL
            self.stdout.write(f"🗄️   Base de datos: {color(db_config.get('NAME'))}")
            self.stdout.write(f"👤  Usuario: {color(db_config.get('USER'))}")
            self.stdout.write(f"🌐  Host: {color(db_config.get('HOST'))}")
            self.stdout.write(f"🔌  Puerto: {color(str(db_config.get('PORT')))}")
            
            # Verificar SSL
            options = db_config.get('OPTIONS', {})
            if options:
                self.stdout.write(f"🔒  Opciones: {color(str(options))}")
        
        self.stdout.write("\n" + "-" * 80)
        self.stdout.write(self.style.HTTP_INFO("  VERIFICANDO CONEXIÓN..."))
        self.stdout.write("-" * 80 + "\n")
        
        # Intentar conectar
        try:
            with connection.cursor() as cursor:
                # Ejecutar query simple según el tipo de base de datos
                if 'postgresql' in db_engine:
                    cursor.execute("SELECT version();")
                    version = cursor.fetchone()[0]
                    self.stdout.write(self.style.SUCCESS("✅ Conexión exitosa a PostgreSQL"))
                    self.stdout.write(f"📌  Versión: {version.split(',')[0]}")
                    
                    # Obtener información adicional
                    cursor.execute("SELECT current_database(), current_user;")
                    db, user = cursor.fetchone()
                    self.stdout.write(f"🗄️   Base de datos actual: {self.style.SUCCESS(db)}")
                    self.stdout.write(f"👤  Usuario actual: {self.style.SUCCESS(user)}")
                    
                    # Contar tablas
                    cursor.execute("""
                        SELECT COUNT(*) 
                        FROM information_schema.tables 
                        WHERE table_schema = 'public'
                    """)
                    table_count = cursor.fetchone()[0]
                    self.stdout.write(f"📊  Tablas en schema 'public': {self.style.SUCCESS(str(table_count))}")
                    
                elif 'sqlite' in db_engine:
                    cursor.execute("SELECT sqlite_version();")
                    version = cursor.fetchone()[0]
                    self.stdout.write(self.style.SUCCESS("✅ Conexión exitosa a SQLite"))
                    self.stdout.write(f"📌  Versión: SQLite {version}")
                    
                    # Contar tablas
                    cursor.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table';")
                    table_count = cursor.fetchone()[0]
                    self.stdout.write(f"📊  Tablas totales: {self.style.SUCCESS(str(table_count))}")
                    
                elif 'mysql' in db_engine:
                    cursor.execute("SELECT VERSION();")
                    version = cursor.fetchone()[0]
                    self.stdout.write(self.style.SUCCESS("✅ Conexión exitosa a MySQL"))
                    self.stdout.write(f"📌  Versión: MySQL {version}")
                else:
                    cursor.execute("SELECT 1;")
                    self.stdout.write(self.style.SUCCESS("✅ Conexión exitosa"))
                
                # Verificar modelos de Django
                from django.apps import apps
                self.stdout.write(f"\n📦  Apps instaladas: {len(apps.get_app_configs())}")
                
                # Listar apps del proyecto
                project_apps = ['authentication', 'empleados', 'horarios', 'registros']
                self.stdout.write("\n📋  Apps del proyecto:")
                for app_name in project_apps:
                    try:
                        app = apps.get_app_config(app_name)
                        models = list(app.get_models())
                        self.stdout.write(f"   • {app_name}: {len(models)} modelo(s)")
                    except LookupError:
                        self.stdout.write(self.style.WARNING(f"   • {app_name}: No encontrada"))
                
        except Exception as e:
            self.stdout.write(self.style.ERROR(f"\n❌ Error al conectar a la base de datos:"))
            self.stdout.write(self.style.ERROR(f"   {str(e)}"))
            self.stdout.write(self.style.WARNING("\n💡 Verifica:"))
            self.stdout.write("   1. Las credenciales en el archivo .env son correctas")
            self.stdout.write("   2. El servidor de base de datos está accesible")
            self.stdout.write("   3. Las reglas de firewall permiten la conexión")
            if 'postgresql' in db_engine or 'mysql' in db_engine:
                self.stdout.write("   4. La base de datos existe en el servidor")
            sys.exit(1)
        
        self.stdout.write("\n" + "=" * 80)
        self.stdout.write(self.style.SUCCESS("✅ VERIFICACIÓN COMPLETADA EXITOSAMENTE"))
        self.stdout.write("=" * 80 + "\n")
