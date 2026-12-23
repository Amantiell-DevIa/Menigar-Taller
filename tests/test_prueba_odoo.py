"""The Odoo test tool, run against the inbox CSV format and a fake Odoo 19 JSON-2 server."""
import base64
import csv
import hashlib
import io
import json
import re
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import prueba_odoo as odoo  # noqa: E402

CLAVE = 'clave-de-prueba-que-no-debe-salir'


def bandeja(*filas):
    """An inbox CSV exactly as backend/OdooConnector.php writes it: BOM, semicolons, every cell quoted."""
    def celda(valor):
        valor = str(valor)
        if re.match(r'^[=+\-@]', valor):
            valor = "'" + valor
        return '"' + valor.replace('"', '""') + '"'
    lineas = [';'.join(celda(c) for c in odoo.COLUMNAS_BANDEJA)]
    for fila in filas:
        lineas.append(';'.join(celda(fila.get(c, '')) for c in odoo.COLUMNAS_BANDEJA))
    return '﻿' + '\r\n'.join(lineas) + '\r\n'


def pieza(codigo, **extra):
    base = {
        'Codigo_Pieza': codigo, 'Solicitud_Web': codigo.rsplit('-P', 1)[0], 'Pieza_N': codigo.rsplit('-P', 1)[1],
        'Modalidad': 'Envío de pieza', 'Tipo_Cliente': 'Taller o empresa', 'Cliente_Razon_Social': 'Taller Inventado Norte S.L.',
        'Persona_Contacto': 'Persona Inventada', 'NIF_CIF': 'B00000000', 'Telefono': '600 111 222', 'Email': 'taller@example.invalid',
        'Direccion': 'Calle Inventada 12', 'CP': '28100', 'Localidad': 'Alcobendas', 'Vehiculo_Marca': 'Volkswagen',
        'Vehiculo_Modelo': 'Golf VII', 'Matricula': '0000 AAA', 'Bastidor_VIN': 'WVWZZZINVENTADO01', 'Pieza_Familia': 'ABS y ESP',
        'Referencia_Declarada_Cliente': '1K0 907 379 AD', 'Referencia_Confirmada_Tecnico': '1K0 907 379 AD',
        'Sintomas_Cliente': 'Testigo de ABS encendido fijo.', 'Adjuntos_N': '2', 'Estado_Recepcion': 'Pendiente de llegada',
    }
    base.update(extra)
    return base


