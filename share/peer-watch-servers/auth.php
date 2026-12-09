<?php
/*
 * peer-watch /servers sign-in (ROP-393 v.7, 9 Dec 2026) - robertpowell.net and fleetfootclinic.co.uk.
 *
 * RoPo's design: a slider, no form to fill in. Sliding asks for a one-time sign-in link, which goes
 * ONLY to PWS_ALLOWED_EMAIL; the page then just says it can be closed (it never shows the address
 * and never says whether anything was sent). The link opens a second slider page: the token is used
 * only by that POST, so a mail scanner that pre-fetches links cannot spend it.
 * RoPo's home addresses (and the tailnet) need no sign-in.
 *
 * Mail leaves this box through its own MTA (mail()), so the page works when ropo.uk is down.
 * pws_send_link() is the ONLY place that sends: the rate limit lives there (standing order).
 * Secrets: /etc/peer-watch-servers.env (root:www-data 0640). Data: /var/lib/peer-watch-servers
 * (www-data 0700). Source: /root/peer-watch-common on ropo.uk.
 */
declare(strict_types=1);

const PWS_ALLOWED_EMAIL = 'mail@robertpowell.com';
const PWS_ENV = '/etc/peer-watch-servers.env';
const PWS_DATA = '/var/lib/peer-watch-servers';
const PWS_WEB_JSON = '/var/lib/peer-watch/web.json';
const PWS_HOSTS = ['robertpowell.net', 'fleetfootclinic.co.uk'];
const PWS_LINK_TTL = 900;              // 15 min
const PWS_SESSION_TTL = 30 * 86400;    // 30 days per browser
const PWS_COOKIE = '__Host-pws';
// Per source (one IPv4 address, or one IPv6 /64) first, so one source cannot spend the box's
// allowance and lock RoPo out; then box-wide, which caps mail volume (reputation) whatever the source.
const PWS_SRC_PER_HOUR = 2;
const PWS_SRC_PER_DAY = 4;
const PWS_MAX_PER_HOUR = 6;
const PWS_MAX_PER_DAY = 20;
// RoPo, 9 Dec: after a link is sent, that source sees only "You can close this page" for 10 minutes
// (no slider), until the link is used. A person cannot slide then, so link requests from that source
// during the wait are a script: PWS_BAN_AFTER of them in an hour logs "ban-request", and the
// peer-watch-servers fail2ban jail (fail2ban-common) bans that address for a day, web ports only.
// A sign-in clears the source's wait and its count.
const PWS_COOLDOWN = 600;
const PWS_BAN_AFTER = 5;
const PWS_HOME = ['81.129.151.196', '81.129.151.215', '81.129.151.32', '81.103.25.79',
                  '2a00:23c4:1229:f801::/64', '100.64.0.0/10', 'fd7a:115c:a1e0::/48'];

function pws_conf(): array
{
    static $c = null;
    if ($c !== null) {
        return $c;
    }
    $c = [];
    foreach (@file(PWS_ENV, FILE_IGNORE_NEW_LINES) ?: [] as $line) {
        if (preg_match('/^([A-Z_]+)=(.*)$/', $line, $m)) {
            $c[$m[1]] = trim($m[2]);
        }
    }
    $ok = preg_match('/^[0-9a-f]{64,}$/', $c['SERVERS_KEY'] ?? '')
        && in_array($c['SERVERS_HOST'] ?? '', PWS_HOSTS, true)
        && preg_match('/^[a-z0-9.-]+@[a-z0-9.-]+$/', $c['SERVERS_FROM'] ?? '')
        && in_array($c['SERVERS_MAIL'] ?? '', ['live', 'dryrun'], true);
    if (!$ok) {
        error_log('peer-watch /servers: ' . PWS_ENV . ' missing or invalid - sign-in is off (home addresses still work)');
        $c = ['invalid' => true];
    }
    return $c;
}

function pws_log(string $event): void
{
    $line = gmdate('Y-m-d H:i:s') . 'Z ' . $event . ' ip=' . ($_SERVER['REMOTE_ADDR'] ?? '-') . "\n";
    @file_put_contents(PWS_DATA . '/activity.log', $line, FILE_APPEND | LOCK_EX);
}

