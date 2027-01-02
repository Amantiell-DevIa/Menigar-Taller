<?php
declare(strict_types=1);

namespace Menigar;

use RuntimeException;
use Throwable;

/**
 * Hands every saved request to Odoo through its JSON-2 API (Odoo 19):
 * the customer, one repair order per piece named with the box code (SOL-...-P1),
 * the vehicle in the order's Properties, readable notes and the piece's photos.
 *
 * The request is always saved on our server first. If Odoo fails, the request stays
 * queued and is retried later; every step looks for what already exists, so a retry
 * never duplicates customers, orders or photos.
 *
 * Private configuration ('odoo' key):
 *   url            https://company.odoo.com (http only for this computer)
 *   db             database name, if Odoo asks for it
 *   keyFile        file with the API key, written by scripts/guardar_clave_odoo.py
 *   onlyTestData   true: only requests whose email is an example address or listed in
 *                  allowedEmails are sent; the rest are marked «skipped». Left out, it
 *                  follows the site: true in mode «review», false in «production»
 *   allowedEmails  extra test addresses
 *   allowedDomains whole domains accepted as test data (e.g. the company's own, «menigar.com»)
 *   testTag        optional tag added to every order (e.g. «PRUEBA formulario»), so test orders
 *                  sent to a real database can be found and deleted together
 *   repliesToOdoo  true: the customer's reply to their confirmation email is kept in the repair
 *                  order (default false: it comes to the mailbox)
 *   keepDays       days a photo stays here after Odoo has it (default 7; see freeSpace)
 */
final class OdooSync
{
    public const FAMILIES = [
        'Cuadros de instrumentos', 'ABS y ESP', 'Displays y cuentakilómetros', 'Pantallas y multimedia',
        'Electrónica de cambio', 'Palancas selectoras', 'Bluetooth Blue&Me', 'Centralitas de motor',
        'Centralitas de climatización', 'BSI y confort', 'Inmovilizadores', 'Otro componente',
    ];
    public const PROPERTIES = [
        'menigar_marca' => 'Marca', 'menigar_modelo' => 'Modelo', 'menigar_matricula' => 'Matrícula',
        'menigar_bastidor' => 'Bastidor', 'menigar_km' => 'Kilómetros', 'menigar_codigo_averia' => 'Código de avería',
    ];
    private const TAGS = ['web' => 'Solicitud web', 'consulta' => 'Consulta previa', 'envio' => 'Envío de pieza'];
    private const TEST_DOMAINS = ['example.invalid', 'example.com', 'example.org', 'example.net', 'example.test'];
    private const MAX_ATTACHMENT = 10 * 1024 * 1024;
    /** From this share of the space on, copies Odoo already has are deleted without waiting keepDays. */
    private const ALMOST_FULL = 0.7;

    private array $cache = [];
    public int $calls = 0;

    public function __construct(private readonly Intake $intake)
    {
        $this->intake->db->exec(<<<'SQL'
CREATE TABLE IF NOT EXISTS odoo_sync (
    request_reference TEXT PRIMARY KEY REFERENCES requests(reference),
    state TEXT NOT NULL DEFAULT 'queued',
    attempts INTEGER NOT NULL DEFAULT 0,
    next_attempt INTEGER NOT NULL DEFAULT 0,
    last_error TEXT NOT NULL DEFAULT '',
    orders TEXT NOT NULL DEFAULT '{}',
    synced_at TEXT NOT NULL DEFAULT ''
);
SQL);
    }

    private function settings(): array
    {
        return is_array($this->intake->config['odoo'] ?? null) ? $this->intake->config['odoo'] : [];
    }

    /** The base URL, or '' when it is missing or not safe to send a key to. */
    public function baseUrl(): string
    {
        $url = trim((string) ($this->settings()['url'] ?? ''));
        $parts = parse_url($url);
        if (!$url || !is_array($parts) || empty($parts['host']) || isset($parts['user']) || isset($parts['pass'])) return '';
        $local = in_array($parts['host'], ['127.0.0.1', 'localhost', '::1'], true);
        if (($parts['scheme'] ?? '') !== 'https' && !(($parts['scheme'] ?? '') === 'http' && $local)) return '';
        return $parts['scheme'] . '://' . $parts['host'] . (isset($parts['port']) ? ':' . $parts['port'] : '');
    }

    private function key(): string
    {
        $file = (string) ($this->settings()['keyFile'] ?? '');
        if ($file !== '' && is_file($file) && is_readable($file)) return trim((string) file_get_contents($file));
        return '';
    }

    public function configured(): bool
    {
        return $this->baseUrl() !== '' && $this->key() !== '';
    }

    /** Whether only test data goes to Odoo. A real customer must never be skipped by an oversight in production. */
    public function testOnly(): bool
    {
        return (bool) ($this->settings()['onlyTestData'] ?? ($this->intake->config['mode'] ?? '') !== 'production');
    }

    public function repliesToOdoo(): bool
    {
        return ($this->settings()['repliesToOdoo'] ?? false) === true;
    }

    public function queue(string $reference): void
    {
        $this->intake->execute('INSERT OR IGNORE INTO odoo_sync(request_reference) VALUES (?)', [$reference]);
    }

    public function state(string $reference): ?array
    {
        $row = $this->intake->one('SELECT * FROM odoo_sync WHERE request_reference=?', [$reference]);
        if ($row) $row['orders'] = json_decode((string) $row['orders'], true) ?: [];
        return $row;
    }

    /** Whether the request still has to go to Odoo. */
    public function waiting(string $reference): bool
    {
        return $this->configured() && in_array($this->state($reference)['state'] ?? '', ['queued', 'error'], true);
    }

    /** Whether another run is sending the request right now. */
    public function sending(string $reference): bool
    {
        $row = $this->state($reference);
        return $row !== null && $row['state'] === 'queued' && (int) $row['next_attempt'] > time();
    }

    /** Links that open each order in Odoo. */
    public function orderUrl(int $id): string
    {
        return $this->baseUrl() . '/odoo/repairs/' . $id;
    }

