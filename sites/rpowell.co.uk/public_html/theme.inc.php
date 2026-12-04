<?php
$theme = [
  'site_html' => '<span class="pill">Robert Powell</span>',
  'logo_html' => '',
  'header_class' => 'band',
  'font' => '"Montserrat",-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif',
  'color_scheme' => 'light',
  'vars_light' => '--bg:#fff; --fg:#333; --muted:#666; --line:#ddd; --card:#fff; --field:#fff; --accent:#c43a00; --track:#eee; --knob:#c43a00; --knobfg:#fff; --band:#343a40;',
  'vars_dark'  => '',
  'measure' => '40rem',
  'stylesheet' => '/contact.css.php',   // contact/privacy CSS as a stylesheet, not inline: CSP without 'unsafe-inline' (4 Dec 2026)
  'footer_links' => [['/', 'Home'], ['/privacy.php', 'Privacy']],
];