function pws_ip_in(string $ip, string $cidr): bool
{
    [$net, $bits] = array_pad(explode('/', $cidr, 2), 2, null);
    $a = @inet_pton($ip);
    $b = @inet_pton($net);
    if ($a === false || $b === false || strlen($a) !== strlen($b)) {
        return false;
    }
    $bits = $bits === null ? strlen($a) * 8 : (int)$bits;
    $bytes = intdiv($bits, 8);
    if (substr($a, 0, $bytes) !== substr($b, 0, $bytes)) {
        return false;
    }
    $rem = $bits % 8;
    if ($rem === 0) {
        return true;
    }
    $mask = (0xff << (8 - $rem)) & 0xff;
    return (ord($a[$bytes]) & $mask) === (ord($b[$bytes]) & $mask);
}

function pws_home(): bool
{
    $ip = $_SERVER['REMOTE_ADDR'] ?? '';
    foreach (PWS_HOME as $cidr) {
        if (pws_ip_in($ip, $cidr)) {
            return true;
        }
    }
    return false;
}

function pws_sig(string $what): string
{
    $c = pws_conf();
    return hash_hmac('sha256', $c['SERVERS_HOST'] . '|' . $what, $c['SERVERS_KEY']);
}

function pws_session(): bool
{
    $v = $_COOKIE[PWS_COOKIE] ?? '';
    if (isset(pws_conf()['invalid']) || !preg_match('/^(\d{10})\.([0-9a-f]{32})\.([0-9a-f]{64})$/', $v, $m)) {
        return false;
    }
    return (int)$m[1] > time() && hash_equals(pws_sig('session|' . $m[1] . '.' . $m[2]), $m[3]);
}

/** Who may see the page: 'home', 'session' or null. */
function pws_who(): ?string
{
    return pws_home() ? 'home' : (pws_session() ? 'session' : null);
}

function pws_set_session(): void
{
    $exp = time() + PWS_SESSION_TTL;
    $payload = $exp . '.' . bin2hex(random_bytes(16));
    setcookie(PWS_COOKIE, $payload . '.' . pws_sig('session|' . $payload), [
        'expires' => $exp, 'path' => '/', 'secure' => true, 'httponly' => true, 'samesite' => 'Lax']);
}

function pws_clear_session(): void
{
    setcookie(PWS_COOKIE, '', ['expires' => 1, 'path' => '/', 'secure' => true, 'httponly' => true, 'samesite' => 'Lax']);
}

/** POSTs must come from this page (Origin, or Sec-Fetch-Site for browsers that omit Origin). */
function pws_same_origin(): bool
{
    $host = pws_conf()['SERVERS_HOST'] ?? '';
    $origin = $_SERVER['HTTP_ORIGIN'] ?? '';
    if ($origin !== '' && $origin !== 'null') {
        return $host !== '' && hash_equals('https://' . $host, $origin);
    }
    // Origin is "null" (or absent) when the page's Referrer-Policy hides it: the browser's own
    // Sec-Fetch-Site then says whether the POST came from this site.
    return ($_SERVER['HTTP_SEC_FETCH_SITE'] ?? '') === 'same-origin';
}

function pws_valid_token(string $t): bool
{
    return (bool)preg_match('/^[A-Za-z0-9_-]{43}$/', $t);
}

/** Spend a sign-in token: true once, within PWS_LINK_TTL. */
function pws_use_token(string $t): bool
{
    if (isset(pws_conf()['invalid']) || !pws_valid_token($t)) {
        return false;
    }
    $f = PWS_DATA . '/tokens/' . hash('sha256', $t);
    $exp = @file_get_contents($f);
    if ($exp === false || !@unlink($f)) {           // unlink first wins: a token works once
        return false;
    }
    return (int)$exp > time();
}

/**
 * The ONLY sender. Mails a one-time link to PWS_ALLOWED_EMAIL, at most PWS_MAX_PER_HOUR an hour and
 * PWS_MAX_PER_DAY a day per box. Returns what happened, for the activity log only: the page shows
 * the same thing whatever it returns.
 */
