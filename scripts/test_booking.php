<?php
require __DIR__ . '/booking.php';
$schema = json_decode(file_get_contents($argv[1]), true, 512, JSON_THROW_ON_ERROR);
$events = [['slug'=>'kurs', 'legacyId'=>7, 'title'=>'Kurs', 'booking'=>'bindande', 'start'=>'2099-01-01',
            'dateLabel'=>'1 januari', 'time'=>'09:00', 'place'=>'Online', 'price'=>'100 kr']];
$server = ['REQUEST_URI'=>'/api/bokning', 'REQUEST_METHOD'=>'POST', 'HTTP_ACCEPT'=>'application/json'];
$form = ['event'=>'kurs', 'firstname'=>'Åsa', 'lastname'=>'Exempel', 'email'=>'test@example.org',
         'emailConfirm'=>'test@example.org', 'phone'=>'0701234567', 'reference'=>'Annat',
         'billingAddress'=>'Gatan 1', 'zipcode'=>'118 50', 'city'=>'Stockholm', 'cf-turnstile-response'=>'valid'];
$count = 0;
function check($ok, $name) {
    if (!$ok) throw new Exception($name);
}
function runCase($fields=[], $request=[], $deliver=true) {
    global $server, $form, $schema, $events, $count;
    return bookingResponse($request + $server, $fields + $form, $schema, $events,
        fn($token) => $token === 'valid',
        function($subject, $body, $reply) use (&$count, $deliver) {
            check(str_contains($subject, 'Kurs') && str_contains($body, 'Åsa') && $reply === 'test@example.org', 'mail');
            $count++;
            return $deliver;
        });
}
check(runCase([], ['REQUEST_METHOD'=>'GET'])[0] === 405, 'method');
check(runCase([], ['HTTP_ORIGIN'=>'https://example.org'])[0] === 403, 'origin');
check(runCase([], ['CONTENT_LENGTH'=>20000])[0] === 413, 'size');
check(runCase(['website'=>'bot'])[2]['ok'], 'honeypot');
check(!runCase(['cf-turnstile-response'=>'bad'])[2]['ok'], 'turnstile');
check(isset(runCase(['email'=>"abc@example.org\r\nBcc: other@example.org"])[2]['errors']['email']), 'headers');
check(isset(runCase(['emailConfirm'=>'x@example.org'])[2]['errors']['emailConfirm']), 'confirmation');
check(isset(runCase(['event'=>'unknown'])[2]['errors']['event']), 'unknown');
check(runCase([], ['REQUEST_URI'=>'/anmalan/?eventid=7','QUERY_STRING'=>'eventid=7'])[1]['Location'] === CALENDAR . 'kurs/', 'legacy');
check(runCase([], ['REQUEST_URI'=>'/bokning/'])[1]['Location'] === CALENDAR, 'calendar');
check($count === 0, 'unexpected mail');
check(runCase()[2]['ok'], 'valid');
check(runCase([], [], false)[0] === 502, 'mail failure');
check(runCase([], ['HTTP_ACCEPT'=>'text/html'])[0] === 303, 'browser');
$events[0]['start'] = '2000-01-01';
check(isset(runCase()[2]['errors']['event']) && $count === 3, 'expired');
echo "Booking checks passed\n";
