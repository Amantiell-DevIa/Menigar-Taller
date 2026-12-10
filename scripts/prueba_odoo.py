#!/usr/bin/env python3
"""Prueba técnica de Odoo con datos inventados (plan general, O04 paso 4).

Parte del archivo CSV que descarga la bandeja del equipo (una fila por pieza) y tiene dos usos:

  convertir  Prepara los archivos para importarlos en Odoo desde la pantalla. Funciona en cualquier plan.
             python3 scripts/prueba_odoo.py convertir SOLICITUD.csv [...] --salida carpeta

  conectar   Crea el cliente y una orden de reparación por pieza con la conexión JSON-2 de Odoo 19.
             La orden lleva como referencia el código de la pieza (SOL-...-P1) y el vehículo en sus Propiedades.
             Con --adjuntos sube las fotos de cada pieza (carpeta/SOL-...-P1/*). Repetirlo no duplica nada.
             python3 scripts/prueba_odoo.py conectar SOLICITUD.csv [...] --url https://EMPRESA.odoo.com [--db EMPRESA] [--adjuntos carpeta]
             Pide la clave de acceso sin mostrarla y no la guarda en ningún sitio.

Solo para datos inventados: se detiene si encuentra un correo que no sea de ejemplo
(example.invalid, example.com...), salvo que se indique --datos-reales-aprobados.
Solo usa la biblioteca estándar de Python.
"""
from __future__ import annotations

import argparse
import base64
import csv
import getpass
import html
import json
import mimetypes
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

# Columnas que escribe backend/OdooConnector.php (buildCsvExport). Un test comprueba que siguen iguales.
COLUMNAS_BANDEJA = [
    'Codigo_Pieza', 'Solicitud_Web', 'Pieza_N', 'Modalidad',
    'Tipo_Cliente', 'Cliente_Razon_Social', 'Persona_Contacto', 'NIF_CIF', 'Telefono', 'Email', 'Direccion', 'CP', 'Localidad', 'Provincia',
    'Vehiculo_Marca', 'Vehiculo_Modelo', 'Matricula', 'Bastidor_VIN', 'Anio', 'Kilometros',
    'Pieza_Familia', 'Fabricante_Pieza', 'Referencia_Declarada_Cliente', 'Referencia_Confirmada_Tecnico',
    'Codigos_DTC', 'Sintomas_Cliente', 'Accesorios_Declarados', 'Adjuntos_N',
    'Estado_Recepcion', 'Estado_Tecnico', 'Estado_Comercial_Cobro', 'Presupuesto_EUR', 'Ticket_Banco_Pruebas', 'Notas_Tecnico',
]

# Las familias de piezas del formulario (data/catalogo-v2.js). En Odoo son los «productos a reparar».
FAMILIAS = [
    ('cuadro', 'Cuadros de instrumentos'), ('abs', 'ABS y ESP'), ('display', 'Displays y cuentakilómetros'),
    ('multimedia', 'Pantallas y multimedia'), ('cambio', 'Electrónica de cambio'), ('palanca', 'Palancas selectoras'),
    ('bluetooth', 'Bluetooth Blue&Me'), ('ecu', 'Centralitas de motor'), ('clima', 'Centralitas de climatización'),
    ('bsi', 'BSI y confort'), ('inmo', 'Inmovilizadores'), ('otro', 'Otro componente'),
]
# Servicios para el presupuesto. Sin precio: los fija la dirección.
SERVICIOS = [('diagnostico', 'Diagnóstico en laboratorio'), ('reparacion', 'Reparación en laboratorio')]
ETIQUETAS = [('web', 'Solicitud web'), ('consulta', 'Consulta previa'), ('envio', 'Envío de pieza')]
# Datos del vehículo que Odoo no tiene: van a las Propiedades de la orden (campo libre por tipo de operación).
PROPIEDADES = [
    ('menigar_marca', 'Marca', 'Vehiculo_Marca'), ('menigar_modelo', 'Modelo', 'Vehiculo_Modelo'),
    ('menigar_matricula', 'Matrícula', 'Matricula'), ('menigar_bastidor', 'Bastidor', 'Bastidor_VIN'),
    ('menigar_anio', 'Año', 'Anio'), ('menigar_km', 'Kilómetros', 'Kilometros'),
]
TOPE_ADJUNTO = 10 * 1024 * 1024
DOMINIOS_DE_EJEMPLO = ('example.invalid', 'example.com', 'example.org', 'example.net', 'example.test')


