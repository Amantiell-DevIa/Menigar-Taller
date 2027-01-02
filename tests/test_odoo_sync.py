"""The form's Odoo connector, run end to end: a real form submission on the PHP backend
reaches a fake Odoo 19 JSON-2 server (tests/test_prueba_odoo.FakeOdoo)."""
from concurrent.futures import ThreadPoolExecutor
import base64
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))
import test_php_intake as base  # noqa: E402
from test_prueba_odoo import CLAVE, FakeOdoo  # noqa: E402
from test_php_intake import ABS_ANSWERS  # noqa: E402


@unittest.skipUnless(Path(base.PHP).is_file(), 'Set MENIGAR_PHP to a PHP 8.3 runtime')
class OdooSyncTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.odoo = ThreadingHTTPServer(('127.0.0.1', 0), FakeOdoo)
        threading.Thread(target=cls.odoo.serve_forever, daemon=True).start()
        cls.temp = tempfile.TemporaryDirectory(prefix='menigar-odoo-tests-')
        cls.key = Path(cls.temp.name) / 'odoo-clave.txt'
        cls.key.write_text(CLAVE + '\n')
        # The PHP sandbox blocks all outbound connections; this test needs one to the fake Odoo.
        cls.sandbox, base.SANDBOX = base.SANDBOX, Path('/nonexistent')
        service = base.Service(cls.temp.name)
        service.config['odoo'] = {'url': f'http://127.0.0.1:{cls.odoo.server_address[1]}', 'keyFile': str(cls.key),
                                  'allowedEmails': ['probador-ficticio@gmail.com'], 'allowedDomains': ['menigar.com'],
                                  'testTag': 'PRUEBA formulario'}
        service.write_config()
        cls.service = service

    @classmethod
    def tearDownClass(cls):
        base.SANDBOX = cls.sandbox
        cls.service.stop()
        cls.odoo.shutdown()
        cls.odoo.server_close()
        cls.temp.cleanup()

    def setUp(self):
        FakeOdoo.datos = {'res.company': [{'id': 1, 'name': 'Laboratorio de prueba'}], 'res.country': [{'id': 68, 'code': 'ES'}],
                          'res.lang': [{'id': 3, 'code': 'es_ES', 'active': True}], 'repair.order': [],
                          'res.country.state': [{'id': 446, 'country_id.code': 'ES', 'code': 'M'}, {'id': 418, 'country_id.code': 'ES', 'code': 'AL'}], 'stock.picking.type': [{'id': 7, 'repair_properties_definition': []}]}
        FakeOdoo.campos_adjunto = {}
        # Custom fields created in Odoo for the piece questions (only some of them, on purpose).
        FakeOdoo.campos_por_modelo = {'repair.order': {'x_menigar_tipo': {'type': 'char'}, 'x_menigar_abs_frena': {'type': 'selection'},
                                                       'x_menigar_referencia': {'type': 'char'}, 'x_menigar_averia': {'type': 'text'}, 'x_menigar_codigo_averia': {'type': 'char'}, 'x_menigar_vehiculo_id': {'type': 'many2one'}, 'x_menigar_vehiculo': {'type': 'char'},
                                                       'x_menigar_abs_fuga': {'type': 'selection'}, 'x_menigar_direccion_envio_id': {'type': 'many2one'}}}
        FakeOdoo.vistas = []
        self.key.write_text(CLAVE + '\n')
        self.client = base.Client(self.service)

    def staff(self):
        return {'Authorization': 'Basic ' + base64.b64encode(('test-staff:' + self.service.password).encode()).decode()}

    def submit(self, email='taller@example.invalid', tax_id='B00000000', weight=0, answers=ABS_ANSWERS, finish=True, expected=201, intent='repair', **customer):
        pdf = b'%PDF-1.4\n% isolated test\n' + (b'%' + b'0' * weight + b'\n' if weight else b'') + b'%%EOF'
        png = base.TestFormForTheTeamTests.tiny_png()
        unit = {'componentKey': 'abs', 'componentName': 'ABS y ESP', 'reference': '1K0 907 379 AD', 'manufacturer': 'ATE',
                'symptoms': 'Testigo de ABS encendido fijo.', 'accessories': 'Sin soporte', 'dtc': '01276 C101E', 'answers': answers,
                'attachments': [{'uploadKey': 'u0a0', 'name': 'etiqueta.pdf', 'mime': 'application/pdf', 'size': len(pdf)}]}
        payload = {'idempotencyKey': uuid.uuid4().hex, 'intent': intent,
                   'customer': {'type': 'taller', 'name': 'Taller Inventado Norte S.L.', 'contact': 'Persona Inventada', 'email': email,
                                'phone': '600 111 222', 'taxId': tax_id, 'address': 'Calle Inventada 12', 'city': 'Alcobendas',
                                'postalCode': '28100', 'country': 'España', **customer},
                   'vehicle': {'brand': 'Volkswagen', 'model': 'Golf VII', 'plate': '0000 AAA', 'vin': 'WVWZZZINVENTADO01', 'year': '2016'},
                   'units': [unit, {**unit, 'componentKey': 'cuadro', 'componentName': 'Cuadros de instrumentos', 'reference': '', 'unknownReference': True,
                                    'answers': {}, 'attachments': [{'uploadKey': 'u1a0', 'name': 'etiqueta-cuadro.png', 'mime': 'image/png', 'size': len(png)}]}],
                   'acceptance': {'privacyRead': True, 'conditionsRead': True, 'version': 'test-v1'}}
        status, saved, _ = self.client.submit(payload, [('u0a0', 'etiqueta.pdf', 'application/pdf', pdf), ('u1a0', 'etiqueta-cuadro.png', 'image/png', png)], finish=finish)
        self.assertEqual(status, expected, saved)
        if expected != 201: return saved['error']
        self.saved, self.receipt = saved, saved['requestId']
        return saved['reference']

    def database(self, sql, *values):
        with sqlite3.connect(Path(self.service.config['dataDir']) / 'solicitudes.sqlite3') as db:
            return db.execute(sql, values).fetchall()

    def configure(self, **changes):
        """Settings for one test only: configure(mode=…, odoo={…}); the usual ones come back when it ends."""
        original = json.loads(json.dumps(self.service.config))
        def back():
            self.service.config.clear(); self.service.config.update(original); self.service.write_config()
        self.addCleanup(back)
        for name, value in changes.items():
            self.service.config[name] = {**self.service.config[name], **value} if isinstance(value, dict) else value
        self.service.write_config()

    def scheduled(self):
        """bin/odoo-sync.php, as the scheduled task runs it."""
        result = self.service.cli('odoo-sync.php')
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def copies(self, reference):
        return sorted(path.name for path in (Path(self.service.config['dataDir']) / 'uploads' / reference).glob('*.bin'))

    def sent_days_ago(self, reference, days):
        self.database('UPDATE odoo_sync SET synced_at=? WHERE request_reference=?',
                      time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() - days * 86400)), reference)

    def customer_mail(self, reference):
        path = Path(self.service.config['dataDir']) / 'spool' / (reference + '-cliente.json')
        deadline = time.monotonic() + 10
        while not path.exists() and time.monotonic() < deadline: time.sleep(.05)
        return json.loads(path.read_text())

    def sync_row(self, reference, wait_for=None):
        deadline = time.monotonic() + 10
        while True:
            with sqlite3.connect(Path(self.service.config['dataDir']) / 'solicitudes.sqlite3') as db:
                db.row_factory = sqlite3.Row
                row = db.execute('SELECT * FROM odoo_sync WHERE request_reference=?', (reference,)).fetchone()
            if wait_for is None or (row and row['state'] == wait_for) or time.monotonic() > deadline:
                return row
            time.sleep(.1)

    def page(self, reference):
        status, page, _ = self.client.request('/equipo/solicitudes/' + reference, headers=self.staff())
        self.assertEqual(status, 200)
        return page.decode()

    def resend(self, reference):
        form = urllib.parse.urlencode({'csrf': self.client.config['csrfToken']}).encode()
        return self.client.request('/equipo/solicitudes/' + reference + '/odoo', form,
                                   {'Origin': self.service.base, 'Content-Type': 'application/x-www-form-urlencoded', **self.staff()})

    def test_a_submitted_form_becomes_a_customer_and_one_order_per_piece_in_odoo(self):
        reference = self.submit()
        row = self.sync_row(reference, 'sent')
        self.assertEqual(row['state'], 'sent', row['last_error'] if row else 'sin fila')
        orders = FakeOdoo.datos['repair.order']
        self.assertEqual([o['name'] for o in orders], [reference + '-P1', reference + '-P2'])
        partner = FakeOdoo.datos['res.partner'][0]
        self.assertEqual((partner['name'], partner['vat'], partner['is_company'], partner['country_id']),
                         ('Taller Inventado Norte S.L.', 'B00000000', True, 68))
        self.assertEqual(orders[0]['partner_id'], partner['id'])
        self.assertEqual(partner['lang'], 'es_ES')
        self.assertEqual(orders[0]['repair_properties']['menigar_matricula'], '0000 AAA')
        self.assertIn('<strong>Qué ocurre:</strong> Testigo de ABS', orders[0]['internal_notes'])
        self.assertIn('<strong>Referencia que indica el cliente:</strong> Sin identificar', orders[1]['internal_notes'])
        # 1 Jan 2027: the conditions are accepted in the form; the order says when, and the request keeps the text.
        for order in orders:
            self.assertRegex(order['internal_notes'], r'<strong>Condiciones de envío y reparación:</strong> Aceptadas en la web el \d\d/\d\d/\d{4} \d\d:\d\d \(versión test-v1\)')
        kept = json.loads(self.database('SELECT payload FROM requests WHERE reference=?', reference)[0][0])['acceptance']
        self.assertEqual((kept['conditionsRead'], kept['version'], len(kept['text'])), (True, 'test-v1', 3))
        products = {p['id']: p['name'] for p in FakeOdoo.datos['product.product']}
        self.assertEqual(products[orders[1]['product_id']], 'Cuadros de instrumentos')
        attachments = FakeOdoo.datos['ir.attachment']
        self.assertEqual([(a['name'], a['res_id'], a['mimetype']) for a in attachments],
                         [('etiqueta.pdf', orders[0]['id'], 'application/pdf'), ('etiqueta-cuadro.png', orders[1]['id'], 'image/png')])
        # The piece's questions: in the notes always, and in the custom fields that exist in Odoo.
        self.assertIn('<strong>¿Frena el coche correctamente?:</strong> No', orders[0]['internal_notes'])
        self.assertEqual((orders[0]['x_menigar_tipo'], orders[0]['x_menigar_abs_frena'], orders[0]['x_menigar_abs_fuga']), ('abs', 'no', 'no'))
        self.assertNotIn('x_menigar_abs_testigo', orders[0])
        self.assertEqual(orders[1]['x_menigar_tipo'], 'cuadro')
        self.assertEqual((orders[0]['x_menigar_referencia'], orders[1]['x_menigar_referencia']), ('1K0 907 379 AD', 'Sin identificar (foto de la etiqueta)'))
        self.assertEqual(orders[0]['x_menigar_averia'], 'Testigo de ABS encendido fijo.')
        self.assertEqual(orders[0]['x_menigar_codigo_averia'], '01276 C101E')
        # The list «Vehículos» (30 Nov 2026): one vehicle for the request, linked to the customer and to every piece.
        vehicle = FakeOdoo.datos['x_menigar_vehiculo'][0]
        self.assertEqual((vehicle['x_matricula'], vehicle['x_bastidor'], vehicle['x_marca'], vehicle['x_modelo'], vehicle['x_partner_id']),
                         ('0000 AAA', 'WVWZZZINVENTADO01', 'Volkswagen', 'Golf VII', partner['id']))
        self.assertEqual({o['x_menigar_vehiculo_id'] for o in orders}, {vehicle['id']})
        self.assertEqual(orders[0]['x_menigar_vehiculo'], 'Volkswagen Golf VII · 0000 AAA · VIN WVWZZZINVENTADO01')
        self.assertNotIn('menigar_anio', orders[0]['repair_properties'])
        self.assertEqual(orders[0]['repair_properties']['menigar_codigo_averia'], '01276 C101E')
        self.assertEqual(base64.b64decode(attachments[0]['raw']), b'%PDF-1.4\n% isolated test\n%%EOF')
        definition = FakeOdoo.datos['stock.picking.type'][0]['repair_properties_definition']
        self.assertEqual([d['name'] for d in definition][:2], ['menigar_marca', 'menigar_modelo'])
        self.assertEqual([d['name'] for d in definition][-2:], ['menigar_km', 'menigar_codigo_averia'])
        tags = {t['id']: t['name'] for t in FakeOdoo.datos['repair.tags']}
        self.assertIn('PRUEBA formulario', [tags[i] for i in orders[0]['tag_ids'][0][2]])
        self.assertTrue(all(h[1].get('Authorization') == f'bearer {CLAVE}' for h in FakeOdoo.vistas))

        page = self.page(reference)
        self.assertIn('En Odoo', page)
        self.assertIn(f'/odoo/repairs/{orders[0]["id"]}', page)
        self.assertIn('Enviada a Odoo', page)

        status, _, _ = self.resend(reference)
        self.assertEqual(status, 200)
        self.assertEqual(len(FakeOdoo.datos['repair.order']), 2)
        self.assertEqual(len(FakeOdoo.datos['ir.attachment']), 2)
        self.assertEqual(len(FakeOdoo.datos['res.partner']), 1)

    def test_real_looking_customers_are_not_sent_to_the_test_odoo(self):
        reference = self.submit(email='alguien@gmail.com')
        time.sleep(.5)
        row = self.sync_row(reference)
        self.assertEqual(row['state'], 'skipped')
        self.assertEqual(FakeOdoo.datos['repair.order'], [])
        self.assertIn('No se envía', self.page(reference))
        reference = self.submit(email='probador-ficticio@gmail.com')
        self.assertEqual(self.sync_row(reference, 'sent')['state'], 'sent')
        # The same tester with a «+tag» (25 Nov 2026), but never a different mailbox.
        reference = self.submit(email='Probador-Ficticio+qa1@gmail.com')
        self.assertEqual(self.sync_row(reference, 'sent')['state'], 'sent')
        reference = self.submit(email='probador-ficticia+qa1@gmail.com')
        time.sleep(.5)
        self.assertEqual(self.sync_row(reference)['state'], 'skipped')
        reference = self.submit(email='Companero@MENIGAR.com')
        self.assertEqual(self.sync_row(reference, 'sent')['state'], 'sent')
        reference = self.submit(email='alguien@nomenigar.com')
        time.sleep(.5)
        self.assertEqual(self.sync_row(reference)['state'], 'skipped')

    def test_a_wrong_key_keeps_the_request_and_the_inbox_button_retries_it(self):
        self.key.write_text('otra-clave-que-odoo-rechaza\n')
        reference = self.submit()
        row = self.sync_row(reference, 'error')
        self.assertEqual(row['state'], 'error')
        self.assertIn('no acepta la clave', row['last_error'])
        self.assertNotIn('otra-clave', row['last_error'])
        self.assertIn('No enviada', self.page(reference))
        self.key.write_text(CLAVE + '\n')
        self.resend(reference)
        self.assertEqual(self.sync_row(reference)['state'], 'sent')
        self.assertEqual(len(FakeOdoo.datos['repair.order']), 2)

    def test_new_contact_data_goes_to_a_contact_inside_the_customer_and_never_overwrites_the_card(self):
        # 25 Nov 2026: a known NIF kept the old card's email, so the service sheet would have gone there.
        card = {'id': 900, 'name': 'Taller Inventado Norte S.L.', 'vat': 'B00000000', 'email': 'antiguo@example.invalid',
                'phone': '600111222', 'street': 'Calle Vieja 1', 'zip': '28100', 'city': 'Alcobendas'}
        FakeOdoo.datos['res.partner'] = [dict(card)]
        reference = self.submit(email='Nuevo+QA@example.invalid')
        self.assertEqual(self.sync_row(reference, 'sent')['state'], 'sent')
        self.assertEqual(FakeOdoo.datos['res.partner'][0], card)
        contact = FakeOdoo.datos['res.partner'][1]
        self.assertEqual((contact['parent_id'], contact['type'], contact['name'], contact['email'], contact['street'], contact['zip']),
                         (900, 'delivery', 'Persona Inventada', 'nuevo+qa@example.invalid', 'Calle Inventada 12', '28100'))
        self.assertEqual({order['partner_id'] for order in FakeOdoo.datos['repair.order']}, {contact['id']})
        # The same person with the same data again: the same contact, not a new one.
        reference = self.submit(email='nuevo+qa@example.invalid')
        self.assertEqual(self.sync_row(reference, 'sent')['state'], 'sent')
        self.assertEqual(len(FakeOdoo.datos['res.partner']), 2)
        self.assertEqual(FakeOdoo.datos['repair.order'][-1]['partner_id'], contact['id'])

    def test_a_different_shipping_address_is_kept_as_a_delivery_address_inside_the_card(self):
        # 9 Dec 2026, the team: the shipping address was only a line in the notes; now it stays on the customer.
        card = {'id': 900, 'name': 'Taller Inventado Norte S.L.', 'vat': 'B00000000', 'email': 'taller@example.invalid',
                'phone': '600111222', 'street': 'Calle Inventada 12', 'zip': '28100', 'city': 'Alcobendas'}
        FakeOdoo.datos['res.partner'] = [dict(card)]
        shipping = {'returnDifferent': True, 'returnAddress': 'Avenida Inventada 5, nave 2', 'returnCity': 'Getafe',
                    'returnPostalCode': '28901', 'returnCountry': 'España'}
        reference = self.submit(**shipping)
        self.assertEqual(self.sync_row(reference, 'sent')['state'], 'sent')
        self.assertEqual(FakeOdoo.datos['res.partner'][0], card)
        delivery = FakeOdoo.datos['res.partner'][1]
        self.assertEqual((delivery['parent_id'], delivery['type'], delivery['street'], delivery['zip'], delivery['city'], delivery['state_id']),
                         (900, 'delivery', 'Avenida Inventada 5, nave 2', '28901', 'Getafe', 446))
        self.assertIn(reference, delivery['comment'])
        self.assertEqual({o['partner_id'] for o in FakeOdoo.datos['repair.order']}, {900})
        self.assertEqual({o['x_menigar_direccion_envio_id'] for o in FakeOdoo.datos['repair.order']}, {delivery['id']})
        self.assertIn('Dirección de envío (distinta de la de facturación):</strong> Avenida Inventada 5', FakeOdoo.datos['repair.order'][0]['internal_notes'])
        # The same address written again is the same delivery address, not a new one.
        reference = self.submit(**{**shipping, 'returnAddress': 'avenida inventada  5, NAVE 2'})
        self.assertEqual(self.sync_row(reference, 'sent')['state'], 'sent')
        self.assertEqual(len(FakeOdoo.datos['res.partner']), 2)
        self.assertEqual(FakeOdoo.datos['repair.order'][-1]['x_menigar_direccion_envio_id'], delivery['id'])
        # Without a different address nothing is added.
        reference = self.submit()
        self.assertEqual(self.sync_row(reference, 'sent')['state'], 'sent')
        self.assertEqual(len(FakeOdoo.datos['res.partner']), 2)
        self.assertNotIn('x_menigar_direccion_envio_id', FakeOdoo.datos['repair.order'][-1])

    def test_a_consultation_followed_by_the_shipment_completes_one_card(self):
        # A consultation asks for no NIF and no address; the shipment that follows brings them (2 Jan 2027).
        self.submit(intent='consultation', tax_id='', address='', city='', postalCode='')
        self.submit()
        (card,) = FakeOdoo.datos['res.partner']
        self.assertEqual((card['vat'], card['street'], card['zip'], card['city']), ('B00000000', 'Calle Inventada 12', '28100', 'Alcobendas'))
        self.assertEqual({order['partner_id'] for order in FakeOdoo.datos['repair.order']}, {card['id']})
        # What the card says is never changed, and with another email nothing is filled in: anyone may know a NIF.
        card.update(street='Calle Antigua 1', phone=False)
        self.submit()
        self.assertEqual((card['street'], card['phone']), ('Calle Antigua 1', '600 111 222'))
        card.update(street=False, zip=False, city=False, phone=False)
        self.submit(email='otra@example.invalid')
        self.assertEqual((card['street'], card['phone']), (False, False))
        self.assertEqual(FakeOdoo.datos['res.partner'][-1]['parent_id'], card['id'])

    def test_the_nif_leads_a_card_without_nif_with_the_same_name_and_email_gets_it(self):
        # 9 Dec 2026, the team: the NIF is what finds and organises a customer. No second card for the same one.
        FakeOdoo.datos['res.partner'] = [{'id': 902, 'name': 'Taller Inventado Norte S.L.', 'email': 'taller@example.invalid', 'is_company': True,
                                          'phone': '600111222', 'street': 'Calle Inventada 12', 'zip': '28100', 'city': 'Alcobendas'}]
        reference = self.submit()
        self.assertEqual(self.sync_row(reference, 'sent')['state'], 'sent')
        self.assertEqual(len(FakeOdoo.datos['res.partner']), 1)
        self.assertEqual((FakeOdoo.datos['res.partner'][0]['vat'], FakeOdoo.datos['res.partner'][0]['is_company']), ('B00000000', True))
        self.assertEqual({o['partner_id'] for o in FakeOdoo.datos['repair.order']}, {902})
        # A card that already has another NIF, or another name, is never given this one.
        FakeOdoo.datos['res.partner'] = [{'id': 903, 'name': 'Taller Inventado Norte S.L.', 'email': 'taller@example.invalid', 'vat': 'A58818501'},
                                         {'id': 904, 'name': 'Otra Persona', 'email': 'taller@example.invalid'}]
        reference = self.submit()
        self.assertEqual(self.sync_row(reference, 'sent')['state'], 'sent')
        self.assertEqual([p.get('vat') for p in FakeOdoo.datos['res.partner']], ['A58818501', None, 'B00000000'])

    def test_the_same_car_written_differently_is_one_vehicle_kept_on_the_company_card(self):
        card = {'id': 900, 'name': 'Taller Inventado Norte S.L.', 'vat': 'B00000000', 'email': 'antiguo@example.invalid',
                'phone': '600111222', 'street': 'Calle Vieja 1', 'zip': '28100', 'city': 'Alcobendas'}
        FakeOdoo.datos['res.partner'] = [dict(card)]
        FakeOdoo.datos['x_menigar_vehiculo'] = [{'id': 700, 'x_matricula': '0000AAA', 'x_partner_id': 900}]
        reference = self.submit(email='nuevo@example.invalid')
        self.assertEqual(self.sync_row(reference, 'sent')['state'], 'sent')
        self.assertEqual(len(FakeOdoo.datos['x_menigar_vehiculo']), 1)
        self.assertEqual({o['x_menigar_vehiculo_id'] for o in FakeOdoo.datos['repair.order']}, {700})
        # A new car for a contact inside the company belongs to the company card.
        FakeOdoo.datos['x_menigar_vehiculo'] = []
        reference = self.submit(email='otro@example.invalid')
        self.assertEqual(self.sync_row(reference, 'sent')['state'], 'sent')
        self.assertEqual(FakeOdoo.datos['x_menigar_vehiculo'][0]['x_partner_id'], 900)
        self.assertEqual(FakeOdoo.datos['x_menigar_vehiculo'][0]['x_matricula'], '0000 AAA')

    def test_a_customer_who_writes_the_same_data_as_the_card_stays_on_the_card(self):
        FakeOdoo.datos['res.partner'] = [{'id': 901, 'name': 'Taller Inventado Norte, S.L.', 'vat': 'ESB00000000', 'email': 'TALLER@example.invalid',
                                          'phone': '+34 600 11 12 22', 'street': 'calle inventada  12', 'zip': '28100', 'city': 'ALCOBENDAS'}]
        reference = self.submit()
        self.assertEqual(self.sync_row(reference, 'sent')['state'], 'sent')
        self.assertEqual(len(FakeOdoo.datos['res.partner']), 1)
        self.assertEqual({order['partner_id'] for order in FakeOdoo.datos['repair.order']}, {901})

    def test_an_email_alone_never_attaches_the_order_to_someone_else(self):
        FakeOdoo.datos['res.partner'] = [{'id': 900, 'name': 'Usuario interno', 'email': 'taller@example.invalid', 'user_ids': [2]}]
        reference = self.submit(tax_id='B00000001')  # no válido: se busca por correo
        self.assertEqual(self.sync_row(reference, 'sent')['state'], 'sent')
        order = FakeOdoo.datos['repair.order'][0]
        self.assertNotEqual(order['partner_id'], 900)
        self.assertEqual(len(FakeOdoo.datos['res.partner']), 2)

    def test_an_invalid_tax_id_goes_to_the_notes_not_to_the_customer(self):
        reference = self.submit(tax_id='B00000001')
        self.assertEqual(self.sync_row(reference, 'sent')['state'], 'sent')
        self.assertNotIn('vat', FakeOdoo.datos['res.partner'][0])
        self.assertIn('NIF no válido, sin pasar a la ficha:</strong> B00000001', FakeOdoo.datos['repair.order'][0]['internal_notes'])

    def test_a_careless_customer_is_tidied_without_guessing(self):
        payload = {'idempotencyKey': uuid.uuid4().hex, 'intent': 'repair',
                   'customer': {'type': 'particular', 'name': 'maria   del carmen', 'email': ' MCarmen@Example.Invalid', 'phone': '0034 600111222',
                                'taxId': '12345678 z', 'address': 'avda constitucion 45', 'city': 'ALMERIA', 'postalCode': '4006', 'country': 'spain',
                                'returnDifferent': True, 'returnAddress': 'pol. ind. la juaida nave 7', 'returnCity': 'viator',
                                'returnPostalCode': '04240', 'returnCountry': 'España'},
                   'vehicle': {'brand': 'peugeot', 'model': '308', 'plate': '1234bcd', 'vin': 'vf3 4c 5fs 0000-0000'},
                   'units': [{'componentName': 'BSI y confort', 'reference': '9664433980', 'symptoms': 'se descarga la bateria por la noche'}],
                   'acceptance': {'privacyRead': True, 'conditionsRead': True, 'version': 'test-v1'}}
        status, saved, _ = self.client.submit(payload)
        self.assertEqual(status, 201, saved)
        self.assertEqual(self.sync_row(saved['reference'], 'sent')['state'], 'sent')
        partner = FakeOdoo.datos['res.partner'][0]
        self.assertEqual((partner['name'], partner['email'], partner['zip'], partner['state_id'], partner['vat']),
                         ('maria del carmen', 'mcarmen@example.invalid', '04006', 418, '12345678Z'))
        order = FakeOdoo.datos['repair.order'][0]
        self.assertEqual((order['repair_properties']['menigar_matricula'], order['repair_properties']['menigar_bastidor']), ('1234BCD', 'VF34C5FS00000000'))
        self.assertIn('<strong>Dirección de envío (distinta de la de facturación):</strong> pol. ind. la juaida nave 7, 04240 viator, España', order['internal_notes'])
        self.assertIn('<strong>Devolución:</strong> Por MRW', order['internal_notes'])

    def test_photos_odoo_already_has_leave_this_server_after_a_week(self):
        # 23 Dec 2026: nothing was ever deleted here, so the form stopped after some 53 requests with photos.
        reference = self.submit()
        self.assertEqual(self.sync_row(reference, 'sent')['state'], 'sent')
        self.assertEqual(len(self.copies(reference)), 2)
        self.sent_days_ago(reference, 6)
        self.assertEqual(self.scheduled()['copiesDeleted'], 0)
        self.assertIn('/archivo/', self.page(reference))
        self.sent_days_ago(reference, 8)
        self.assertEqual(self.scheduled()['copiesDeleted'], 2)
        self.assertFalse((Path(self.service.config['dataDir']) / 'uploads' / reference).exists())
        self.assertEqual(self.scheduled()['copiesDeleted'], 0)
        # The team finds them in the order; the customer sees which files they sent, without a broken link.
        page, orders = self.page(reference), FakeOdoo.datos['repair.order']
        self.assertNotIn('/archivo/', page)
        self.assertRegex(page, r'/odoo/repairs/' + str(orders[1]['id']) + r'"[^>]*><svg.*?</svg><span>etiqueta-cuadro\.png · en Odoo')
        self.assertIn('comprobados en Odoo y borrados de este servidor', page)
        bearer = {'Authorization': 'Bearer ' + self.receipt}
        status, sheet, _ = self.client.request('/api/resumen', headers=bearer)
        files = [file['id'] for unit in sheet['units'] for file in unit['attachments']]
        self.assertEqual((status, sorted(sheet['filesAtLaboratory'])), (200, sorted(files)))
        self.assertEqual(self.client.request('/api/archivos/' + files[0], headers=bearer)[0], 410)
        # A backup made now is complete, and restoring it to test never reaches the laboratory's Odoo.
        archive, restored = Path(self.temp.name) / (reference + '.zip'), Path(self.temp.name) / (reference + '-restaurada')
        backup = self.service.cli('backup.php', '--output', str(archive))
        self.assertEqual(backup.returncode, 0, backup.stderr)
        restore = subprocess.run([base.PHP, str(ROOT / 'backend/bin/restore.php'), '--archive', str(archive), '--sha256', json.loads(backup.stdout)['sha256'],
                                  '--destination', str(restored), '--base-url', self.service.base, '--public-root', str(ROOT)], capture_output=True, text=True)
        self.assertEqual(restore.returncode, 0, restore.stderr)
        self.assertNotIn("'odoo' =>", (restored / 'config.php').read_text())

    def test_a_photo_stays_here_unless_odoo_holds_that_very_file_in_its_order(self):
        def another_file(attachment): attachment['checksum'] = '0' * 40
        def cut_short(attachment): attachment['file_size'] -= 1
        def in_another_order(attachment): attachment['res_id'] = 999999
        for change in [None, another_file, cut_short, in_another_order]:
            with self.subTest(change=change and change.__name__):
                FakeOdoo.datos['ir.attachment'] = []
                reference = self.submit()
                self.assertEqual(self.sync_row(reference, 'sent')['state'], 'sent')
                self.sent_days_ago(reference, 30)
                if change: change(FakeOdoo.datos['ir.attachment'][0])
                else: del FakeOdoo.datos['ir.attachment'][0]
                self.assertEqual(self.scheduled()['copiesDeleted'], 1)
                self.assertEqual(len(self.copies(reference)), 1)
        # And nothing is deleted when Odoo does not answer.
        reference = self.submit()
        self.assertEqual(self.sync_row(reference, 'sent')['state'], 'sent')
        self.sent_days_ago(reference, 30)
        self.key.write_text('otra-clave-que-odoo-rechaza\n')
        self.assertNotEqual(self.service.cli('odoo-sync.php').returncode, 0)
        self.assertEqual(len(self.copies(reference)), 2)

    def test_the_form_keeps_accepting_requests_when_the_space_runs_low(self):
        used = sum(path.stat().st_size for path in Path(self.service.config['dataDir']).rglob('*') if path.is_file())
        self.configure(storageBudgetBytes=used + 6 * 1024 * 1024)
        for _ in range(12):  # 12 MB of files in 6 MB of space
            self.assertEqual(self.sync_row(self.submit(weight=1024 * 1024), 'sent')['state'], 'sent')

    def test_the_customers_reply_to_their_copy_goes_to_their_order(self):
        # 23 Dec 2026: the copy says «responde a este correo» and those replies ended in Outlook, away from the order.
        self.configure(odoo={'repliesToOdoo': True}, notifications={'customerCopy': True, 'customerTestAllowed': ['@example.invalid']})
        reference = self.submit()
        mail = self.customer_mail(reference)
        self.assertIn('responde a este correo', mail['body'])
        self.assertEqual(mail['replyTo'], 'catchall@empresa-de-prueba.odoo.com')
        noted, = FakeOdoo.datos['mail.message']
        self.assertEqual((noted['res_id'], noted['message_id']), (FakeOdoo.datos['repair.order'][0]['id'], mail['messageId']))
        self.assertRegex(mail['messageId'], r'^<[0-9a-f]{40}@127\.0\.0\.1>$')
        # Odoo writes to nobody, and the customer's private link does not travel to it.
        self.assertEqual((noted['notify_skip_followers'], noted['subtype_xmlid'], 'partner_ids' in noted), (True, 'mail.mt_comment', False))
        self.assertNotIn('resumen.html', noted['body'])

    def test_if_odoo_fails_the_customer_still_gets_their_copy_and_replies_reach_the_mailbox(self):
        self.configure(odoo={'repliesToOdoo': True}, notifications={'customerCopy': True, 'customerTestAllowed': ['@example.invalid']})
        self.key.write_text('otra-clave-que-odoo-rechaza\n')
        reference = self.submit()
        self.assertEqual(self.customer_mail(reference)['replyTo'], '')
        self.assertEqual(self.sync_row(reference, 'error')['state'], 'error')

    def test_the_customer_does_not_wait_for_odoo_and_nothing_is_sent_twice(self):
        # 23 Dec 2026: with one piece and one photo, the customer looked at «Guardando solicitud…» for 12 seconds.
        self.configure(odoo={'repliesToOdoo': True}, notifications={'customerCopy': True, 'customerTestAllowed': ['@example.invalid']})
        reference = self.submit(finish=False)
        self.assertTrue(self.saved['unfinished'])
        self.assertEqual((FakeOdoo.vistas, self.sync_row(reference)['state']), ([], 'queued'))
        original, FakeOdoo.responder = FakeOdoo.responder, lambda server, *answer: (time.sleep(.05), original(server, *answer))[1]
        self.addCleanup(setattr, FakeOdoo, 'responder', original)
        with ThreadPoolExecutor(3) as pool:  # The page reloaded twice while the first one was still working.
            answers = list(pool.map(lambda _: self.client.finish(self.saved), range(3)))
        self.assertEqual([status for status, *_ in answers], [200] * 3)
        self.assertEqual(self.sync_row(reference)['state'], 'sent')
        self.assertEqual([order['name'] for order in FakeOdoo.datos['repair.order']], [reference + '-P1', reference + '-P2'])
        self.assertEqual(self.customer_mail(reference)['replyTo'], 'catchall@empresa-de-prueba.odoo.com')
        self.assertEqual(self.database("SELECT count(*) FROM events WHERE request_reference=? AND kind LIKE 'customer_email%'", reference), [(1,)])
        self.assertEqual(self.client.finish(self.saved)[1], {'unfinished': False})

    def test_if_the_page_closes_too_soon_the_scheduled_task_does_the_rest(self):
        self.configure(odoo={'repliesToOdoo': True}, notifications={'customerCopy': True, 'customerTestAllowed': ['@example.invalid']})
        reference = self.submit(finish=False)
        result = self.scheduled()
        self.assertEqual((result['requests'][reference], result['emailsSent']), ('sent', 1))
        mail = self.customer_mail(reference)
        self.assertEqual(mail['replyTo'], 'catchall@empresa-de-prueba.odoo.com')
        self.assertIn('/resumen.html#' + self.receipt, mail['body'])
        # The link's token is kept only until the email goes out.
        self.assertEqual(self.database('SELECT * FROM customer_copies'), [])
        self.assertEqual(self.scheduled()['emailsSent'], 0)

    def team_mail(self, reference):
        return json.loads((Path(self.service.config['dataDir']) / 'spool' / (reference + '.json')).read_text())

    def where(self, path):
        """Where a link of an email goes, for somebody who has not signed in anywhere."""
        class Stay(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *_): return None
        try: answer = urllib.request.build_opener(Stay()).open(self.service.base + path)
        except urllib.error.HTTPError as error: answer = error
        with answer: return answer.status, answer.headers.get('Location')

    def test_the_team_notice_opens_each_order_in_odoo(self):
        self.database('DELETE FROM notifications')  # Those of other tests would go out first.
        self.configure(notifications={'immediate': True, 'richEmail': True})
        reference = self.submit(finish=False)
        notice, link, panel = self.team_mail(reference), f'/equipo/orden/{reference}-P', f'/equipo/solicitudes/{reference}'
        # The notice leaves before Odoo is asked: until then its buttons open the request's page, which asks for a login.
        self.assertEqual(self.where(link + '1'), (302, panel))
        self.client.finish(self.saved)
        for number, order in enumerate(FakeOdoo.datos['repair.order'], 1):
            self.assertIn(self.service.base + link + str(number), notice['body'])
            self.assertIn(f'href="{self.service.base}{link}{number}"', notice['html'])
            self.assertEqual(self.where(link + str(number)), (302, f"{self.service.config['odoo']['url']}/odoo/repairs/{order['id']}"))
        # A reply to the notice would come back to MENIGAR: it says so, and how to answer the customer.
        for part in (notice['body'], notice['html']):
            self.assertIn('Enviar mensaje', part)
            self.assertIn('No respondas a este aviso', part)
            self.assertIn(self.service.base + panel, part)
            self.assertNotIn('600 111 222', part)
        self.assertEqual(self.where('/equipo/orden/SOL-20270102-ABCDEF01-P1'), (302, '/equipo/solicitudes/SOL-20270102-ABCDEF01'))
        self.assertEqual([self.where(path)[0] for path in (panel, link + '1/datos.csv', '/equipo/orden/otra')], [401] * 3)

    def test_a_team_notice_that_could_not_go_out_is_retried_by_the_scheduled_task(self):
        self.database('DELETE FROM notifications')  # Those of other tests would go out first.
        self.configure(notifications={'immediate': True, 'transport': 'sendmail'})
        reference = self.submit()
        state = lambda: self.database('SELECT state,attempts FROM notifications WHERE request_reference=?', reference)[0]
        self.assertEqual(state(), ('retry', 1))
        self.configure(notifications={'transport': 'spool'})
        self.scheduled()
        self.assertEqual(state(), ('retry', 1), 'aún no le toca')
        self.database('UPDATE notifications SET next_attempt=0')
        self.assertEqual(self.scheduled()['notices']['testSpooled'], 1)
        self.assertEqual(state(), ('test_spooled', 2))

    def test_the_team_notice_goes_out_even_without_the_odoo_part(self):
        # An upload that leaves OdooSync.php behind must not silence MENIGAR's notices.
        self.database('DELETE FROM notifications')
        reference = self.submit()
        with tempfile.TemporaryDirectory() as folder:
            copy = Path(folder) / 'backend'
            shutil.copytree(ROOT / 'backend', copy, ignore=shutil.ignore_patterns('OdooSync.php'))
            result = subprocess.run([base.PHP, str(copy / 'bin/notify.php'), '--config', str(self.service.config_path), '--public-root', str(ROOT)],
                                    capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['testSpooled'], 1)
        self.assertIn(f'/equipo/solicitudes/{reference}', self.team_mail(reference)['body'])
        self.assertNotIn('Odoo', self.team_mail(reference)['body'])

    def test_the_backend_runs_on_the_sqlite_of_the_hosting(self):
        # Hostytec has SQLite 3.26 (this computer, a newer one): these came later.
        for path in (ROOT / 'backend').rglob('*.php'):
            for sql in ['RETURNING token', 'RETURNING *', 'DROP COLUMN', 'STRICT;']: self.assertNotIn(sql, path.read_text(), path)

    def test_abs_questions_take_only_yes_or_no(self):
        # 23 Dec 2026: the team ruled out «No lo sé».
        error = self.submit(answers={**ABS_ANSWERS, 'abs_fuga': 'nose'}, expected=422)
        self.assertIn('Responde a las preguntas de la pieza 1', error)
        self.assertEqual(FakeOdoo.datos['repair.order'], [])

    def test_an_option_missing_in_odoo_never_stops_the_order(self):
        fields = FakeOdoo.campos_por_modelo['repair.order']
        fields['x_menigar_abs_frena'], fields['x_menigar_abs_fuga'] = ({'type': 'selection', 'selection': options} for options in ([['si', 'Sí']], [['si', 'Sí'], ['no', 'No']]))
        reference = self.submit(answers={'abs_testigo': 'no', 'abs_frena': 'no', 'abs_fuga': 'no'})
        row = self.sync_row(reference, 'sent')
        self.assertEqual(row['state'], 'sent', row['last_error'])
        order = FakeOdoo.datos['repair.order'][0]
        self.assertNotIn('x_menigar_abs_frena', order)
        self.assertEqual(order['x_menigar_abs_fuga'], 'no')
        self.assertIn('<strong>¿Frena el coche correctamente?:</strong> No', order['internal_notes'])

    def test_on_the_public_site_real_customers_reach_odoo_without_the_test_label(self):
        reference = self.submit(email='alguien@gmail.com')
        time.sleep(.5)
        self.assertEqual(self.sync_row(reference)['state'], 'skipped')
        self.configure(mode='production', baseUrl='https://example.invalid')
        for setting in ['testTag', 'allowedEmails', 'allowedDomains']: self.service.config['odoo'].pop(setting)
        self.service.write_config()
        self.database("UPDATE odoo_sync SET state='queued', next_attempt=0 WHERE request_reference=?", reference)
        self.assertEqual(self.scheduled()['requests'][reference], 'sent')
        self.assertEqual([order['name'] for order in FakeOdoo.datos['repair.order']], [reference + '-P1', reference + '-P2'])
        self.assertNotIn('PRUEBA formulario', [tag['name'] for tag in FakeOdoo.datos['repair.tags']])

    def test_without_odoo_configured_the_inbox_keeps_the_csv_card(self):
        status, page, _ = self.client.request('/equipo/solicitudes/' + self.submit(), headers=self.staff())
        self.assertIn(b'Odoo (prueba)', page)
        saved = self.service.config.pop('odoo')
        self.service.write_config()
        try:
            reference = self.submit()
            self.assertIsNone(self.sync_row(reference))
            self.assertIn('no está conectada a ningún programa', self.page(reference))
        finally:
            self.service.config['odoo'] = saved
            self.service.write_config()


if __name__ == '__main__':
    unittest.main()
