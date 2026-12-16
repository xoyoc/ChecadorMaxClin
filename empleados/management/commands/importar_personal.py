"""
Importa al personal desde el Excel "HORARIO LABORAL" en dos pasos:

  1. usuarios:  crea un User por cada persona del Excel.
  2. empleados: liga cada User con su Empleado (código, sucursal y
                departamento). Crea la Sucursal si no existe.

Por defecto solo muestra lo que haría. Para guardar, agrega --aplicar.

    python manage.py importar_personal "HORARIO LABORAL 2026.xlsx" --paso usuarios
    python manage.py importar_personal "HORARIO LABORAL 2026.xlsx" --paso usuarios --aplicar
    python manage.py importar_personal "HORARIO LABORAL 2026.xlsx" --paso empleados --aplicar

Formato esperado: una fila de encabezado por sucursal ("MAXCLIN 1", "ONTIME",
...) con "ENTRADA" en la segunda columna, seguida de una fila por persona con
su nombre en la primera columna. Las filas sin nombre (p. ej. las de días de
la semana) y el título se ignoran.

Los usuarios se crean sin contraseña utilizable: los empleados checan con el
rostro en el quiosco y no necesitan iniciar sesión. Si alguno debe entrar al
sistema, se le asigna contraseña desde el admin.
"""
import re
import unicodedata
from dataclasses import dataclass

import openpyxl
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from empleados.models import Empleado
from registros.models import Sucursal


@dataclass
class Persona:
    nombre: str
    sucursal: str
    fila: int

    @property
    def username(self):
        return generar_username(self.nombre)


def quitar_acentos(texto):
    texto = unicodedata.normalize('NFD', texto)
    return ''.join(c for c in texto if unicodedata.category(c) != 'Mn')


def generar_username(nombre):
    """'CLAUDIA GPE' -> 'claudia.gpe'; 'Hortencia ' -> 'hortencia'."""
    partes = re.findall(r'[a-z0-9]+', quitar_acentos(nombre).lower())
    return '.'.join(partes)[:150]


def prefijo_sucursal(nombre):
    """'MAXCLIN 1' -> 'MC1'; 'ONTIME' -> 'ONT'."""
    limpio = quitar_acentos(nombre).upper()
    m = re.match(r'MAXCLIN\s*(\d+)', limpio)
    if m:
        return f'MC{m.group(1)}'
    letras = re.sub(r'[^A-Z0-9]', '', limpio)
    return (letras[:3] or 'SUC')


def es_encabezado_sucursal(fila):
    a, b = fila[0], fila[1] if len(fila) > 1 else None
    return isinstance(a, str) and a.strip() and isinstance(b, str) and b.strip().upper() == 'ENTRADA'


def leer_personal(ruta):
    """Devuelve la lista de Persona en el orden del Excel."""
    try:
        wb = openpyxl.load_workbook(ruta, data_only=True, read_only=True)
    except Exception as e:
        raise CommandError(f'No se pudo abrir {ruta}: {e}')
    ws = wb.worksheets[0]

    personas, sucursal, vistos = [], None, set()
    for n, fila in enumerate(ws.iter_rows(values_only=True), start=1):
        fila = tuple(fila) + (None,) * 2
        if es_encabezado_sucursal(fila):
            sucursal = ' '.join(fila[0].split())
            continue
        nombre = fila[0]
        if sucursal is None or not isinstance(nombre, str) or not nombre.strip():
            continue
        nombre = ' '.join(nombre.split()).title()
        clave = (generar_username(nombre), sucursal)
        if clave in vistos:
            continue
        vistos.add(clave)
        personas.append(Persona(nombre=nombre, sucursal=sucursal, fila=n))
    return personas


