"""Security regression tests for the MENIGAR intake backend, Odoo sync, CLI scripts and frontend."""
import base64
import csv
import io
import json
import os
import sqlite3
import stat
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
sys.path.insert(0, str(ROOT / 'scripts'))

import test_php_intake as base  # noqa: E402
from test_php_intake import ABS_ANSWERS  # noqa: E402
from test_prueba_odoo import CLAVE, FakeOdoo  # noqa: E402
try:  # The company's Odoo admin scripts stay on the office computer; their checks run only there.
    import configurar_odoo  # noqa: E402
    import importar_clientes_odoo  # noqa: E402
except ImportError:
    configurar_odoo = importar_clientes_odoo = None
ADMIN_SCRIPTS = configurar_odoo is not None and importar_clientes_odoo is not None


def tiny_png():
    return base.TestFormForTheTeamTests.tiny_png()


@unittest.skipUnless(Path(base.PHP).is_file(), 'Set MENIGAR_PHP to a PHP 8.3 runtime')
class BackendSecurityAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix='menigar-sec-tests-')
        cls.service = base.Service(cls.temp.name)

    @classmethod
    def tearDownClass(cls):
        cls.service.stop()
        cls.temp.cleanup()

    def setUp(self):
        self.client = base.Client(self.service)

    def staff(self, password=None):
        pwd = self.service.password if password is None else password
        return {'Authorization': 'Basic ' + base64.b64encode(('test-staff:' + pwd).encode()).decode()}

    def fixture(self, *, intent='consultation', email='prueba@example.invalid', name='Prueba ficticia',
                symptoms='Fallo intermitente en pruebas.', file_name='etiqueta.png', file_mime='image/png',
                file_bytes=None):
        blob = tiny_png() if file_bytes is None else file_bytes
        unit = {
            'componentKey': 'abs',
            'componentName': 'ABS / ESP',
            'reference': '0012-ABC',
            'answers': ABS_ANSWERS,
            'symptoms': symptoms,
            'accessories': 'Cable',
            'attachments': [{'uploadKey': 'u0a0', 'name': file_name, 'mime': file_mime, 'size': len(blob)}],
        }
        payload = {
            'idempotencyKey': uuid.uuid4().hex,
            'intent': intent,
            'customer': {
                'type': 'particular',
                'name': name,
                'email': email,
                'phone': '600000000',
            },
            'vehicle': {'brand': 'Honda', 'model': 'Civic'},
            'units': [unit],
            'acceptance': {'privacyRead': True, 'conditionsRead': True, 'version': 'test-v1'},
        }
        return payload, [('u0a0', file_name, file_mime, blob)]

    def test_01_security_headers_and_private_permissions(self):
        status, _, headers = self.client.request('/api/config')
        self.assertEqual(status, 200)
        self.assertIsNone(headers.get('X-Powered-By'))
        self.assertEqual(headers.get('X-Frame-Options'), 'DENY')
        self.assertEqual(headers.get('Cross-Origin-Opener-Policy'), 'same-origin')
        self.assertIn('camera=()', headers.get('Permissions-Policy', ''))
        csp = headers.get('Content-Security-Policy', '')
        self.assertIn("object-src 'none'", csp)
        self.assertIn("frame-ancestors 'none'", csp)
        self.assertIn("base-uri 'none'", csp)

        # Verify private storage, sessions directory and SQLite file permissions.
        data_dir = Path(self.service.config['dataDir'])
        self.assertEqual(stat.S_IMODE(data_dir.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE((data_dir / 'sessions').stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE((data_dir / 'uploads').stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE((data_dir / 'spool').stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE((data_dir / 'solicitudes.sqlite3').stat().st_mode), 0o600)

        # Verify file downloads include restrictive sandbox CSP and nosniff.
        payload, files = self.fixture()
        status, saved, _ = self.client.submit(payload, files)
        self.assertEqual(status, 201, saved)
        status, summary, _ = self.client.request('/api/resumen', headers={'Authorization': 'Bearer ' + saved['requestId']})
        self.assertEqual(status, 200, summary)
        file_id = summary['units'][0]['attachments'][0]['id']
        status, _, fheaders = self.client.request(
            '/api/archivos/' + file_id, headers={'Authorization': 'Bearer ' + saved['requestId']}
        )
        self.assertEqual(status, 200)
        self.assertEqual(fheaders.get('X-Content-Type-Options'), 'nosniff')
        self.assertIn("default-src 'none'", fheaders.get('Content-Security-Policy', ''))
        self.assertIn('sandbox', fheaders.get('Content-Security-Policy', ''))

    def test_02_inbox_intent_filter_immune_to_symptoms_spoofing(self):
        spoof_symptoms = 'Cliente menciona {"intent":"repair","trampa":true} y "intent":"repair" en el texto'
        payload, files = self.fixture(intent='consultation', symptoms=spoof_symptoms)
        status, saved, _ = self.client.submit(payload, files)
        self.assertEqual(status, 201, saved)
        ref = saved['reference']

        status, envios_html, _ = self.client.request('/equipo/solicitudes?vista=envios', headers=self.staff())
        self.assertEqual(status, 200)
        self.assertNotIn(ref, envios_html.decode())

        status, consultas_html, _ = self.client.request('/equipo/solicitudes?vista=consultas', headers=self.staff())
        self.assertEqual(status, 200)
        self.assertIn(ref, consultas_html.decode())

    def test_03_mailto_injection_percent_encoded_and_email_crlf_rejected(self):
        # CRLF / comma in email must be rejected at validation time.
        bad_payload, bad_files = self.fixture(email='cliente@example.invalid\r\nBcc: evil@example.invalid')
        status, _, _ = self.client.submit(bad_payload, bad_files)
        self.assertEqual(status, 422)

        # PHP FILTER_VALIDATE_EMAIL permits ?/& in local-part; Views must percent-encode them in mailto:.
        tricky_email = 'cliente?subject=fraude&bcc=x@example.invalid'
        payload, files = self.fixture(email=tricky_email)
        status, saved, _ = self.client.submit(payload, files)
        self.assertEqual(status, 201, saved)
        status, html, _ = self.client.request('/equipo/solicitudes/' + saved['reference'], headers=self.staff())
        self.assertEqual(status, 200)
        decoded = html.decode()
        self.assertIn('mailto:cliente%3Fsubject=fraude%26bcc=x@example.invalid', decoded)
        self.assertNotIn('href="mailto:cliente?subject=', decoded)

    def test_04_csv_formula_injection_blocked_with_leading_spaces_and_tabs(self):
        payload, files = self.fixture(
            name="=CMD|' /C calc'!A0",
            symptoms='+SUM(A1:A2)',
        )
        status, saved, _ = self.client.submit(payload, files)
        self.assertEqual(status, 201, saved)
        ref = saved['reference']

        # Also simulate untrimmed leading spaces/tabs stored directly in SQLite technician_notes.
        with sqlite3.connect(Path(self.service.config['dataDir']) / 'solicitudes.sqlite3') as db:
            db.execute(
                'UPDATE workshop_units SET technician_notes=? WHERE request_reference=?',
                ('  =HYPERLINK("http://evil")', ref),
            )
            db.commit()
        status, body, _ = self.client.request(
            '/equipo/solicitudes/' + ref + '/datos.csv', headers=self.staff()
        )
        self.assertEqual(status, 200)
        text = body.decode('utf-8-sig')
        rows = list(csv.reader(io.StringIO(text), delimiter=';'))
        flat = [cell for row in rows for cell in row]
        self.assertTrue(any(cell.startswith("'=CMD") for cell in flat), flat)
        self.assertTrue(any(cell.startswith("'+SUM") for cell in flat), flat)
        # Re-export after ensuring workshop_units row exists and updating it directly with leading spaces.
        with sqlite3.connect(Path(self.service.config['dataDir']) / 'solicitudes.sqlite3') as db:
            db.execute(
                'UPDATE workshop_units SET technician_notes=? WHERE request_reference=?',
                ('\t=HYPERLINK("http://evil")', ref),
            )
            db.commit()
        status, body2, _ = self.client.request(
            '/equipo/solicitudes/' + ref + '/datos.csv', headers=self.staff()
        )
        self.assertEqual(status, 200)
        rows2 = list(csv.reader(io.StringIO(body2.decode('utf-8-sig')), delimiter=';'))
        flat2 = [cell for row in rows2 for cell in row]
        self.assertTrue(any(cell.startswith("'\t=HYPERLINK") for cell in flat2), flat2)

    def test_05_unit_update_caps_length_and_strips_control_chars(self):
        payload, files = self.fixture()
        status, saved, _ = self.client.submit(payload, files)
        self.assertEqual(status, 201, saved)
        ref = saved['reference']

        status, _, _ = self.client.request('/equipo/solicitudes/' + ref, headers=self.staff())
        self.assertEqual(status, 200)
        status, cfg, _ = self.client.request('/api/config')
        self.assertEqual(status, 200)

        long_ref = 'REF-\x00\x07' + ('A' * 250)
        form = urllib.parse.urlencode({
            'csrf': cfg['csrfToken'],
            'confirmed_reference': long_ref,
            'reception_state': 'recibido_ok',
            'technician_notes': 'Nota\x00\x07 limpia',
        }).encode()
        status, _, _ = self.client.request(
            '/equipo/solicitudes/' + ref + '/unidad/1',
            form,
            {'Origin': self.service.base, 'Content-Type': 'application/x-www-form-urlencoded', **self.staff()},
        )
        self.assertIn(status, (200, 303))
        with sqlite3.connect(Path(self.service.config['dataDir']) / 'solicitudes.sqlite3') as db:
            row = db.execute(
                'SELECT confirmed_reference, technician_notes FROM workshop_units WHERE request_reference=? AND unit_number=1',
                (ref,),
            ).fetchone()
        self.assertIsNotNone(row)
        self.assertLessEqual(len(row[0]), 120)
        self.assertNotIn('\x00', row[0])
        self.assertNotIn('\x07', row[0])
        self.assertEqual(row[1], 'Nota limpia')

    def test_06_staff_bruteforce_lockout_blocks_valid_credentials_before_verify(self):
        with tempfile.TemporaryDirectory(prefix='menigar-lockout-') as tmp:
            svc = base.Service(tmp)
            try:
                client = base.Client(svc)
                bad_auth = {'Authorization': 'Basic ' + base64.b64encode(b'test-staff:wrong-pass').decode()}
                good_auth = {'Authorization': 'Basic ' + base64.b64encode(('test-staff:' + svc.password).encode()).decode()}
                for i in range(20):
                    status, _, _ = client.request('/equipo/solicitudes', headers=bad_auth)
                    self.assertEqual(status, 401, f'Expected 401 on failure {i + 1}')
                # 21st request MUST be rejected with 429 BEFORE verifying even a VALID password.
                status, _, headers = client.request('/equipo/solicitudes', headers=good_auth)
                self.assertEqual(status, 429, 'Locked-out IP bypassed throttle with valid password!')
                self.assertIsNotNone(headers.get('Retry-After'))
            finally:
                svc.stop()

    def test_07_https_enforced_in_review_mode_when_baseurl_is_https(self):
        with tempfile.TemporaryDirectory(prefix='menigar-https-') as tmp:
            svc = base.Service(tmp)
            try:
                svc.config['baseUrl'] = 'https://www.menigar.com'
                svc.config['basePath'] = '/pruebas'
                svc.config['mode'] = 'review'
                svc.write_config()
                req = urllib.request.Request(svc.base + '/api/config')
                try:
                    urllib.request.urlopen(req, timeout=10)
                    self.fail('Expected HTTP 403 when baseUrl is https:// over plain HTTP')
                except urllib.error.HTTPError as err:
                    self.assertEqual(err.code, 403)
            finally:
                svc.stop()

    def test_08_subpath_session_cookie_is_scoped_to_base_path(self):
        with tempfile.TemporaryDirectory(prefix='menigar-cookie-') as tmp:
            svc = base.Service(tmp)
            try:
                svc.config['basePath'] = '/pruebas'
                svc.write_config()
                req = urllib.request.Request(svc.base + '/api/config')
                with urllib.request.urlopen(req, timeout=10) as resp:
                    cookies = resp.headers.get_all('Set-Cookie') or []
                self.assertTrue(any('MENIGAR_INTAKE=' in c and 'path=/pruebas/' in c.lower() for c in cookies), cookies)
            finally:
                svc.stop()

    def test_09_magic_bytes_reject_disguised_file_payload(self):
        fake_pdf = b'<html><script>alert(1)</script></html>'
        payload, files = self.fixture(file_name='falso.pdf', file_mime='application/pdf', file_bytes=fake_pdf)
        status, _, _ = self.client.submit(payload, files)
        self.assertEqual(status, 422)


@unittest.skipUnless(Path(base.PHP).is_file(), 'Set MENIGAR_PHP to a PHP 8.3 runtime')
class OdooSecurityAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.odoo = ThreadingHTTPServer(('127.0.0.1', 0), FakeOdoo)
        threading.Thread(target=cls.odoo.serve_forever, daemon=True).start()
        cls.temp = tempfile.TemporaryDirectory(prefix='menigar-odoo-sec-')
        cls.key = Path(cls.temp.name) / 'odoo-clave.txt'
        cls.key.write_text(CLAVE + '\n')
        cls.sandbox, base.SANDBOX = base.SANDBOX, Path('/nonexistent')
        svc = base.Service(cls.temp.name)
        svc.config['odoo'] = {
            'url': f'http://127.0.0.1:{cls.odoo.server_address[1]}',
            'keyFile': str(cls.key),
            'allowedEmails': ['pruebas@example.invalid'],
            'allowedDomains': ['menigar.com'],
            'testTag': 'PRUEBA formulario',
        }
        svc.write_config()
        cls.service = svc

    @classmethod
    def tearDownClass(cls):
        base.SANDBOX = cls.sandbox
        cls.service.stop()
        cls.odoo.shutdown()
        cls.odoo.server_close()
        cls.temp.cleanup()

    def setUp(self):
        FakeOdoo.datos = {
            'res.company': [{'id': 1, 'name': 'Laboratorio de prueba'}],
            'res.country': [{'id': 68, 'code': 'ES'}],
            'res.lang': [{'id': 3, 'code': 'es_ES', 'active': True}],
            'repair.order': [],
            'res.country.state': [{'id': 446, 'country_id.code': 'ES', 'code': 'M'}],
            'stock.picking.type': [{'id': 7, 'repair_properties_definition': []}],
        }
        FakeOdoo.campos_adjunto = {}
        FakeOdoo.campos_por_modelo = {'repair.order': {'x_menigar_tipo': {'type': 'char'}}}
        FakeOdoo.vistas = []
        self.client = base.Client(self.service)

    def test_01_odoo_attachment_enforces_mime_extension_over_attacker_filename(self):
        png = tiny_png()
        unit = {
            'componentKey': 'abs',
            'componentName': 'ABS y ESP',
            'reference': '1K0-907-379',
            'symptoms': 'Fallo ABS en pruebas',
            'answers': ABS_ANSWERS,
            'attachments': [{'uploadKey': 'u0a0', 'name': '../../evil.html', 'mime': 'image/png', 'size': len(png)}],
        }
        payload = {
            'idempotencyKey': uuid.uuid4().hex,
            'intent': 'repair',
            'customer': {
                'type': 'particular',
                'name': 'Cliente Prueba',
                'email': 'pruebas@example.invalid',
                'phone': '600111222',
                'taxId': '12345678Z',
                'address': 'Calle 1',
                'city': 'Alcobendas',
                'postalCode': '28100',
                'country': 'España',
            },
            'vehicle': {'brand': 'Seat', 'model': 'Leon'},
            'units': [unit],
            'acceptance': {'privacyRead': True, 'conditionsRead': True, 'version': 'test-v1'},
        }
        status, saved, _ = self.client.submit(payload, [('u0a0', '../../evil.html', 'image/png', png)])
        self.assertEqual(status, 201, saved)
        ref = saved['reference']

        deadline = time.monotonic() + 10
        row = None
        while time.monotonic() < deadline:
            with sqlite3.connect(Path(self.service.config['dataDir']) / 'solicitudes.sqlite3') as db:
                db.row_factory = sqlite3.Row
                row = db.execute('SELECT * FROM odoo_sync WHERE request_reference=?', (ref,)).fetchone()
            if row and row['state'] == 'sent':
                break
            time.sleep(0.1)
        self.assertIsNotNone(row)
        self.assertEqual(row['state'], 'sent', row['last_error'])
        attachments = FakeOdoo.datos.get('ir.attachment', [])
        self.assertEqual(len(attachments), 1)
        self.assertTrue(attachments[0]['name'].endswith('.png'), attachments[0]['name'])
        self.assertNotIn('.html', attachments[0]['name'].lower())
        self.assertNotIn('..', attachments[0]['name'])
        self.assertEqual(attachments[0]['mimetype'], 'image/png')

    def test_02_odoo_sync_rejects_non_https_remote_url_without_leaking_key(self):
        php_code = r"""
        require $argv[1] . '/backend/Intake.php';
        require $argv[1] . '/backend/OdooSync.php';
        $tmp = $argv[2];
        $keyFile = $tmp . '/k.txt';
        file_put_contents($keyFile, "SECRETO-TEST-999999\n");
        $intake = new Menigar\Intake([
            'mode' => 'review',
            'acceptSubmissions' => true,
            'baseUrl' => 'http://127.0.0.1:9',
            'secret' => str_repeat('a', 64),
            'dataDir' => $tmp . '/data',
            'termsVersion' => 'test-v1',
            'minFreeBytes' => 0,
            'odoo' => ['url' => 'http://odoo.menigar.invalid', 'keyFile' => $keyFile],
        ], $argv[1]);
        $sync = new Menigar\OdooSync($intake);
        $method = new ReflectionMethod($sync, 'call');
        $method->setAccessible(true);
        try {
            $method->invoke($sync, 'res.company', 'search_read', ['limit' => 1]);
            echo "ALLOWED";
        } catch (Throwable $e) {
            echo $e->getMessage();
        }
        """
        with tempfile.TemporaryDirectory(prefix='menigar-odoo-tls-') as tmp:
            proc = subprocess.run([base.PHP, '-r', php_code, str(ROOT), tmp], capture_output=True, text=True, check=True)
            self.assertNotEqual(proc.stdout.strip(), 'ALLOWED')
            self.assertIn('no está configurada', proc.stdout)
            self.assertNotIn('SECRETO-TEST-999999', proc.stdout)

    def test_03_odoo_attachment_skips_file_with_tampered_sha256(self):
        php_code = r"""
        require $argv[1] . '/backend/Intake.php';
        require $argv[1] . '/backend/OdooSync.php';
        $tmp = $argv[2];
        $keyFile = $tmp . '/k.txt';
        file_put_contents($keyFile, $argv[4] . "\n");
        $intake = new Menigar\Intake([
            'mode' => 'review',
            'acceptSubmissions' => true,
            'baseUrl' => 'http://127.0.0.1:9',
            'secret' => str_repeat('b', 64),
            'dataDir' => $tmp . '/data',
            'termsVersion' => 'test-v1',
            'minFreeBytes' => 0,
            'odoo' => ['url' => $argv[3], 'keyFile' => $keyFile, 'allowedEmails' => ['pruebas@example.invalid'], 'testTag' => 'PRUEBA'],
        ], $argv[1]);
        $ref = 'SOL-20261201-ABCD1234';
        $id = str_repeat('a', 48);
        $rel = $ref . '/' . $id . '.bin';
        $dir = $intake->storage . '/uploads/' . $ref;
        mkdir($dir, 0700, true);
        file_put_contents($dir . '/' . $id . '.bin', 'TAMPERED-CONTENT');
        $intake->execute('INSERT INTO requests VALUES (?,?,?,?,?,?,NULL)', [
            $ref, 'k1', 't1', 'p1', json_encode(['intent' => 'repair']), '2026-12-01T10:00:00Z'
        ]);
        $intake->execute('INSERT INTO files VALUES (?,?,?,?,?,?,?,?)', [
            $id, $ref, 1, 'foto.png', 'image/png', 16, str_repeat('0', 64), $rel
        ]);
        $sync = new Menigar\OdooSync($intake);
        $method = new ReflectionMethod($sync, 'attachFiles');
        $method->setAccessible(true);
        try {
            $method->invoke($sync, $ref, 1, 999);
            echo 'UPLOADED';
        } catch (RuntimeException $e) {
            echo $e->getMessage();
        }
        """
        with tempfile.TemporaryDirectory(prefix='menigar-odoo-sha-') as tmp:
            url = f'http://127.0.0.1:{self.odoo.server_address[1]}'
            proc = subprocess.run([base.PHP, '-r', php_code, str(ROOT), tmp, url, CLAVE], capture_output=True, text=True, check=True)
            self.assertIn('Error de integridad', proc.stdout)
            self.assertEqual(FakeOdoo.datos.get('ir.attachment', []), [])


class ScriptsAndFrontendSecurityTests(unittest.TestCase):
    @unittest.skipUnless(ADMIN_SCRIPTS, 'scripts de administración de Odoo no presentes')
    def test_01_python_odoo_scripts_require_https_for_remote_hosts(self):
        with self.assertRaises((SystemExit, RuntimeError)):
            configurar_odoo.Odoo('http://odoo.example.com', 'clave-falsa', apply=False)
        with self.assertRaises((SystemExit, RuntimeError)):
            importar_clientes_odoo.Odoo('http://odoo.example.com', 'clave-falsa')
        # Loopback remains allowed for local unit tests.
        self.assertEqual(configurar_odoo.Odoo('http://127.0.0.1:8069', 'clave', apply=False).base, 'http://127.0.0.1:8069/json/2/')
        self.assertEqual(importar_clientes_odoo.Odoo('http://localhost:8069', 'clave').base, 'http://localhost:8069/json/2/')

    @unittest.skipUnless(ADMIN_SCRIPTS, 'scripts de administración de Odoo no presentes')
    def test_02_excel_export_neutralizes_formula_injection(self):
        self.assertEqual(importar_clientes_odoo.safe_excel('=HYPERLINK("http://evil")'), "'=HYPERLINK(\"http://evil\")")
        self.assertEqual(importar_clientes_odoo.safe_excel('  +1+1'), "'  +1+1")
        self.assertEqual(importar_clientes_odoo.safe_excel('\t-cmd'), "'\t-cmd")
        self.assertEqual(importar_clientes_odoo.safe_excel('@SUM(A1:A2)'), "'@SUM(A1:A2)")
        self.assertEqual(importar_clientes_odoo.safe_excel('Taller Normal S.L.'), 'Taller Normal S.L.')

    def test_03_solicitud_js_sanitizes_poisoned_unit_id_in_session_storage(self):
        node_script = r"""
        const assert = require('node:assert/strict');
        const fs = require('node:fs');
        const vm = require('node:vm');
        const path = require('node:path');
        const root = process.argv[1];
        const storage = new Map();
        const key = 'menigar-request-v2:';
        storage.set(key, JSON.stringify({
          key: 'test-request-0123456789',
          step: 1,
          values: { clientType: 'particular', intent: 'consultation' },
          units: [{ id: '"><img src=x onerror=alert(1)>', componentKey: 'abs', reference: '123', symptoms: 'test', answers: {} }]
        }));
        const nodes = new Map();
        class El {
          constructor(id='') { this.id=id; this.value=''; this.checked=false; this.hidden=false; this.required=false; this.disabled=false; this.dataset={}; this.attributes={}; this._html=''; this.events=new Map(); this.files=[]; this.validity={valid:true}; }
          addEventListener(n,c) { if (!this.events.has(n)) this.events.set(n,[]); this.events.get(n).push(c); }
          setAttribute(n,v) { this.attributes[n]=v; }
          removeAttribute(n) { delete this.attributes[n]; }
          getClientRects() { return this.hidden ? [] : [{}]; }
          focus() {}
          querySelectorAll() { return []; }
          querySelector() { return null; }
          set innerHTML(v) { this._html = v; }
          get innerHTML() { return this._html; }
        }
        const el = id => { if (!nodes.has(id)) nodes.set(id, new El(id)); return nodes.get(id); };
        const form = el('requestForm');
        form.elements = { intent: { value: 'consultation' } };
        form.reset = () => {};
        const sections = [0,1,2].map(s => Object.assign(new El(), { dataset: { step: String(s) } }));
        const ctx = {
          window: {}, location: { search: '' }, URLSearchParams, Map, Set, Uint8Array, console,
          crypto: { randomUUID: () => 'safe-unit-uuid-1234' },
          sessionStorage: { getItem: k => storage.get(k) || null, setItem: (k,v) => storage.set(k,v), removeItem: k => storage.delete(k) },
          document: { getElementById: el, querySelectorAll: s => s === '.request-step' ? sections : [] },
          fetch: async () => ({ ok: true, json: async () => ({ mode: 'review', submissions: true, transport: 'json' }) })
        };
        vm.createContext(ctx);
        vm.runInContext(fs.readFileSync(path.join(root, 'data/catalogo-v2.js'), 'utf8'), ctx);
        vm.runInContext(fs.readFileSync(path.join(root, 'data/preguntas-pieza.js'), 'utf8'), ctx);
        vm.runInContext(fs.readFileSync(path.join(root, 'solicitud.js'), 'utf8'), ctx);
        const html = el('unitsContainer').innerHTML;
        assert.ok(!html.includes('<img src=x'), 'Unescaped DOM injection found in unitsContainer');
        assert.ok(html.includes('safe-unit-uuid-1234'), 'Poisoned unit.id was not replaced with safe UUID');
        console.log('OK');
        """
        proc = subprocess.run(['node', '-e', node_script, str(ROOT)], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), 'OK')

    def test_04_sensitive_files_excluded_from_git_and_vercel(self):
        vercelignore = (ROOT / '.vercelignore').read_text(encoding='utf-8')
        gitignore = (ROOT / '.gitignore').read_text(encoding='utf-8')
        for pattern in ('*.sqlite3', '*.sqlite3-*', '*clave*', '*.env'):
            self.assertIn(pattern, vercelignore, f'{pattern} missing from .vercelignore')
        for pattern in ('*.sqlite3', '*.sqlite3-*', '*clave*.txt', '*.env'):
            self.assertIn(pattern, gitignore, f'{pattern} missing from .gitignore')
        # The names of private folders are not published (public repository): they are listed only
        # in this computer's .git/info/exclude. Every one of them that exists must be ignored by git.
        proc = subprocess.run(['git', '-C', str(ROOT), 'rev-parse', '--git-common-dir'], capture_output=True, text=True)
        exclude = Path(ROOT, proc.stdout.strip(), 'info', 'exclude') if proc.returncode == 0 else None
        private = []
        if exclude and exclude.is_file():
            for line in exclude.read_text(encoding='utf-8').splitlines():
                line = line.strip()
                if line and not line.startswith('#') and not any(c in line for c in '*?['):
                    private.append(line.strip('/'))
        present = [name for name in private if (ROOT / name).exists()]
        if present:
            proc = subprocess.run(['git', '-C', str(ROOT), 'check-ignore', '--no-index', *present], capture_output=True, text=True)
            ignored = {line.strip().rstrip('/') for line in proc.stdout.splitlines()}
            self.assertEqual(sorted(set(present) - ignored), [], 'private files that git would publish')


if __name__ == '__main__':
    unittest.main()