    /**
     * Sends the requests that are due, or only $only: now, whatever its schedule, or with $force false only if it is due.
     * Returns [reference => 'sent'|'error'|'skipped'].
     */
    public function run(int $limit = 5, ?string $only = null, bool $force = true): array
    {
        if (!$this->configured()) return [];
        if ($only !== null && !$force) {
            $rows = [$this->intake->one("SELECT * FROM odoo_sync WHERE request_reference=? AND state IN ('queued','error') AND next_attempt<=?", [$only, time()])];
        } elseif ($only !== null) {
            $this->queue($only);
            $this->intake->execute("UPDATE odoo_sync SET next_attempt=0, state=CASE WHEN state='skipped' THEN 'queued' ELSE state END WHERE request_reference=? AND state<>'sent'", [$only]);
            $rows = [$this->intake->one('SELECT * FROM odoo_sync WHERE request_reference=?', [$only])];
        } else {
            $statement = $this->intake->db->prepare("SELECT * FROM odoo_sync WHERE state IN ('queued','error') AND next_attempt<=? ORDER BY next_attempt LIMIT " . max(1, min(50, $limit)));
            $statement->execute([time()]);
            $rows = $statement->fetchAll();
        }
        $results = [];
        foreach ($rows as $sync) {
            if (!$sync || $sync['state'] === 'sent') continue;
            $reference = (string) $sync['request_reference'];
            // Claim the row so two simultaneous runs never send the same request twice.
            $claim = $this->intake->db->prepare('UPDATE odoo_sync SET next_attempt=? WHERE request_reference=? AND next_attempt=? AND state=?');
            $claim->execute([time() + 600, $reference, $sync['next_attempt'], $sync['state']]);
            if ($claim->rowCount() !== 1) continue;
            $row = $this->intake->byReference($reference);
            $reason = $this->notTestData($row);
            if ($reason !== '') {
                $this->intake->execute("UPDATE odoo_sync SET state='skipped', last_error=? WHERE request_reference=?", [$reason, $reference]);
                $results[$reference] = 'skipped';
                continue;
            }
            try {
                $orders = $this->push($row);
                $this->intake->execute("UPDATE odoo_sync SET state='sent', last_error='', orders=?, synced_at=?, attempts=attempts+1 WHERE request_reference=?",
                    [json_encode($orders, JSON_THROW_ON_ERROR), $this->intake->now(), $reference]);
                $this->intake->execute('INSERT INTO events(request_reference,kind,actor,created_at) VALUES (?,?,?,?)', [$reference, 'odoo_sent', 'sistema', $this->intake->now()]);
                $results[$reference] = 'sent';
            } catch (Throwable $error) {
                $attempts = (int) $sync['attempts'] + 1;
                $message = $error instanceof RuntimeException ? $error->getMessage() : 'Error interno al preparar los datos para Odoo.';
                $this->intake->execute("UPDATE odoo_sync SET state='error', attempts=?, next_attempt=?, last_error=? WHERE request_reference=?",
                    [$attempts, time() + min(21600, 60 * (2 ** min($attempts, 9))), $this->clean($message), $reference]);
                error_log('MENIGAR Odoo: ' . get_class($error) . ' en ' . $reference);
                $results[$reference] = 'error';
            }
        }
        return $results;
    }

    private function notTestData(array $row): string
    {
        $settings = $this->settings();
        if (!$this->testOnly()) return '';
        $payload = json_decode((string) $row['payload'], true, 512, JSON_THROW_ON_ERROR);
        // Compared by mailbox: «nombre+prueba1@gmail.com» is the same tester as «nombre@gmail.com».
        $email = Intake::mailbox((string) ($payload['customer']['email'] ?? ''));
        $allowed = array_map(fn($a) => Intake::mailbox((string) $a), is_array($settings['allowedEmails'] ?? null) ? $settings['allowedEmails'] : []);
        $domains = array_map(fn($d) => ltrim(strtolower((string) $d), '@'), is_array($settings['allowedDomains'] ?? null) ? $settings['allowedDomains'] : []);
        foreach ([...self::TEST_DOMAINS, ...$domains] as $domain) if ($domain !== '' && str_ends_with($email, '@' . $domain)) return '';
        if (in_array($email, $allowed, true)) return '';
        return 'No se envía a la prueba de Odoo: el correo no es de prueba. Usa una dirección de la empresa, @example.invalid o una de las autorizadas.';
    }

    private function clean(string $message): string
    {
        $key = $this->key();
        if ($key !== '') $message = str_replace($key, '***', $message);
        $message = preg_replace('/bearer\s+\S+/i', 'bearer ***', $message) ?? '';
        return mb_substr(trim($message), 0, 300);
    }

    // ------------------------------------------------------------------ JSON-2

    private function call(string $model, string $method, array $params = []): mixed
    {
        $base = $this->baseUrl();
        $key = $this->key();
        $db = (string) ($this->settings()['db'] ?? '');
        if ($base === '' || $key === '' || preg_match('/[\r\n\0]/', $key . $db)) throw new RuntimeException('La conexión con Odoo no está configurada.');
        $isHttps = str_starts_with($base, 'https://');
        $body = json_encode($params ?: new \stdClass(), JSON_THROW_ON_ERROR | JSON_UNESCAPED_UNICODE);
        $headers = ['Authorization: bearer ' . $key, 'Content-Type: application/json; charset=utf-8', 'User-Agent: menigar-formulario/1'];
        if ($db !== '') $headers[] = 'X-Odoo-Database: ' . $db;
        $url = $base . '/json/2/' . $model . '/' . $method;
        $this->calls++;
        if (function_exists('curl_init')) {
            $curl = curl_init($url);
            curl_setopt_array($curl, [CURLOPT_POST => true, CURLOPT_POSTFIELDS => $body, CURLOPT_HTTPHEADER => $headers,
                CURLOPT_RETURNTRANSFER => true, CURLOPT_CONNECTTIMEOUT => 8, CURLOPT_TIMEOUT => 30, CURLOPT_FOLLOWLOCATION => false,
                CURLOPT_SSL_VERIFYPEER => true, CURLOPT_SSL_VERIFYHOST => 2,
                CURLOPT_PROTOCOLS => $isHttps ? CURLPROTO_HTTPS : (CURLPROTO_HTTP | CURLPROTO_HTTPS)]);
            $response = curl_exec($curl);
            $status = (int) curl_getinfo($curl, CURLINFO_RESPONSE_CODE);
            $failure = $response === false ? curl_error($curl) : '';
            curl_close($curl);
        } else {
            $context = stream_context_create([
                'http' => ['method' => 'POST', 'header' => implode("\r\n", $headers), 'content' => $body,
                    'timeout' => 30, 'ignore_errors' => true, 'follow_location' => 0],
                'ssl' => ['verify_peer' => true, 'verify_peer_name' => true],
            ]);
            $response = @file_get_contents($url, false, $context);
            $status = preg_match('~^HTTP/\S+\s+(\d{3})~', $http_response_header[0] ?? '', $m) ? (int) $m[1] : 0;
            $failure = $response === false ? 'sin respuesta' : '';
        }
        if ($response === false || $status === 0) throw new RuntimeException('No se pudo conectar con Odoo (' . $this->clean((string) $failure) . ').');
        $decoded = json_decode((string) $response, true);
        if ($status >= 400) {
            $detail = is_array($decoded) ? trim(($decoded['name'] ?? '') . ': ' . ($decoded['message'] ?? ''), ': ') : '';
            if ($status === 401) throw new RuntimeException('Odoo no acepta la clave: no es válida o ha caducado. Crea otra y guárdala con scripts/guardar_clave_odoo.py.');
            throw new RuntimeException('Odoo respondió ' . $status . ' en ' . $model . '.' . $method . ($detail !== '' ? ': ' . $detail : '') . '.');
        }
        return $decoded;
    }