class Parada(Exception):
    """Un problema que se explica al usuario sin traza."""


# ---------------------------------------------------------------- lectura del archivo de la bandeja

def _limpiar(valor: str) -> str:
    # La bandeja antepone un apóstrofo a lo que empieza por = + - @ para que Excel no lo ejecute.
    if len(valor) > 1 and valor[0] == "'" and valor[1] in '=+-@':
        valor = valor[1:]
    return valor.strip()


def leer_bandeja(rutas: list[Path]) -> list[dict]:
    filas, vistas = [], set()
    for ruta in rutas:
        with ruta.open(encoding='utf-8-sig', newline='') as archivo:
            lector = csv.DictReader(archivo, delimiter=';', quotechar='"')
            faltan = [c for c in COLUMNAS_BANDEJA if c not in (lector.fieldnames or [])]
            if faltan:
                raise Parada(f'{ruta.name} no parece un archivo de la bandeja: faltan las columnas {", ".join(faltan[:4])}.')
            for fila in lector:
                fila = {k: _limpiar(v or '') for k, v in fila.items() if k}
                if not fila['Codigo_Pieza'] or fila['Codigo_Pieza'] in vistas:
                    continue
                vistas.add(fila['Codigo_Pieza'])
                filas.append(fila)
    if not filas:
        raise Parada('Los archivos no tienen ninguna pieza.')
    return filas


def comprobar_datos_inventados(filas: list[dict], aprobado: bool) -> None:
    if aprobado:
        return
    reales = sorted({f['Codigo_Pieza'].rsplit('-P', 1)[0] for f in filas
                     if f['Email'] and not f['Email'].lower().endswith(DOMINIOS_DE_EJEMPLO)})
    if reales:
        raise Parada('Estas solicitudes llevan un correo que no es de ejemplo: ' + ', '.join(reales) + '. '
                     'La prueba de Odoo es solo con datos inventados. Si la dirección ha aprobado usar datos reales, '
                     'repite con --datos-reales-aprobados.')


# ---------------------------------------------------------------- NIF, NIE y CIF

def nif_valido(valor: str) -> str | None:
    """Devuelve el NIF limpio si su letra o dígito de control cuadra; None si Odoo lo rechazaría."""
    nif = re.sub(r'[\s.\-]', '', valor.upper())
    if nif.startswith('ES'):
        nif = nif[2:]
    letras = 'TRWAGMYFPDXBNJZSQVHLCKE'
    if re.fullmatch(r'\d{8}[A-Z]', nif):
        return nif if letras[int(nif[:8]) % 23] == nif[8] else None
    if re.fullmatch(r'[XYZ]\d{7}[A-Z]', nif):
        numero = 'XYZ'.index(nif[0]) * 10_000_000 + int(nif[1:8])
        return nif if letras[numero % 23] == nif[8] else None
    if re.fullmatch(r'[ABCDEFGHJNPQRSUVW]\d{7}[0-9A-J]', nif):
        digitos = [int(d) for d in nif[1:8]]
        suma = sum(digitos[1::2]) + sum(sum(divmod(d * 2, 10)) for d in digitos[0::2])
        control = (10 - suma % 10) % 10
        return nif if nif[8] in (str(control), 'JABCDEFGHI'[control]) else None
    return None


# ---------------------------------------------------------------- de la bandeja a Odoo

