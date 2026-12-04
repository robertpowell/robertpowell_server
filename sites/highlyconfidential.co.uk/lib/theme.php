<?php
$theme = [
  'site_html' => 'highlyconfidential<span class="tld">.co.uk</span>',
  'logo_html' => '<picture><source srcset="/logo-mark-light.svg" media="(prefers-color-scheme: dark)"><img class="mark" src="/logo-mark.svg" alt="" width="64" height="64"></picture>',
  'font' => 'system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif',
  'vars_light' => '--bg:#f8fafc; --fg:#0f172a; --muted:#64748b; --line:#cbd5e1; --card:#fff; --field:#fff; --accent:#0f172a; --track:#e2e8f0; --knob:#0f172a; --knobfg:#e2e8f0;',
  'vars_dark'  => '--bg:#0b1120; --fg:#e2e8f0; --muted:#94a3b8; --line:#1e293b; --card:#0f172a; --field:#0b1120; --accent:#e2e8f0; --ok:#4ade80; --bad:#f87171; --track:#1e293b; --knob:#e2e8f0; --knobfg:#0f172a;',
  'stylesheet' => '/contact.css.php',   // contact/privacy CSS as a stylesheet, not inline: CSP without 'unsafe-inline' (4 Dec 2026)
  'footer_links' => [['/', 'Front page'], ['/privacy.php', 'Privacy']],
];