    private function findOrCreate(string $model, array $domain, array $values): int
    {
        $found = $this->call($model, 'search_read', ['domain' => $domain, 'fields' => ['id'], 'limit' => 1]);
        if ($found) return (int) $found[0]['id'];
        return (int) $this->call($model, 'create', ['vals_list' => [$values]])[0];
    }

    /**
     * The contact the repair orders go to. The NIF (or, without one, the same name and email) finds the
     * customer. When this request brings another email, phone or address than the customer's card, the
     * orders go to a contact inside that customer with this request's data, so the service-sheet email
     * and the MRW return use what the customer wrote now. The card itself is never overwritten: when the email is the
     * same too, only what it did not have yet is filled in (a consultation brings no address; the shipment after it does).
     */
    private function customerFor(array $customer, array $domain, array $values): int
    {
        $fields = ['email', 'phone', 'street', 'zip', 'city'];
        $found = $this->call('res.partner', 'search_read', ['domain' => $domain, 'fields' => ['name', ...$fields], 'limit' => 1]);
        if (!$found) return (int) $this->call('res.partner', 'create', ['vals_list' => [$values]])[0];
        $card = $found[0];
        // Only what the customer wrote this time counts: an empty field in the request is not a change.
        $given = array_filter(array_intersect_key($values, array_flip($fields)), static fn($value) => (string) $value !== '');
        $differs = static fn(array $record, array $keys): bool => (bool) array_filter($keys,
            fn($key) => self::comparable($key, (string) ($record[$key] ?? '')) !== self::comparable($key, (string) $given[$key]));
        $fill = self::missing($card, $given);
        if ($fill) {
            $location = isset($fill['street']) ? array_filter(array_intersect_key($values, ['state_id' => 1, 'country_id' => 1])) : [];
            $this->call('res.partner', 'write', ['ids' => [(int) $card['id']], 'vals' => $fill + $location]);
            $card = [...$card, ...$fill];
        }
        if (!$differs($card, array_keys($given))) return (int) $card['id'];

        $name = trim((string) ($customer['contact'] ?? '')) !== '' ? trim((string) $customer['contact']) : (string) $values['name'];
        $ownAddress = $differs($card, array_values(array_intersect(['street', 'zip', 'city'], array_keys($given))));
        $contacts = $this->call('res.partner', 'search_read', ['domain' => [['parent_id', '=', (int) $card['id']]], 'fields' => ['name', ...$fields]]);
        foreach ($contacts as $contact) {
            if (self::comparable('name', (string) $contact['name']) === self::comparable('name', $name) && !$differs($contact, array_keys($given))) {
                return (int) $contact['id'];
            }
        }
        // «delivery» keeps its own address (Odoo copies the parent's into a plain «contact»).
        // Mark auto-created child contacts so reception verifies identity before shipping or invoicing.
        return (int) $this->call('res.partner', 'create', ['vals_list' => [array_filter([
            'parent_id' => (int) $card['id'], 'type' => $ownAddress ? 'delivery' : 'contact', 'name' => $name, ...$given,
            'country_id' => $values['country_id'] ?? null, 'state_id' => $ownAddress ? ($values['state_id'] ?? null) : null,
            'lang' => $values['lang'] ?? null,
            'comment' => '<p>Contacto creado automáticamente desde solicitud web (datos distintos a la ficha principal): verificar identidad antes de facturar o enviar.</p>',
        ], static fn($value) => $value !== null && $value !== '')]])[0];
    }

    /** What the card of this same customer (same email) still lacks: the phone, or the address when it has none at all. */
    private static function missing(array $card, array $given): array
    {
        if (!isset($given['email']) || self::comparable('email', (string) ($card['email'] ?? '')) !== self::comparable('email', (string) $given['email'])) return [];
        $address = ['street' => 1, 'zip' => 1, 'city' => 1];
        $fill = trim((string) ($card['phone'] ?? '')) === '' ? array_intersect_key($given, ['phone' => 1]) : [];
        if (trim(implode('', array_map('strval', array_intersect_key($card, $address)))) === '' && isset($given['street'])) $fill += array_intersect_key($given, $address);
        return $fill;
    }

    /** The same email, phone or address however it is written (case, spaces, +34). */
    private static function comparable(string $field, string $value): string
    {
        $value = mb_strtolower(trim(preg_replace('/\s+/u', ' ', $value) ?? ''));
        if ($field !== 'phone') return $value;
        $digits = preg_replace('/\D+/', '', $value) ?? '';
        return preg_replace('/^(?:00)?34(?=\d{9}$)/', '', $digits) ?? $digits;
    }

    /** The customer's own card: the contact itself, or the company it belongs to. */
    private function cardOf(int $partner): int
    {
        $parent = $this->call('res.partner', 'search_read', ['domain' => [['id', '=', $partner]], 'fields' => ['parent_id'], 'limit' => 1])[0]['parent_id'] ?? null;
        return is_array($parent) ? (int) $parent[0] : ((int) $parent ?: $partner);
    }

