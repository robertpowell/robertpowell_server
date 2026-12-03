<?php
// Confirm page for the 17:00 "uncommitted work" Pushover (commit-alert, 3 Dec 2026).
// Reached only through the one-time link in that notification. Anything else gets the
// site's ordinary 404. This page runs NOTHING: pressing the button writes a small request
// file, and the root-side /usr/local/sbin/commit-alert (started by commit-alert.path)
// checks the token AND the PIN and runs commit-live.sh. The PIN is never checked here: the
// web server cannot read its hash. Three wrong PINs and the link stops working. No cookies, no scripts, not tracked.
const CA_STATE = '/var/lib/commit-alert';

// Styles live in commit.css, never in the page: ropo.uk's vhost sends "style-src 'self'" and
// inline styles are dropped there (the page rendered bare, 3 Dec 2026).
header("Content-Security-Policy: default-src 'none'; style-src 'self'; img-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'");
// Optional per-box look: theme.php beside this file returns ['css' => [extra sheets], 'logo' => '/img/x.jpg'].
$theme = is_file(__DIR__ . '/theme.php') ? (array)(include __DIR__ . '/theme.php') : [];
header('X-Frame-Options: DENY');
header('Referrer-Policy: no-referrer');
header('Cache-Control: no-store');
header('X-Robots-Tag: noindex, nofollow');

