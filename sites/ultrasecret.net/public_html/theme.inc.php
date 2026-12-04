<?php
$theme = [
  'site_html' => 'ultrasecret<span class="tld">.net</span>',
  'logo_html' => '<img src="/logo-mark.svg" alt="" width="40" height="40" class="us-logo">',
  'font' => 'system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif',
  'vars_light' => '--bg:#fff; --fg:#111; --muted:#666; --line:#ddd; --card:#fafafa; --field:#fff; --accent:#0f172a; --track:#e5e5e5; --knob:#0f172a; --knobfg:#fff;',
  'vars_dark'  => '--bg:#111; --fg:#eee; --muted:#999; --line:#333; --card:#1a1a1a; --field:#111; --accent:#eee; --ok:#4ade80; --bad:#f87171; --track:#2a2a2a; --knob:#eee; --knobfg:#111;',
  'head_extra' => '<link rel="icon" href="/favicon.svg?v=1793808632" type="image/svg+xml">',   // contact + privacy pages had no icon link (4 Dec 2026)
  'stylesheet' => '/contact.css.php',   // contact/privacy CSS as a stylesheet, not inline: CSP without 'unsafe-inline' (4 Dec 2026)
  'css_extra' => "\n.us-logo { border-radius:9px; vertical-align:middle; margin-right:.5rem; }\n",   // was a style="" on the logo
  'footer_links' => [['/', 'Home'], ['/privacy.php', 'Privacy']],
];
