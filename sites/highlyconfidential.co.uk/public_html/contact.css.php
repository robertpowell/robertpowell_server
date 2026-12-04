<?php
declare(strict_types=1);
/* Stylesheet for contact.php and privacy.php (4 Dec 2026): served from the site so the CSP needs no
   'unsafe-inline'. The CSS itself lives in /var/www/shared/contact (see page-css.php). */
require '/var/www/shared/contact/page-css.php';
require '/var/www/highlyconfidential.co.uk/lib/theme.php';
contact_css_serve($theme);