class FakeOdoo(BaseHTTPRequestHandler):
    """Just enough of /json/2/<model>/<method> for the tool: search_read, search_count and create."""
    datos: dict = {}
    vistas: list = []
    campos_adjunto = {'datas': {'type': 'binary'}}
    recomprime = True

    def log_message(self, *args):
        pass

    def responder(self, estado, cuerpo):
        datos = json.dumps(cuerpo).encode()
        self.send_response(estado)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(datos)))
        self.end_headers()
        self.wfile.write(datos)

    @staticmethod
    def cumple(registro, dominio):
        for campo, operador, valor in dominio:
            actual = registro.get(campo)
            if operador == '=' and valor is not False and actual != valor:
                return False
            if operador == '=ilike' and str(actual or '').lower() != str(valor).lower():
                return False
            if operador == 'in' and actual not in valor:
                return False
            if operador == '=' and valor is False and actual not in (False, None, []):
                return False
        return True

    def do_POST(self):
        cuerpo = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        FakeOdoo.vistas.append((self.path, dict(self.headers), cuerpo))
        if self.headers.get('Authorization') != f'bearer {CLAVE}':
            return self.responder(401, {'name': 'werkzeug.exceptions.Unauthorized', 'message': 'Invalid apikey'})
        if not self.headers.get('Content-Type', '').startswith('application/json'):
            return self.responder(415, {'name': 'UnsupportedMediaType', 'message': 'json only'})
        _, _, _, modelo, metodo = self.path.split('/')
        tabla = FakeOdoo.datos.setdefault(modelo, [])
        if metodo == 'fields_get':
            campos = getattr(FakeOdoo, 'campos_por_modelo', {}).get(modelo, FakeOdoo.campos_adjunto)
            return self.responder(200, {k: v for k, v in campos.items() if k in cuerpo.get('allfields', [k])})
        # Like Odoo: a value that is not in a selection field's list is refused, and the whole record with it.
        for valores in cuerpo.get('vals_list', []) + [cuerpo.get('vals', {})]:
            for campo, valor in valores.items():
                lista = getattr(FakeOdoo, 'campos_por_modelo', {}).get(modelo, {}).get(campo, {}).get('selection')
                if lista and valor not in [opcion[0] for opcion in lista]:
                    return self.responder(500, {'name': 'builtins.ValueError', 'message': f'Wrong value for {modelo}.{campo}: {valor!r}'})
        if metodo == 'message_post':
            mensajes = FakeOdoo.datos.setdefault('mail.message', [])
            mensajes.append({'id': 5000 + len(mensajes), 'model': modelo, 'res_id': cuerpo['ids'][0], 'reply_to': '"MENIGAR" <catchall@empresa-de-prueba.odoo.com>',
                             **{k: v for k, v in cuerpo.items() if k != 'ids'}})
            return self.responder(200, [mensajes[-1]['id']])
        if metodo == 'write':
            for registro in tabla:
                if registro['id'] in cuerpo['ids']:
                    registro.update(cuerpo['vals'])
            return self.responder(200, True)
        if metodo == 'create':
            ids = []
            for valores in cuerpo['vals_list']:
                registro = {'id': sum(len(t) for t in FakeOdoo.datos.values()) + 1, **valores}
                if modelo == 'repair.order':
                    registro.setdefault('picking_type_id', [7, 'Almacén: Reparaciones'])
                if modelo == 'ir.attachment':
                    contenido = base64.b64decode(valores.get('raw') or valores.get('datas') or '')
                    # Odoo makes large photos smaller, unless the request asks for the file as it is.
                    if FakeOdoo.recomprime and not cuerpo.get('context', {}).get('image_no_postprocess'):
                        contenido = b'recomprimida ' + contenido
                    registro.update(file_size=len(contenido), checksum=hashlib.sha1(contenido).hexdigest())
                tabla.append(registro)
                ids.append(registro['id'])
            return self.responder(200, ids)
        encontrados = [r for r in tabla if self.cumple(r, cuerpo.get('domain', []))]
        if metodo == 'search_count':
            return self.responder(200, len(encontrados))
        if metodo == 'search_read':
            encontrados = encontrados[:cuerpo['limit']] if cuerpo.get('limit') else encontrados
            return self.responder(200, [{k: r.get(k) for k in ['id', *cuerpo.get('fields', [])]} for r in encontrados])
        return self.responder(404, {'name': 'odoo.exceptions.MissingError', 'message': 'no method'})


