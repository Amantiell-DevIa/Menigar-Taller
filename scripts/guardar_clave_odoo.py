#!/usr/bin/env python3
"""Guarda la clave de acceso de Odoo para el conector del formulario, sin mostrarla.

    python3 scripts/guardar_clave_odoo.py RUTA/odoo-clave.txt --portapapeles
    python3 scripts/guardar_clave_odoo.py RUTA/odoo-clave.txt

Con --portapapeles toma la clave que acabas de copiar en Odoo (y luego vacía el
portapapeles). Sin él, la pide con el texto oculto para que la pegues.
La escribe en ese archivo con permisos solo para el propietario (0600). Nadie más la
ve: ni la pantalla, ni el historial de la terminal. La ruta debe estar fuera de la
carpeta pública de la web. Para cambiarla, vuelve a lanzar el script.
"""
from __future__ import annotations

import getpass
import os
import re
import string
import subprocess
import sys
from pathlib import Path


def motivo_rechazo(clave: str) -> str | None:
    """Explica por qué no parece una clave de Odoo, sin repetir su contenido."""
    if not clave:
        return 'no ha llegado nada. Copia la clave otra vez en Odoo y vuelve a probar.'
    if len(clave) < 20:
        return (f'solo han llegado {len(clave)} caracteres; una clave de Odoo tiene unos 40 '
                '(letras a-f y números). Puede que se copiara solo una parte.')
    if not all(c in string.ascii_letters + string.digits + '-_' for c in clave):
        return ('lleva caracteres que una clave de Odoo no tiene (por ejemplo, tildes o símbolos). '
                'Puede que se copiara también el texto de alrededor.')
    return None


def leer_portapapeles() -> str:
    return subprocess.run(['pbpaste'], capture_output=True, text=True, check=True).stdout


def main(argv: list[str]) -> int:
    args = [a for a in argv[1:] if a != '--portapapeles']
    del_portapapeles = '--portapapeles' in argv[1:]
    if len(args) != 1:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    destino = Path(args[0]).expanduser().resolve()
    if any(parte in ('httpdocs', 'public_html', 'public') for parte in destino.parts):
        print('Parado: la clave no puede ir dentro de la carpeta pública de la web.', file=sys.stderr)
        return 1
    if not destino.parent.is_dir():
        print(f'Parado: no existe la carpeta {destino.parent}.', file=sys.stderr)
        return 1
    if del_portapapeles:
        # Se espera a que la copies: si no, el portapapeles aún tiene este mismo comando.
        input('Ahora copia la clave en Odoo y después pulsa Intro aquí... ')
        bruto = leer_portapapeles()
        encontrada = re.search(r'\b[0-9a-fA-F]{40}\b', bruto)
        if encontrada:
            bruto = encontrada.group(0)
    else:
        bruto = getpass.getpass('Pega la clave de Odoo (no se ve al escribirla) y pulsa Intro: ')
    # Al copiar desde Odoo a veces se cuelan espacios o saltos de línea: fuera.
    clave = ''.join(bruto.split())
    motivo = motivo_rechazo(clave)
    if motivo:
        print(f'Parado: {motivo} No se ha guardado nada.', file=sys.stderr)
        return 1
    descriptor = os.open(destino, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, 'w', encoding='utf-8') as archivo:
        archivo.write(clave + '\n')
    os.chmod(destino, 0o600)
    if del_portapapeles:
        subprocess.run(['pbcopy'], input='', text=True, check=False)
    print(f'Clave guardada en {destino} ({len(clave)} caracteres; solo tú puedes leer el archivo).')
    if del_portapapeles:
        print('He vaciado el portapapeles para que la clave no se quede ahí.')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
