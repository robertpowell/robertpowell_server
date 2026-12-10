<?php
/* peer-watch /servers (ROP-393 v.7): the status page, or the sign-in slider. Logic in auth.php. */
declare(strict_types=1);
require '/usr/local/share/peer-watch-servers/auth.php';

function head(string $title, string $script): void
{
    echo "<!DOCTYPE html>\n<html lang=\"en-GB\">\n<head>\n<meta charset=\"utf-8\">\n"
       . "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
       . "<meta name=\"robots\" content=\"noindex, nofollow, noarchive\">\n"
       . '<title>' . pws_h($title) . "</title>\n"
       . '<link rel="stylesheet" href="' . pws_asset('servers.css') . "\">\n"
       . '<script src="' . pws_asset($script) . "\" defer></script>\n</head>\n";
}

/** A sign-in slider: action 'request' (mail a link) or 'signin' (spend the link's token). */
function render_slider(string $action, string $label, ?string $note = null, string $token = ''): void
{
    head('Servers', 'signin.js');
    echo "<body class=\"signin\">\n<main class=\"signin-box\">\n<h1>Servers</h1>\n";
    if ($note !== null) {
        echo '<p class="signin-note">' . pws_h($note) . "</p>\n";
    }
    echo '<form method="post" action="/servers/" class="slide-form">' . "\n"
       . '<input type="hidden" name="action" value="' . pws_h($action) . "\">\n"
       . ($token !== '' ? '<input type="hidden" name="t" value="' . pws_h($token) . "\">\n" : '')
       . '<div class="slide-wrap"><span class="slide-label" aria-hidden="true">' . pws_h($label) . " &rarr;</span>\n"
       . '<input type="range" class="slide" min="0" max="100" value="0" aria-label="' . pws_h($label)
       . '" aria-describedby="slide-help"></div>' . "\n"
       . '<p id="slide-help" class="slide-help">Drag to the end, or press Enter.</p>' . "\n"
       . '<noscript><button type="submit" class="plain-btn">' . pws_h(str_replace('Slide', 'Go', $label)) . "</button></noscript>\n"
       . "</form>\n</main>\n</body>\n</html>\n";
}

/** After a link request: the same notice whatever happened (RoPo: no address, no 'sent'). */
function render_close(): void
{
    head('Servers', 'signin.js');
    echo "<body class=\"signin\">\n<main class=\"signin-box\">\n<h1>Servers</h1>\n"
       . "<p class=\"signin-note\">You can close this page.</p>\n"
       . "<button type=\"button\" class=\"plain-btn\" data-close>Close page</button>\n"
       . "</main>\n</body>\n</html>\n";
}

function render_notice(string $text): void
{
    head('Servers', 'signin.js');
    echo "<body class=\"signin\">\n<main class=\"signin-box\">\n<h1>Servers</h1>\n<p class=\"signin-note\">"
       . pws_h($text) . "</p>\n<p><a href=\"/servers/\">Back</a></p>\n</main>\n</body>\n</html>\n";
}

function render_status(bool $canSignOut): void
{
    head('Servers', 'servers.js');
    $signout = $canSignOut
        ? '<form method="post" action="/servers/" class="signout"><input type="hidden" name="action" value="signout">'
          . '<button type="submit" class="plain-btn small">Sign out</button></form>'
        : '';
    echo <<<HTML
<body>
<header>
  <div class="head-row"><h1 id="title">Servers</h1>{$signout}</div>
  <p class="sub"><span id="checked">Loading…</span></p>
  <nav aria-label="The three status pages">
    <span class="nav-label">Status pages:</span>
    <a href="https://ropo.uk/dashboard/peer-watch" data-host="ropo.uk">ropo.uk</a>
    <a href="https://robertpowell.net/servers/" data-host="robertpowell.net">robertpowell.net</a>
    <a href="https://fleetfootclinic.co.uk/servers/" data-host="fleetfootclinic.co.uk">fleetfootclinic.co.uk</a>
  </nav>
</header>
<main>
  <div id="banner" class="banner" hidden></div>
  <p class="about">The three droplets check each other every 2 minutes. This page shows how <strong id="me">this box</strong> sees the other two, and on its own tile how the other two see it. If one stops answering for 10 minutes, a priority Pushover is sent. If this page will not load, try one of the other two.</p>
  <div id="tiles" class="tiles"></div>
  <section class="quiet">
    <h2>Quiet now</h2>
    <ul id="quiet"><li>Loading…</li></ul>
    <p class="hint">To quiet a box for planned work, use the form on the ropo.uk page, or <code>peer-watch quiet-all &lt;box&gt; &lt;minutes&gt; --by &lt;you&gt;</code> as root on any of the three boxes.</p>
  </section>
</main>
</body>
</html>

HTML;
}

if (($_SERVER['REQUEST_METHOD'] ?? 'GET') === 'POST') {
    if (!pws_same_origin()) {
        pws_log('refused: POST not from this page');
        http_response_code(400);
        render_notice('Please reload this page and try again.');
        exit;
    }
    $action = is_string($_POST['action'] ?? null) ? $_POST['action'] : '';
    if ($action === 'request') {
        pws_log('link requested: ' . pws_send_link());
        render_close();
    } elseif ($action === 'signin') {
        if (pws_use_token(is_string($_POST['t'] ?? null) ? $_POST['t'] : '')) {
            pws_set_session();
            pws_note_signin();
            pws_log('signed in');
            header('Location: /servers/', true, 303);
        } else {
            pws_log('sign-in link expired or already used');
            if (pws_waiting()) {
                render_close();
            } else {
                render_slider('request', 'Slide for a new link', 'That link has expired or was already used.');
            }
        }
    } elseif ($action === 'signout') {
        pws_clear_session();
        pws_log('signed out');
        header('Location: /servers/', true, 303);
    } else {
        http_response_code(400);
        render_notice('Please reload this page and try again.');
    }
    exit;
}

$who = pws_who();
if ($who !== null) {
    render_status($who === 'session');
    exit;
}
$t = is_string($_GET['t'] ?? null) ? $_GET['t'] : '';
if (pws_valid_token($t)) {
    render_slider('signin', 'Slide to sign in', null, $t);
} elseif (pws_waiting()) {
    render_close();                 // a link went to this source in the last 10 minutes: no slider
} else {
    render_slider('request', 'Slide to sign in');
}