    /**
     * The NIF leads (team request, 9 Dec 2026): a customer is found by NIF whatever name or email comes with it.
     * When no card has this NIF yet but one without NIF has the same name and email, that card is this customer:
     * it gets the NIF instead of a second card being made. Only an empty NIF is ever filled; one never changes.
     */
    private function adoptTaxId(string $taxId, array $values): void
    {
        if (($values['email'] ?? '') === '') return;
        if ($this->call('res.partner', 'search_read', ['domain' => [['vat', 'in', [$taxId, 'ES' . $taxId]]], 'fields' => ['id'], 'limit' => 1])) return;
        $found = $this->call('res.partner', 'search_read', ['domain' => [['vat', '=', false], ['parent_id', '=', false],
            ['email', '=ilike', (string) $values['email']], ['name', '=ilike', (string) $values['name']], ['user_ids', '=', false]],
            'fields' => ['is_company'], 'limit' => 1]);
        if (!$found) return;
        $this->call('res.partner', 'write', ['ids' => [(int) $found[0]['id']], 'vals' => ['vat' => $taxId]]);
        // Odoo 20 recomputes «company or person» when the NIF changes; it stays what it was.
        $this->call('res.partner', 'write', ['ids' => [(int) $found[0]['id']], 'vals' => ['is_company' => (bool) ($found[0]['is_company'] ?? false)]]);
    }

    /**
     * A shipping address other than the billing one is kept as a delivery address inside the customer's card
     * (team request, 9 Dec 2026), so it is there for the next order and for the MRW return; the same address
     * written again is the same delivery address. The order points to it; the notes keep the line too.
     */
    private function shippingFor(array $customer, int $partner, string $reference, ?int $spain): ?int
    {
        $address = ['street' => (string) ($customer['returnAddress'] ?? ''), 'zip' => (string) ($customer['returnPostalCode'] ?? ''), 'city' => (string) ($customer['returnCity'] ?? '')];
        if (trim($address['street']) === '') return null;
        $card = $this->cardOf($partner);
        $known = $this->call('res.partner', 'search_read', ['domain' => [['parent_id', '=', $card], ['type', '=', 'delivery']], 'fields' => ['street', 'zip', 'city']]);
        foreach ($known as $contact) {
            $same = true;
            foreach ($address as $field => $value) $same = $same && self::comparable($field, (string) ($contact[$field] ?? '')) === self::comparable($field, $value);
            if ($same) return (int) $contact['id'];
        }
        $country = trim((string) ($customer['returnCountry'] ?? ''));
        $inSpain = in_array(mb_strtolower($country, 'UTF-8'), ['', 'españa', 'espana', 'spain', 'es'], true);
        $countryId = $inSpain ? $spain : ($this->call('res.country', 'search_read', ['domain' => [['name', '=ilike', $country]], 'fields' => ['id'], 'limit' => 1])[0]['id'] ?? null);
        $name = trim((string) ($customer['contact'] ?? '')) !== '' ? trim((string) $customer['contact']) : (string) ($customer['name'] ?? '');
        return (int) $this->call('res.partner', 'create', ['vals_list' => [array_filter([
            'parent_id' => $card, 'type' => 'delivery', 'name' => $name, ...$address,
            'country_id' => $countryId, 'state_id' => $inSpain ? $this->province($address['zip']) : null, 'lang' => $this->spanish(),
            'comment' => '<p>Dirección de envío indicada en la solicitud web ' . htmlspecialchars($reference, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') . '.</p>',
        ], static fn($value) => $value !== null && $value !== '')]])[0];
    }

    private function cached(string $key, callable $make): mixed
    {
        return $this->cache[$key] ??= $make();
    }

    // ------------------------------------------------------------------ the request

    public static function validTaxId(string $value): string
    {
        $id = strtoupper((string) preg_replace('/[\s.\-]/', '', $value));
        if (str_starts_with($id, 'ES')) $id = substr($id, 2);
        $letters = 'TRWAGMYFPDXBNJZSQVHLCKE';
        if (preg_match('/^\d{8}[A-Z]$/D', $id)) return $letters[(int) substr($id, 0, 8) % 23] === $id[8] ? $id : '';
        if (preg_match('/^[XYZ]\d{7}[A-Z]$/D', $id)) {
            $number = strpos('XYZ', $id[0]) * 10000000 + (int) substr($id, 1, 7);
            return $letters[$number % 23] === $id[8] ? $id : '';
        }
        if (preg_match('/^[ABCDEFGHJNPQRSUVW]\d{7}[0-9A-J]$/D', $id)) {
            $sum = 0;
            for ($i = 0; $i < 7; $i++) {
                $digit = (int) $id[$i + 1];
                $sum += $i % 2 === 1 ? $digit : intdiv($digit * 2, 10) + ($digit * 2) % 10;
            }
            $control = (10 - $sum % 10) % 10;
            return in_array($id[8], [(string) $control, 'JABCDEFGHI'[$control]], true) ? $id : '';
        }
        return '';
    }

    /** Spanish postal-code prefix (01–52) => Odoo province code. */
    private const PROVINCES = ['VI', 'AB', 'A', 'AL', 'AV', 'BA', 'PM', 'B', 'BU', 'CC', 'CA', 'CS', 'CR', 'CO', 'C', 'CU', 'GI', 'GR',
        'GU', 'SS', 'H', 'HU', 'J', 'LE', 'L', 'LO', 'LU', 'M', 'MA', 'MU', 'NA', 'OR', 'O', 'P', 'GC', 'PO', 'SA', 'TF', 'S', 'SG', 'SE',
        'SO', 'T', 'TE', 'TO', 'V', 'VA', 'BI', 'ZA', 'Z', 'CE', 'ME'];

    /** Customers type carelessly: tidy what can be tidied without guessing. */
    private static function tidy(array $payload): array
    {
        $line = static fn($value) => trim((string) preg_replace('/\s+/u', ' ', (string) $value));
        $customer = $payload['customer'] ?? [];
        foreach ($customer as $field => $value) if (is_string($value)) $customer[$field] = $line($value);
        $customer['email'] = strtolower($customer['email'] ?? '');
        // A Spanish postal code typed without its leading zero (4006 for Almería).
        foreach (['postalCode' => 'country', 'returnPostalCode' => 'returnCountry'] as $field => $country) {
            $inSpain = in_array(mb_strtolower($customer[$country] ?? '', 'UTF-8'), ['', 'españa', 'espana', 'spain', 'es'], true);
            if ($inSpain && preg_match('/^\d{4}$/D', $customer[$field] ?? '')) $customer[$field] = '0' . $customer[$field];
        }
        $vehicle = $payload['vehicle'] ?? [];
        foreach (['brand', 'model', 'plate', 'vin', 'year', 'km'] as $field) if (isset($vehicle[$field])) $vehicle[$field] = $line($vehicle[$field]);
        if (($vehicle['plate'] ?? '') !== '') $vehicle['plate'] = mb_strtoupper($vehicle['plate'], 'UTF-8');
        if (($vehicle['vin'] ?? '') !== '') $vehicle['vin'] = strtoupper((string) preg_replace('/[\s.\-]/', '', $vehicle['vin']));
        return ['customer' => $customer, 'vehicle' => $vehicle] + $payload;
    }

    private function province(string $zip): ?int
    {
        if (!preg_match('/^(\d{2})\d{3}$/D', $zip) || (int) substr($zip, 0, 2) < 1 || (int) substr($zip, 0, 2) > 52) return null;
        $code = self::PROVINCES[(int) substr($zip, 0, 2) - 1];
        return $this->cached('province:' . $code, fn() => $this->call('res.country.state', 'search_read',
            ['domain' => [['country_id.code', '=', 'ES'], ['code', '=', $code]], 'fields' => ['id'], 'limit' => 1])[0]['id'] ?? null);
    }

    private static function notes(string $code, string $reference, array $payload, array $unit, string $rejectedTaxId, string $created): string
    {
        $vehicle = $payload['vehicle'] ?? [];
        $customer = $payload['customer'] ?? [];
        $repair = ($payload['intent'] ?? '') === 'repair';
        $returnTo = $repair && ($customer['returnDifferent'] ?? false)
            ? trim(implode(', ', array_filter([$customer['returnAddress'] ?? '', trim(($customer['returnPostalCode'] ?? '') . ' ' . ($customer['returnCity'] ?? '')), $customer['returnCountry'] ?? ''])))
            : '';
        $model = ($vehicle['modelUnknown'] ?? false) ? 'por identificar' : (string) ($vehicle['model'] ?? '');
        $rows = [
            'Código de pieza' => $code, 'Solicitud web' => $reference,
            'Modalidad' => ($payload['intent'] ?? '') === 'repair' ? 'Envío de pieza' : 'Consulta',
            'Pieza' => $unit['componentName'] ?? '', 'Fabricante' => $unit['manufacturer'] ?? '',
            'Referencia que indica el cliente' => ($unit['unknownReference'] ?? false) ? 'Sin identificar' : ($unit['reference'] ?? ''),
            'Qué ocurre' => $unit['symptoms'] ?? '', 'Códigos de avería' => $unit['dtc'] ?? '', 'Accesorios' => $unit['accessories'] ?? '',
            'Vehículo' => trim(($unit['vehicleBrand'] ?: ($vehicle['brand'] ?? '')) . ' ' . ($unit['vehicleModel'] ?: $model)),
            'Matrícula' => $vehicle['plate'] ?? '', 'Bastidor' => $vehicle['vin'] ?? '',
            'Persona de contacto' => $customer['contact'] ?? '',
            'Cómo nos llega la pieza' => $repair ? (['agencia_cliente' => 'La envía el cliente por agencia', 'entrega_mano' => 'La trae en mano'][$customer['deliveryMethod'] ?? ''] ?? '') : '',
            'Devolución' => $repair ? (['mrw_menigar' => 'Por MRW, la gestiona MENIGAR', 'recogida_mano' => 'La recoge en mano'][$customer['returnMethod'] ?? ''] ?? '') : '',
            'Dirección de envío (distinta de la de facturación)' => $returnTo,
            'NIF no válido, sin pasar a la ficha' => $rejectedTaxId,
            'Condiciones de envío y reparación' => Intake::acceptedTerms($payload, $created),
        ];
        foreach ($unit['answers'] ?? [] as $item) $rows[(string) ($item['question'] ?? '')] = (string) ($item['answer'] ?? '');
        $html = '';
        foreach ($rows as $label => $value) {
            if ((string) $value === '') continue;
            $html .= '<p><strong>' . htmlspecialchars($label, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') . ':</strong> ' . nl2br(htmlspecialchars((string) $value, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8')) . '</p>';
        }
        return $html;
    }

