<?php
declare(strict_types=1);
namespace Menigar;

use Throwable;

final class Http
{
    public function __construct(private readonly Intake $intake) {}
    public static function headers(): void
    {
        header_remove('X-Powered-By');
        header('Cache-Control: no-store, private'); header('X-Content-Type-Options: nosniff');
        header('Referrer-Policy: same-origin'); header('X-Robots-Tag: noindex, nofollow');
        header('X-Frame-Options: DENY');
        header('Cross-Origin-Opener-Policy: same-origin');
        header('Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=(), usb=()');
        header("Content-Security-Policy: default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; font-src 'self'; connect-src 'self'; object-src 'none'; frame-src https://www.youtube-nocookie.com https://www.google.com; frame-ancestors 'none'; form-action 'self'; base-uri 'none'");
        if (in_array(strtolower($_SERVER['HTTPS'] ?? ''), ['on', '1'], true) || (int) ($_SERVER['SERVER_PORT'] ?? 0) === 443) {
            header('Strict-Transport-Security: max-age=31536000; includeSubDomains');
        }
    }
    public static function json(array $data, int $status = 200): void
    {
        http_response_code($status); header('Content-Type: application/json; charset=utf-8');
        echo json_encode($data, JSON_THROW_ON_ERROR | JSON_UNESCAPED_UNICODE | JSON_INVALID_UTF8_SUBSTITUTE);
    }
    private function session(): void
    {
        if (session_status() !== PHP_SESSION_ACTIVE) {
            $basePath = rtrim((string) ($this->intake->config['basePath'] ?? ''), '/');
            $cookiePath = $basePath !== '' ? $basePath . '/' : '/';
            $savePath = $this->intake->storage . '/sessions';
            if (!is_dir($savePath)) mkdir($savePath, 0700);
            session_name('MENIGAR_INTAKE');
            session_start(['save_path' => $savePath, 'use_strict_mode' => 1, 'use_only_cookies' => 1,
                'cookie_httponly' => true, 'cookie_samesite' => 'Lax', 'cookie_lifetime' => 0, 'gc_maxlifetime' => 7200,
                'cookie_secure' => str_starts_with($this->intake->config['baseUrl'], 'https://'), 'cookie_path' => $cookiePath]);
        }
        if (!isset($_SESSION['csrf'])) $_SESSION['csrf'] = bin2hex(random_bytes(32));
    }
    private function csrf(): string { $this->session(); return $_SESSION['csrf']; }
    private function allowedOrigins(): array
    {
        $list = $this->intake->config['allowedOrigins'] ?? [$this->intake->config['baseUrl']];
        return is_array($list) && $list ? $list : [$this->intake->config['baseUrl']];
    }
    private function checkPost(bool $form = false): void
    {
        $origin = $_SERVER['HTTP_ORIGIN'] ?? '';
        // A form posted from our own page can arrive with «Origin: null» (strict referrer
        // policies, older browsers). Accept it only when the browser itself states that
        // the request comes from this same site; the form token below is still required.
        $sameSite = ($_SERVER['HTTP_SEC_FETCH_SITE'] ?? '') === 'same-origin';
        if (!in_array($origin, $this->allowedOrigins(), true) && !(in_array($origin, ['null', ''], true) && $sameSite)) throw new HttpError(403, 'El origen del envío no está permitido. Recarga la página de MENIGAR.');
        $this->session();
        $token = $form ? ($_POST['csrf'] ?? '') : ($_SERVER['HTTP_X_CSRF_TOKEN'] ?? '');
        if (!is_string($token) || !hash_equals($_SESSION['csrf'], $token)) throw new HttpError(419, 'La sesión ha caducado. Recarga el formulario; conserva los datos antes de hacerlo.');
    }
    private function jsonBody(): array
    {
        if (!str_starts_with(strtolower($_SERVER['CONTENT_TYPE'] ?? ''), 'application/json') || (int) ($_SERVER['CONTENT_LENGTH'] ?? 0) > 16384) throw new HttpError(415, 'El formato de la petición no es válido.');
        $body = json_decode(file_get_contents('php://input'), true, 64, JSON_THROW_ON_ERROR);
        if (!is_array($body)) throw new HttpError(400, 'No se han podido leer los datos.');
        return $body;
    }
    private function bearerRow(): array
    {
        $ip = $_SERVER['REMOTE_ADDR'] ?? '';
        $this->intake->checkThrottle('receipt-failure:' . $ip, 30);
        $this->intake->throttle('receipt-read:' . $ip, 180);
        $header = $_SERVER['HTTP_AUTHORIZATION'] ?? $_SERVER['REDIRECT_HTTP_AUTHORIZATION'] ?? '';
        $token = '';
        if (preg_match('/^Bearer ([A-Za-z0-9_-]{43})$/D', $header, $match)) {
            $token = $match[1];
        } else {
            $xToken = $_SERVER['HTTP_X_RECEIPT_TOKEN'] ?? '';
            if (preg_match('/^[A-Za-z0-9_-]{43}$/D', $xToken)) $token = $xToken;
        }
        if ($token !== '') {
            try { return $this->intake->byToken($token); }
            catch (HttpError $error) { $this->intake->throttle('receipt-failure:' . $ip, 30); throw $error; }
        }
        $this->intake->throttle('receipt-failure:' . $ip, 30);
        throw new HttpError(404, 'Solicitud no encontrada.');
    }
    private function staff(): string
    {
        $users = $this->intake->config['staffUsers'] ?? [];
        if (!$users) throw new HttpError(503, 'El acceso del equipo todavía no está habilitado.');
        $ip = $_SERVER['REMOTE_ADDR'] ?? '';
        // Enforce rate-limit BEFORE verifying credentials so locked-out attackers cannot bypass lockout.
        $this->intake->checkThrottle('staff-failure:' . $ip, 20);
        $name = $_SERVER['PHP_AUTH_USER'] ?? ''; $password = $_SERVER['PHP_AUTH_PW'] ?? '';
        if (!$name && preg_match('/^Basic ([A-Za-z0-9+\/=]{1,2048})$/D', $_SERVER['HTTP_AUTHORIZATION'] ?? $_SERVER['REDIRECT_HTTP_AUTHORIZATION'] ?? '', $m)) {
            $decoded = base64_decode($m[1], true);
            if (is_string($decoded) && str_contains($decoded, ':')) [$name, $password] = explode(':', $decoded, 2);
        }
        $hash = (is_string($name) && strlen($name) <= 64 && isset($users[$name])) ? $users[$name] : '$2y$10$92IXUNpkjO0rOQ5byMi.Ye4oKoEa3Ro9llC/.og/at2uheWG/igi';
        $valid = is_string($name) && strlen($name) <= 64 && is_string($password) && strlen($password) <= 1024
            && password_verify($password, $hash) && isset($users[$name]);
        if (!$valid) {
            $this->intake->throttle('staff-failure:' . $ip, 20);
            header('WWW-Authenticate: Basic realm="MENIGAR equipo", charset="UTF-8"');
            throw new HttpError(401, 'Identifícate con tu acceso del equipo.');
        }
        return $name;
    }
    private function uploads(): array
    {
        if (array_diff(array_keys($_FILES), ['files'])) throw new HttpError(422, 'Hay archivos sin una pieza asociada.');
        $group = $_FILES['files'] ?? []; $out = [];
        if (!$group) return [];
        if (!is_array($group['name'] ?? null)) throw new HttpError(422, 'El formato de los adjuntos no es válido.');
        foreach ($group['name'] as $key => $name) {
            if (!is_string($key) || !preg_match('/^u\d+a\d+$/D', $key) || !is_string($name)
                || !is_string($group['tmp_name'][$key] ?? null) || !is_int($group['error'][$key] ?? null)) throw new HttpError(422, 'El formato de los adjuntos no es válido.');
            $out[$key] = ['name' => $name, 'tmp_name' => $group['tmp_name'][$key], 'error' => $group['error'][$key]];
        }
        return $out;
    }
    private function file(array $row, string $id, bool $inline = false): void
    {
        if (!preg_match('/^[a-f0-9]{48}$/D', $id)) throw new HttpError(404, 'Archivo no encontrado.');
        $file = $this->intake->one('SELECT * FROM files WHERE id=? AND request_reference=?', [$id, $row['reference']]);
        if (!$file) throw new HttpError(404, 'Archivo no encontrado.');
        if (in_array($id, $this->intake->purgedFiles($row['reference']), true)) throw new HttpError(410, 'Este archivo ya no se guarda en la web: lo tiene el laboratorio con la orden de la pieza.');
        $root = $this->intake->storage . '/uploads/'; $path = realpath($root . $file['path']);
        if (!$path || !str_starts_with($path, $root) || !is_file($path)) throw new HttpError(404, 'Archivo no encontrado.');
        if (filesize($path) !== (int) $file['bytes'] || !hash_equals($file['sha256'], hash_file('sha256', $path))) throw new HttpError(503, 'El archivo no está disponible. Contacta con el laboratorio.');
        $suffix = ['image/jpeg' => '.jpg', 'image/png' => '.png', 'image/webp' => '.webp', 'application/pdf' => '.pdf'][$file['mime']] ?? null;
        if ($suffix === null) throw new HttpError(503, 'El archivo no está disponible. Contacta con el laboratorio.');
        header('Content-Type: ' . $file['mime']); header('Content-Length: ' . $file['bytes']);
        $downloadName = (pathinfo($file['name'], PATHINFO_FILENAME) ?: 'archivo') . $suffix;
        $disposition = $inline && str_starts_with($file['mime'], 'image/') ? 'inline' : 'attachment';
        header("Content-Security-Policy: default-src 'none'; " . ($disposition === 'inline' ? "img-src 'self'; " : '') . 'sandbox');
        header('Content-Disposition: ' . $disposition . '; filename="archivo' . $suffix . '"; filename*=UTF-8\'\'' . rawurlencode($downloadName));
        if ($_SERVER['REQUEST_METHOD'] !== 'HEAD') readfile($path);
    }
    public function run(): void
    {
        self::headers();
        try {
            $host = strtolower($_SERVER['HTTP_HOST'] ?? '');
            $validHosts = array_map(static fn($u) => strtolower((string) parse_url($u, PHP_URL_HOST)) . (parse_url($u, PHP_URL_PORT) ? ':' . parse_url($u, PHP_URL_PORT) : ''), $this->allowedOrigins());
            if (!in_array($host, $validHosts, true)) throw new HttpError(403, 'Dominio de solicitud no permitido.');
            $httpsRequired = $this->intake->config['mode'] === 'production' || str_starts_with($this->intake->config['baseUrl'], 'https://');
            if ($httpsRequired && !in_array(strtolower($_SERVER['HTTPS'] ?? ''), ['on','1'], true) && (int) ($_SERVER['SERVER_PORT'] ?? 0) !== 443) throw new HttpError(403, 'Utiliza la dirección HTTPS de MENIGAR.');
            $rawPath = (string) parse_url($_SERVER['REQUEST_URI'], PHP_URL_PATH);
            $basePath = rtrim((string) ($this->intake->config['basePath'] ?? ''), '/');
            $path = ($basePath !== '' && str_starts_with($rawPath, $basePath . '/')) ? substr($rawPath, strlen($basePath)) : $rawPath;
            $method = $_SERVER['REQUEST_METHOD'];
            if ($path === '/api/config' && $method === 'GET') {
                $this->intake->throttle('config:' . ($_SERVER['REMOTE_ADDR'] ?? ''), max(300, (int) ($this->intake->config['requestsPerHour'] ?? 30) * 10));
                self::json(['mode' => $this->intake->config['mode'], 'submissions' => $this->intake->enabled(),
                    'transport' => 'multipart', 'receiptTransport' => 'bearer_fragment', 'recovery' => true,
                    'csrfToken' => $this->csrf(), 'emailConfigured' => ($this->intake->config['notifications']['transport'] ?? '') === 'sendmail',
                    'workshopIntegrationConfigured' => false,
                    'termsVersion' => $this->intake->config['termsVersion'] ?? 'draft',
                    ...$this->intake->limits]); return;
            }
            if ($path === '/api/solicitudes' && $method === 'POST') {
                $this->checkPost();
                if ((int) ($_SERVER['CONTENT_LENGTH'] ?? 0) > $this->intake->limits['maxBodyBytes']) throw new HttpError(413, 'El conjunto del envío supera el tamaño permitido. Reduce los archivos y vuelve a intentarlo.');
                if (!str_starts_with(strtolower($_SERVER['CONTENT_TYPE'] ?? ''), 'multipart/form-data;')) throw new HttpError(415, 'El formulario debe enviar los archivos en su formato original.');
                $this->intake->throttle('intake:' . ($_SERVER['REMOTE_ADDR'] ?? ''), (int) ($this->intake->config['requestsPerHour'] ?? 30));
                $payload = $_POST['payload'] ?? '';
                if (!is_string($payload) || strlen($payload) > 128 * 1024) throw new HttpError(400, 'No se han podido leer los datos del formulario.');
                $raw = json_decode($payload, true, 64, JSON_THROW_ON_ERROR);
                if (!is_array($raw)) throw new HttpError(400, 'No se han podido leer los datos del formulario.');
                [$code, $data] = $this->intake->save($raw, $this->uploads()); self::json($data, $code); return;
            }
            // The form asks for this in the background, with the confirmation already on screen.
            if ($path === '/api/terminar' && $method === 'POST') {
                $this->checkPost(); $row = $this->bearerRow();
                // Neither a closed page nor the customer's next click has to wait for Odoo.
                ignore_user_abort(true); session_write_close();
                $this->intake->finish($row['reference']);
                self::json(['unfinished' => $this->intake->unfinished($row['reference'])]); return;
            }
            if ($path === '/api/recuperar' && $method === 'POST') {
                $this->checkPost(); $this->intake->throttle('recovery:' . ($_SERVER['REMOTE_ADDR'] ?? ''), 100);
                self::json($this->intake->recover((string) ($this->jsonBody()['idempotencyKey'] ?? ''))); return;
            }
            if ($path === '/api/resumen' && $method === 'GET') {
                $row = $this->bearerRow();
                self::json(['reference' => $row['reference'], 'createdAt' => $row['created_at'], 'mode' => $this->intake->config['mode'], ...json_decode($row['payload'], true, 512, JSON_THROW_ON_ERROR),
                    // The laboratory has these in Odoo and they can no longer be downloaded from here.
                    'filesAtLaboratory' => $this->intake->purgedFiles($row['reference'])]); return;
            }
            if (preg_match('~^/api/archivos/([a-f0-9]{48})$~D', $path, $m) && in_array($method, ['GET', 'HEAD'], true)) {
                $this->file($this->bearerRow(), $m[1]); return;
            }
            // The button in the team's notice: straight to the order in Odoo, which asks for its own login, so nothing
            // is shown here. While Odoo does not have the order, the request's page on this server (team login).
            if (preg_match('~^/equipo/orden/(SOL-\d{8}-[A-F0-9]{8})(-P\d{1,2})$~D', $path, $m) && in_array($method, ['GET', 'HEAD'], true)) {
                $this->intake->throttle('order-link:' . ($_SERVER['REMOTE_ADDR'] ?? ''), 300);
                $sync = class_exists(OdooSync::class) ? new OdooSync($this->intake) : null;
                $order = $sync?->configured() ? (int) ($sync->state($m[1])['orders'][$m[1] . $m[2]] ?? 0) : 0;
                header('Location: ' . ($order ? $sync->orderUrl($order) : $basePath . '/equipo/solicitudes/' . $m[1]), true, 302); return;
            }
            if (str_starts_with($path, '/equipo')) {
                $actor = $this->staff(); $csrf = $this->csrf();
                $test = $this->intake->config['mode'] !== 'production';
                if (($path === '/equipo' || $path === '/equipo/' || $path === '/equipo/solicitudes/') && in_array($method, ['GET', 'HEAD'], true)) {
                    header('Location: ' . $basePath . '/equipo/solicitudes', true, 302); return;
                }
                if ($path === '/equipo/solicitudes' && $method === 'GET') {
                    // Match "intent" strictly at the start of the JSON object so user symptoms cannot spoof filters.
                    $views = ['todas' => '1=1', 'sin-revisar' => 'r.reviewed_at IS NULL',
                        'envios' => "r.payload LIKE '{\"intent\":\"repair\",%'", 'consultas' => "r.payload LIKE '{\"intent\":\"consultation\",%'"];
                    $view = is_string($_GET['vista'] ?? null) && isset($views[$_GET['vista']]) ? $_GET['vista'] : 'todas';
                    $query = is_string($_GET['q'] ?? null) ? mb_substr(trim($_GET['q']), 0, 80) : '';
                    $counts = [];
                    foreach ($views as $key => $where) $counts[$key] = (int) $this->intake->db->query('SELECT count(*) FROM requests r WHERE ' . $where)->fetchColumn();
                    // Small volumes: filter the text in PHP, so accents and capitals match as people type them.
                    $rows = $this->intake->db->query('SELECT r.*,n.state notification_state,(SELECT actor FROM events e WHERE e.request_reference=r.reference AND e.kind=\'reviewed\' ORDER BY e.id DESC LIMIT 1) reviewed_by FROM requests r LEFT JOIN notifications n ON n.request_reference=r.reference WHERE ' . $views[$view] . ' ORDER BY r.created_at DESC,r.reference DESC LIMIT 2000')->fetchAll();
                    if ($query !== '') $rows = array_values(array_filter($rows, static fn(array $row): bool => Views::matches($row, $query)));
                    $page = max(1, min(10000, (int) ($_GET['pagina'] ?? 1)));
                    $found = count($rows);
                    $rows = array_slice($rows, ($page - 1) * 50, 50);
                    header('Content-Type: text/html; charset=utf-8');
                    echo Views::inbox($rows, $page, $found, $basePath, $test, ['view' => $view, 'query' => $query, 'counts' => $counts, 'actor' => $actor]);
                    return;
                }
                if (preg_match('~^/equipo/solicitudes/(SOL-\d{8}-[A-F0-9]{8})(?:/(revisada|correo|hoja-tecnica|datos\.csv|odoo|unidad/(\d+)|archivo/([a-f0-9]{48})))?/?$~D', $path, $m)) {
                    $row = $this->intake->byReference($m[1]); $action = $m[2] ?? '';
                    $odoo = class_exists(OdooConnector::class) ? new OdooConnector($this->intake) : null;
                    $sync = class_exists(OdooSync::class) ? new OdooSync($this->intake) : null;
                    if ($action === 'odoo') {
                        if ($method === 'POST' && $sync && $sync->configured()) {
                            $this->checkPost(true);
                            $sync->run(1, $m[1]);
                        }
                        header('Location: ' . $basePath . '/equipo/solicitudes/' . $m[1] . '#odoo', true, $method === 'POST' ? 303 : 302);
                        return;
                    }
                    if ($action === '' && $method === 'GET') {
                        $odooPayload = $odoo ? $odoo->buildOdooPayload($row) : [];
                        header('Content-Type: text/html; charset=utf-8');
                        $events = $this->intake->db->prepare('SELECT kind,actor,created_at FROM events WHERE request_reference=? ORDER BY id');
                        $events->execute([$m[1]]);
                        $odooState = [];
                        if ($sync && $sync->configured()) {
                            $state = $sync->state($m[1]) ?? ['state' => 'nuevo', 'orders' => [], 'last_error' => '', 'synced_at' => '', 'attempts' => 0];
                            $state['links'] = array_map(fn($id) => $sync->orderUrl((int) $id), $state['orders']);
                            $odooState = $state;
                        }
                        echo Views::staffRequest($row, $csrf, $this->intake->config['mode'], $odooPayload, $basePath, isset($_GET['guardado']) ? (int) $_GET['guardado'] : 0, $events->fetchAll(), $actor, $odooState, $this->intake->purgedFiles($m[1]));
                        return;
                    }
                    if ($action === 'correo' && $method === 'GET') {
                        require_once __DIR__ . '/Notifications.php';
                        $notifier = new Notifications($this->intake);
                        $notif = $this->intake->one('SELECT * FROM notifications WHERE request_reference=? ORDER BY id DESC LIMIT 1', [$m[1]]);
                        header('Content-Type: text/html; charset=utf-8');
                        echo Views::emailPreview($row, $notifier->previewEmail($m[1]), $notif, $basePath, $test, $actor);
                        return;
                    }
                    if ($action === 'hoja-tecnica' && $method === 'GET' && $odoo) {
                        header('Content-Type: text/html; charset=utf-8');
                        echo Views::workSheet($row, $odoo->buildOdooPayload($row), $basePath, $test, $actor);
                        return;
                    }
                    if ($action === 'datos.csv' && $method === 'GET' && $odoo) {
                        $csv = $odoo->buildCsvExport($row);
                        header('Content-Type: text/csv; charset=utf-8');
                        header('Content-Length: ' . strlen($csv));
                        header('Content-Disposition: attachment; filename="' . $m[1] . '-datos.csv"');
                        echo $csv;
                        return;
                    }
                    if (str_starts_with($action, 'unidad/') && $odoo) {
                        $unitNum = (int) $m[3];
                        if (in_array($method, ['GET', 'HEAD'], true)) {
                            header('Location: ' . $basePath . '/equipo/solicitudes/' . $m[1] . '#unidad-' . $unitNum, true, 302);
                            return;
                        }
                        if ($method === 'POST') {
                            $this->checkPost(true);
                            $odoo->updateUnit($m[1], $unitNum, $_POST, $actor);
                            header('Location: ' . $basePath . '/equipo/solicitudes/' . $m[1] . '?guardado=' . $unitNum . '#unidad-' . $unitNum . '-guardar', true, 303);
                            return;
                        }
                    }
                    if (str_starts_with($action, 'archivo/') && in_array($method, ['GET', 'HEAD'], true)) { $this->file($row, $m[4], isset($_GET['ver'])); return; }
                    if ($action === 'revisada') {
                        if (in_array($method, ['GET', 'HEAD'], true)) {
                            header('Location: ' . $basePath . '/equipo/solicitudes/' . $m[1], true, 302);
                            return;
                        }
                        if ($method === 'POST') {
                            $this->checkPost(true);
                            $now = $this->intake->now();
                            $this->intake->db->exec('BEGIN IMMEDIATE');
                            try {
                                $previous = $this->intake->byReference($m[1]);
                                if (!$previous['reviewed_at']) {
                                    $this->intake->execute('UPDATE requests SET reviewed_at=? WHERE reference=?', [$now, $m[1]]);
                                    $this->intake->execute('INSERT INTO events(request_reference,kind,actor,created_at) VALUES (?,?,?,?)', [$m[1], 'reviewed', $actor, $now]);
                                }
                                $this->intake->db->exec('COMMIT');
                            } catch (Throwable $e) { $this->intake->db->exec('ROLLBACK'); throw $e; }
                            header('Location: ' . $basePath . '/equipo/solicitudes/' . $m[1], true, 303); return;
                        }
                    }
                }
            }
            throw new HttpError(404, 'Ruta no disponible.');
        } catch (\JsonException $e) { self::json(['error' => 'No se han podido leer los datos. No se ha guardado una solicitud nueva.'], 400); }
        catch (HttpError $e) { self::json(['error' => $e->getMessage()], $e->status); }
        catch (Throwable $e) { error_log('MENIGAR intake: ' . get_class($e)); self::json(['error' => 'No se pudo completar la operación. Conserva los datos y vuelve a intentarlo.'], 500); }
        finally { if (session_status() === PHP_SESSION_ACTIVE) session_write_close(); }
    }
}
