#!/usr/bin/env python3
"""Configuración privada de la web definitiva: el formulario recibe solicitudes reales y las pasa a Odoo.

En qué se diferencia de la del formulario de prueba (scripts/crear_config_prueba.py):

  - pasan a Odoo todas las solicitudes, no solo las de prueba, y sin la etiqueta de prueba;
  - el cliente recibe su copia por correo y, si la contesta, su respuesta queda en la orden de Odoo;
  - la clave y las contraseñas son nuevas: las de la prueba no sirven.

Escribe en una carpeta PRIVADA (fuera del proyecto, permisos 600):

  config.php           va a APP_ROOT/private/config.php en el servidor, fuera de la carpeta pública
  accesos-equipo.txt   usuario y contraseña de cada persona, para dárselos en mano

La clave de Odoo no va dentro: se guarda aparte, en APP_ROOT/private/odoo-clave.txt, con
scripts/guardar_clave_odoo.py. El script no sube nada y no muestra ninguna contraseña en pantalla.
Se usa una sola vez: si ya hay una configuración en esa carpeta, no la cambia, porque con otra clave
dejarían de abrirse los enlaces que ya tienen los clientes.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from crear_config_prueba import DEFAULT_PHP, hashes, new_password, write_private  # noqa: E402


def addresses(text: str) -> list[str]:
    return [item.strip() for item in text.split(',') if item.strip()]


def config(args: argparse.Namespace, staff: dict[str, str]) -> dict:
    private = args.app_root.rstrip('/') + '/private'
    return {
        'mode': 'production',
        'acceptSubmissions': True,
        'baseUrl': args.base_url,
        'basePath': '',
        'allowedOrigins': [args.base_url, *addresses(args.otros_origenes)],
        'secret': secrets.token_hex(32),
        'dataDir': private + '/data',
        'termsVersion': args.condiciones,
        'maxFileBytes': 5 * 1024 * 1024,
        'maxTotalBytes': 15 * 1024 * 1024,
        'maxFilesPerUnit': 5,
        'maxTotalFiles': 50,
        'maxUnits': 10,
        'minFreeBytes': 50 * 1024 * 1024,
        'storageBudgetBytes': 256 * 1024 * 1024,
        'requestsPerHour': 30,
        'staffUsers': staff,
        'notifications': {'transport': 'sendmail', 'immediate': True, 'richEmail': True, 'customerCopy': True,
                          'to': addresses(args.para), 'from': args.de},
        # Without onlyTestData or testTag on purpose: in this mode every request goes to Odoo, and unlabelled.
        'odoo': {'url': args.odoo, 'keyFile': private + '/odoo-clave.txt', 'repliesToOdoo': True, 'keepDays': 7},
    }


def site(text: str) -> str:
    address = text.strip().rstrip('/')
    if not re.fullmatch(r'https://[A-Za-z0-9.-]+\.[A-Za-z]{2,}', address):
        raise argparse.ArgumentTypeError('debe ser una dirección https:// sin nada detrás, como https://www.menigar.com')
    return address


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('destino', type=Path, help='carpeta privada, fuera del proyecto')
    parser.add_argument('--odoo', type=site, required=True, help='dirección del Odoo de MENIGAR, https://….odoo.com')
    parser.add_argument('--usuarios', required=True, help='nombres de acceso del equipo, separados por comas')
    parser.add_argument('--para', default='informacion@menigar.com', help='quién recibe el aviso de cada solicitud, separados por comas')
    parser.add_argument('--de', default='informacion@menigar.com')
    parser.add_argument('--base-url', type=site, default='https://www.menigar.com')
    parser.add_argument('--otros-origenes', default='https://menigar.com', help='la misma web con otra dirección (sin www)')
    parser.add_argument('--app-root', default='/var/www/vhosts/menigar.com', help='carpeta del servidor donde van backend/ y private/, una por encima de la pública')
    parser.add_argument('--carpeta-publica', default='httpdocs', help='nombre de la carpeta pública, dentro de --app-root')
    parser.add_argument('--condiciones', default='web-' + date.today().isoformat(), help='versión de los textos legales que acepta el cliente')
    parser.add_argument('--php', default=os.environ.get('MENIGAR_PHP', DEFAULT_PHP))
    args = parser.parse_args()

    if Path(__file__).resolve().parents[1] in [args.destino.resolve(), *args.destino.resolve().parents]:
        raise SystemExit('La carpeta privada no puede estar dentro del proyecto.')
    if (args.destino / 'config.php').exists():
        raise SystemExit(f'Ya hay una configuración en {args.destino}. No la cambio: con otra clave dejarían de abrirse los enlaces que ya tienen los clientes.')
    passwords = {name: new_password() for name in addresses(args.usuarios)}
    settings = config(args, hashes(passwords, args.php))
    write_private(args.destino / 'config.php', "<?php\n// Configuración privada de la web de MENIGAR. No publicar ni copiar al proyecto.\nreturn json_decode(<<<'MENIGAR_CONFIG'\n"
                  + json.dumps(settings, indent=2, ensure_ascii=False) + "\nMENIGAR_CONFIG\n, true);\n")
    write_private(args.destino / 'accesos-equipo.txt', '\n'.join([
        'Accesos a la zona del equipo de la web de MENIGAR', f'Dirección: {args.base_url}/equipo/solicitudes', '',
        'Dáselos a cada persona en mano o por teléfono, no por correo ni WhatsApp.', '',
        *(f'{name}: {password}' for name, password in passwords.items())]) + '\n')
    root = args.app_root.rstrip('/')
    options = f'--config {root}/private/config.php --public-root {root}/{args.carpeta_publica}'
    print(f'Configuración y accesos creados en {args.destino} ({len(passwords)} usuarios). Las contraseñas están solo en accesos-equipo.txt.\n'
          f'Falta, en el servidor:\n'
          f'  1. Subir config.php a {root}/private/\n'
          f'  2. Guardar la clave de Odoo en {root}/private/odoo-clave.txt\n'
          f'  3. Comprobar que «warnings» sale vacío:\n     php {root}/backend/bin/check.php {options}\n'
          f'  4. Programar cada 10 minutos (reintenta lo que Odoo no recibió y libera espacio):\n     php {root}/backend/bin/odoo-sync.php {options}')


if __name__ == '__main__':
    main()