def _clave(texto: str) -> str:
    return re.sub(r'[^a-z0-9]+', '_', texto.lower()).strip('_')


def _familia(nombre: str) -> str:
    for _, etiqueta in FAMILIAS:
        if etiqueta.lower() == nombre.lower():
            return etiqueta
    return 'Otro componente'


def _notas(fila: dict, nif_rechazado: str = '') -> str:
    vehiculo = ' '.join(x for x in (fila['Vehiculo_Marca'], fila['Vehiculo_Modelo']) if x)
    datos = [
        ('Código de pieza', fila['Codigo_Pieza']), ('Solicitud web', fila['Solicitud_Web']), ('Modalidad', fila['Modalidad']),
        ('Pieza', fila['Pieza_Familia']), ('Fabricante', fila['Fabricante_Pieza']),
        ('Referencia que indica el cliente', fila['Referencia_Declarada_Cliente']),
        ('Referencia comprobada', fila['Referencia_Confirmada_Tecnico']
         if fila['Referencia_Confirmada_Tecnico'] != fila['Referencia_Declarada_Cliente'] else ''),
        ('Qué ocurre', fila['Sintomas_Cliente']), ('Códigos de avería', fila['Codigos_DTC']),
        ('Accesorios', fila['Accesorios_Declarados']), ('Archivos adjuntos en la bandeja', fila['Adjuntos_N'] if fila['Adjuntos_N'] != '0' else ''),
        ('Vehículo', vehiculo), ('Matrícula', fila['Matricula']), ('Bastidor', fila['Bastidor_VIN']),
        ('Año', fila['Anio']), ('Kilómetros', fila['Kilometros']), ('Persona de contacto', fila['Persona_Contacto']),
        ('NIF no válido, sin pasar a la ficha', nif_rechazado),
    ]
    return ''.join(f'<p><strong>{html.escape(k)}:</strong> {html.escape(v)}</p>' for k, v in datos if v)


def preparar(filas: list[dict]) -> dict:
    """Agrupa clientes, productos y órdenes, y anota lo que no encaja."""
    clientes, ordenes, avisos = {}, [], []
    for fila in filas:
        nif = nif_valido(fila['NIF_CIF']) if fila['NIF_CIF'] else None
        rechazado = fila['NIF_CIF'] if fila['NIF_CIF'] and not nif else ''
        if rechazado:
            avisos.append(f'{fila["Codigo_Pieza"]}: el NIF «{rechazado}» no cuadra y Odoo lo rechazaría; va a las notas.')
        base = nif or fila['Email'].lower() or f'{fila["Cliente_Razon_Social"]} {fila["Telefono"]}'
        clave = 'menigar_cliente_' + _clave(base)
        cliente = clientes.setdefault(clave, {
            'id': clave, 'name': fila['Cliente_Razon_Social'] or 'Cliente sin nombre',
            'is_company': fila['Tipo_Cliente'] == 'Taller o empresa', 'vat': nif or '',
            'email': fila['Email'], 'phone': fila['Telefono'], 'street': fila['Direccion'], 'zip': fila['CP'],
            'city': fila['Localidad'], 'country_code': 'ES',
            'comment': (f'<p>Persona de contacto: {html.escape(fila["Persona_Contacto"])}</p>' if fila['Persona_Contacto'] else '')
                       + (f'<p>Provincia: {html.escape(fila["Provincia"])}</p>' if fila['Provincia'] else ''),
        })
        if cliente['name'] != (fila['Cliente_Razon_Social'] or 'Cliente sin nombre'):
            avisos.append(f'{fila["Codigo_Pieza"]}: el mismo cliente aparece como «{cliente["name"]}» y como '
                          f'«{fila["Cliente_Razon_Social"]}». Se queda el primer nombre.')
        familia = _familia(fila['Pieza_Familia'])
        if familia == 'Otro componente' and fila['Pieza_Familia']:
            avisos.append(f'{fila["Codigo_Pieza"]}: la pieza «{fila["Pieza_Familia"]}» no es una familia del formulario; va como «Otro componente».')
        consulta = fila['Modalidad'] == 'Consulta'
        ordenes.append({
            'id': 'menigar_pieza_' + _clave(fila['Codigo_Pieza']), 'codigo': fila['Codigo_Pieza'], 'cliente': clave,
            'producto': familia, 'etiquetas': ['web', 'consulta' if consulta else 'envio'], 'notas': _notas(fila, rechazado),
            'vehiculo': {nombre: fila[columna] for nombre, _, columna in PROPIEDADES if fila[columna]},
        })
    return {'clientes': list(clientes.values()), 'ordenes': ordenes, 'avisos': avisos}