class Command(BaseCommand):
    help = 'Crea usuarios y empleados desde el Excel de horario laboral (en dos pasos).'

    def add_arguments(self, parser):
        parser.add_argument('archivo', help='Ruta al Excel (HORARIO LABORAL 2026.xlsx)')
        parser.add_argument('--paso', choices=['usuarios', 'empleados'], required=True,
                            help='usuarios: crea los User; empleados: liga cada User con su Empleado')
        parser.add_argument('--departamento', default='General',
                            help='Departamento para los empleados nuevos (default: General)')
        parser.add_argument('--aplicar', action='store_true',
                            help='Guardar en la base de datos (sin esto solo muestra la vista previa)')

    def handle(self, *args, **options):
        personas = leer_personal(options['archivo'])
        if not personas:
            raise CommandError('No se encontró personal en el Excel.')

        aplicar = options['aplicar']
        if not aplicar:
            self.stdout.write(self.style.WARNING('VISTA PREVIA: no se guarda nada (usa --aplicar).'))

        repetidos = self._usernames_repetidos(personas)
        if repetidos:
            raise CommandError(
                'Hay nombres iguales en distintas sucursales; agrega un apellido en el Excel: '
                + ', '.join(sorted(repetidos))
            )

        with transaction.atomic():
            if options['paso'] == 'usuarios':
                self._paso_usuarios(personas)
            else:
                self._paso_empleados(personas, options['departamento'])
            if not aplicar:
                transaction.set_rollback(True)

    @staticmethod
    def _usernames_repetidos(personas):
        vistos, repetidos = set(), set()
        for p in personas:
            if p.username in vistos:
                repetidos.add(p.nombre)
            vistos.add(p.username)
        return repetidos

    def _paso_usuarios(self, personas):
        creados = existentes = 0
        for p in personas:
            user = User.objects.filter(username=p.username).first()
            if user:
                existentes += 1
                self.stdout.write(f'  = {p.username:<16} {p.nombre} ({p.sucursal}) ya existe')
                continue
            partes = p.nombre.split(' ', 1)
            user = User(username=p.username, first_name=partes[0][:150],
                        last_name=(partes[1] if len(partes) > 1 else '')[:150])
            user.set_unusable_password()
            user.save()
            creados += 1
            self.stdout.write(self.style.SUCCESS(f'  + {p.username:<16} {p.nombre} ({p.sucursal})'))
        self.stdout.write(f'\nUsuarios nuevos: {creados}; ya existentes: {existentes}')

    def _paso_empleados(self, personas, departamento):
        ligados = existentes = sin_usuario = 0
        for p in personas:
            user = User.objects.filter(username=p.username).first()
            if user is None:
                sin_usuario += 1
                self.stdout.write(self.style.ERROR(
                    f'  ! {p.username:<16} sin usuario; corre primero --paso usuarios'))
                continue

            sucursal = Sucursal.objects.filter(nombre__iexact=p.sucursal).first()
            if sucursal is None:
                sucursal = Sucursal.objects.create(nombre=p.sucursal)
                self.stdout.write(self.style.SUCCESS(f'  + sucursal {p.sucursal}'))

            empleado = Empleado.objects.filter(user=user).first()
            if empleado:
                existentes += 1
                if empleado.sucursal_id != sucursal.id:
                    self.stdout.write(self.style.WARNING(
                        f'  ~ {empleado.codigo_empleado:<8} {p.nombre}: está en '
                        f'{empleado.sucursal or "sin sucursal"}, el Excel dice {p.sucursal} (no se cambia)'))
                else:
                    self.stdout.write(f'  = {empleado.codigo_empleado:<8} {p.nombre} ya ligado')
                continue

            codigo = self._siguiente_codigo(prefijo_sucursal(p.sucursal))
            Empleado.objects.create(user=user, codigo_empleado=codigo, sucursal=sucursal,
                                    departamento=departamento, activo=True)
            ligados += 1
            self.stdout.write(self.style.SUCCESS(f'  + {codigo:<8} {p.nombre} -> {p.username} ({p.sucursal})'))

        self.stdout.write(f'\nEmpleados nuevos: {ligados}; ya ligados: {existentes}; sin usuario: {sin_usuario}')

    @staticmethod
    def _siguiente_codigo(prefijo):
        usados = Empleado.objects.filter(codigo_empleado__startswith=f'{prefijo}-').values_list(
            'codigo_empleado', flat=True)
        mayor = 0
        for c in usados:
            m = re.fullmatch(rf'{re.escape(prefijo)}-(\d+)', c)
            if m:
                mayor = max(mayor, int(m.group(1)))
        return f'{prefijo}-{mayor + 1:03d}'
