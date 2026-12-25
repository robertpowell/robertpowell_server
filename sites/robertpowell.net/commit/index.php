<?php
// Confirm page for the 17:00 "uncommitted work" Pushover (commit-alert, 3 Dec 2026).
// Reached only through the one-time link in that notification. Anything else gets the
// site's ordinary 404. This page runs NOTHING: pressing the button writes a small request
// file, and the root-side /usr/local/sbin/commit-alert (started by commit-alert.path)
// checks the token AND the PIN and runs commit-live.sh. The PIN is never checked here: the
// web server cannot read its hash. Three wrong PINs and the link stops working.
// The PIN field carries data-1p-ignore (and the LastPass / Bitwarden / Dashlane equivalents) so password
// managers do not offer to save or update it as the site's password (14 Dec 2026, RoPo).
// It is a plain text field named "code" under a "Code" label, digits visible: 1Password offered "update
// password" for type="password" even with data-1p-ignore, and again for a text field masked with dots
// by CSS (14 Dec 2026). Anything that looks like a password makes it ask. The request file still says "pin". No cookies, no scripts, not tracked.
const CA_STATE = '/var/lib/commit-alert';

// Styles live in commit.css, never in the page: ropo.uk's vhost sends "style-src 'self'" and
// inline styles are dropped there (the page rendered bare, 3 Dec 2026).
// Optional per-box look: theme.php beside this file returns ['css' => [extra sheets], 'logo' => '/img/x.jpg',
// 'fonts' => true if those sheets load the site's own fonts]. Without 'fonts' the policy allows none.
$theme = is_file(__DIR__ . '/theme.php') ? (array)(include __DIR__ . '/theme.php') : [];
header("Content-Security-Policy: default-src 'none'; style-src 'self'; img-src 'self'; " . (!empty($theme['fonts']) ? "font-src 'self'; " : '') . "form-action 'self'; base-uri 'none'; frame-ancestors 'none'");
header('X-Frame-Options: DENY');
header('Referrer-Policy: no-referrer');
header('Cache-Control: no-store');
header('X-Robots-Tag: noindex, nofollow');

function not_found(): never {
    http_response_code(404);
    // The site's own 404 page, under a policy with no 'unsafe-inline' (14 Dec 2026, ROP-400): a 404
    // page that needs inline styles is fixed in that page, never by loosening this.
    header("Content-Security-Policy: default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self' data:; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'");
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
    $pin = (string)($_POST['code'] ?? $_POST['pin'] ?? '');   // 'pin' = pages from before 14 Dec 2026
    // ROP-400: the Deploy button (only where commit-alert offers one). Anything else is a commit.
    $action = (string)($_POST['action'] ?? '') === 'deploy' ? 'deploy' : 'commit';
    if (!preg_match('/^\d{4,12}$/', $pin)) { $pin = ''; }
    $fails = (int)($pending['fails'] ?? 0);
    $name = bin2hex(random_bytes(8)) . '.json';
    $tmp = CA_STATE . '/tmp/' . $name;   // written here first, then renamed, so root never reads half a file
    if (@file_put_contents($tmp, json_encode(['token' => $token, 'pin' => $pin, 'message' => $msg, 'action' => $action])) === false
        || !@rename($tmp, CA_STATE . '/requests/' . $name)) {
        http_response_code(500);
        exit('Could not queue the request. Nothing was changed.');
    }
    header('Location: /commit/?t=' . $token . '&w=1&f=' . $fails . ($action === 'deploy' ? '&a=d' : ''), true, 303);
    exit;
}

$fails = (int)($pending['fails'] ?? 0);
$seen = (int)($_GET['f'] ?? 0);
$wrong = !$done && isset($_GET['w']) && $fails > $seen;      // root has rejected the PIN just sent
$waiting = $running || (!$done && isset($_GET['w']) && !$wrong);
$tries = min(40, max(0, (int)($_GET['n'] ?? 0)));
// ROP-400: deploy waiting (pending) or done (result). Absent on boxes without a "deploy" setting.
$deploys = $live ? array_values(array_filter((array)($pending['deploy'] ?? []), 'is_array')) : [];
$deploying = ($running && ($result['action'] ?? '') === 'deploy') || (($_GET['a'] ?? '') === 'd');
$a = $deploying ? '&amp;a=d' : '';
$commitWork = !empty($pending['dirty']) || !empty($pending['ahead']) || !empty($pending['live']);
$allGreen = $deploys && !in_array(false, array_map(fn($d) => !empty($d['green']), $deploys), true);
?><!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<?php if ($waiting && $tries < 40): ?><meta http-equiv="refresh" content="3;url=/commit/?t=<?= h($token) ?>&amp;w=1&amp;f=<?= $seen ?>&amp;n=<?= $tries + 1 ?><?= $a ?>"><?php endif; ?>
<title><?= $deploys && !$commitWork ? 'Deploy' : 'Commit' ?></title>
<?php foreach ((array)($theme['css'] ?? []) as $sheet): ?><link rel="stylesheet" href="<?= h($sheet) ?>">
<?php endforeach; ?><link rel="stylesheet" href="/commit/commit.css?v=<?= (int)@filemtime(__DIR__ . '/commit.css') ?>"></head><body><div class="container">
<div class="header"><?php if (!empty($theme['logo'])): ?><img src="<?= h($theme['logo']) ?>" alt=""><?php endif; ?>
<h1><?= $deploys && !$commitWork ? 'Deploy' : 'Commit' ?></h1><p><?= h($want) ?> server</p></div>
<main>
<?php if ($done && ($result['action'] ?? '') === 'deploy'): ?>
  <?php if ($result['ok']): ?>
    <div class="box <?= empty($result['warning']) ? 'ok' : 'wait' ?>"><strong>Deployed: <?= h($result['head']) ?></strong><br><?= empty($result['warning']) ? 'The box and GitHub now match.' : 'The box and GitHub match, but the deploy reported a warning: see the output.' ?></div>
  <?php else: ?>
    <div class="box bad"><strong>Nothing was deployed, or the deploy did not complete.</strong><?php if (!empty($result['left'])): ?><br>Still out of sync: <?= h($result['left']) ?><?php endif; ?></div>
  <?php endif; ?>
  <div class="section-title">Deploy</div><p><?= h($result['message']) ?></p>
  <div class="section-title">Output</div><pre><?= h($result['output']) ?></pre>