# ---------------------------------------------------------------- uso 1: archivos para importar

def _escribir(ruta: Path, cabecera: list[str], filas: list[list]) -> None:
    with ruta.open('w', encoding='utf-8-sig', newline='') as archivo:  # con BOM: Odoo detecta UTF-8
        escritor = csv.writer(archivo, quoting=csv.QUOTE_ALL)
        escritor.writerow(cabecera)
        escritor.writerows(filas)


def convertir(filas: list[dict], salida: Path) -> dict:
    datos = preparar(filas)
    salida.mkdir(parents=True, exist_ok=True)
    _escribir(salida / '1-productos.csv', ['id', 'name', 'type', 'sale_ok', 'purchase_ok', 'list_price'],
              [[f'menigar_producto_{k}', n, 'consu', 'False', 'False', '0'] for k, n in FAMILIAS]
              + [[f'menigar_servicio_{k}', n, 'service', 'True', 'False', '0'] for k, n in SERVICIOS])
    _escribir(salida / '2-etiquetas.csv', ['id', 'name'], [[f'menigar_etiqueta_{k}', n] for k, n in ETIQUETAS])
    _escribir(salida / '3-contactos.csv',
              ['id', 'name', 'company_type', 'vat', 'email', 'phone', 'street', 'zip', 'city', 'country_id/id', 'comment'],
              [[c['id'], c['name'], 'company' if c['is_company'] else 'person', c['vat'], c['email'], c['phone'], c['street'], c['zip'], c['city'],
                'base.es', c['comment']] for c in datos['clientes']])
    _escribir(salida / '4-ordenes-de-reparacion.csv',
              ['id', 'partner_id/id', 'product_id', 'tag_ids/id', 'under_warranty', 'internal_notes'],
              [[o['id'], o['cliente'], o['producto'], ','.join(f'menigar_etiqueta_{e}' for e in o['etiquetas']), 'False', o['notas']]
               for o in datos['ordenes']])
    informe = [
        f'Archivos para importar en Odoo, en este orden: {salida}',
        f'  1-productos.csv              {len(FAMILIAS) + len(SERVICIOS)} productos (familias de piezas y servicios)',
        f'  2-etiquetas.csv              {len(ETIQUETAS)} etiquetas',
        f'  3-contactos.csv              {len(datos["clientes"])} clientes',
        f'  4-ordenes-de-reparacion.csv  {len(datos["ordenes"])} órdenes, una por pieza',
        '',
        'Lo que no tiene sitio propio en Odoo y va a las notas internas de cada orden: el código de la pieza,',
        'el vehículo, la matrícula, el bastidor, la referencia, los síntomas, los códigos de avería y los accesorios.',
        'Al importar, la referencia de la orden la pone Odoo (por ejemplo WH/RO/00001); el código SOL va en las notas.',
        'Los estados del laboratorio y del presupuesto no se importan: en Odoo los lleva la propia orden.',
        'Las fotos no viajan en el archivo: siguen en la bandeja.',
    ]
    if datos['avisos']:
        informe += ['', 'Avisos:'] + [f'  - {a}' for a in datos['avisos']]
    (salida / 'informe.txt').write_text('\n'.join(informe) + '\n', encoding='utf-8')
    return datos


