<?php
declare(strict_types=1);

namespace Menigar;

use PDO;
use RuntimeException;
use Throwable;

final class HttpError extends RuntimeException
{
    public function __construct(public readonly int $status, string $message) { parent::__construct($message); }
}

final class Intake
{
    /** What the customer accepts in the form to send a piece. Same words as «repairTermsText» in solicitud.html (a test checks it);
     *  whoever changes them also changes «termsVersion» in the configuration. */
    public const REPAIR_TERMS = [
        'El solicitante declara que son ciertos los datos aportados para la reparación de este material. La falsificación de estos datos puede ser un delito penado por la ley. La alteración de datos para modificar el precio de las cosas es ilegal y acarrea responsabilidades penales.',
        'Desarrollos Digitales Menigar, S.L. no se hace responsable de la autenticidad de estos datos, ya que no puede comprobarlos, por lo que el único responsable de los mismos es quien envía esta petición de reparación, que exime a Desarrollos Digitales Menigar, S.L. de cualquier responsabilidad que se derive de su falta de veracidad.',
        'El presupuesto final se confirma al revisar la pieza.',
    ];

    public readonly PDO $db;
    public readonly array $limits;
    public readonly string $storage;
    public readonly string $publicRoot;
    private ?array $questions = null;

    /**
     * The mailbox an address reaches, to compare it with the addresses allowed while testing:
     * case and a «+tag» before the @ do not change the mailbox, and Gmail also ignores dots.
     * The mail itself still goes to the address exactly as the customer wrote it.
     */
    public static function mailbox(string $email): string
    {
        $email = strtolower(trim($email));
        $at = strrpos($email, '@');
        if ($at === false) return $email;
        $local = substr($email, 0, $at);
        $domain = substr($email, $at + 1);
        $plus = strpos($local, '+');
        if ($plus !== false) $local = substr($local, 0, $plus);
        if ($domain === 'googlemail.com') $domain = 'gmail.com';
        if ($domain === 'gmail.com') $local = str_replace('.', '', $local);
        return $local . '@' . $domain;
    }

    public static function bytes(string $value): int
    {
        $value = trim($value);
        if ($value === '' || $value === '0' || $value === '-1') return PHP_INT_MAX;
        $power = ['k' => 1, 'm' => 2, 'g' => 3][strtolower(substr($value, -1))] ?? 0;
        return (int) ((float) $value * (1024 ** $power));
    }

