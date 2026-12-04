<?php
/* Standalone page shell used by the static sites and the blog front for contact/privacy pages.
   $theme keys: title, site_html (heading), tagline, logo_html, font, vars_light (css var block),
   vars_dark (css var block or ''), header_class, footer_links [[href,label],...], color_scheme */
$e = fn($s) => htmlspecialchars((string)$s, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
require_once __DIR__ . '/page-css.php';   // CSS inline (default) or as the site's stylesheet
?>
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title><?= $e($theme['title']) ?></title>
<?= $theme['head_extra'] ?? '' ?>
<?php if (contact_css_external()) { echo contact_css_link($theme), "\n"; } else { echo '<style>', contact_css_shell($theme), "</style>\n"; } ?>
</head>
<body>
<main>
  <header class="ph <?= $e($theme['header_class'] ?? '') ?>">
    <?php if (!empty($theme['logo_html'])): ?><a class="home" href="/" aria-label="Home page"><?= $theme['logo_html'] ?></a><?php endif; ?>
    <h1><?= $theme['site_html'] ?></h1>
    <?php if (!empty($theme['tagline'])): ?><p><?= $theme['tagline'] ?></p><?php endif; ?>
  </header>
  <?= $content_html ?>
  <footer class="pf"><?php
    $links = [];
    foreach ($theme['footer_links'] as [$href, $label]) { $links[] = '<a href="' . $e($href) . '">' . $e($label) . '</a>'; }
    echo implode(' &middot; ', $links);
  ?></footer>
</main>
<?php if (!empty($script_src)): ?><script src="<?= $e($script_src) ?>" defer></script><?php endif; ?>
</body>
</html>
