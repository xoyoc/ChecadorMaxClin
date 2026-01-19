#!/usr/bin/env python
"""
Script para importar empleados desde el archivo Excel Psq.xlsx
Uso: python import_empleados.py
"""
import os
import django
import sys
from datetime import datetime, time

# Configurar Django
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'checador.settings')
django.setup()

from django.contrib.auth.models import User
from empleados.models import Empleado
from horarios.models import Horario
import pandas as pd


def parse_time(time_str):
    """
    Convierte strings de hora como '10AM', '6:00PM' a objetos time
    """
    if pd.isna(time_str) or time_str == 'NO APLICA':
        return None
    
    time_str = str(time_str).strip().upper()
    
    # Manejar formatos como "10AM" o "6:00PM"
    if 'AM' in time_str or 'PM' in time_str:
        try:
            # Remover espacios
            time_str = time_str.replace(' ', '')
            
            # Determinar si es AM o PM
            is_pm = 'PM' in time_str
            time_str = time_str.replace('AM', '').replace('PM', '')
            
            # Separar hora y minutos
            if ':' in time_str:
                hour, minute = map(int, time_str.split(':'))
            else:
                hour = int(time_str)
                minute = 0
            
            # Ajustar para PM
            if is_pm and hour != 12:
                hour += 12
            elif not is_pm and hour == 12:
                hour = 0
                
            return time(hour=hour, minute=minute)
        except Exception as e:
            print(f"Error parseando hora '{time_str}': {e}")
            return None
    
    return None


def generate_username(nombre_completo):
    """
    Genera un username único a partir del nombre completo
    """
    # Convertir a minúsculas y remover espacios extras
    nombre = nombre_completo.lower().strip()
    # Tomar el primer nombre y apellido
    partes = nombre.split()
    if len(partes) >= 2:
        base_username = f"{partes[0]}.{partes[-1]}"
    else:
        base_username = partes[0]
    
    # Remover caracteres especiales
    base_username = base_username.replace('á', 'a').replace('é', 'e').replace('í', 'i')
    base_username = base_username.replace('ó', 'o').replace('ú', 'u').replace('ñ', 'n')
    
    # Verificar si existe y agregar número si es necesario
    username = base_username
    counter = 1
    while User.objects.filter(username=username).exists():
        username = f"{base_username}{counter}"
        counter += 1
    
    return username


def generate_codigo_empleado():
    """
    Genera un código de empleado único
    """
    # Obtener el último código
    ultimo = Empleado.objects.order_by('-codigo_empleado').first()
    if ultimo and ultimo.codigo_empleado.isdigit():
        nuevo_numero = int(ultimo.codigo_empleado) + 1
    else:
        nuevo_numero = 1001  # Empezar desde 1001
    
    return str(nuevo_numero)


def import_empleados(excel_file='Psq.xlsx', password_default='Checador2024!'):
    """
    Importa empleados desde el archivo Excel
    """
    print(f"Leyendo archivo {excel_file}...")
    df = pd.read_excel(excel_file)
    
    print(f"Total de registros a importar: {len(df)}")
    print("\nColumnas encontradas:", df.columns.tolist())
    print("\n" + "="*80)
    
    creados = 0
    actualizados = 0
    errores = 0
    
    for index, row in df.iterrows():
        try:
            nombre_completo = str(row['Nombre del trabajador']).strip()
            sucursal = str(row['Sucursal']).strip() if pd.notna(row['Sucursal']) else ''
            puesto = str(row['Puesto']).strip() if pd.notna(row['Puesto']) else ''
            hora_entrada = parse_time(row['Hora de entrada'])
            hora_salida = parse_time(row['Hora de salida'])
            
            print(f"\n{index + 1}. Procesando: {nombre_completo}")
            print(f"   Sucursal: {sucursal}")
            print(f"   Puesto: {puesto}")
            print(f"   Horario: {hora_entrada} - {hora_salida}")
            
            # Separar nombre y apellidos
            partes_nombre = nombre_completo.split()
            if len(partes_nombre) >= 2:
                first_name = partes_nombre[0]
                last_name = ' '.join(partes_nombre[1:])
            else:
                first_name = nombre_completo
                last_name = ''
            
            # Generar username
            username = generate_username(nombre_completo)
            
            # Crear o actualizar usuario
            user, user_created = User.objects.get_or_create(
                username=username,
                defaults={
                    'first_name': first_name,
                    'last_name': last_name,
                    'email': f'{username}@checador.local',
                }
            )
            
            if user_created:
                user.set_password(password_default)
                user.save()
                print(f"   ✓ Usuario creado: {username}")
            else:
                print(f"   → Usuario existente: {username}")
            
            # Crear o actualizar empleado
            empleado, emp_created = Empleado.objects.get_or_create(
                user=user,
                defaults={
                    'codigo_empleado': generate_codigo_empleado(),
                    'sucursal': sucursal,
                    'departamento': sucursal,  # Usar sucursal como departamento
                    'puesto': puesto,
                    'activo': True,
                    'horas_semana': 40,
                }
            )
            
            if not emp_created:
                # Actualizar datos existentes
                empleado.sucursal = sucursal
                empleado.departamento = sucursal
                empleado.puesto = puesto
                empleado.save()
                print(f"   ✓ Empleado actualizado: {empleado.codigo_empleado}")
                actualizados += 1
            else:
                print(f"   ✓ Empleado creado: {empleado.codigo_empleado}")
                creados += 1
            
            # Crear horarios para la semana (Lunes a Viernes)
            if hora_entrada and hora_salida:
                for dia in range(1, 6):  # 1=Lunes, 5=Viernes
                    horario, horario_created = Horario.objects.get_or_create(
                        empleado=empleado,
                        dia_semana=dia,
                        defaults={
                            'hora_entrada': hora_entrada,
                            'hora_salida': hora_salida,
                            'tolerancia_minutos': 10,
                        }
                    )
                    
                    if not horario_created:
                        # Actualizar horario existente
                        horario.hora_entrada = hora_entrada
                        horario.hora_salida = hora_salida
                        horario.save()
                
                print(f"   ✓ Horarios configurados (Lunes-Viernes)")
            
        except Exception as e:
            errores += 1
            print(f"   ✗ ERROR: {str(e)}")
            import traceback
            traceback.print_exc()
    
    print("\n" + "="*80)
    print("\nResumen de importación:")
    print(f"  • Empleados creados: {creados}")
    print(f"  • Empleados actualizados: {actualizados}")
    print(f"  • Errores: {errores}")
    print(f"  • Total procesados: {creados + actualizados + errores}")
    print(f"\n  Password por defecto para todos: {password_default}")
    print("\n¡Importación completada!")


if __name__ == '__main__':
    import_empleados()