function pws_send_link(): string
{
    $c = pws_conf();
    if (isset($c['invalid'])) {
        return 'off';
    }
    @mkdir(PWS_DATA . '/tokens', 0700, true);
    $lock = fopen(PWS_DATA . '/send.lock', 'c');
    if ($lock === false || !flock($lock, LOCK_EX)) {
        return 'lock-failed';
    }
    try {
        $now = time();
        $src = pws_source($_SERVER['REMOTE_ADDR'] ?? '');
        $sent = [];
        foreach (json_decode((string)@file_get_contents(PWS_DATA . '/sends.json'), true) ?: [] as $e) {
            if (is_int($e)) {
                $e = [$e, ''];                       // v.7 entries had no source
            }
            if (is_array($e) && is_int($e[0] ?? null) && is_string($e[1] ?? null) && $e[0] > $now - 86400) {
                $sent[] = [$e[0], $e[1]];
            }
        }
        if (pws_waiting($src)) {
            return pws_refuse_waiting($src);
        }
        $limited = pws_limit($sent, $src, $now);
        if ($limited !== null) {
            return $limited;
        }
        foreach (glob(PWS_DATA . '/tokens/*') ?: [] as $old) {     // tidy expired tokens
            if ((int)@file_get_contents($old) < $now) {
                @unlink($old);
            }
        }
        $token = rtrim(strtr(base64_encode(random_bytes(32)), '+/', '-_'), '=');
        file_put_contents(PWS_DATA . '/tokens/' . hash('sha256', $token), (string)($now + PWS_LINK_TTL));
        $host = $c['SERVERS_HOST'];
        $when = (new DateTime('@' . $now))->setTimezone(new DateTimeZone('Europe/London'))->format('H:i j M');
        $ip = preg_replace('/[^0-9a-fA-F:.]/', '', $_SERVER['REMOTE_ADDR'] ?? '');
        $subject = 'Sign-in link: ' . $host . '/servers';
        $body = "Someone (probably you) asked to sign in to https://{$host}/servers/ at {$when} UK, from {$ip}.\n\n"
              . "Sign in - the link works once, for 15 minutes:\n"
              . "https://{$host}/servers/?t={$token}\n\n"
              . "If this was not you, ignore this email: nothing happens unless the link is used.\n"
              . "Links are limited to " . PWS_SRC_PER_HOUR . " an hour per address (" . PWS_MAX_PER_HOUR . " in all).\n\n"
              . "-- peer-watch on {$host} (ROP-393)\n";
        $headers = "From: \"{$host} servers\" <{$c['SERVERS_FROM']}>\r\n"
                 . "Auto-Submitted: auto-generated\r\nMIME-Version: 1.0\r\n"
                 . "Content-Type: text/plain; charset=us-ascii\r\nContent-Transfer-Encoding: 7bit";
        if (preg_match('/[^\x0a\x20-\x7e]/', $subject . $body)) {      // 7bit promise above: ASCII only
            error_log('peer-watch /servers: sign-in mail not sent - it would not be plain ASCII');
            return 'mail-failed';
        }
        if ($c['SERVERS_MAIL'] === 'dryrun') {
            $ok = file_put_contents(PWS_DATA . '/dryrun-mail.txt',
                "To: " . PWS_ALLOWED_EMAIL . "\r\nSubject: {$subject}\r\n{$headers}\r\n\r\n{$body}") !== false;
        } else {
            $ok = mail(PWS_ALLOWED_EMAIL, $subject, $body, $headers, '-f' . $c['SERVERS_FROM']);
        }
        if (!$ok) {
            error_log('peer-watch /servers: could not hand the sign-in link to the mail system');
            return 'mail-failed';
        }
        $sent[] = [$now, $src];
        file_put_contents(PWS_DATA . '/sends.json', json_encode($sent));
        return $c['SERVERS_MAIL'] === 'dryrun' ? 'sent-dryrun' : 'sent';
    } finally {
        flock($lock, LOCK_UN);
        fclose($lock);
    }
}

