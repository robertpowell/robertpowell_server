<?php
declare(strict_types=1);
/* CSS of the shared contact and privacy pages (4 Dec 2026).
   The three blocks used to sit inline in page-standalone.php, form-fragment.php and hc_qr_card().
   They now live in page-shell-css.php, form.css and qr.css, and reach the page one of two ways:
     - inline <style> (the default): byte-identical to before, so callers that don't opt in see no change;
     - one stylesheet served by the site itself, so its CSP can drop 'unsafe-inline' from style-src.
       A site opts in with 'stylesheet' => '/contact.css.php' in its theme; that file calls contact_css_serve().
   The stylesheet keeps the inline order (shell, form, QR card), so the cascade is unchanged.
   'css_extra' in a theme is appended to the stylesheet only (rules a site used to put in style="" attributes). */

function contact_css_external(): bool {
    return !empty($GLOBALS['theme']['stylesheet']);
}

/* 'shell_css' => false: the site has its own page (robertpowell.net), so its stylesheet carries only the form and
   QR card CSS, and form-fragment.php puts the <link> where the inline form CSS used to be (same cascade order). */
function contact_css_has_shell(): bool {
    return ($GLOBALS['theme']['shell_css'] ?? true) !== false;
}

function contact_css_shell(array $theme): string {
    ob_start(); include __DIR__ . '/page-shell-css.php'; return (string)ob_get_clean();
}

function contact_css_form(): string { return (string)file_get_contents(__DIR__ . '/form.css'); }

function contact_css_qr(): string { return (string)file_get_contents(__DIR__ . '/qr.css'); }

function contact_css_all(array $theme): string {
    return ((($theme['shell_css'] ?? true) !== false) ? contact_css_shell($theme) : '')
         . contact_css_form() . contact_css_qr() . ($theme['css_extra'] ?? '');
}

function contact_css_version(array $theme): string {
    return substr(hash('sha256', contact_css_all($theme)), 0, 12);   // changes whenever the CSS does: cache-bust
}

function contact_css_link(array $theme): string {
    return '<link rel="stylesheet" href="' . htmlspecialchars($theme['stylesheet'] . '?v=' . contact_css_version($theme), ENT_QUOTES) . '">';
}

/* Answer a request for the site's stylesheet (called from the site's contact.css.php). */
function contact_css_serve(array $theme): void {
    $m = $_SERVER['REQUEST_METHOD'] ?? 'GET';
    if ($m !== 'GET' && $m !== 'HEAD') { http_response_code(405); header('Allow: GET, HEAD'); exit; }
    $css = contact_css_all($theme);
    $v = substr(hash('sha256', $css), 0, 12);
    header('Content-Type: text/css; charset=utf-8');
    // The current version is immutable; anything else (an old ?v from a cached page) must revalidate.
    $current = (($_GET['v'] ?? '') === $v);
    header('Cache-Control: ' . ($current ? 'public, max-age=31536000, immutable' : 'no-cache'));
    // Our own Expires also stops a site's mod_expires (ExpiresByType text/css) adding a second, conflicting
    // Cache-Control: mod_expires leaves a response that already carries Expires alone.
    header('Expires: ' . gmdate('D, d M Y H:i:s', $current ? time() + 31536000 : 0) . ' GMT');
    if ($m === 'GET') { echo $css; }
    exit;
}
