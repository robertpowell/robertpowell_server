<?php
/**
 * /polar/ — unlisted video page (2026-11-03).
 *
 * Not linked from anywhere on robertpowell.net, absent from the sitemap, and sent with noindex
 * (header below and in polar/.htaccess), so it is reached only by someone given the address.
 * Shows the one video file found in media/ (mp4, m4v, webm or mov; a poster.jpg|png and a
 * title.txt are used if present). polar.js reports playback progress to beacon.php; the daily
 * email comes from /usr/local/bin/polar-video-report.py.
 */
declare(strict_types=1);

header("Content-Security-Policy: default-src 'none'; script-src 'self'; style-src 'self'; "
     . "media-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'");
header('X-Robots-Tag: noindex, nofollow, noarchive');
header('Referrer-Policy: no-referrer');
header('Cache-Control: no-store');

$types = ['mp4' => 'video/mp4', 'm4v' => 'video/mp4', 'webm' => 'video/webm', 'mov' => 'video/quicktime'];
$dir = __DIR__ . '/media';
$file = $mime = null;
$names = glob($dir . '/*') ?: [];
sort($names);
foreach ($names as $f) {
    $ext = strtolower(pathinfo($f, PATHINFO_EXTENSION));
    if (is_file($f) && isset($types[$ext])) { $file = basename($f); $mime = $types[$ext]; break; }
}
$poster = null;
foreach (['poster.jpg', 'poster.png'] as $p) { if (is_file("$dir/$p")) { $poster = $p; break; } }
$title = is_file("$dir/title.txt") ? trim((string)file_get_contents("$dir/title.txt")) : '';
$h = fn(?string $s): string => htmlspecialchars((string)$s, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
?>
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow, noarchive">
<meta name="copyright" content="Copyright Robert Powell 2026">
<meta name="author" content="Robert Powell">
<title><?= $h($title !== '' ? $title : 'Video') ?></title>
<link rel="icon" href="/favicon.ico">
<link rel="stylesheet" href="polar.css?v=1796379388">
</head>
<body>
<main>
<?php if ($file === null): ?>
  <h1>Nothing to see here yet</h1>
  <p class="note">The video has not been uploaded.</p>
<?php else: ?>
<?php if ($title !== ''): ?>  <h1><?= $h($title) ?></h1>
<?php endif; ?>
  <video id="v" controls playsinline preload="metadata" controlslist="nodownload" data-file="<?= $h($file) ?>"<?= $poster ? ' poster="media/' . $h($poster) . '"' : '' ?>>
    <source src="media/<?= $h(rawurlencode($file)) ?>" type="<?= $h($mime) ?>">
    Your browser cannot play this video.
  </video>
  <div class="bar"><span class="copy">&copy; Robert Powell 2026</span><a class="dl" id="dl" href="download.php" rel="nofollow">Download video</a></div>
  <script src="polar.js"></script>
<?php endif; ?>
</main>
</body>
</html>