function not_found(): never {
    http_response_code(404);
    header("Content-Security-Policy: default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; object-src 'none'; base-uri 'self'; form-action 'none'; frame-ancestors 'none'");
    @readfile(($_SERVER['DOCUMENT_ROOT'] ?? '') . '/404.html');
    exit;
}
function load(string $name): ?array {
    $raw = @file_get_contents(CA_STATE . '/' . $name);
    $j = $raw === false ? null : json_decode($raw, true);
    return is_array($j) ? $j : null;
}
function h(?string $s): string { return htmlspecialchars((string)$s, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8'); }

$token = (string)($_POST['t'] ?? $_GET['t'] ?? '');
if (!preg_match('/^[0-9a-f]{64}$/', $token)) { not_found(); }
$hash = hash('sha256', $token);

$pending = load('pending.json');
$result  = load('result.json');
$live    = $pending && hash_equals((string)$pending['token_sha256'], $hash) && time() < (int)$pending['expires'];
$mine    = $result && hash_equals((string)$result['token_sha256'], $hash) && time() - (int)$result['when'] < 86400;
$running = $mine && !empty($result['running']);   // root has taken the request and is committing
$done    = $mine && !$running;
if (!$live && !$mine) { not_found(); }
// The alias exists on every vhost of a box; only the host named in the alert may use it.
$want = (string)(($live ? $pending['host'] : $result['host']) ?? '');
$pending = $live ? $pending : ['host' => $want];
if ($want !== '' && !hash_equals($want, strtolower((string)($_SERVER['HTTP_HOST'] ?? '')))) { not_found(); }

if ($_SERVER['REQUEST_METHOD'] === 'POST' && $live) {
    $msg = trim(preg_replace('/[\x00-\x1f\x7f]+/', ' ', (string)($_POST['message'] ?? '')));
    $msg = mb_substr($msg, 0, 200);
    $pin = (string)($_POST['pin'] ?? '');
    if (!preg_match('/^\d{4,12}$/', $pin)) { $pin = ''; }
    $fails = (int)($pending['fails'] ?? 0);
    $name = bin2hex(random_bytes(8)) . '.json';
    $tmp = CA_STATE . '/tmp/' . $name;   // written here first, then renamed, so root never reads half a file
    if (@file_put_contents($tmp, json_encode(['token' => $token, 'pin' => $pin, 'message' => $msg])) === false
        || !@rename($tmp, CA_STATE . '/requests/' . $name)) {
        http_response_code(500);
        exit('Could not queue the commit. Nothing was changed.');
    }
    header('Location: /commit/?t=' . $token . '&w=1&f=' . $fails, true, 303);
    exit;
}

$fails = (int)($pending['fails'] ?? 0);
$seen = (int)($_GET['f'] ?? 0);
$wrong = !$done && isset($_GET['w']) && $fails > $seen;      // root has rejected the PIN just sent
$waiting = $running || (!$done && isset($_GET['w']) && !$wrong);
$tries = min(40, max(0, (int)($_GET['n'] ?? 0)));
?><!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<?php if ($waiting && $tries < 40): ?><meta http-equiv="refresh" content="3;url=/commit/?t=<?= h($token) ?>&amp;w=1&amp;f=<?= $seen ?>&amp;n=<?= $tries + 1 ?>"><?php endif; ?>
<title>Commit</title>
<?php foreach ((array)($theme['css'] ?? []) as $sheet): ?><link rel="stylesheet" href="<?= h($sheet) ?>">
<?php endforeach; ?><link rel="stylesheet" href="/commit/commit.css?v=<?= (int)@filemtime(__DIR__ . '/commit.css') ?>"></head><body><div class="container">
<div class="header"><?php if (!empty($theme['logo'])): ?><img src="<?= h($theme['logo']) ?>" alt=""><?php endif; ?>
<h1>Commit</h1><p><?= h($want) ?> server</p></div>
<main>
<?php if ($done): ?>
  <?php if ($result['ok']): ?>
    <div class="box ok"><strong>Committed and pushed<?= $result['head'] !== '' ? ': ' . h($result['head']) : '' ?></strong><br>The box and GitHub now match.</div>
  <?php else: ?>
    <div class="box bad"><strong>The commit did not complete.</strong><?php if (!empty($result['left'])): ?><br>Still out of sync: <?= h($result['left']) ?><?php endif; ?></div>
  <?php endif; ?>
  <div class="section-title">Message</div><p><?= h($result['message']) ?></p>
  <div class="section-title">Output</div><pre><?= h($result['output']) ?></pre>
<?php elseif ($waiting): ?>
  <div class="box wait"><strong>Committing...</strong><br><?= $tries < 40 ? 'This page refreshes by itself.' : 'This is taking longer than expected. A Pushover will follow with the outcome.' ?></div>
<?php else: ?>
  <?php if ($wrong): ?><div class="box bad"><strong>Wrong PIN.</strong> <?= max(0, 3 - $fails) ?> attempt<?= 3 - $fails === 1 ? '' : 's' ?> left before this link stops working. Nothing was committed.</div><?php endif; ?>
  <p class="sub"><?= h($pending['summary']) ?>. Checked <?= h(date('H:i', (int)$pending['created'])) ?> UTC.</p>
  <?php if (!empty($pending['behind'])): ?><div class="box wait">GitHub is <?= (int)$pending['behind'] ?> commit(s) ahead of this box. They are pulled in first; if that cannot be done cleanly nothing is committed.</div><?php endif; ?>
  <?php if (!empty($pending['live'])): ?><div class="section-title">Live files that differ from the checkout</div><ul><?php foreach ($pending['live'] as $f): ?><li><?= h($f) ?></li><?php endforeach; ?></ul><?php endif; ?>
  <?php if (!empty($pending['dirty'])): ?><div class="section-title">Changed files (M changed, ?? new, D deleted)</div><ul><?php foreach ($pending['dirty'] as $f): ?><li><?= h($f) ?></li><?php endforeach; ?></ul><?php endif; ?>
  <?php if (!empty($pending['ahead'])): ?><div class="section-title">Not pushed</div><p><?= (int)$pending['ahead'] ?> commit(s) waiting to go to GitHub.</p><?php endif; ?>
  <form method="post" action="/commit/">
    <input type="hidden" name="t" value="<?= h($token) ?>">
    <div class="section-title">Commit message</div>
    <textarea name="message" maxlength="200" required><?= h($pending['message']) ?></textarea>
    <div class="section-title">PIN</div>
    <input type="password" name="pin" inputmode="numeric" pattern="\d{4,12}" maxlength="12" autocomplete="off" required>
    <button type="submit">Commit and push</button>
  </form>
  <p><small>Commits whatever has changed at the moment you press the button. This link works once and expires 24 hours after the alert.</small></p>
<?php endif; ?>
</main></div></body></html>
