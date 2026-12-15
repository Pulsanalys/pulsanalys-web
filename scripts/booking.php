<?php
declare(strict_types=1);
// Shared database and rendering functions.
require_once __DIR__ . '/events.php';
const CALENDAR = '/utbildningar-och-forelasningar/';
const INBOX = 'info@pulsanalys.se';

function bookingResponse(array $server, array $form, array $schema, array $events,
                         callable $verify, callable $save, callable $send): array {
    $path = parse_url($server['REQUEST_URI'], PHP_URL_PATH);
    if (in_array($path, ['/anmalan', '/anmalan/', '/bokning', '/bokning/'], true)) {
        parse_str($server['QUERY_STRING'] ?? '', $query);
        $id = $query['eventid'] ?? '';
        foreach ($events as $event) {
            if (is_string($id) && preg_match('/^[1-9][0-9]*$/D', $id)
                && (string)($event['legacyId'] ?? '') === $id) {
                return [301, ['Location' => CALENDAR . rawurlencode($event['slug']) . '/'], []];
            }
        }
        return [301, ['Location' => CALENDAR], []];
    }
    if ($path !== '/api/bokning') return [404, [], []];
    if ($server['REQUEST_METHOD'] !== 'POST') return [405, ['Allow' => 'POST'], []];
    if (isset($server['HTTP_ORIGIN']) && $server['HTTP_ORIGIN'] !== 'https://pulsanalys.se') {
        return [403, [], ['ok' => false, 'message' => 'Ogiltig förfrågan.']];
    }
    if ((int)($server['CONTENT_LENGTH'] ?? 0) > 16384) {
        return [413, [], ['ok' => false, 'message' => 'Förfrågan är för stor.']];
    }
    $event = null;
    foreach ($events as $candidate) {
        if ($candidate['slug'] === ($form['event'] ?? null)) {
            $event = $candidate;
            break;
        }
    }
    $reply = static function (bool $ok, string $message = '', array $errors = [], int $status = 200)
        use ($server, $event): array {
        if (str_contains($server['HTTP_ACCEPT'] ?? '', 'application/json')) {
            $body = ['ok' => $ok];
            if ($message !== '') $body['message'] = $message;
            if ($errors) $body['errors'] = $errors;
            return [$status, [], $body];
        }
        $back = CALENDAR . ($event ? rawurlencode($event['slug']) . '/' : '');
        return [303, ['Location' => $back . '?bokning=' . ($ok ? 'skickad' : 'fel') . '#bokning'], []];
    };
    if (!empty($form[$schema['honeypot']])) return $reply(true);
    $token = $form['cf-turnstile-response'] ?? '';
    if (!is_string($token) || $token === '' || strlen($token) > 2048 || !$verify($token)) {
        return $reply(false, 'Vi kunde inte bekräfta att du är en människa. Ladda om sidan och försök igen.');
    }
    $today = (new DateTimeImmutable('now', new DateTimeZone('Europe/Stockholm')))->format('Y-m-d');
    $errors = $values = [];
    if (!$event || $event['start'] < $today) $errors['event'] = 'Välj ett aktuellt kurstillfälle i kalendern.';
    foreach ($schema['fields'] as $field) {
        $key = $field['name'];
        $raw = $form[$key] ?? '';
        $v = is_string($raw) ? trim(preg_replace('/[\s\x00-\x1f\x7f]+/u', ' ', $raw) ?? '') : '';
        $values[$key] = $v;
        if ($v === '') {
            if ($field['required']) $errors[$key] = 'Fyll i fältet ' . $field['label'] . '.';
        } elseif (preg_match_all('/./u', $v) > $field['maxLength']) {
            $errors[$key] = 'Högst ' . $field['maxLength'] . ' tecken.';
        } elseif ($field['type'] === 'email' && !filter_var($v, FILTER_VALIDATE_EMAIL)) {
            $errors[$key] = 'Skriv e-postadressen som namn@foretag.se.';
        } elseif (isset($field['options']) && !in_array($v, $field['options'], true)) {
            $errors[$key] = 'Välj en referens i listan.';
        } elseif ($key === 'phone' && !preg_match('/^\+?[0-9][0-9 ()-]{5,}$/D', $v)) {
            $errors[$key] = 'Skriv telefonnumret, till exempel 070-123 45 67.';
        } elseif ($key === 'zipcode' && !preg_match('/^[0-9A-Za-z][0-9A-Za-z -]{1,10}$/D', $v)) {
            $errors[$key] = 'Skriv postnumret, till exempel 118 50.';
        } elseif ($key === 'orgnumber' && !preg_match('/^[0-9]{6}-?[0-9]{4}$/D', $v)) {
            $errors[$key] = 'Skriv organisationsnumret som 556600-3868.';
        }
    }
    if (!isset($errors['emailConfirm']) && strcasecmp($values['email'], $values['emailConfirm']) !== 0) {
        $errors['emailConfirm'] = 'E-postadresserna är inte likadana.';
    }
    $address = $form['address'] ?? '';
    if (!is_string($address) || mb_strlen($address) > 255) $errors['address'] = 'Kontrollera adressen.';
    else $values['address'] = trim(preg_replace('/[[:cntrl:]]+/', ' ', $address));
    if ($errors) return $reply(false, 'Kontrollera de markerade fälten.', $errors);
    $result = $save($event, $values);
    if ($result !== 'saved') {
        return $reply(false, match ($result) {
            'duplicate' => 'Anmälan finns redan för det här tillfället.',
            'full' => 'Tillfället är fullbokat. Välj ett annat datum.',
            default => 'Tillfället har ändrats. Ladda om sidan innan du bokar.',
        });
    }
    $kind = $event['booking'] === 'intresseanmalan' ? 'Intresseanmälan' : 'Anmälan';
    $subject = $kind . ': ' . $event['title'] . ', ' . $event['dateLabel'];
    $lines = [$subject, $event['time'] . ', ' . $event['place'], $event['price'] ?? '', ''];
    foreach ($schema['fields'] as $field) {
        if ($field['name'] !== 'emailConfirm') $lines[] = $field['label'] . ': ' . $values[$field['name']];
    }
    // The registration is committed. A failed notification must not prompt a second booking.
    try {
        $sent = $send($subject, implode("\r\n", $lines), $values['email']);
    } catch (Throwable $e) {
        $sent = false;
    }
    if (!$sent) error_log('Booking notification failed for event ' . (int)$event['legacyId']);
    return $reply(true);
}

