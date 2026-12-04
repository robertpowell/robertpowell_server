<?php
declare(strict_types=1);
/* Stylesheet for contact.php's form and QR card (4 Dec 2026); the CSS lives in /var/www/shared/contact (page-css.php).
   Keep $theme in step with contact.php. */
require '/var/www/shared/contact/page-css.php';
$theme = ['stylesheet' => '/contact.css.php', 'shell_css' => false];
contact_css_serve($theme);