    public function __construct(public readonly array $config, string $publicRoot)
    {
        if (!in_array($config['mode'] ?? '', ['review', 'production'], true)
            || strlen($config['secret'] ?? '') < 32
            || !preg_match('~^https?://[^/]+$~D', $config['baseUrl'] ?? '')
            || parse_url($config['baseUrl'], PHP_URL_USER) !== null
            || ($config['mode'] === 'production' && !str_starts_with($config['baseUrl'], 'https://'))) {
            throw new HttpError(503, 'El servicio de solicitudes todavía no está habilitado. Contacta con el laboratorio.');
        }
        if (!extension_loaded('pdo_sqlite') || !extension_loaded('fileinfo')) {
            throw new HttpError(503, 'El servicio de solicitudes no está disponible. Contacta con el laboratorio.');
        }
        $directory = $config['dataDir'] ?? '';
        if (!$directory || !str_starts_with($directory, DIRECTORY_SEPARATOR)) throw new HttpError(503, 'Configuración privada pendiente.');
        $oldMask = umask(0077);
        try {
            if (!is_dir($directory) && !mkdir($directory, 0700, true)) throw new RuntimeException('Private directory unavailable');
            $this->storage = realpath($directory) ?: throw new RuntimeException('Private directory unavailable');
            $public = realpath($publicRoot) ?: throw new RuntimeException('Public directory unavailable');
            $this->publicRoot = $public;
            if ($this->storage === $public || str_starts_with($this->storage . '/', $public . '/')) {
                throw new HttpError(503, 'El almacenamiento de solicitudes debe ser privado.');
            }
            foreach (['uploads', 'spool', 'sessions'] as $sub) {
                $subDir = $this->storage . '/' . $sub;
                if (!is_dir($subDir)) mkdir($subDir, 0700);
                if (is_link($subDir)) throw new RuntimeException('Unexpected symbolic directory');
                chmod($subDir, 0700);
            }
            chmod($this->storage, 0700);
            $this->db = new PDO('sqlite:' . $this->storage . '/solicitudes.sqlite3', null, null,
                [PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION, PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC]);
            $this->db->exec('PRAGMA foreign_keys=ON; PRAGMA busy_timeout=5000; PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL;');
            $this->db->exec(<<<'SQL'
CREATE TABLE IF NOT EXISTS requests (
 reference TEXT PRIMARY KEY, key_hash TEXT UNIQUE NOT NULL, token_hash TEXT UNIQUE NOT NULL,
 payload_hash TEXT NOT NULL, payload TEXT NOT NULL, created_at TEXT NOT NULL, reviewed_at TEXT
);
CREATE TABLE IF NOT EXISTS files (
 id TEXT PRIMARY KEY, request_reference TEXT NOT NULL REFERENCES requests(reference),
 unit_number INTEGER NOT NULL, name TEXT NOT NULL, mime TEXT NOT NULL,
 bytes INTEGER NOT NULL, sha256 TEXT NOT NULL, path TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS notifications (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_reference TEXT NOT NULL UNIQUE REFERENCES requests(reference),
 state TEXT NOT NULL DEFAULT 'queued', attempts INTEGER NOT NULL DEFAULT 0,
 next_attempt INTEGER NOT NULL DEFAULT 0, last_error TEXT, sent_at TEXT
);
CREATE TABLE IF NOT EXISTS events (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_reference TEXT NOT NULL REFERENCES requests(reference),
 kind TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS odoo_files (
 file_id TEXT PRIMARY KEY REFERENCES files(id), attachment_id INTEGER NOT NULL, purged_at TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS customer_copies (
 request_reference TEXT PRIMARY KEY REFERENCES requests(reference), token TEXT NOT NULL, next_attempt INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS rate_limits (bucket TEXT NOT NULL, window INTEGER NOT NULL, count INTEGER NOT NULL, PRIMARY KEY(bucket,window));
SQL);
            foreach (['solicitudes.sqlite3', 'solicitudes.sqlite3-wal', 'solicitudes.sqlite3-shm'] as $dbFile) {
                if (is_file($this->storage . '/' . $dbFile)) chmod($this->storage . '/' . $dbFile, 0600);
            }
        } finally { umask($oldMask); }
        $postLimit = self::bytes((string) ini_get('post_max_size'));
        $headroom = min(256 * 1024, (int) ($postLimit / 8));
        $total = min((int) ($config['maxTotalBytes'] ?? 15 * 1024 * 1024), max(0, $postLimit - $headroom));
        // Whole MiB makes the visible limit understandable and reserves metadata space.
        $total = (int) floor($total / (1024 * 1024)) * 1024 * 1024;
        $this->limits = [
            'maxFileBytes' => min((int) ($config['maxFileBytes'] ?? 5 * 1024 * 1024), self::bytes((string) ini_get('upload_max_filesize'))),
            'maxFilesPerUnit' => min(5, max(1, (int) ($config['maxFilesPerUnit'] ?? 5))),
            'maxTotalBytes' => $total,
            'maxTotalFiles' => min((int) ($config['maxTotalFiles'] ?? 50), (int) ini_get('max_file_uploads')),
            'maxUnits' => min(10, max(1, (int) ($config['maxUnits'] ?? 10))),
            'maxBodyBytes' => min($postLimit, $total + 256 * 1024),
        ];
        if ($total < 1024 * 1024 || $this->limits['maxTotalFiles'] < 1) throw new HttpError(503, 'Los adjuntos todavía no están habilitados.');
    }

    /** Extra questions per piece (data/preguntas-pieza.js, shared with the form). */
    public function unitQuestions(): array
    {
        if ($this->questions !== null) return $this->questions;
        $source = @file_get_contents($this->publicRoot . '/data/preguntas-pieza.js');
        $start = $source === false ? false : strpos($source, '{');
        $end = $source === false ? false : strrpos($source, '}');
        $decoded = $start !== false && $end !== false ? json_decode(substr($source, $start, $end - $start + 1), true) : null;
        return $this->questions = is_array($decoded) ? $decoded : [];
    }

    public function enabled(): bool
    {
        if (($this->config['acceptSubmissions'] ?? false) !== true) return false;
        if ($this->config['mode'] !== 'production') return true;
        $mail = $this->config['notifications'] ?? [];
        // One address, several separated by commas or a list, like Notifications: a list used to leave the form closed.
        $to = is_array($mail['to'] ?? '') ? $mail['to'] : explode(',', (string) ($mail['to'] ?? ''));
        return !empty($this->config['staffUsers']) && ($mail['transport'] ?? '') === 'sendmail'
            && $to && !array_filter($to, static fn($address) => !filter_var(trim((string) $address), FILTER_VALIDATE_EMAIL))
            && filter_var($mail['from'] ?? '', FILTER_VALIDATE_EMAIL);
    }
    public function storageBytes(): int
    {
        $bytes = (int) $this->db->query("SELECT COALESCE(sum(bytes),0) FROM files WHERE id NOT IN (SELECT file_id FROM odoo_files WHERE purged_at<>'')")->fetchColumn();
        foreach (['solicitudes.sqlite3', 'solicitudes.sqlite3-wal', 'solicitudes.sqlite3-shm'] as $file) if (is_file($this->storage . '/' . $file)) $bytes += filesize($this->storage . '/' . $file);
        foreach (glob($this->storage . '/spool/*.json') ?: [] as $file) $bytes += filesize($file);
        return $bytes;
    }
    public function storageBudget(): int { return (int) ($this->config['storageBudgetBytes'] ?? 128 * 1024 * 1024); }
    /** Files of a request whose copy here was deleted because Odoo has them (OdooSync::freeSpace). @return list<string> */
    public function purgedFiles(string $reference): array
    {
        $statement = $this->db->prepare("SELECT f.id FROM files f JOIN odoo_files o ON o.file_id=f.id WHERE f.request_reference=? AND o.purged_at<>''");
        $statement->execute([$reference]);
        return $statement->fetchAll(PDO::FETCH_COLUMN);
    }
    public function now(): string { return gmdate('Y-m-d\TH:i:s\Z'); }
    public function token(string $key): string { return rtrim(strtr(base64_encode(hash_hmac('sha256', 'receipt:' . $key, $this->config['secret'], true)), '+/', '-_'), '='); }
    public function keyHash(string $key): string { return hash_hmac('sha256', 'idempotency:' . $key, $this->config['secret']); }
    public function one(string $query, array $params = []): ?array
    {
        $s = $this->db->prepare($query); $s->execute($params); return $s->fetch() ?: null;
    }
    public function execute(string $query, array $params = []): void { $s = $this->db->prepare($query); $s->execute($params); }

    public function checkThrottle(string $bucket, int $limit, int $seconds = 3600): void
    {
        $bucket = hash_hmac('sha256', $bucket, $this->config['secret']);
        $window = (int) floor(time() / $seconds) * $seconds;
        $row = $this->one('SELECT count FROM rate_limits WHERE bucket=? AND window=?', [$bucket, $window]);
        if (($row['count'] ?? 0) >= $limit) {
            header('Retry-After: ' . max(60, ($window + $seconds) - time()));
            throw new HttpError(429, 'Se han realizado varios intentos. Espera unos minutos o contacta con el laboratorio.');
        }
    }

    public function throttle(string $bucket, int $limit, int $seconds = 3600): void
    {
        $bucket = hash_hmac('sha256', $bucket, $this->config['secret']);
        $window = (int) floor(time() / $seconds) * $seconds;
        $this->db->exec('BEGIN IMMEDIATE');
        try {
            $row = $this->one('SELECT count FROM rate_limits WHERE bucket=? AND window=?', [$bucket, $window]);
            if (($row['count'] ?? 0) >= $limit) {
                header('Retry-After: ' . max(60, ($window + $seconds) - time()));
                throw new HttpError(429, 'Se han realizado varios intentos. Espera unos minutos o contacta con el laboratorio.');
            }
            $this->execute('INSERT OR REPLACE INTO rate_limits VALUES (?,?,?)', [$bucket, $window, ($row['count'] ?? 0) + 1]);
            $this->execute('DELETE FROM rate_limits WHERE window < ?', [time() - 86400]);
            $this->db->exec('COMMIT');
        } catch (Throwable $e) { $this->db->exec('ROLLBACK'); throw $e; }
    }

    private function text(mixed $value, int $max = 300): string
    {
        if ($value === null) return '';
        if (!is_string($value) && !is_int($value)) throw new HttpError(422, 'Revisa los datos del formulario.');
        $value = trim((string) $value);
        if (strlen($value) > $max * 4 || mb_strlen($value, 'UTF-8') > $max || str_contains($value, "\0")) throw new HttpError(422, 'Uno de los campos supera el tamaño permitido.');
        return $value;
    }

    public function normalize(array $raw, array $uploads): array
    {
        $key = $this->text($raw['idempotencyKey'] ?? null, 100);
        if (!preg_match('/^[A-Za-z0-9_-]{16,100}$/D', $key)) throw new HttpError(422, 'Falta la identificación de este envío. Recarga e inténtalo de nuevo.');
        if (($raw['website'] ?? '') !== '') throw new HttpError(422, 'No se ha podido enviar la solicitud. Vuelve a intentarlo.');
        $intent = $raw['intent'] ?? '';
        if (!in_array($intent, ['consultation', 'repair'], true)) throw new HttpError(422, 'Selecciona el tipo de solicitud.');
        if (!is_array($raw['customer'] ?? null) || !is_array($raw['vehicle'] ?? null)) throw new HttpError(422, 'Completa los datos de contacto y del vehículo.');
        $customer = [];
        foreach (['type', 'name', 'contact', 'email', 'phone', 'deliveryMethod', 'returnMethod', 'taxId', 'address', 'city', 'province', 'postalCode', 'country', 'returnAddress', 'returnCity', 'returnPostalCode', 'returnCountry'] as $field) $customer[$field] = $this->text($raw['customer'][$field] ?? null);
        if (!in_array($customer['deliveryMethod'], ['agencia_cliente', 'entrega_mano'], true)) {
            $customer['deliveryMethod'] = 'agencia_cliente';
        }
        if (!in_array($customer['returnMethod'], ['mrw_menigar', 'recogida_mano'], true)) {
            $customer['returnMethod'] = 'mrw_menigar';
        }
        $customer['returnDifferent'] = ($raw['customer']['returnDifferent'] ?? false) === true;
        if (!in_array($customer['type'], ['particular', 'taller'], true) || mb_strlen($customer['name']) < 2 || !filter_var($customer['email'], FILTER_VALIDATE_EMAIL) || preg_match('/[\r\n,]/', $customer['email']) || strlen(preg_replace('/\D/', '', $customer['phone'])) < 7) throw new HttpError(422, 'Revisa tu nombre, correo y teléfono de contacto.');
        if ($customer['type'] === 'taller' && !$customer['contact']) throw new HttpError(422, 'Indica la persona de contacto del taller.');
        if ($intent === 'repair') {
            foreach (['taxId', 'address', 'city', 'postalCode', 'country'] as $field) if (!$customer[$field]) throw new HttpError(422, 'Completa el NIF y la dirección de facturación para preparar el envío.');
            if ($customer['returnDifferent']) foreach (['returnAddress', 'returnCity', 'returnPostalCode', 'returnCountry'] as $field) if (!$customer[$field]) throw new HttpError(422, 'Completa la dirección de envío.');
        }
        $vehicle = [];
        foreach (['brand', 'model', 'plate', 'vin', 'year', 'km'] as $field) $vehicle[$field] = $this->text($raw['vehicle'][$field] ?? null, 120);
        // Accept older consultation drafts while storing unknown data structurally.
        $legacyUnknownModel = mb_strtolower($vehicle['model'], 'UTF-8') === 'por identificar';
        $vehicle['modelUnknown'] = ($raw['vehicle']['modelUnknown'] ?? false) === true || $legacyUnknownModel;
        if ($vehicle['modelUnknown']) $vehicle['model'] = '';
        if (!$vehicle['brand']) throw new HttpError(422, 'Indica la marca del vehículo.');
        if ($intent === 'repair' && $vehicle['modelUnknown']) throw new HttpError(422, 'Para preparar el envío necesitamos el modelo. Si no lo conoces, elige «Consultar mi pieza».');
        if (!$vehicle['model'] && !$vehicle['modelUnknown']) throw new HttpError(422, 'Indica el modelo o marca «No conozco el modelo» para una consulta.');
        if (!is_array($raw['units'] ?? null) || !array_is_list($raw['units']) || count($raw['units']) < 1 || count($raw['units']) > $this->limits['maxUnits']) throw new HttpError(422, 'Añade entre una y diez piezas a la solicitud.');
        $units = []; $files = []; $usedUploads = []; $total = 0;
        foreach ($raw['units'] as $position => $unitRaw) {
            if (!is_array($unitRaw)) throw new HttpError(422, 'Revisa los datos de cada pieza.');
            $unit = [];
            foreach (['catalogUid', 'componentKey', 'componentName', 'manufacturer', 'reference', 'dtc', 'symptoms', 'accessories', 'vehicleBrand', 'vehicleModel'] as $field) $unit[$field] = $this->text($unitRaw[$field] ?? null, in_array($field, ['symptoms', 'accessories'], true) ? 2000 : 200);
            $unit['unknownReference'] = ($unitRaw['unknownReference'] ?? false) === true;
            if (!$unit['componentName'] || mb_strlen($unit['symptoms']) < 8) throw new HttpError(422, 'Indica qué pieza es y describe el fallo.');
            // Questions for this kind of piece: every one answered with one of its options.
            $unit['answers'] = [];
            $asked = $this->unitQuestions()[$unit['componentKey']]['questions'] ?? [];
            $given = is_array($unitRaw['answers'] ?? null) ? $unitRaw['answers'] : [];
            foreach ($asked as $question) {
                $value = is_string($given[$question['key']] ?? null) ? $given[$question['key']] : '';
                $label = null;
                foreach ($question['options'] as [$optionValue, $optionLabel]) if ($optionValue === $value) $label = $optionLabel;
                if ($label === null) throw new HttpError(422, 'Responde a las preguntas de la pieza ' . ($position + 1) . '.');
                $unit['answers'][] = ['key' => $question['key'], 'question' => $question['label'], 'value' => $value, 'answer' => $label];
            }
            $attachments = $unitRaw['attachments'] ?? [];
            if (!is_array($attachments) || !array_is_list($attachments) || count($attachments) > $this->limits['maxFilesPerUnit']) throw new HttpError(422, 'Hay demasiados archivos en una pieza.');
            $unit['attachments'] = [];
            foreach ($attachments as $attachment) {
                if (!is_array($attachment)) throw new HttpError(422, 'Revisa los archivos adjuntos.');
                $uploadKey = $attachment['uploadKey'] ?? '';
                if (!is_string($uploadKey) || !preg_match('/^u\d+a\d+$/D', $uploadKey) || isset($usedUploads[$uploadKey]) || !isset($uploads[$uploadKey])) throw new HttpError(422, 'Falta uno de los archivos. Vuelve a adjuntarlo antes de enviar.');
                $usedUploads[$uploadKey] = true;
                $upload = $uploads[$uploadKey];
                if ($upload['error'] !== UPLOAD_ERR_OK || !is_uploaded_file($upload['tmp_name'])) throw new HttpError(422, 'No se ha recibido un archivo completo. Vuelve a adjuntarlo.');
                $size = filesize($upload['tmp_name']);
                if (!$size || $size > $this->limits['maxFileBytes']) throw new HttpError(422, 'Uno de los archivos supera el tamaño permitido.');
                $mime = (new \finfo(FILEINFO_MIME_TYPE))->file($upload['tmp_name']);
                if (!in_array($mime, ['image/jpeg', 'image/png', 'image/webp', 'application/pdf'], true)) throw new HttpError(422, 'Solo se admiten fotos JPG, PNG, WebP e informes PDF.');
                $start = (string) file_get_contents($upload['tmp_name'], false, null, 0, 12);
                if ($mime === 'application/pdf') {
                    if (!str_starts_with($start, '%PDF-')) throw new HttpError(422, 'El PDF no tiene un formato válido.');
                } else {
                    $validMagic = match ($mime) {
                        'image/jpeg' => str_starts_with($start, "\xFF\xD8\xFF"),
                        'image/png' => str_starts_with($start, "\x89PNG\r\n\x1A\n"),
                        'image/webp' => str_starts_with($start, 'RIFF') && substr($start, 8, 4) === 'WEBP',
                        default => false,
                    };
                    $dimensions = $validMagic ? @getimagesize($upload['tmp_name']) : false;
                    if (!$dimensions || $dimensions['mime'] !== $mime || $dimensions[0] <= 0 || $dimensions[1] <= 0 || $dimensions[0] * $dimensions[1] > 50000000) throw new HttpError(422, 'La imagen no tiene un formato o tamaño válido.');
                }
                if (($attachment['mime'] ?? $mime) !== $mime) throw new HttpError(422, 'El contenido de un archivo no coincide con su formato.');
                $name = basename(str_replace('\\', '/', $this->text($attachment['name'] ?? $upload['name'], 180)));
                $name = preg_replace('/[\x00-\x1f\x7f]/u', '_', $name) ?: 'archivo';
                $hash = hash_file('sha256', $upload['tmp_name']);
                $extension = ['image/jpeg' => '.jpg', 'image/png' => '.png', 'image/webp' => '.webp', 'application/pdf' => '.pdf'][$mime];
                $stem = pathinfo($name, PATHINFO_FILENAME) ?: 'archivo';
                $meta = ['name' => $name, 'downloadName' => $stem . $extension, 'mime' => $mime, 'size' => $size, 'sha256' => $hash];
                $unit['attachments'][] = $meta;
                $files[] = ['uploadKey' => $uploadKey, 'unit' => $position + 1, 'attachment' => count($unit['attachments']) - 1, 'tmp' => $upload['tmp_name'], 'meta' => $meta];
                $total += $size;
                if ($total > $this->limits['maxTotalBytes'] || count($files) > $this->limits['maxTotalFiles']) throw new HttpError(422, 'El conjunto de archivos supera el límite indicado en el formulario.');
            }
            // The laboratory needs the reference, or a photo of the label to read it.
            $photo = array_filter($unit['attachments'], static fn(array $file) => str_starts_with($file['mime'], 'image/'));
            if ($unit['reference'] === '' && !$photo) throw new HttpError(422, 'Escribe la referencia de la pieza ' . ($position + 1) . ' o adjunta una foto de su etiqueta.');
            $unit['unknownReference'] = $unit['reference'] === '';
            $units[] = $unit;
        }
        if (count($usedUploads) !== count($uploads)) throw new HttpError(422, 'Hay archivos sin una pieza asociada.');
        if (!is_array($raw['acceptance'] ?? null) || ($raw['acceptance']['privacyRead'] ?? false) !== true || ($raw['acceptance']['conditionsRead'] ?? false) !== true) throw new HttpError(422, 'Revisa la información de privacidad y las condiciones de la solicitud.');
        if (($raw['acceptance']['version'] ?? '') !== ($this->config['termsVersion'] ?? 'draft')) throw new HttpError(422, 'Las condiciones de la solicitud han cambiado. Revisa la versión actual antes de enviar.');
        return [$key, ['intent' => $intent, 'customer' => $customer, 'vehicle' => $vehicle, 'units' => $units,
            'contextQuery' => $this->text($raw['contextQuery'] ?? null, 300),
            // The text itself is kept with the request: it proves what the customer accepted, even if it changes later.
            'acceptance' => ['privacyRead' => true, 'conditionsRead' => true, 'version' => $this->config['termsVersion'] ?? 'draft']
                + ($intent === 'repair' ? ['text' => self::REPAIR_TERMS] : [])], $files];
    }

    /** «Aceptadas en la web el 01/01/2027 18:32 (versión …)», or nothing if this request did not accept them. */
    public static function acceptedTerms(array $payload, string $created): string
    {
        $acceptance = $payload['acceptance'] ?? [];
        if (empty($acceptance['text']) || ($acceptance['conditionsRead'] ?? false) !== true) return '';
        $when = (new \DateTimeImmutable($created))->setTimezone(new \DateTimeZone('Europe/Madrid'))->format('d/m/Y H:i');
        return 'Aceptadas en la web el ' . $when . ' (versión ' . ($acceptance['version'] ?? '') . ')';
    }

    public function save(array $raw, array $uploads): array
    {
        if (!$this->enabled()) throw new HttpError(503, 'La recepción de solicitudes todavía no está habilitada. Contacta con el laboratorio.');
        [$key, $payload, $files] = $this->normalize($raw, $uploads);
        $digest = hash('sha256', json_encode($payload, JSON_THROW_ON_ERROR | JSON_UNESCAPED_UNICODE));
        $odooSync = class_exists(OdooSync::class) ? new OdooSync($this) : null;
        $sendToOdoo = $odooSync !== null && $odooSync->configured();
        $this->db->exec('BEGIN IMMEDIATE'); $savedFiles = []; $directory = null;
        try {
            $previous = $this->one('SELECT reference,payload_hash,payload,created_at FROM requests WHERE key_hash=?', [$this->keyHash($key)]);
            if ($previous) {
                if (!hash_equals($previous['payload_hash'], $digest)) throw new HttpError(409, 'Este envío ya se guardó con otros datos. Recupera el resumen o inicia una nueva solicitud.');
                $this->db->exec('COMMIT');
                return [200, $this->receipt($previous, $this->token($key))];
            }
            $bytes = array_sum(array_column(array_column($files, 'meta'), 'size'));
            $free = disk_free_space($this->storage);
            if ($free === false || $free < (int) ($this->config['minFreeBytes'] ?? 50 * 1024 * 1024) + $bytes) throw new HttpError(503, 'No se ha podido guardar la solicitud. Conserva los datos y contacta con el laboratorio.');
            if ($this->storageBytes() + $bytes + 256 * 1024 > $this->storageBudget()) throw new HttpError(503, 'No se ha podido guardar la solicitud. Conserva los datos y contacta con el laboratorio.');
            $reference = 'SOL-' . (new \DateTimeImmutable('now', new \DateTimeZone('Europe/Madrid')))->format('Ymd') . '-' . strtoupper(bin2hex(random_bytes(4)));
            $directory = $this->storage . '/uploads/' . $reference;
            if (!mkdir($directory, 0700)) throw new RuntimeException('Private request directory unavailable');
            $created = $this->now();
            foreach ($files as &$file) {
                $id = bin2hex(random_bytes(24)); $destination = $directory . '/' . $id . '.bin';
                if (!move_uploaded_file($file['tmp'], $destination)) throw new RuntimeException('Upload persistence failed');
                chmod($destination, 0600); $savedFiles[] = $destination;
                $file['id'] = $id; $file['path'] = $reference . '/' . $id . '.bin';
                $payload['units'][$file['unit'] - 1]['attachments'][$file['attachment']]['id'] = $id;
            }
            unset($file);
            $encoded = json_encode($payload, JSON_THROW_ON_ERROR | JSON_UNESCAPED_UNICODE);
            $this->execute('INSERT INTO requests(reference,key_hash,token_hash,payload_hash,payload,created_at) VALUES (?,?,?,?,?,?)', [$reference, $this->keyHash($key), hash('sha256', $this->token($key)), $digest, $encoded, $created]);
            foreach ($files as $file) $this->execute('INSERT INTO files VALUES (?,?,?,?,?,?,?,?)', [$file['id'], $reference, $file['unit'], $file['meta']['name'], $file['meta']['mime'], $file['meta']['size'], $file['meta']['sha256'], $file['path']]);
            $this->execute('INSERT INTO notifications(request_reference) VALUES (?)', [$reference]);
            if ($sendToOdoo) $this->execute('INSERT OR IGNORE INTO odoo_sync(request_reference) VALUES (?)', [$reference]);
            // The private link of the customer's email cannot be rebuilt later: its token waits here until the email goes out.
            if (($this->config['notifications']['customerCopy'] ?? false) === true) {
                $this->execute('INSERT INTO customer_copies(request_reference,token) VALUES (?,?)', [$reference, $this->token($key)]);
            }
            $this->execute('INSERT INTO events(request_reference,kind,actor,created_at) VALUES (?,?,?,?)', [$reference, 'submitted', 'customer', $created]);
            $this->db->exec('COMMIT');
            $savedRow = ['reference' => $reference, 'payload' => $encoded, 'created_at' => $created];
            if (($this->config['notifications']['immediate'] ?? false) === true) {
                try {
                    if (class_exists(OdooConnector::class)) {
                        (new OdooConnector($this))->ensureUnitsForRequest($savedRow);
                    }
                    if (!class_exists(Notifications::class) && is_file(__DIR__ . '/Notifications.php')) {
                        require_once __DIR__ . '/Notifications.php';
                    }
                    if (class_exists(Notifications::class)) {
                        (new Notifications($this))->run(5);
                    }
                } catch (Throwable $error) {
                    // The request is already saved; the notice stays queued or marked for retry.
                    // Leave a trace so a silent mail failure can be found in the server log.
                    error_log('MENIGAR aviso inmediato: ' . get_class($error) . ' en ' . $reference);
                }
            }
            return [201, $this->receipt($savedRow, $this->token($key))];
        } catch (Throwable $e) {
            $this->db->exec('ROLLBACK');
            foreach ($savedFiles as $file) if (is_file($file)) unlink($file);
            if ($directory && is_dir($directory)) rmdir($directory);
            throw $e;
        }
    }

    /** Whether Odoo or the customer's copy still wait for this request. */
    public function unfinished(string $reference): bool
    {
        if ($this->one('SELECT 1 FROM customer_copies WHERE request_reference=?', [$reference])) return true;
        return class_exists(OdooSync::class) && (new OdooSync($this))->waiting($reference);
    }

    /**
     * The slow part of a request that is already saved, in this order: it goes to Odoo; the customer's copy goes out
     * by email (after Odoo, so that their reply can be kept in the order); and the photos Odoo already holds are
     * deleted from here. If Odoo fails, the copy goes out all the same, with replies to the mailbox, and the request
     * stays queued. The form asks for this once the customer has their answer on screen (they waited 12 seconds on
     * 23 Dec 2026: the server cannot go on working after answering); the scheduled bin/odoo-sync.php picks up the rest.
     */
    public function finish(string $reference): void
    {
        $odoo = class_exists(OdooSync::class) ? new OdooSync($this) : null;
        if ($odoo && !$odoo->configured()) $odoo = null;
        $step = static function (string $label, callable $work) use ($reference): void {
            try { $work(); } catch (Throwable $error) { error_log('MENIGAR ' . $label . ': ' . get_class($error) . ' en ' . $reference); }
        };
        if ($odoo) $step('Odoo', static fn() => $odoo->run(1, $reference, false));
        $step('copia al cliente', fn() => $this->sendCopy($reference, $odoo));
        if ($odoo) $step('espacio', static fn() => $odoo->freeSpace());
    }

    /** Customer copies nobody sent: the phone lost the connection, or the page was closed too soon. */
    public function sendWaitingCopies(int $limit = 20): int
    {
        $odoo = class_exists(OdooSync::class) ? new OdooSync($this) : null;
        if ($odoo && !$odoo->configured()) $odoo = null;
        $waiting = $this->db->prepare('SELECT request_reference FROM customer_copies WHERE next_attempt<=? ORDER BY rowid LIMIT ' . max(1, $limit));
        $waiting->execute([time()]);
        $sent = 0;
        foreach ($waiting->fetchAll(PDO::FETCH_COLUMN) as $reference) if ($this->sendCopy((string) $reference, $odoo)) $sent++;
        return $sent;
    }

    /**
     * One copy per request: whoever claims the row sends it, and a send cut short can be tried again after ten minutes.
     * It waits while the request is on its way to Odoo. No RETURNING here: the hosting has SQLite 3.26.
     */
    private function sendCopy(string $reference, ?OdooSync $odoo): bool
    {
        $copy = $odoo?->sending($reference) ? null : $this->one('SELECT * FROM customer_copies WHERE request_reference=? AND next_attempt<=?', [$reference, time()]);
        if (!$copy) return false;
        $claim = $this->db->prepare('UPDATE customer_copies SET next_attempt=? WHERE request_reference=? AND next_attempt=?');
        $claim->execute([time() + 600, $reference, $copy['next_attempt']]);
        if ($claim->rowCount() !== 1) return false;
        if (!class_exists(Notifications::class) && is_file(__DIR__ . '/Notifications.php')) require_once __DIR__ . '/Notifications.php';
        $result = (new Notifications($this))->sendCustomerCopy($reference, $copy['token'], $odoo);
        $this->execute('DELETE FROM customer_copies WHERE request_reference=?', [$reference]);
        return in_array($result, ['sent', 'test_spooled'], true);
    }

    public function receipt(array $row, string $token): array
    {
        $payload = json_decode($row['payload'], true, 512, JSON_THROW_ON_ERROR);
        $notification = $this->one('SELECT state FROM notifications WHERE request_reference=?', [$row['reference']]);
        $basePath = rtrim((string) ($this->config['basePath'] ?? ''), '/');
        $out = ['reference' => $row['reference'], 'requestId' => $token, 'mode' => $this->config['mode'],
            'unitReferences' => array_map(fn($n) => $row['reference'] . '-P' . $n, range(1, count($payload['units']))),
            'units' => array_map(fn($u) => ['componentName' => $u['componentName'], 'reference' => $u['reference']], $payload['units']),
            'summaryUrl' => $basePath . '/resumen.html#' . $token, 'downloadUrl' => $basePath . '/resumen.html#' . $token . '&descargar=datos',
            'status' => 'saved_for_review', 'unfinished' => $this->unfinished($row['reference']), 'emailSent' => ($notification['state'] ?? '') === 'sent', 'notificationState' => $notification['state'] ?? 'queued', 'workshopIntegration' => 'not_configured'];
        return $out;
    }

    public function recover(string $key): array
    {
        if (!preg_match('/^[A-Za-z0-9_-]{16,100}$/D', $key)) throw new HttpError(404, 'Solicitud no encontrada.');
        $row = $this->one('SELECT * FROM requests WHERE key_hash=?', [$this->keyHash($key)]);
        if (!$row) throw new HttpError(404, 'Solicitud no encontrada.');
        return $this->receipt($row, $this->token($key));
    }

    public function byToken(string $token): array
    {
        if (!preg_match('/^[A-Za-z0-9_-]{43}$/D', $token)) throw new HttpError(404, 'Solicitud no encontrada.');
        return $this->one('SELECT * FROM requests WHERE token_hash=?', [hash('sha256', $token)]) ?? throw new HttpError(404, 'Solicitud no encontrada.');
    }

    public function byReference(string $reference): array
    {
        if (!preg_match('/^SOL-\d{8}-[A-F0-9]{8}$/D', $reference)) throw new HttpError(404, 'Solicitud no encontrada.');
        return $this->one('SELECT * FROM requests WHERE reference=?', [$reference]) ?? throw new HttpError(404, 'Solicitud no encontrada.');
    }
}