# ---------------------------------------------------------------- uso 2: conexión JSON-2

class Odoo:
    def __init__(self, url: str, clave: str, db: str = '', abrir=urllib.request.urlopen):
        partes = urllib.parse.urlsplit(url.strip())
        local = partes.hostname in ('localhost', '127.0.0.1', '::1')
        if partes.scheme != 'https' and not (partes.scheme == 'http' and local):
            raise Parada('La dirección de Odoo debe empezar por https://, para que la clave no viaje sin cifrar.')
        if not partes.hostname or partes.username or partes.password:
            raise Parada('La dirección de Odoo no es válida.')
        self.base = f'{partes.scheme}://{partes.netloc}'
        self._clave, self.db, self._abrir, self.llamadas = clave, db, abrir, 0

    def __call__(self, modelo: str, metodo: str, **parametros):
        cuerpo = json.dumps(parametros).encode()
        cabeceras = {'Authorization': f'bearer {self._clave}', 'Content-Type': 'application/json; charset=utf-8',
                     'User-Agent': 'menigar-prueba-odoo/1'}
        if self.db:
            cabeceras['X-Odoo-Database'] = self.db
        peticion = urllib.request.Request(f'{self.base}/json/2/{modelo}/{metodo}', cuerpo, cabeceras, method='POST')
        self.llamadas += 1
        try:
            with self._abrir(peticion, timeout=30) as respuesta:
                return json.loads(respuesta.read() or b'null')
        except urllib.error.HTTPError as error:
            try:
                detalle = json.loads(error.read() or b'{}')
            except ValueError:
                detalle = {}
            finally:
                error.close()
            mensaje = str(detalle.get('message') or '')[:300]
            if error.code == 401:
                raise Parada('Odoo no acepta la clave: no es válida o ha caducado. Crea otra en Preferencias → Seguridad de la cuenta.') from None
            if error.code == 403:
                raise Parada(f'Odoo dice que este usuario no tiene permiso ({modelo}.{metodo}). {mensaje}') from None
            if error.code == 404:
                raise Parada(f'Odoo no encuentra {modelo}.{metodo}. Si es repair.order, instala la aplicación Reparaciones. {mensaje}') from None
            raise Parada(f'Odoo respondió {error.code} en {modelo}.{metodo}: {detalle.get("name", "")} {mensaje}'.strip()) from None
        except urllib.error.URLError as error:
            raise Parada(f'No se pudo llegar a {self.base}: {error.reason}') from None


def _buscar_o_crear(odoo: Odoo, modelo: str, dominio: list, valores: dict) -> tuple[int, bool]:
    encontrados = odoo(modelo, 'search_read', domain=dominio, fields=['id'], limit=1)
    if encontrados:
        return encontrados[0]['id'], False
    return odoo(modelo, 'create', vals_list=[valores])[0], True


def _id(valor):
    # Odoo devuelve los many2one como [id, nombre]; el simulador, a veces, como id.
    return valor[0] if isinstance(valor, list) else valor


def _preparar_propiedades(odoo: Odoo, orden: int) -> None:
    """Añade las propiedades del vehículo al tipo de operación de reparación si aún no existen."""
    tipo = _id(odoo('repair.order', 'search_read', domain=[['id', '=', orden]], fields=['picking_type_id'], limit=1)[0]['picking_type_id'])
    actual = odoo('stock.picking.type', 'search_read', domain=[['id', '=', tipo]], fields=['repair_properties_definition'], limit=1)
    definicion = list((actual[0].get('repair_properties_definition') if actual else None) or [])
    nombres = {d.get('name') for d in definicion}
    nuevas = [{'name': n, 'string': etiqueta, 'type': 'char'} for n, etiqueta, _ in PROPIEDADES if n not in nombres]
    if nuevas:
        odoo('stock.picking.type', 'write', ids=[tipo], vals={'repair_properties_definition': definicion + nuevas})


