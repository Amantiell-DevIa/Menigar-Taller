<?php
declare(strict_types=1);
namespace Menigar;

use Throwable;

final class Notifications
{
    public function __construct(private readonly Intake $intake) {}

    /**
     * Team notice for a new request. It carries what the laboratory needs to triage the
     * piece, but no contact or tax data: name, phone, email, address, NIF, plate and VIN
     * stay behind the team login (plan general O03, paso 2). The mailbox is a copy that
     * travels and stays on servers; the inbox is the single place with personal data.
     */
    private function buildRichBody(string $reference, string $staffUrl): array
    {
        $test = ($this->intake->config['mode'] ?? '') !== 'production';
        $prefix = $test ? 'PRUEBA · ' : '';
        $row = $this->intake->one('SELECT * FROM requests WHERE reference=?', [$reference]);
        if (!$row) {
            return [
                'subject' => $prefix . 'MENIGAR: nueva solicitud ' . $reference,
                'body' => "Nueva solicitud web: $reference\nConsulta los datos y archivos en el acceso del equipo:\n$staffUrl\n",
            ];
        }
        $payload = json_decode((string) $row['payload'], true, 512, JSON_THROW_ON_ERROR);
        $c = $payload['customer'] ?? [];
        $v = $payload['vehicle'] ?? [];
        $units = $payload['units'] ?? [];
        $shipping = ($payload['intent'] ?? '') === 'repair';
        $vehicle = trim(($v['brand'] ?? '') . ' ' . (($v['modelUnknown'] ?? false) ? '(modelo por identificar)' : ($v['model'] ?? '')));
        $unitCount = count($units);
        $pieces = $unitCount . ($unitCount === 1 ? ' pieza' : ' piezas');
        $kind = $shipping ? 'Envío de pieza' : 'Consulta';
        $client = ($c['type'] ?? '') === 'taller' ? 'Taller o empresa' : 'Particular';
        $when = self::madridTime((string) ($row['created_at'] ?? ''));
        $inbound = ($c['deliveryMethod'] ?? '') === 'entrega_mano' ? 'La entrega en mano en Alcobendas' : 'La envía por mensajería por su cuenta';
        $outbound = ($c['returnMethod'] ?? '') === 'recogida_mano' ? 'La recoge en mano en Alcobendas' : 'MENIGAR la devuelve por MRW';
        // Each piece is an order in Odoo, with the contact, the photos and «Enviar mensaje». The link looks for the order when
        // it is pressed: this notice leaves before Odoo is asked, so MENIGAR hears of the request even if Odoo is down.
        $inOdoo = class_exists(OdooSync::class) && (new OdooSync($this->intake))->configured();
        $orderUrl = static fn(int $number): string => str_replace('/equipo/solicitudes/', '/equipo/orden/', $staffUrl) . '-P' . $number;
        $open = static fn(int $number): string => $unitCount === 1 ? 'Abrir la orden en Odoo' : 'Abrir en Odoo la pieza ' . $number;
        $declared = static fn(array $u): string => ($u['unknownReference'] ?? false) || !($u['reference'] ?? '') ? 'Sin identificar' : (string) $u['reference'];

        $subject = $prefix . 'MENIGAR · ' . $kind . ' ' . $reference . ' · ' . $pieces . ($vehicle !== '' ? ' · ' . $vehicle : '');

        $lines = [];
        if ($test) {
            $lines[] = 'PRUEBA: esta solicitud viene del formulario de prueba. No es un cliente real.';
            $lines[] = '';
        }
        $lines[] = ($shipping ? 'Nuevo envío de pieza' : 'Nueva consulta') . ' desde la web';
        $lines[] = 'Referencia: ' . $reference;
        $lines[] = 'Recibida: ' . $when;
        $lines[] = 'Cliente: ' . $client;
        $lines[] = 'Vehículo: ' . ($vehicle !== '' ? $vehicle : 'No indicado');
        if ($shipping) {
            $lines[] = 'Llegada de la pieza: ' . $inbound;
            $lines[] = 'Devolución: ' . $outbound;
        }
        $lines[] = '';
        foreach ($units as $idx => $u) {
            $num = $idx + 1;
            $lines[] = 'Pieza ' . $num . ' de ' . $unitCount . ' (' . $reference . '-P' . $num . '): ' . ($u['componentName'] ?? '');
            if (!empty($u['manufacturer'])) $lines[] = '  Fabricante: ' . $u['manufacturer'];
            $lines[] = '  Referencia que indica el cliente: ' . $declared($u);
            if (!empty($u['dtc'])) $lines[] = '  Código de avería: ' . $u['dtc'];
            $lines[] = '  Qué ocurre: ' . ($u['symptoms'] ?? '');
            if (!empty($u['accessories'])) $lines[] = '  Accesorios: ' . $u['accessories'];
            foreach ($u['answers'] ?? [] as $item) $lines[] = '  ' . $item['question'] . ' ' . $item['answer'];
            $attachments = count($u['attachments'] ?? []);
            $lines[] = '  Fotos o documentos: ' . ($attachments ?: 'ninguno');
            $lines[] = '';
        }
        if ($inOdoo) {
            foreach ($units as $idx => $u) $lines[] = $open($idx + 1) . ': ' . $orderUrl($idx + 1);
            $lines[] = 'Ahí están el contacto, las fotos y los mensajes. Para contestar al cliente, pulsa «Enviar mensaje» en la orden.';
            $lines[] = 'No respondas a este aviso: la respuesta volvería a MENIGAR y el cliente no la recibiría.';
            $lines[] = '';
            $lines[] = 'Si Odoo no se abre, la copia de la web (pide tu usuario del equipo):';
        } else {
            $lines[] = 'Datos de contacto, fotos y ficha completa (pide tu usuario del equipo):';
        }
        $lines[] = $staffUrl;
        $lines[] = '';
        $lines[] = 'Este aviso no confirma una orden de reparación ni un pago.';

        $e = static fn($value): string => htmlspecialchars((string) $value, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
        $cell = 'padding:4px 0;vertical-align:top;';
        $label = $cell . 'color:#556b7d;width:38%;';
        $unitsHtml = '';
        foreach ($units as $idx => $u) {
            $num = $idx + 1;
            $attachments = count($u['attachments'] ?? []);
            $unitsHtml .= '<div style="margin:0 0 12px;padding:14px 16px;border:1px solid #d5dfe8;border-radius:10px;background:#f8fbfd;">'
                . '<p style="margin:0 0 8px;font-size:15px;font-weight:700;color:#0b2234;">Pieza ' . $num . ' de ' . $unitCount . ': ' . $e($u['componentName'] ?? '')
                . ' <span style="font-weight:400;color:#556b7d;font-size:13px;">' . $e($reference . '-P' . $num) . '</span></p>'
                . '<table style="width:100%;border-collapse:collapse;font-size:13px;color:#1e3342;">'
                . (!empty($u['manufacturer']) ? '<tr><td style="' . $label . '">Fabricante</td><td style="' . $cell . '">' . $e($u['manufacturer']) . '</td></tr>' : '')
                . '<tr><td style="' . $label . '">Referencia que indica el cliente</td><td style="' . $cell . 'font-weight:600;">' . $e($declared($u)) . '</td></tr>'
                . (!empty($u['dtc']) ? '<tr><td style="' . $label . '">Código de avería</td><td style="' . $cell . 'font-family:monospace;">' . $e($u['dtc']) . '</td></tr>' : '')
                . '<tr><td style="' . $label . '">Qué ocurre</td><td style="' . $cell . '">' . nl2br($e($u['symptoms'] ?? '')) . '</td></tr>'
                . (!empty($u['accessories']) ? '<tr><td style="' . $label . '">Accesorios</td><td style="' . $cell . '">' . $e($u['accessories']) . '</td></tr>' : '')
                . implode('', array_map(static fn(array $item): string => '<tr><td style="' . $label . '">' . $e($item['question']) . '</td><td style="' . $cell . '">' . $e($item['answer']) . '</td></tr>', $u['answers'] ?? []))
                . '<tr><td style="' . $label . '">Fotos o documentos</td><td style="' . $cell . '">' . ($attachments ?: 'ninguno') . '</td></tr>'
                . '</table></div>';
        }
        $rows = '<tr><td style="' . $label . '">Recibida</td><td style="' . $cell . '">' . $e($when) . '</td></tr>'
            . '<tr><td style="' . $label . '">Cliente</td><td style="' . $cell . '">' . $e($client) . '</td></tr>'
            . '<tr><td style="' . $label . '">Vehículo</td><td style="' . $cell . 'font-weight:600;">' . $e($vehicle !== '' ? $vehicle : 'No indicado') . '</td></tr>'
            . ($shipping ? '<tr><td style="' . $label . '">Llegada de la pieza</td><td style="' . $cell . '">' . $e($inbound) . '</td></tr>'
                . '<tr><td style="' . $label . '">Devolución</td><td style="' . $cell . '">' . $e($outbound) . '</td></tr>' : '');

        $button = static fn(string $url, string $text): string => '<a href="' . $e($url) . '" style="display:inline-block;margin:0 8px 8px 0;background:#0f3852;color:#ffffff;text-decoration:none;padding:11px 18px;border-radius:8px;font-weight:700;font-size:14px;">' . $e($text) . '</a>';
        $note = static fn(string $text): string => '<p style="margin:0 0 6px;font-size:13px;color:#3d5163;">' . $text . '</p>';
        $actions = $inOdoo
            ? '<p style="margin:18px 0 2px;">' . implode('', array_map(static fn(int $idx): string => $button($orderUrl($idx + 1), $open($idx + 1)), array_keys($units))) . '</p>'
                . $note('Ahí están el contacto, las fotos y los mensajes. Para contestar al cliente, pulsa <strong>Enviar mensaje</strong> en la orden.')
                . $note('<strong>No respondas a este aviso:</strong> la respuesta volvería a MENIGAR y el cliente no la recibiría.')
                . '<p style="margin:0;font-size:12px;color:#586f82;">Si Odoo no se abre, tienes <a href="' . $e($staffUrl) . '" style="color:#0f5c8a;">la copia de la web</a>, con tu usuario del equipo. Este aviso no confirma una orden de reparación ni un pago.</p>'
            : '<p style="margin:18px 0 6px;">' . $button($staffUrl, 'Abrir la ficha completa') . '</p>'
                . '<p style="margin:0;font-size:12px;color:#586f82;">Los datos de contacto y las fotos están en la ficha, con tu usuario del equipo. Este aviso no confirma una orden de reparación ni un pago.</p>';

        $html = '<div style="font-family:-apple-system,BlinkMacSystemFont,\'Segoe UI\',Roboto,Helvetica,Arial,sans-serif;max-width:640px;margin:0 auto;background:#ffffff;border:1px solid #d5dfe8;border-radius:12px;overflow:hidden;color:#162633;">'
            . ($test ? '<div style="background:#fff4d6;color:#7a4b00;padding:10px 24px;font-size:13px;font-weight:700;">PRUEBA: esta solicitud viene del formulario de prueba. No es un cliente real.</div>' : '')
            . '<div style="background:#0b1e2d;color:#ffffff;padding:20px 24px;">'
            . '<div style="font-size:12px;letter-spacing:0.08em;text-transform:uppercase;color:#8bb4d0;margin-bottom:6px;">MENIGAR · ' . $e($kind) . ' desde la web</div>'
            . '<div style="font-size:22px;font-weight:800;">' . $e($reference) . '</div>'
            . '<div style="font-size:14px;color:#cfe0ec;margin-top:4px;">' . $e($pieces) . ($vehicle !== '' ? ' · ' . $e($vehicle) : '') . '</div>'
            . '</div>'
            . '<div style="padding:20px 24px;">'
            . '<table style="width:100%;border-collapse:collapse;font-size:13px;color:#1e3342;margin-bottom:16px;">' . $rows . '</table>'
            . $unitsHtml
            . $actions
            . '</div></div>';

        return ['subject' => $subject, 'body' => implode("\r\n", $lines) . "\r\n", 'html' => $html];
    }

    /**
     * Copy for the customer of what they have just sent, with the private link to their
     * request sheet. In test mode it only goes to the addresses allowed for testing.
     * If they reply, the reply goes to their order in Odoo ('repliesToOdoo'); without Odoo, to the mailbox.
     */
    public function sendCustomerCopy(string $reference, string $token, ?OdooSync $odoo = null): string
    {
        $settings = $this->intake->config['notifications'] ?? [];
        $row = $this->intake->one('SELECT * FROM requests WHERE reference=?', [$reference]);
        if (!$row || ($settings['customerCopy'] ?? false) !== true) return 'disabled';
        $payload = json_decode((string) $row['payload'], true, 512, JSON_THROW_ON_ERROR);
        $email = strtolower(trim((string) ($payload['customer']['email'] ?? '')));
        $test = ($this->intake->config['mode'] ?? '') !== 'production';
        $allowed = false;
        $mailbox = Intake::mailbox($email);
        foreach ((array) ($settings['customerTestAllowed'] ?? []) as $rule) {
            $rule = strtolower(trim((string) $rule));
            if ($rule === '') continue;
            if (str_starts_with($rule, '@') ? str_ends_with($mailbox, $rule) : Intake::mailbox($rule) === $mailbox) $allowed = true;
        }
        $event = fn(string $kind) => $this->intake->execute('INSERT INTO events(request_reference,kind,actor,created_at) VALUES (?,?,?,?)', [$reference, $kind, 'worker', $this->intake->now()]);
        if (!filter_var($email, FILTER_VALIDATE_EMAIL) || preg_match('/[\r\n,]/', $email) || ($test && !$allowed)) { $event('customer_email_skipped'); return 'skipped'; }
        // Limit customer-copy emails per recipient mailbox to prevent email-bombing via the public form.
        try { $this->intake->throttle('customer-copy:' . $mailbox, $test ? 50 : 5, 3600); }
        catch (HttpError) { $event('customer_email_skipped'); return 'skipped'; }
        $basePath = rtrim((string) ($this->intake->config['basePath'] ?? ''), '/');
        $message = $this->buildCustomerBody($payload, $reference, (string) $row['created_at'], $this->intake->config['baseUrl'] . $basePath . '/resumen.html#' . $token, $test);
        $seed = 'customer:' . $reference; $replyTo = '';
        if ($odoo?->repliesToOdoo()) {
            try { $replyTo = $odoo->receiveReplies($reference, $this->messageId($seed), $email); }
            catch (Throwable $error) { error_log('MENIGAR respuesta del cliente en Odoo: ' . get_class($error) . ' en ' . $reference); }
        }
        try {
            $transport = $settings['transport'] ?? 'spool';
            if ($transport === 'spool') {
                if (!$test) throw new \RuntimeException('Test transport cannot notify production');
                $path = $this->intake->storage . '/spool/' . $reference . '-cliente.json';
                if (file_put_contents($path, json_encode(['testOnly' => true, 'to' => $email, 'messageId' => $this->messageId($seed), 'replyTo' => $replyTo, ...$message], JSON_THROW_ON_ERROR | JSON_UNESCAPED_UNICODE), LOCK_EX) === false) throw new \RuntimeException('Spool write failed');
                chmod($path, 0600);
                $event('customer_email_test_spooled'); return 'test_spooled';
            }
            if ($transport !== 'sendmail') throw new \RuntimeException('Notification transport unavailable');
            $this->deliver([$email], $message['subject'], $message['body'], $message['html'], $seed, $replyTo);
            $event('customer_email_sent'); return 'sent';
        } catch (Throwable $error) {
            error_log('MENIGAR copia al cliente: ' . get_class($error) . ' en ' . $reference);
            $event('customer_email_failed'); return 'failed';
        }
    }

    private function buildCustomerBody(array $payload, string $reference, string $created, string $sheetUrl, bool $test): array
    {
        $c = $payload['customer'] ?? [];
        $v = $payload['vehicle'] ?? [];
        $units = $payload['units'] ?? [];
        $shipping = ($payload['intent'] ?? '') === 'repair';
        $name = trim((string) (($c['contact'] ?? '') ?: ($c['name'] ?? '')));
        $vehicle = trim(($v['brand'] ?? '') . ' ' . (($v['modelUnknown'] ?? false) ? '(modelo por identificar)' : ($v['model'] ?? '')));
        $address = 'C/ José Echegaray 16, Edificio A1, Planta 2.ª, Nave 4 · 28100 Alcobendas (Madrid)';
        $subject = ($test ? 'PRUEBA · ' : '') . 'MENIGAR · Hemos recibido tu ' . ($shipping ? 'petición de reparación ' : 'consulta ') . $reference;
        $accepted = Intake::acceptedTerms($payload, $created);
        $steps = $shipping ? [
            'Escribe la referencia ' . $reference . ' por fuera de la caja, bien visible. Si tienes impresora, en el enlace de abajo hay una etiqueta lista para pegar.',
            'Protege bien la pieza: conectores cubiertos y sin holgura dentro de la caja.',
            'Envíanos el paquete (recomendamos MRW) o tráelo en mano a: ' . $address . '.',
            'Cuando la pieza llegue al laboratorio te enviaremos por correo la hoja de servicio.',
        ] : [
            'Nuestro laboratorio revisará los datos y las fotos que nos has enviado.',
            'Te contestaremos por correo o por teléfono con la viabilidad y un presupuesto orientativo.',
            'Si después quieres enviarnos la pieza, te diremos cómo prepararla.',
        ];
        $rows = [
            'Referencia' => $reference, 'Fecha' => self::madridTime($created),
            'Nombre o empresa' => $c['name'] ?? '', 'Persona de contacto' => $c['contact'] ?? '', 'Teléfono' => $c['phone'] ?? '', 'Correo' => $c['email'] ?? '',
            'Vehículo' => $vehicle, 'Matrícula' => $v['plate'] ?? '', 'Bastidor (VIN)' => $v['vin'] ?? '', 'Kilómetros' => $v['km'] ?? '',
        ];
        if ($shipping) {
            $rows['DNI / NIF'] = $c['taxId'] ?? '';
            $rows['Dirección'] = implode(', ', array_filter([$c['address'] ?? '', $c['postalCode'] ?? '', $c['city'] ?? '', $c['province'] ?? '']));
            $rows['Devolución'] = ($c['returnMethod'] ?? '') === 'recogida_mano' ? 'La recoges en mano en Alcobendas' : 'Te la devolvemos por MRW';
        }
        $rows = array_filter($rows, static fn($value) => (string) $value !== '');
        $pieces = [];
        foreach ($units as $index => $u) {
            $piece = ['Pieza' => $u['componentName'] ?? '', 'Código de la pieza' => $reference . '-P' . ($index + 1),
                'Marca de la pieza' => $u['manufacturer'] ?? '', 'Referencia' => ($u['reference'] ?? '') !== '' ? $u['reference'] : 'La leeremos en la foto de la etiqueta',
                'Código de avería' => $u['dtc'] ?? '', 'Qué ocurre' => $u['symptoms'] ?? '', 'Accesorios' => $u['accessories'] ?? '',
                'Fotos o documentos' => (string) count($u['attachments'] ?? [])];
            foreach ($u['answers'] ?? [] as $item) $piece[(string) $item['question']] = (string) $item['answer'];
            $pieces[] = array_filter($piece, static fn($value) => (string) $value !== '');
        }

        $lines = [];
        if ($test) array_push($lines, 'PRUEBA: este correo viene del formulario de prueba de MENIGAR. No envíes ninguna pieza con él.', '');
        array_push($lines, 'Hola' . ($name !== '' ? ' ' . $name : '') . ':', '',
            'Hemos recibido tu ' . ($shipping ? 'petición de reparación' : 'consulta') . ' con la referencia ' . $reference . '.' . ($accepted !== '' ? ' Has aceptado las condiciones en la web: no hay que imprimir ni firmar nada.' : ''), '', 'Qué pasa ahora:');
        foreach ($steps as $i => $step) $lines[] = ($i + 1) . '. ' . $step;
        array_push($lines, '', ($shipping ? 'Tu resguardo y la etiqueta: ' : 'Tu solicitud: ') . $sheetUrl,
            'Este enlace es personal: no lo compartas.', '', 'Lo que nos has enviado:');
        foreach ($rows as $label => $value) $lines[] = $label . ': ' . $value;
        foreach ($pieces as $piece) { $lines[] = ''; foreach ($piece as $label => $value) $lines[] = $label . ': ' . $value; }
        if ($accepted !== '') array_push($lines, '', 'Condiciones de envío y reparación. ' . $accepted . ':', ...$payload['acceptance']['text']);
        array_push($lines, '', 'Si algo no es correcto, responde a este correo o llámanos al 91 662 27 81.', '', 'MENIGAR · Laboratorio de electrónica del automóvil', $address);

        $e = static fn($value): string => htmlspecialchars((string) $value, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
        $table = static function (array $data) use ($e): string {
            $html = '<table style="width:100%;border-collapse:collapse;font-size:14px;color:#1e3342;">';
            foreach ($data as $label => $value) $html .= '<tr><td style="padding:5px 0;vertical-align:top;color:#556b7d;width:40%;">' . $e($label) . '</td><td style="padding:5px 0;vertical-align:top;">' . nl2br($e($value)) . '</td></tr>';
            return $html . '</table>';
        };
        $html = '<div style="font-family:-apple-system,BlinkMacSystemFont,\'Segoe UI\',Roboto,Helvetica,Arial,sans-serif;max-width:640px;margin:0 auto;background:#ffffff;border:1px solid #d5dfe8;border-radius:12px;overflow:hidden;color:#162633;">'
            . ($test ? '<div style="background:#fff4d6;color:#7a4b00;padding:10px 24px;font-size:13px;font-weight:700;">PRUEBA: este correo viene del formulario de prueba de MENIGAR. No envíes ninguna pieza con él.</div>' : '')
            . '<div style="background:#0b1e2d;color:#ffffff;padding:22px 24px;">'
            . '<div style="font-size:12px;letter-spacing:0.08em;text-transform:uppercase;color:#8bb4d0;margin-bottom:6px;">MENIGAR · ' . ($shipping ? 'Petición de reparación' : 'Consulta') . ' recibida</div>'
            . '<div style="font-size:24px;font-weight:800;">' . $e($reference) . '</div></div>'
            . '<div style="padding:22px 24px;font-size:15px;line-height:1.55;">'
            . '<p style="margin:0 0 12px;">Hola' . ($name !== '' ? ' ' . $e($name) : '') . ':</p>'
            . '<p style="margin:0 0 16px;">Hemos recibido tu ' . ($shipping ? 'petición de reparación' : 'consulta') . '. ' . ($accepted !== '' ? 'Has aceptado las condiciones en la web: no hay que imprimir ni firmar nada. ' : '') . 'Guarda este correo: lleva tu referencia y el enlace a tu solicitud.</p>'
            . '<p style="margin:0 0 6px;font-weight:700;">Qué pasa ahora</p><ol style="margin:0 0 18px;padding-left:20px;">'
            . implode('', array_map(static fn($step) => '<li style="margin:0 0 6px;">' . $e($step) . '</li>', $steps)) . '</ol>'
            . '<p style="margin:0 0 6px;"><a href="' . $e($sheetUrl) . '" style="display:inline-block;background:#0f3852;color:#ffffff;text-decoration:none;padding:12px 20px;border-radius:8px;font-weight:700;">'
            . ($shipping ? 'Ver mi resguardo y la etiqueta' : 'Ver mi solicitud') . '</a></p>'
            . '<p style="margin:0 0 22px;font-size:12px;color:#586f82;">Este enlace es personal: no lo compartas.</p>'
            . '<p style="margin:0 0 8px;font-weight:700;">Lo que nos has enviado</p>' . $table($rows)
            . implode('', array_map(static fn($piece) => '<div style="margin:14px 0 0;padding:12px 16px;border:1px solid #d5dfe8;border-radius:10px;background:#f8fbfd;">' . $table($piece) . '</div>', $pieces))
            . ($accepted !== '' ? '<p style="margin:22px 0 6px;font-weight:700;">Condiciones de envío y reparación</p><p style="margin:0 0 8px;font-size:13px;color:#1e3342;">' . $e($accepted) . '.</p>'
                . implode('', array_map(static fn($text) => '<p style="margin:0 0 8px;font-size:12px;color:#586f82;">' . $e($text) . '</p>', $payload['acceptance']['text'])) : '')
            . '<p style="margin:22px 0 0;font-size:13px;color:#586f82;">Si algo no es correcto, responde a este correo o llámanos al <strong>91 662 27 81</strong>.<br>MENIGAR · Laboratorio de electrónica del automóvil · ' . $e($address) . '</p>'
            . '</div></div>';
        return ['subject' => $subject, 'body' => implode("\r\n", $lines) . "\r\n", 'html' => $html];
    }

    /** The same for the same message. Odoo recognises replies by it, so it is short enough to never be split in two lines. */
    private function messageId(string $seed): string
    {
        return '<' . substr(hash_hmac('sha256', $seed, $this->intake->config['secret']), 0, 40) . '@' . parse_url($this->intake->config['baseUrl'], PHP_URL_HOST) . '>';
    }

    /** Hands one message (plain text plus HTML) to the server's mail program. Replies go to the mailbox unless told otherwise. */
    private function deliver(array $recipients, string $subject, string $body, string $html, string $seed, string $replyTo = ''): void
    {
        $settings = $this->intake->config['notifications'] ?? [];
        $from = (string) ($settings['from'] ?? '');
        foreach ($recipients as $address) if (!filter_var($address, FILTER_VALIDATE_EMAIL) || preg_match('/[\r\n,]/', $address)) throw new \RuntimeException('Mail configuration unavailable');
        if (!$recipients || !filter_var($from, FILTER_VALIDATE_EMAIL) || !preg_match('/^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/D', $from) || !function_exists('mail')) throw new \RuntimeException('Mail configuration unavailable');
        $messageId = $this->messageId($seed);
        $cleanSubject = preg_replace('/[\r\n]+/', ' ', $subject) ?? $subject;
        $encodedSubject = '=?UTF-8?B?' . base64_encode($cleanSubject) . '?=';
        if ($html !== '') {
            $boundary = '=_Menigar_' . substr($messageId, 1, 24);
            $headers = [
                'From' => '=?UTF-8?B?' . base64_encode('MENIGAR Recepción') . '?= <' . $from . '>',
                'Reply-To' => $replyTo !== '' ? 'MENIGAR <' . $replyTo . '>' : $from,
                'MIME-Version' => '1.0',
                'Content-Type' => 'multipart/alternative; boundary="' . $boundary . '"',
                'Message-ID' => $messageId,
            ];
            // Base64-encode MIME parts to guarantee RFC 5322 line length compliance and prevent boundary/dot spoofing.
            $mimeBody = "--{$boundary}\r\nContent-Type: text/plain; charset=UTF-8\r\nContent-Transfer-Encoding: base64\r\n\r\n" . chunk_split(base64_encode($body))
                . "--{$boundary}\r\nContent-Type: text/html; charset=UTF-8\r\nContent-Transfer-Encoding: base64\r\n\r\n" . chunk_split(base64_encode($html)) . "--{$boundary}--\r\n";
        } else {
            $headers = [
                'From' => '=?UTF-8?B?' . base64_encode('MENIGAR Recepción') . '?= <' . $from . '>',
                'Reply-To' => $replyTo !== '' ? 'MENIGAR <' . $replyTo . '>' : $from,
                'MIME-Version' => '1.0',
                'Content-Type' => 'text/plain; charset=UTF-8',
                'Content-Transfer-Encoding' => 'base64',
                'Message-ID' => $messageId,
            ];
            $mimeBody = chunk_split(base64_encode($body));
        }
        $to = implode(', ', $recipients);
        if (!@mail($to, $encodedSubject, $mimeBody, $headers, '-f' . $from) && !@mail($to, $encodedSubject, $mimeBody, $headers)) {
            throw new \RuntimeException('Mail transport rejected message');
        }
    }

    private static function madridTime(string $utc): string
    {
        try {
            return (new \DateTimeImmutable($utc))->setTimezone(new \DateTimeZone('Europe/Madrid'))->format('d/m/Y H:i');
        } catch (Throwable) {
            return $utc;
        }
    }

    /** One address or a list (for a test: the laboratory mailbox plus a copy). */
    private function recipients(array $settings): array
    {
        $raw = $settings['to'] ?? '';
        $list = is_array($raw) ? $raw : explode(',', (string) $raw);
        return array_values(array_filter(array_map(static fn($value) => trim((string) $value), $list), static fn($value) => $value !== ''));
    }

    public function previewEmail(string $reference): array
    {
        $settings = $this->intake->config['notifications'] ?? [];
        $basePath = rtrim((string) ($this->intake->config['basePath'] ?? ''), '/');
        $staffUrl = $this->intake->config['baseUrl'] . $basePath . '/equipo/solicitudes/' . $reference;
        $rich = $this->buildRichBody($reference, $staffUrl);
        return [
            'to' => implode(', ', $this->recipients($settings) ?: ['informacion@menigar.com']),
            'from' => 'MENIGAR Recepción <' . ($settings['from'] ?? 'informacion@menigar.com') . '>',
            'subject' => $rich['subject'],
            'body' => $rich['body'],
            'html' => $rich['html'] ?? '',
            'staffUrl' => $staffUrl,
        ];
    }

    public function run(int $limit = 30): array
    {
        $lockPath = $this->intake->storage . '/notifications.lock';
        $lock = fopen($lockPath, 'c');
        if ($lock) @chmod($lockPath, 0600);
        if (!$lock || !flock($lock, LOCK_EX | LOCK_NB)) return ['busy' => true, 'acceptedByMailServer' => 0, 'testSpooled' => 0];
        $result = ['busy' => false, 'acceptedByMailServer' => 0, 'testSpooled' => 0, 'retry' => 0, 'failed' => 0];
        try {
            // A previous worker died after claiming a job. It may have handed the
            // message to the MTA already: flag for review instead of resending.
            $this->intake->execute("UPDATE notifications SET state='uncertain',last_error='previous_worker_interrupted' WHERE state='sending'");
            for ($i = 0; $i < min(100, max(1, $limit)); $i++) {
                $job = $this->intake->one("SELECT * FROM notifications WHERE state IN ('queued','retry') AND next_attempt<=? ORDER BY id LIMIT 1", [time()]);
                if (!$job) break;
                $attempt = (int) $job['attempts'] + 1;
                $this->intake->execute("UPDATE notifications SET state='sending',attempts=? WHERE id=?", [$attempt, $job['id']]);
                $deliveryUncertain = false;
                try {
                    $settings = $this->intake->config['notifications'] ?? [];
                    $transport = $settings['transport'] ?? 'spool';
                    $reference = $job['request_reference'];
                    $basePath = rtrim((string) ($this->intake->config['basePath'] ?? ''), '/');
                    $staffUrl = $this->intake->config['baseUrl'] . $basePath . '/equipo/solicitudes/' . $reference;
                    $message = ['reference' => $reference, 'staffUrl' => $staffUrl,
                        'subject' => 'MENIGAR: nueva solicitud ' . $reference,
                        'body' => "Nueva solicitud web: $reference\nConsulta los datos y archivos en el acceso privado del equipo:\n" . $staffUrl . "\n\nEl registro no confirma una orden de reparación ni un pago.\n"];
                    if (($settings['richEmail'] ?? false) === true) {
                        $rich = $this->buildRichBody($reference, $staffUrl);
                        $message['subject'] = $rich['subject'];
                        $message['body'] = $rich['body'];
                        $message['html'] = $rich['html'] ?? '';
                    }
                    if ($transport === 'spool') {
                        if ($this->intake->config['mode'] !== 'review') throw new \RuntimeException('Test transport cannot notify production');
                        $path = $this->intake->storage . '/spool/' . $reference . '.json';
                        if (file_put_contents($path, json_encode(['testOnly' => true, ...$message], JSON_THROW_ON_ERROR | JSON_UNESCAPED_UNICODE), LOCK_EX) === false) throw new \RuntimeException('Spool write failed');
                        chmod($path, 0600); $state = 'test_spooled'; $result['testSpooled']++;
                    } elseif ($transport === 'sendmail' && in_array($this->intake->config['mode'], ['production', 'review'], true)) {
                        $recipients = $this->recipients($settings);
                        $deliveryUncertain = true;
                        try {
                            $this->deliver($recipients, $message['subject'], $message['body'], (string) ($message['html'] ?? ''), 'notification:' . $reference);
                        } catch (\RuntimeException $mailError) {
                            $deliveryUncertain = false;
                            throw $mailError;
                        }
                        $state = 'sent'; $result['acceptedByMailServer']++;
                    } else throw new \RuntimeException('Notification transport unavailable');
                    $this->intake->execute('UPDATE notifications SET state=?,last_error=NULL,sent_at=? WHERE id=?', [$state, $state === 'sent' ? $this->intake->now() : null, $job['id']]);
                    $this->intake->execute('INSERT INTO events(request_reference,kind,actor,created_at) VALUES (?,?,?,?)', [$reference, $state === 'sent' ? 'notification_accepted_by_mta' : 'notification_test_spooled', 'worker', $this->intake->now()]);
                } catch (Throwable $error) {
                    $state = $deliveryUncertain ? 'uncertain' : ($attempt < 5 ? 'retry' : 'failed');
                    $this->intake->execute('UPDATE notifications SET state=?,next_attempt=?,last_error=? WHERE id=?', [$state, time() + min(3600, 60 * (2 ** ($attempt - 1))), 'notification_transport_failed', $job['id']]);
                    $result[$state] = ($result[$state] ?? 0) + 1;
                }
            }
            return $result;
        } finally { flock($lock, LOCK_UN); fclose($lock); }
    }
}