class TestBandejaYConversion(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def archivo(self, nombre, *filas):
        ruta = self.dir / nombre
        ruta.write_text(bandeja(*filas), encoding='utf-8')
        return ruta

    def test_columns_match_the_php_export(self):
        php = (ROOT / 'backend/OdooConnector.php').read_text(encoding='utf-8')
        bloque = re.search(r'\$headers = \[(.*?)\];', php, re.S).group(1)
        self.assertEqual(re.findall(r"'([^']+)'", bloque), odoo.COLUMNAS_BANDEJA)

    def test_families_match_the_form_catalogue(self):
        catalogo = (ROOT / 'data/catalogo-v2.js').read_text(encoding='utf-8')
        familias = json.loads(re.search(r'window\.MENIGAR_FAMILIES = (\[.*?\]);', catalogo).group(1))
        self.assertEqual([(f['key'], f['name']) for f in familias], odoo.FAMILIAS[:-1])

    def test_reads_the_inbox_file_and_undoes_the_excel_protection(self):
        ruta = self.archivo('a.csv', pieza('SOL-1-P1', Codigos_DTC='-01130', Sintomas_Cliente='Línea 1 | Línea 2'))
        fila = odoo.leer_bandeja([ruta, ruta])[0]
        self.assertEqual(fila['Codigos_DTC'], '-01130')
        self.assertEqual(len(odoo.leer_bandeja([ruta, ruta])), 1)

    def test_rejects_a_file_that_is_not_from_the_inbox(self):
        ruta = self.dir / 'otro.csv'
        ruta.write_text('nombre;correo\nA;b\n', encoding='utf-8')
        with self.assertRaises(odoo.Parada):
            odoo.leer_bandeja([ruta])

    def test_spanish_tax_ids(self):
        self.assertEqual(odoo.nif_valido('B00000000'), 'B00000000')
        self.assertEqual(odoo.nif_valido('es 12345678-z'), '12345678Z')
        self.assertEqual(odoo.nif_valido('X1234567L'), 'X1234567L')
        self.assertEqual(odoo.nif_valido('A58818501'), 'A58818501')
        self.assertIsNone(odoo.nif_valido('12345678A'))
        self.assertIsNone(odoo.nif_valido('B00000001'))
        self.assertIsNone(odoo.nif_valido('cualquier cosa'))

    def test_only_invented_data_unless_approved(self):
        filas = odoo.leer_bandeja([self.archivo('a.csv', pieza('SOL-1-P1', Email='alguien@gmail.com'))])
        with self.assertRaises(odoo.Parada) as parada:
            odoo.comprobar_datos_inventados(filas, aprobado=False)
        self.assertIn('SOL-1', str(parada.exception))
        odoo.comprobar_datos_inventados(filas, aprobado=True)

    def test_conversion_files_for_the_import_screen(self):
        filas = odoo.leer_bandeja([
            self.archivo('a.csv', pieza('SOL-1-P1'), pieza('SOL-1-P2', Pieza_Familia='Cuadros de instrumentos', Referencia_Declarada_Cliente='Sin identificar')),
            self.archivo('b.csv', pieza('SOL-2-P1', Modalidad='Consulta', Tipo_Cliente='Particular', Cliente_Razon_Social='Cliente Inventada',
                                        NIF_CIF='12345678A', Email='cliente@example.invalid', Pieza_Familia='Algo raro', Persona_Contacto='')),
            self.archivo('c.csv', pieza('SOL-3-P1', Cliente_Razon_Social='Otro nombre del mismo NIF')),
        ])
        datos = odoo.convertir(filas, self.dir / 'importar')
        leer = lambda nombre: list(csv.DictReader(io.StringIO((self.dir / 'importar' / nombre).read_text(encoding='utf-8-sig'))))
        contactos, ordenes = leer('3-contactos.csv'), leer('4-ordenes-de-reparacion.csv')
        self.assertEqual(len(leer('1-productos.csv')), len(odoo.FAMILIAS) + len(odoo.SERVICIOS))
        self.assertEqual([c['name'] for c in contactos], ['Taller Inventado Norte S.L.', 'Cliente Inventada'])
        self.assertEqual(contactos[0]['vat'], 'B00000000')
        self.assertEqual(contactos[0]['company_type'], 'company')
        self.assertEqual(contactos[1]['company_type'], 'person')
        self.assertEqual(contactos[1]['vat'], '')
        self.assertEqual(contactos[1]['country_id/id'], 'base.es')
        self.assertEqual(len(ordenes), 4)
        self.assertEqual(ordenes[0]['id'], 'menigar_pieza_sol_1_p1')
        self.assertEqual(ordenes[0]['partner_id/id'], contactos[0]['id'])
        self.assertEqual(ordenes[1]['product_id'], 'Cuadros de instrumentos')
        self.assertEqual(ordenes[2]['product_id'], 'Otro componente')
        self.assertEqual(ordenes[2]['tag_ids/id'], 'menigar_etiqueta_web,menigar_etiqueta_consulta')
        self.assertEqual(ordenes[3]['partner_id/id'], contactos[0]['id'])
        self.assertIn('<strong>Código de pieza:</strong> SOL-1-P1', ordenes[0]['internal_notes'])
        self.assertIn('<strong>Matrícula:</strong> 0000 AAA', ordenes[0]['internal_notes'])
        self.assertIn('NIF no válido, sin pasar a la ficha:</strong> 12345678A', ordenes[2]['internal_notes'])
        self.assertNotIn('Referencia comprobada', ordenes[0]['internal_notes'])
        avisos = ' '.join(datos['avisos'])
        self.assertIn('12345678A', avisos)
        self.assertIn('Algo raro', avisos)
        self.assertIn('Otro nombre del mismo NIF', avisos)
        self.assertIn('Avisos:', (self.dir / 'importar/informe.txt').read_text(encoding='utf-8'))

    def test_notes_escape_html(self):
        filas = odoo.leer_bandeja([self.archivo('a.csv', pieza('SOL-1-P1', Sintomas_Cliente='<script>x</script> & más'))])
        notas = odoo.preparar(filas)['ordenes'][0]['notas']
        self.assertIn('&lt;script&gt;x&lt;/script&gt; &amp; más', notas)
        self.assertNotIn('<script>', notas)


class TestConexion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.servidor = ThreadingHTTPServer(('127.0.0.1', 0), FakeOdoo)
        threading.Thread(target=cls.servidor.serve_forever, daemon=True).start()
        cls.url = f'http://127.0.0.1:{cls.servidor.server_address[1]}'

    @classmethod
    def tearDownClass(cls):
        cls.servidor.shutdown()
        cls.servidor.server_close()

    def setUp(self):
        FakeOdoo.datos = {'res.company': [{'id': 1, 'name': 'Laboratorio de prueba'}], 'res.country': [{'id': 68, 'code': 'ES'}],
                          'repair.order': [], 'stock.picking.type': [{'id': 7, 'repair_properties_definition': [
                              {'name': 'a1b2', 'string': 'Prioridad interna', 'type': 'char'}]}]}
        FakeOdoo.vistas = []
        FakeOdoo.campos_adjunto = {'datas': {'type': 'binary'}}
        self.tmp = tempfile.TemporaryDirectory()
        ruta = Path(self.tmp.name) / 'a.csv'
        ruta.write_text(bandeja(pieza('SOL-1-P1'), pieza('SOL-1-P2', Pieza_Familia='Cuadros de instrumentos'),
                                pieza('SOL-2-P1', Modalidad='Consulta', NIF_CIF='', Email='cliente@example.invalid',
                                      Cliente_Razon_Social='Cliente Inventada', Tipo_Cliente='Particular')), encoding='utf-8')
        self.filas = odoo.leer_bandeja([ruta])

    def tearDown(self):
        self.tmp.cleanup()

    def test_creates_one_order_per_piece_named_with_its_code_and_never_duplicates(self):
        salida = []
        primera = odoo.conectar(self.filas, odoo.Odoo(self.url, CLAVE, 'laboratorio-prueba'), salida.append)
        self.assertEqual((primera['clientes_nuevos'], primera['ordenes_nuevas'], primera['ordenes_existentes']), (2, 3, 0))
        ordenes = FakeOdoo.datos['repair.order']
        self.assertEqual([o['name'] for o in ordenes], ['SOL-1-P1', 'SOL-1-P2', 'SOL-2-P1'])
        socios = {p['id']: p for p in FakeOdoo.datos['res.partner']}
        self.assertEqual(socios[ordenes[0]['partner_id']]['vat'], 'B00000000')
        self.assertEqual(socios[ordenes[0]['partner_id']]['country_id'], 68)
        self.assertEqual(ordenes[0]['partner_id'], ordenes[1]['partner_id'])
        self.assertNotEqual(ordenes[0]['partner_id'], ordenes[2]['partner_id'])
        productos = {p['id']: p['name'] for p in FakeOdoo.datos['product.product']}
        self.assertEqual(productos[ordenes[1]['product_id']], 'Cuadros de instrumentos')
        etiquetas = {t['id']: t['name'] for t in FakeOdoo.datos['repair.tags']}
        self.assertEqual([etiquetas[i] for i in ordenes[2]['tag_ids'][0][2]], ['Solicitud web', 'Consulta previa'])
        self.assertIn('Conectado con Odoo: Laboratorio de prueba', salida[0])

        segunda = odoo.conectar(self.filas, odoo.Odoo(self.url, CLAVE, 'laboratorio-prueba'), lambda _: None)
        self.assertEqual((segunda['clientes_nuevos'], segunda['ordenes_nuevas'], segunda['ordenes_existentes']), (0, 0, 3))
        self.assertEqual(len(FakeOdoo.datos['repair.order']), 3)
        self.assertEqual(len(FakeOdoo.datos['product.product']), len(odoo.FAMILIAS))

    def test_vehicle_goes_to_properties_and_photos_to_attachments_once(self):
        carpeta = Path(self.tmp.name) / 'adjuntos'
        (carpeta / 'SOL-1-P1').mkdir(parents=True)
        (carpeta / 'SOL-1-P1' / 'etiqueta.jpg').write_bytes(b'foto inventada')
        (carpeta / 'SOL-1-P1' / '.DS_Store').write_bytes(b'x')
        (carpeta / 'SOL-1-P1' / 'enorme.pdf').write_bytes(b'0' * (odoo.TOPE_ADJUNTO + 1))
        salida = []
        primera = odoo.conectar(self.filas, odoo.Odoo(self.url, CLAVE), salida.append, adjuntos=carpeta)
        definicion = FakeOdoo.datos['stock.picking.type'][0]['repair_properties_definition']
        self.assertEqual(definicion[0]['name'], 'a1b2')
        self.assertEqual([d['name'] for d in definicion[1:]], [n for n, _, _ in odoo.PROPIEDADES])
        orden = FakeOdoo.datos['repair.order'][0]
        self.assertEqual(orden['repair_properties']['menigar_matricula'], '0000 AAA')
        self.assertEqual(orden['repair_properties']['menigar_bastidor'], 'WVWZZZINVENTADO01')
        adjuntos = FakeOdoo.datos['ir.attachment']
        self.assertEqual([(a['name'], a['res_model'], a['res_id'], a['mimetype']) for a in adjuntos],
                         [('etiqueta.jpg', 'repair.order', orden['id'], 'image/jpeg')])
        self.assertEqual(primera['fotos_nuevas'], 1)
        self.assertEqual(adjuntos[0]['datas'], 'Zm90byBpbnZlbnRhZGE=')
        self.assertTrue(any('enorme.pdf' in linea for linea in salida))

        segunda = odoo.conectar(self.filas, odoo.Odoo(self.url, CLAVE), lambda _: None, adjuntos=carpeta)
        self.assertEqual(segunda['fotos_nuevas'], 0)
        self.assertEqual(len(FakeOdoo.datos['ir.attachment']), 1)
        self.assertEqual(len(FakeOdoo.datos['stock.picking.type'][0]['repair_properties_definition']), 1 + len(odoo.PROPIEDADES))

    def test_photos_use_raw_on_odoo_online_19_3(self):
        FakeOdoo.campos_adjunto = {}
        carpeta = Path(self.tmp.name) / 'adjuntos'
        (carpeta / 'SOL-1-P1').mkdir(parents=True)
        (carpeta / 'SOL-1-P1' / 'etiqueta.webp').write_bytes(b'foto inventada')
        odoo.conectar(self.filas, odoo.Odoo(self.url, CLAVE), lambda _: None, adjuntos=carpeta)
        adjunto = FakeOdoo.datos['ir.attachment'][0]
        self.assertNotIn('datas', adjunto)
        self.assertEqual(adjunto['raw'], 'Zm90byBpbnZlbnRhZGE=')
        self.assertEqual(adjunto['mimetype'], 'image/webp')

    def test_requests_follow_the_json2_format(self):
        odoo.conectar(self.filas, odoo.Odoo(self.url, CLAVE, 'laboratorio-prueba'), lambda _: None)
        ruta, cabeceras, cuerpo = FakeOdoo.vistas[0]
        self.assertEqual(ruta, '/json/2/res.company/search_read')
        self.assertEqual(cabeceras['Authorization'], f'bearer {CLAVE}')
        self.assertEqual(cabeceras['X-Odoo-Database'], 'laboratorio-prueba')
        self.assertTrue(cabeceras['Content-Type'].startswith('application/json'))
        creaciones = [c for r, _, c in FakeOdoo.vistas if r == '/json/2/repair.order/create']
        self.assertTrue(all(len(c['vals_list']) == 1 for c in creaciones))

    def test_wrong_key_stops_with_a_plain_message_and_never_prints_the_key(self):
        salida, errores = io.StringIO(), io.StringIO()
        ruta = Path(self.tmp.name) / 'a.csv'
        with mock.patch('getpass.getpass', return_value='otra-clave-secreta'), redirect_stdout(salida), redirect_stderr(errores):
            codigo = odoo.main(['conectar', str(ruta), '--url', self.url])
        self.assertEqual(codigo, 1)
        self.assertIn('no acepta la clave', errores.getvalue())
        self.assertNotIn('otra-clave-secreta', salida.getvalue() + errores.getvalue())
        self.assertEqual(FakeOdoo.datos['repair.order'], [])

    def test_full_run_from_the_command_line(self):
        salida = io.StringIO()
        ruta = Path(self.tmp.name) / 'a.csv'
        with mock.patch('getpass.getpass', return_value=CLAVE), redirect_stdout(salida):
            codigo = odoo.main(['conectar', str(ruta), '--url', self.url])
        self.assertEqual(codigo, 0)
        self.assertIn('SOL-1-P1', salida.getvalue())
        self.assertNotIn(CLAVE, salida.getvalue())

    def test_refuses_plain_http_outside_this_computer(self):
        for url in ('http://empresa.odoo.com', 'ftp://empresa.odoo.com', 'https://usuario:clave@empresa.odoo.com', 'https://'):
            with self.assertRaises(odoo.Parada, msg=url):
                odoo.Odoo(url, CLAVE)
        self.assertEqual(odoo.Odoo('https://empresa.odoo.com/odoo/action-1', CLAVE).base, 'https://empresa.odoo.com')


if __name__ == '__main__':
    unittest.main()