    /** @return array<string,int> piece code => Odoo repair order id */
    public function push(array $row): array
    {
        $reference = (string) $row['reference'];
        $payload = self::tidy(json_decode((string) $row['payload'], true, 512, JSON_THROW_ON_ERROR));
        $customer = $payload['customer'] ?? [];
        $vehicle = $payload['vehicle'] ?? [];

        $tags = $this->cached('tags', function (): array {
            $ids = [];
            foreach (self::TAGS as $key => $name) $ids[$key] = $this->findOrCreate('repair.tags', [['name', '=', $name]], ['name' => $name]);
            return $ids;
        });
        $spain = $this->cached('spain', fn() => $this->call('res.country', 'search_read', ['domain' => [['code', '=', 'ES']], 'fields' => ['id'], 'limit' => 1])[0]['id'] ?? null);

        $taxId = self::validTaxId((string) ($customer['taxId'] ?? ''));
        $rejected = ($customer['taxId'] ?? '') !== '' && $taxId === '' ? (string) $customer['taxId'] : '';
        $email = (string) ($customer['email'] ?? '');
        // NIF identifies a customer. An email alone does not (families and workshops share one; it may even be
        // an Odoo user's), so it only reuses a contact with the same name that is not an internal user.
        $domain = $taxId !== '' ? [['vat', 'in', [$taxId, 'ES' . $taxId]]]
            : [['email', '=ilike', $email], ['name', '=ilike', (string) ($customer['name'] ?? '')], ['user_ids', '=', false]];
        $comment = '';
        if (($customer['contact'] ?? '') !== '') $comment .= '<p>Persona de contacto: ' . htmlspecialchars($customer['contact'], ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') . '</p>';
        if (($customer['province'] ?? '') !== '') $comment .= '<p>Provincia: ' . htmlspecialchars($customer['province'], ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') . '</p>';
        $partnerValues = array_filter([
            'name' => $customer['name'] ?? 'Cliente sin nombre', 'is_company' => ($customer['type'] ?? '') === 'taller',
            'email' => $email, 'phone' => $customer['phone'] ?? '', 'street' => $customer['address'] ?? '',
            'zip' => $customer['postalCode'] ?? '', 'city' => $customer['city'] ?? '', 'vat' => $taxId,
            'country_id' => $spain, 'state_id' => $this->province($customer['postalCode'] ?? ''),
            'comment' => $comment, 'lang' => $this->spanish(),
        ], static fn($value) => $value !== '' && $value !== null);
        if ($taxId !== '') $this->adoptTaxId($taxId, $partnerValues);
        $partner = $this->customerFor($customer, $domain, $partnerValues);
        $vehicleId = $this->vehicleFor($vehicle, $partner);
        $shipping = ($payload['intent'] ?? '') === 'repair' && ($customer['returnDifferent'] ?? false)
            ? $this->shippingFor($customer, $partner, $reference, $spain) : null;

        $orders = [];
        $vehicleProperties = array_filter([
            'menigar_marca' => $vehicle['brand'] ?? '', 'menigar_modelo' => ($vehicle['modelUnknown'] ?? false) ? '' : ($vehicle['model'] ?? ''),
            'menigar_matricula' => $vehicle['plate'] ?? '', 'menigar_bastidor' => $vehicle['vin'] ?? '',
            'menigar_km' => $vehicle['km'] ?? '',
        ], static fn($value) => $value !== '');

        foreach ($payload['units'] ?? [] as $index => $unit) {
            $number = $index + 1;
            $code = $reference . '-P' . $number;
            $family = in_array($unit['componentName'] ?? '', self::FAMILIES, true) ? $unit['componentName'] : 'Otro componente';
            $product = $this->cached('product:' . $family, fn() => $this->findOrCreate('product.product', [['name', '=', $family]],
                ['name' => $family, 'type' => 'consu', 'sale_ok' => false, 'purchase_ok' => false]));
            $existing = $this->call('repair.order', 'search_read', ['domain' => [['name', '=', $code]], 'fields' => ['id'], 'limit' => 1]);
            $link = $vehicleId ? ['x_menigar_vehiculo_id' => $vehicleId] : [];
            if ($shipping && in_array('x_menigar_direccion_envio_id', $this->orderFields(), true)) $link['x_menigar_direccion_envio_id'] = $shipping;
            if ($existing) {
                $order = (int) $existing[0]['id'];
                if ($link) $this->call('repair.order', 'write', ['ids' => [$order], 'vals' => $link]);
            } else {
                $order = (int) $this->call('repair.order', 'create', ['vals_list' => [[
                    'name' => $code, 'partner_id' => $partner, 'product_id' => $product,
                    'tag_ids' => [[6, 0, $this->orderTags($tags, $payload)]],
                    'under_warranty' => false, 'internal_notes' => self::notes($code, $reference, $payload, $unit, $rejected, (string) $row['created_at']),
                ] + $link + $this->answerFields($unit, self::vehicleLine($payload['vehicle'] ?? [], $unit))]])[0];
            }
            $orders[$code] = $order;

            $unitVehicle = $vehicleProperties;
            if (($unit['vehicleBrand'] ?? '') !== '') $unitVehicle['menigar_marca'] = $unit['vehicleBrand'];
            if (($unit['vehicleModel'] ?? '') !== '') $unitVehicle['menigar_modelo'] = $unit['vehicleModel'];
            // The fault code is per piece, shown at a glance next to the kilometres (team request, 26 Nov 2026).
            if (trim((string) ($unit['dtc'] ?? '')) !== '') $unitVehicle['menigar_codigo_averia'] = trim((string) $unit['dtc']);
            if ($unitVehicle) {
                $this->cached('properties', fn() => $this->ensureProperties($order));
                $this->call('repair.order', 'write', ['ids' => [$order], 'vals' => ['repair_properties' => $unitVehicle]]);
            }
            $this->attachFiles($reference, $number, $order);
        }
        return $orders;
    }

    /**
     * The piece's own questions, in the custom fields created in Odoo by scripts/configurar_odoo.py
     * (x_menigar_<key>, x_menigar_tipo to show the right group, and the reference and fault for the
     * service sheet). Fields that do not exist are simply skipped:
     * the answers are always in the notes too.
     */
    /** The x_menigar_* fields the repair orders of this Odoo have (set up by scripts/configurar_odoo.py). */
    private function orderFields(): array
    {
        return array_keys($this->orderFieldOptions());
    }

    /** Each of those fields with the options of its list, or null when it is not a list. @return array<string,?list<string>> */
    private function orderFieldOptions(): array
    {
        return $this->cached('answerFields', function (): array {
            $fields = $this->call('repair.order', 'fields_get', ['attributes' => ['type', 'selection']]);
            $fields = is_array($fields) ? array_filter($fields, static fn($name) => str_starts_with((string) $name, 'x_menigar_'), ARRAY_FILTER_USE_KEY) : [];
            return array_map(static fn($field) => is_array($field['selection'] ?? null) ? array_map(static fn($option) => (string) $option[0], $field['selection']) : null, $fields);
        });
    }

    /**
     * The vehicle of the list «Vehículos» for this request: found by VIN, which identifies the car, or by plate
     * however it is written; otherwise created for the customer (the company, when the order goes to a contact
     * inside it). Null when this Odoo has no vehicle list or the request gives neither plate nor VIN.
     */
    private function vehicleFor(array $vehicle, int $partner): ?int
    {
        if (!in_array('x_menigar_vehiculo_id', $this->orderFields(), true)) return null;
        $plate = trim((string) ($vehicle['plate'] ?? ''));
        $vin = trim((string) ($vehicle['vin'] ?? ''));
        if ($plate === '' && $vin === '') return null;
        $compact = static fn(string $value): string => strtoupper((string) preg_replace('/[\s.\-]/', '', $value));
        $plates = array_values(array_unique(array_filter([$plate, $compact($plate),
            preg_match('/^(\d{4})([A-Z]{3})$/D', $compact($plate), $m) ? $m[1] . ' ' . $m[2] : ''])));
        $searches = [];
        if ($vin !== '') $searches[] = [['x_bastidor', 'in', array_values(array_unique([$vin, $compact($vin)]))]];
        if ($plate !== '') $searches[] = [['x_matricula', 'in', $plates]];
        foreach ($searches as $domain) {
            $found = $this->call('x_menigar_vehiculo', 'search_read', ['domain' => $domain, 'fields' => ['id'], 'limit' => 1]);
            if ($found) return (int) $found[0]['id'];
        }
        $owner = $this->cardOf($partner);
        // Current Spanish plates are kept as «1234 ABC», however they were typed.
        $stored = preg_match('/^(\d{4})([A-Z]{3})$/D', $compact($plate), $m) ? $m[1] . ' ' . $m[2] : $plate;
        return (int) $this->call('x_menigar_vehiculo', 'create', ['vals_list' => [array_filter([
            'x_matricula' => $stored, 'x_bastidor' => $compact($vin), 'x_marca' => trim((string) ($vehicle['brand'] ?? '')),
            'x_modelo' => ($vehicle['modelUnknown'] ?? false) ? '' : trim((string) ($vehicle['model'] ?? '')), 'x_partner_id' => $owner,
        ], static fn($value) => $value !== '' && $value !== 0)]])[0];
    }

    private function answerFields(array $unit, string $vehicle = ''): array
    {
        $existing = $this->orderFields();
        $values = [];
        if (in_array('x_menigar_tipo', $existing, true) && ($unit['componentKey'] ?? '') !== '') $values['x_menigar_tipo'] = (string) $unit['componentKey'];
        // What the customer said, in plain fields the service sheet can print without the internal notes.
        if (in_array('x_menigar_referencia', $existing, true)) $values['x_menigar_referencia'] = ($unit['reference'] ?? '') !== '' ? (string) $unit['reference'] : 'Sin identificar (foto de la etiqueta)';
        if (in_array('x_menigar_averia', $existing, true)) $values['x_menigar_averia'] = (string) ($unit['symptoms'] ?? '');
        if (in_array('x_menigar_vehiculo', $existing, true)) $values['x_menigar_vehiculo'] = $vehicle;
        if (in_array('x_menigar_codigo_averia', $existing, true)) $values['x_menigar_codigo_averia'] = (string) ($unit['dtc'] ?? '');
        foreach ($unit['answers'] ?? [] as $item) {
            $field = 'x_menigar_' . ($item['key'] ?? '');
            $value = (string) ($item['value'] ?? '');
            // Odoo refuses the whole order over an option its list does not have yet; the notes always carry the answer.
            if (in_array($field, $existing, true) && in_array($value, $this->orderFieldOptions()[$field] ?? [$value], true)) $values[$field] = $value;
        }
        return $values;
    }

    /** One line with the vehicle for the service sheet: «Volkswagen Golf VII · 1234 ABC · VIN …». */
    private static function vehicleLine(array $vehicle, array $unit): string
    {
        $model = trim((($unit['vehicleBrand'] ?? '') ?: ($vehicle['brand'] ?? '')) . ' ' . (($unit['vehicleModel'] ?? '') ?: (($vehicle['modelUnknown'] ?? false) ? '' : ($vehicle['model'] ?? ''))));
        return implode(' · ', array_filter([$model, $vehicle['plate'] ?? '', ($vehicle['vin'] ?? '') !== '' ? 'VIN ' . $vehicle['vin'] : '', ($vehicle['km'] ?? '') !== '' ? $vehicle['km'] . ' km' : '']));
    }

    private function orderTags(array $tags, array $payload): array
    {
        $ids = [$tags['web'], ($payload['intent'] ?? '') === 'repair' ? $tags['envio'] : $tags['consulta']];
        $testTag = trim((string) ($this->settings()['testTag'] ?? ''));
        if ($testTag !== '') $ids[] = $this->cached('testTag', fn() => $this->findOrCreate('repair.tags', [['name', '=', $testTag]], ['name' => $testTag]));
        return $ids;
    }

    private function ensureProperties(int $order): bool
    {
        $type = $this->call('repair.order', 'search_read', ['domain' => [['id', '=', $order]], 'fields' => ['picking_type_id'], 'limit' => 1])[0]['picking_type_id'] ?? null;
        $type = is_array($type) ? (int) $type[0] : (int) $type;
        $current = $this->call('stock.picking.type', 'search_read', ['domain' => [['id', '=', $type]], 'fields' => ['repair_properties_definition'], 'limit' => 1]);
        $definition = is_array($current[0]['repair_properties_definition'] ?? null) ? $current[0]['repair_properties_definition'] : [];
        $names = array_column($definition, 'name');
        $added = false;
        foreach (self::PROPERTIES as $name => $label) {
            if (!in_array($name, $names, true)) { $definition[] = ['name' => $name, 'string' => $label, 'type' => 'char']; $added = true; }
        }
        if ($added) $this->call('stock.picking.type', 'write', ['ids' => [$type], 'vals' => ['repair_properties_definition' => $definition]]);
        return true;
    }

    private function attachFiles(string $reference, int $unitNumber, int $order): void
    {
        $statement = $this->intake->db->prepare('SELECT id,name,mime,bytes,sha256,path FROM files WHERE request_reference=? AND unit_number=? ORDER BY rowid');
        $statement->execute([$reference, $unitNumber]);
        $uploadsRoot = realpath($this->intake->storage . '/uploads');
        if ($uploadsRoot === false) return;
        $extensions = ['image/jpeg' => '.jpg', 'image/png' => '.png', 'image/webp' => '.webp', 'application/pdf' => '.pdf'];
        $seen = [];
        foreach ($statement->fetchAll() as $file) {
            if ((int) $file['bytes'] > self::MAX_ATTACHMENT) continue;
            $ext = $extensions[(string) $file['mime']] ?? null;
            if ($ext === null) continue;
            if (!preg_match('~^SOL-\d{8}-[A-F0-9]{8}/[a-f0-9]{48}\.bin$~D', (string) $file['path'])) {
                throw new RuntimeException('Ruta de archivo no válida para ' . $reference . '-P' . $unitNumber . '.');
            }
            // Enforce an extension matching the verified MIME type so untrusted filenames (.html, .svg) never reach Odoo.
            $stem = pathinfo((string) $file['name'], PATHINFO_FILENAME) ?: 'archivo';
            $name = $stem . $ext;
            if (isset($seen[$name])) $name = $stem . ' (' . (++$seen[$name]) . ')' . $ext;
            else $seen[$name] = 1;
            $exists = $this->call('ir.attachment', 'search_read', ['domain' => [['res_model', '=', 'repair.order'], ['res_id', '=', $order], ['name', '=', $name]], 'fields' => ['id'], 'limit' => 1]);
            if ($exists) { $this->remember((string) $file['id'], (int) $exists[0]['id']); continue; }
            $realPath = realpath($uploadsRoot . '/' . $file['path']);
            if ($realPath === false || !str_starts_with($realPath, $uploadsRoot . '/') || !is_file($realPath)) {
                throw new RuntimeException('No se encuentra en el servidor un archivo de ' . $reference . '-P' . $unitNumber . '.');
            }
            if (filesize($realPath) !== (int) $file['bytes'] || !hash_equals((string) $file['sha256'], (string) hash_file('sha256', $realPath))) {
                throw new RuntimeException('Error de integridad en un archivo de ' . $reference . '-P' . $unitNumber . '.');
            }
            $content = file_get_contents($realPath);
            if ($content === false) throw new RuntimeException('No se encuentra en el servidor un archivo de ' . $reference . '-P' . $unitNumber . '.');
            // Odoo makes photos over 1920 px smaller unless told not to; kept as sent, freeSpace can tell it is the same file.
            $created = $this->call('ir.attachment', 'create', ['context' => ['image_no_postprocess' => true], 'vals_list' => [[
                'name' => $name, 'res_model' => 'repair.order', 'res_id' => $order, 'mimetype' => $file['mime'],
                $this->contentField() => base64_encode($content),
            ]]]);
            $this->remember((string) $file['id'], (int) $created[0]);
        }
    }

    private function remember(string $file, int $attachment): void
    {
        $this->intake->execute('INSERT INTO odoo_files(file_id,attachment_id) VALUES (?,?) ON CONFLICT(file_id) DO UPDATE SET attachment_id=excluded.attachment_id', [$file, $attachment]);
    }

    /**
     * Deletes from this server the photos and reports Odoo already has, so the space never runs out (23 Dec 2026).
     * A copy goes only when Odoo answers that it holds that very file (size and SHA-1) in one of the request's
     * orders, and keepDays after it was sent; sooner when the space is ALMOST_FULL. Anything else stays here.
     * Returns how many were deleted.
     */
    public function freeSpace(): int
    {
        if (!$this->configured()) return 0;
        $days = max(0, (int) ($this->settings()['keepDays'] ?? 7));
        if ($this->intake->storageBytes() > self::ALMOST_FULL * $this->intake->storageBudget()) $days = 0;
        $statement = $this->intake->db->prepare("SELECT f.id,f.request_reference,f.bytes,f.path,o.attachment_id,s.orders FROM odoo_files o
            JOIN files f ON f.id=o.file_id JOIN odoo_sync s ON s.request_reference=f.request_reference
            WHERE o.purged_at='' AND s.state='sent' AND s.synced_at<=? ORDER BY s.synced_at");
        $statement->execute([gmdate('Y-m-d\TH:i:s\Z', time() - $days * 86400)]);
        $copies = $statement->fetchAll();
        if (!$copies) return 0;
        $held = array_column($this->call('ir.attachment', 'search_read', [
            'domain' => [['id', 'in', array_map('intval', array_column($copies, 'attachment_id'))], ['res_model', '=', 'repair.order']],
            'fields' => ['res_id', 'file_size', 'checksum']]), null, 'id');
        $same = array_filter($copies, function (array $copy) use ($held): bool {
            $there = $held[(int) $copy['attachment_id']] ?? null;
            $path = $this->intake->storage . '/uploads/' . $copy['path'];
            return $there && in_array((int) $there['res_id'], array_map('intval', json_decode((string) $copy['orders'], true) ?: []), true)
                && (int) $there['file_size'] === (int) $copy['bytes'] && is_file($path)
                && hash_equals((string) $there['checksum'], (string) sha1_file($path));
        });
        if (!$same) return 0;
        // Noted first and deleted afterwards: the database never counts on a file that is no longer there.
        // Each copy is noted once, even if the scheduled task and a new request coincide.
        $now = $this->intake->now();
        $this->intake->db->exec('BEGIN IMMEDIATE');
        try {
            $note = $this->intake->db->prepare("UPDATE odoo_files SET purged_at=? WHERE file_id=? AND purged_at=''");
            $same = array_filter($same, static fn(array $copy): bool => $note->execute([$now, $copy['id']]) && $note->rowCount() === 1);
            foreach (array_unique(array_column($same, 'request_reference')) as $reference) {
                $this->intake->execute('INSERT INTO events(request_reference,kind,actor,created_at) VALUES (?,?,?,?)', [$reference, 'copies_in_odoo', 'sistema', $now]);
            }
            $this->intake->db->exec('COMMIT');
        } catch (Throwable $error) { $this->intake->db->exec('ROLLBACK'); throw $error; }
        foreach ($same as $copy) {
            $path = $this->intake->storage . '/uploads/' . $copy['path'];
            if (!unlink($path)) error_log('MENIGAR espacio: no se pudo borrar una copia de ' . $copy['request_reference']);
            @rmdir(dirname($path));
        }
        return count($same);
    }

    /**
     * Makes the customer's reply to their confirmation land in their repair order (the first piece's) and not in the
     * mailbox (23 Dec 2026). The email still goes out from this server: Odoo only writes its Message-ID down in the
     * order, finds it again in the reply and keeps the reply there, photos included. No email leaves Odoo here.
     * Returns the address the reply must go to, or '' when it has to come to the mailbox, as always.
     */
    public function receiveReplies(string $reference, string $messageId, string $email): string
    {
        $state = $this->state($reference);
        $order = (int) (array_values($state['orders'] ?? [])[0] ?? 0);
        if (($state['state'] ?? '') !== 'sent' || !$order) return '';
        $message = $this->call('repair.order', 'message_post', ['ids' => [$order], 'message_id' => $messageId,
            'body' => 'Confirmación para el cliente, por correo a ' . $email . '. Si responde a ese correo, su respuesta aparecerá aquí.',
            'message_type' => 'comment', 'subtype_xmlid' => 'mail.mt_comment', 'notify_skip_followers' => true]);
        $saved = $this->call('mail.message', 'search_read', ['domain' => [['id', '=', (int) (is_array($message) ? ($message[0] ?? 0) : $message)]],
            'fields' => ['message_id', 'reply_to'], 'limit' => 1])[0] ?? [];
        // From «Name <catchall@company.odoo.com>», the address; only if Odoo kept the Message-ID it has to recognise.
        return ($saved['message_id'] ?? '') === $messageId
            && preg_match('/([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})>?$/D', trim((string) ($saved['reply_to'] ?? '')), $found) ? $found[1] : '';
    }

    /** Spanish for customers created from the web, so Odoo's emails go out in Spanish (if Spanish is active). */
    private function spanish(): ?string
    {
        return $this->cached('lang', function (): ?string {
            $found = $this->call('res.lang', 'search_read', ['domain' => [['code', 'in', ['es_ES', 'es_419', 'es']], ['active', '=', true]], 'fields' => ['code'], 'limit' => 1]);
            return $found[0]['code'] ?? null;
        });
    }

    /** Odoo 19.0 takes the file in «datas»; Odoo Online 19.3 removed that field and takes it in «raw». */
    private function contentField(): string
    {
        return $this->cached('contentField', function (): string {
            $fields = $this->call('ir.attachment', 'fields_get', ['allfields' => ['datas'], 'attributes' => ['type']]);
            return is_array($fields) && isset($fields['datas']) ? 'datas' : 'raw';
        });
    }
}