def _campo_contenido(odoo: Odoo) -> str:
    """Odoo 19.0 recibe el archivo en «datas»; Odoo en línea 19.3 quitó ese campo y lo recibe en «raw»."""
    if not hasattr(odoo, '_campo_contenido'):
        campos = odoo('ir.attachment', 'fields_get', allfields=['datas'], attributes=['type'])
        odoo._campo_contenido = 'datas' if 'datas' in (campos or {}) else 'raw'
    return odoo._campo_contenido


def _subir_adjuntos(odoo: Odoo, orden: int, carpeta: Path, avisos: list) -> int:
    if not carpeta.is_dir():
        return 0
    subidos = 0
    for archivo in sorted(p for p in carpeta.iterdir() if p.is_file() and not p.name.startswith('.')):
        if archivo.stat().st_size > TOPE_ADJUNTO:
            avisos.append(f'{carpeta.name}: {archivo.name} pasa de 10 MB y no se sube.')
            continue
        dominio = [['res_model', '=', 'repair.order'], ['res_id', '=', orden], ['name', '=', archivo.name]]
        if odoo('ir.attachment', 'search_read', domain=dominio, fields=['id'], limit=1):
            continue
        odoo('ir.attachment', 'create', vals_list=[{
            'name': archivo.name, 'res_model': 'repair.order', 'res_id': orden,
            'mimetype': mimetypes.guess_type(archivo.name)[0] or 'application/octet-stream',
            _campo_contenido(odoo): base64.b64encode(archivo.read_bytes()).decode(),
        }])
        subidos += 1
    return subidos


def conectar(filas: list[dict], odoo: Odoo, escribir=print, adjuntos: Path | None = None) -> dict:
    datos = preparar(filas)
    empresa = odoo('res.company', 'search_read', domain=[], fields=['name'], limit=1)
    escribir(f'Conectado con Odoo: {empresa[0]["name"] if empresa else "(sin empresa)"}')
    odoo('repair.order', 'search_count', domain=[])
    espana = odoo('res.country', 'search_read', domain=[['code', '=', 'ES']], fields=['id'], limit=1)
    resumen = {'clientes_nuevos': 0, 'ordenes_nuevas': 0, 'ordenes_existentes': 0, 'fotos_nuevas': 0, 'ordenes': {}}

    etiquetas = {}
    for clave, nombre in ETIQUETAS:
        etiquetas[clave], _ = _buscar_o_crear(odoo, 'repair.tags', [['name', '=', nombre]], {'name': nombre})
    productos = {}
    for clave, nombre in FAMILIAS:
        productos[nombre], _ = _buscar_o_crear(odoo, 'product.product', [['name', '=', nombre]],
                                               {'name': nombre, 'type': 'consu', 'sale_ok': False, 'purchase_ok': False})

    clientes = {}
    for c in datos['clientes']:
        if c['vat']:
            dominio = [['vat', 'in', [c['vat'], 'ES' + c['vat']]]]
        elif c['email']:
            dominio = [['email', '=ilike', c['email']], ['name', '=ilike', c['name']], ['user_ids', '=', False]]
        else:
            dominio = [['name', '=', c['name']], ['phone', '=', c['phone']]]
        valores = {k: c[k] for k in ('name', 'is_company', 'email', 'phone', 'street', 'zip', 'city', 'comment') if c[k] not in ('', None)}
        if c['vat']:
            valores['vat'] = c['vat']
        if espana:
            valores['country_id'] = espana[0]['id']
        clientes[c['id']], nuevo = _buscar_o_crear(odoo, 'res.partner', dominio, valores)
        resumen['clientes_nuevos'] += nuevo

    for o in datos['ordenes']:
        existente = odoo('repair.order', 'search_read', domain=[['name', '=', o['codigo']]], fields=['id'], limit=1)
        if existente:
            resumen['ordenes_existentes'] += 1
            resumen['ordenes'][o['codigo']] = (existente[0]['id'], 'ya estaba, no se duplica')
            continue
        nuevo = odoo('repair.order', 'create', vals_list=[{
            'name': o['codigo'], 'partner_id': clientes[o['cliente']], 'product_id': productos[o['producto']],
            'tag_ids': [[6, 0, [etiquetas[e] for e in o['etiquetas']]]], 'under_warranty': False, 'internal_notes': o['notas'],
        }])[0]
        resumen['ordenes_nuevas'] += 1
        resumen['ordenes'][o['codigo']] = (nuevo, 'creada')

    # Vehículo en Propiedades y fotos como adjuntos, también en las órdenes que ya existían.
    avisos = list(datos['avisos'])
    if datos['ordenes']:
        _preparar_propiedades(odoo, resumen['ordenes'][datos['ordenes'][0]['codigo']][0])
    for o in datos['ordenes']:
        numero, estado = resumen['ordenes'][o['codigo']]
        if o['vehiculo']:
            odoo('repair.order', 'write', ids=[numero], vals={'repair_properties': o['vehiculo']})
        fotos = _subir_adjuntos(odoo, numero, adjuntos / o['codigo'], avisos) if adjuntos else 0
        resumen['fotos_nuevas'] += fotos
        extra = (' · vehículo' if o['vehiculo'] else '') + (f' · {fotos} foto(s) nuevas' if fotos else '')
        escribir(f'  {o["codigo"]}  →  orden {numero}: {estado}{extra}')
    escribir(f'Clientes nuevos: {resumen["clientes_nuevos"]}. Órdenes nuevas: {resumen["ordenes_nuevas"]}. '
             f'Ya existían: {resumen["ordenes_existentes"]}. Fotos nuevas: {resumen["fotos_nuevas"]}. Llamadas a Odoo: {odoo.llamadas}.')
    for aviso in avisos:
        escribir(f'Aviso: {aviso}')
    return resumen