<?php elseif ($done): ?>
  <?php if ($result['ok']): ?>
    <div class="box ok"><strong>Committed and pushed<?= $result['head'] !== '' ? ': ' . h($result['head']) : '' ?></strong><br>The box and GitHub now match.</div>
  <?php else: ?>
    <div class="box bad"><strong>The commit did not complete.</strong><?php if (!empty($result['left'])): ?><br>Still out of sync: <?= h($result['left']) ?><?php endif; ?></div>
  <?php endif; ?>
  <div class="section-title">Message</div><p><?= h($result['message']) ?></p>
  <div class="section-title">Output</div><pre><?= h($result['output']) ?></pre>
<?php elseif ($waiting): ?>
  <div class="box wait"><strong><?= $deploying ? 'Deploying...' : 'Committing...' ?></strong><br><?= $tries < 40 ? 'This page refreshes by itself.' : 'This is taking longer than expected. A Pushover will follow with the outcome.' ?></div>
<?php else: ?>
  <?php if ($wrong): ?><div class="box bad"><strong>Wrong PIN.</strong> <?= max(0, 3 - $fails) ?> attempt<?= 3 - $fails === 1 ? '' : 's' ?> left before this link stops working. Nothing was <?= $deploying ? 'deployed' : 'committed' ?>.</div><?php endif; ?>
  <p class="sub"><?= h($pending['summary']) ?>. Checked <?= h(date('H:i', (int)$pending['created'])) ?> UTC.</p>
  <?php if (!empty($pending['behind'])): ?><div class="box wait">GitHub has <?= (int)$pending['behind'] ?> commit(s) this box does not. This page never pulls them in, so a push from here fails until they are pulled by hand.</div><?php endif; ?>
  <?php if (!empty($pending['live'])): ?><div class="section-title">Live files that differ from the checkout</div><ul><?php foreach ($pending['live'] as $f): ?><li><?= h($f) ?></li><?php endforeach; ?></ul><?php endif; ?>
  <?php if (!empty($pending['dirty'])): ?><div class="section-title">Changed files (M changed, ?? new, D deleted)</div><ul><?php foreach ($pending['dirty'] as $f): ?><li><?= h($f) ?></li><?php endforeach; ?></ul><?php endif; ?>
  <?php if (!empty($pending['ahead'])): ?><div class="section-title">Not pushed</div><p><?= (int)$pending['ahead'] ?> commit(s) waiting to go to GitHub.</p><?php endif; ?>
<?php foreach ($deploys as $d): ?>
  <div class="section-title">Waiting to deploy: <?= h((string)($d['name'] ?? '')) ?></div>
  <ul><?php foreach ((array)($d['commits'] ?? []) as $c): ?><li><?= h((string)$c) ?></li><?php endforeach; ?></ul>
  <div class="box <?= !empty($d['green']) ? 'ok' : 'bad' ?> gap"><?= !empty($d['green']) ? '<strong>Green.</strong> ' : '<strong>Not green: no Deploy button.</strong> ' ?><?= h((string)($d['check'] ?? '')) ?><?php if (empty($d['green'])): ?><br>Once dev's test run for this exact commit is green, the next 17:00 alert offers the button (or run <code>commit-alert check --now</code>).<?php endif; ?></div>
<?php endforeach; ?>
<?php if ($allGreen): ?>
  <form method="post" action="/commit/">
    <input type="hidden" name="t" value="<?= h($token) ?>">
    <input type="hidden" name="action" value="deploy">
    <div class="section-title">Code</div>
    <input type="text" name="code" inputmode="numeric" pattern="\d{4,12}" maxlength="12" autocomplete="off" autocapitalize="off" spellcheck="false" data-1p-ignore data-lpignore="true" data-bwignore data-form-type="other" required>
    <button type="submit">Deploy to <?= h(implode(', ', array_map(fn($d) => (string)($d['name'] ?? ''), $deploys))) ?></button>
  </form>
  <p><small>Deploys exactly <?= h(implode(', ', array_map(fn($d) => substr((string)($d['target'] ?? ''), 0, 7), $deploys))) ?>. If GitHub moves on before you press, nothing is deployed and a new link is sent. The deploy runs its own checks again first.<?= $commitWork ? ' This link works once: after one button, a new link comes for whatever is left.' : '' ?></small></p>
<?php endif; ?>
<?php if ($commitWork || !$deploys): ?>
  <form method="post" action="/commit/">
    <input type="hidden" name="t" value="<?= h($token) ?>">
    <div class="section-title">Commit message</div>
    <textarea name="message" maxlength="200" required><?= h($pending['message']) ?></textarea>
    <div class="section-title">Code</div>
    <input type="text" name="code" inputmode="numeric" pattern="\d{4,12}" maxlength="12" autocomplete="off" autocapitalize="off" spellcheck="false" data-1p-ignore data-lpignore="true" data-bwignore data-form-type="other" required>
    <button type="submit">Commit and push</button>
  </form>
  <p><small>Commits whatever has changed at the moment you press the button. This link works once and expires 24 hours after the alert.</small></p>
<?php endif; ?>
<?php endif; ?>
</main></div></body></html>