/** The rate-limit source: an IPv4 address, or the /64 of an IPv6 address. */
function pws_source(string $ip): string
{
    $b = @inet_pton($ip);
    if ($b === false) {
        return 'unknown';
    }
    return strlen($b) === 16 ? bin2hex(substr($b, 0, 8)) . '::/64' : $ip;
}

/**
 * Rate-limit decision on the last day's sends ([[time, source], ...]): null = may send, else the
 * reason. Pure, so it can be tested without a web server.
 */
function pws_limit(array $sent, string $src, int $now): ?string
{
    $hour = $day = $srcHour = $srcDay = 0;
    foreach ($sent as [$ts, $from]) {
        if ($ts <= $now - 86400) {
            continue;
        }
        $day++;
        $hour += $ts > $now - 3600 ? 1 : 0;
        if ($from === $src) {
            $srcDay++;
            $srcHour += $ts > $now - 3600 ? 1 : 0;
        }
    }
    if ($srcHour >= PWS_SRC_PER_HOUR || $srcDay >= PWS_SRC_PER_DAY) {
        return 'limited-source';
    }
    if ($hour >= PWS_MAX_PER_HOUR || $day >= PWS_MAX_PER_DAY) {
        return 'limited-box';
    }
    return null;
}

function pws_read_json(string $name): array
{
    $d = json_decode((string)@file_get_contents(PWS_DATA . '/' . $name), true);
    return is_array($d) ? $d : [];
}

function pws_write_json(string $name, array $d): void
{
    file_put_contents(PWS_DATA . '/' . $name . '.tmp', json_encode($d));
    rename(PWS_DATA . '/' . $name . '.tmp', PWS_DATA . '/' . $name);
}

/** True while this source waits: a link went to it in the last PWS_COOLDOWN s and it has not signed in since. */
function pws_waiting(?string $src = null): bool
{
    $src ??= pws_source($_SERVER['REMOTE_ADDR'] ?? '');
    $since = time() - PWS_COOLDOWN;
    $signedIn = (int)(pws_read_json('signins.json')[$src] ?? 0);
    foreach (pws_read_json('sends.json') as $e) {
        if (is_array($e) && ($e[1] ?? null) === $src && is_int($e[0] ?? null) && $e[0] > $since && $e[0] > $signedIn) {
            return true;
        }
    }
    return false;
}

/** A sign-in ends the source's wait and clears its refused count. */
function pws_note_signin(): void
{
    $src = pws_source($_SERVER['REMOTE_ADDR'] ?? '');
    $s = array_filter(pws_read_json('signins.json'), fn($ts) => is_int($ts) && $ts > time() - 86400);
    $s[$src] = time();
    pws_write_json('signins.json', $s);
    $r = pws_read_json('refused.json');
    unset($r[$src]);
    pws_write_json('refused.json', $r);
}

/** A link request during the wait: count it; at PWS_BAN_AFTER in an hour, ask fail2ban for a ban. */
function pws_refuse_waiting(string $src): string
{
    $now = time();
    $r = pws_read_json('refused.json');
    $list = array_values(array_filter($r[$src] ?? [], fn($ts) => is_int($ts) && $ts > $now - 3600));
    $list[] = $now;
    $r[$src] = $list;
    foreach ($r as $k => $v) {                       // drop sources with nothing in the last hour
        if (!array_filter((array)$v, fn($ts) => is_int($ts) && $ts > $now - 3600)) {
            unset($r[$k]);
        }
    }
    pws_write_json('refused.json', $r);
    if (count($list) >= PWS_BAN_AFTER) {
        pws_log('ban-request: ' . count($list) . ' link requests in an hour during the wait');
    }
    return 'refused-waiting (' . count($list) . ' in the last hour)';
}

function pws_h(string $s): string
{
    return htmlspecialchars($s, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
}

function pws_asset(string $file): string
{
    return pws_h($file . '?v=' . (@filemtime('/var/www/peer-watch-servers/' . $file) ?: 0));
}