# ---------------------------------------------------------------- línea de órdenes

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Prueba técnica de Odoo con los archivos de la bandeja.')
    usos = parser.add_subparsers(dest='uso', required=True)
    c = usos.add_parser('convertir', help='prepara los archivos para importar en Odoo')
    c.add_argument('archivos', nargs='+', type=Path)
    c.add_argument('--salida', type=Path, default=Path('importar-en-odoo'))
    k = usos.add_parser('conectar', help='crea clientes y órdenes por la conexión JSON-2')
    k.add_argument('archivos', nargs='+', type=Path)
    k.add_argument('--url', required=True, help='por ejemplo https://laboratorio-prueba.odoo.com')
    k.add_argument('--db', default='', help='nombre de la base de datos, si Odoo lo pide')
    k.add_argument('--adjuntos', type=Path, help='carpeta con una subcarpeta por pieza (SOL-...-P1) con sus fotos')
    for sub in (c, k):
        sub.add_argument('--datos-reales-aprobados', action='store_true',
                         help='solo si la dirección ha aprobado usar datos reales')
    args = parser.parse_args(argv)
    try:
        filas = leer_bandeja(args.archivos)
        comprobar_datos_inventados(filas, args.datos_reales_aprobados)
        if args.uso == 'convertir':
            convertir(filas, args.salida)
            print((args.salida / 'informe.txt').read_text(encoding='utf-8'), end='')
        else:
            clave = getpass.getpass('Clave de acceso de Odoo (no se ve al escribirla): ').strip()
            if not clave:
                raise Parada('No se ha escrito ninguna clave.')
            if args.adjuntos and not args.adjuntos.is_dir():
                raise Parada(f'No existe la carpeta de adjuntos {args.adjuntos}.')
            conectar(filas, Odoo(args.url, clave, args.db), adjuntos=args.adjuntos)
        return 0
    except Parada as problema:
        print(f'Parado: {problema}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