function checkHuman(string $token, string $key): bool {
    $ch = curl_init('https://challenges.cloudflare.com/turnstile/v0/siteverify');
    curl_setopt_array($ch, [
        CURLOPT_POST => true, CURLOPT_POSTFIELDS => http_build_query(['secret' => $key, 'response' => $token]),
        CURLOPT_RETURNTRANSFER => true, CURLOPT_TIMEOUT => 8, CURLOPT_CONNECTTIMEOUT => 4,
    ]);
    $result = json_decode((string)curl_exec($ch), true);
    return curl_getinfo($ch, CURLINFO_RESPONSE_CODE) === 200 && ($result['success'] ?? false) === true
        && ($result['hostname'] ?? '') === 'pulsanalys.se' && ($result['action'] ?? '') === 'booking';
}

function sendBooking(string $subject, string $body, string $email): bool {
    $headers = ['From' => INBOX, 'Reply-To' => $email, 'MIME-Version' => '1.0',
                'Content-Type' => 'text/plain; charset=UTF-8', 'Content-Transfer-Encoding' => 'base64'];
    return mail(INBOX, mb_encode_mimeheader($subject, 'UTF-8', 'B', "\r\n"),
                chunk_split(base64_encode($body)), $headers);
}

if (PHP_SAPI !== 'cli') {
    ini_set('display_errors', '0');
    header('Cache-Control: no-store');
    header('Content-Type: application/json; charset=utf-8');
    try {
        $configPath = '__PRIVATE_KEY_PATH__';
        $preview = $configPath === 'preview-snapshot';
        if ($preview) {
            if (!in_array($_SERVER['REQUEST_METHOD'], ['GET','HEAD'], true)) {
                http_response_code(405);
                header('Allow: GET, HEAD');
                exit;
            }
            $events = json_decode(file_get_contents(__DIR__ . '/data/events.json'), true, 16, JSON_THROW_ON_ERROR);
            $today = localNow()->format('Y-m-d');
            $events = array_values(array_filter($events, static fn($event) => $event['start'] >= $today));
        } else {
            $config = json_decode((string)@file_get_contents($configPath), true, 16, JSON_THROW_ON_ERROR);
            $key = $config['turnstile'] ?? '';
            if (!$key || !function_exists('curl_init') || !function_exists('mail') || !function_exists('mb_encode_mimeheader')) {
                throw new RuntimeException('Booking configuration unavailable');
            }
            $db = new PDO('mysql:host=localhost;dbname=' . $config['name'] . ';charset=utf8mb4',
                $config['user'], $config['password'], [PDO::ATTR_ERRMODE=>PDO::ERRMODE_EXCEPTION,
                PDO::ATTR_EMULATE_PREPARES=>false, PDO::ATTR_TIMEOUT=>5]);
            $events = upcoming($db);
        }
        $path = parse_url($_SERVER['REQUEST_URI'], PHP_URL_PATH);
        if ($path === '/data/events.json') {
            echo json_encode($events, JSON_THROW_ON_ERROR);
            exit;
        }
        if (preg_match('~^/utbildningar-och-forelasningar/event-([1-9][0-9]*)/?$~D', $path, $match)) {
            foreach ($events as $event) {
                if ($event['legacyId'] !== (int)$match[1]) continue;
                $html = file_get_contents(__DIR__ . CALENDAR . 'pa-event-template/index.html');
                header('Content-Type: text/html; charset=utf-8');
                echo renderDetail($html, $event);
                exit;
            }
            header('Location: ' . CALENDAR, true, 302);
            exit;
        }
        if (preg_match('~^/(?:[a-zA-Z0-9_-]+/)*(?:index[.]html)?$~D', $path)
            && !in_array($path, ['/anmalan/', '/bokning/'], true)) {
            $file = __DIR__ . $path . (str_ends_with($path, '/') ? 'index.html' : '');
            if (!is_file($file)) { http_response_code(404); exit; }
            $html = file_get_contents($file);
            header('Content-Type: text/html; charset=utf-8');
            if ($preview) {
                $notice = '<p style="text-align:center;padding:10px;background:#fff2c9;color:#222">Förhandsvisning · Kursdata uppdateras vid nästa publicering av preview · Bokning avstängd</p>';
                $html = preg_replace('~<body[^>]*>~i', '$0' . $notice, $html, 1);
            }
            echo renderCalendar($html, $events), '<!--pa-release:', basename(__DIR__), '-->';
            exit;
        }
        if ($preview && $path === '/api/bokning') {
            http_response_code(405);
            header('Allow: GET, HEAD');
            exit;
        }
        $schema = json_decode(file_get_contents(__DIR__ . '/booking-fields.json'), true, 512, JSON_THROW_ON_ERROR);
        [$status, $headers, $body] = bookingResponse($_SERVER, $_POST, $schema, $events,
            static fn($token) => checkHuman($token, $key),
            static fn($event, $values) => registerAttendee($db, $event, $values), 'sendBooking');
        foreach ($headers as $name => $value) header($name . ': ' . $value);
        http_response_code($status);
        if ($body) echo json_encode($body);
    } catch (Throwable $e) {
        http_response_code(503);
        echo json_encode(['ok' => false, 'message' => 'Tekniskt fel. Mejla info@pulsanalys.se.']);
    }
}
