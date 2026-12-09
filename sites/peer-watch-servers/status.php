<?php
/* peer-watch /servers/status.php (ROP-393 v.7): web.json, only for home addresses or a signed-in browser. */
declare(strict_types=1);
require '/usr/local/share/peer-watch-servers/auth.php';
header('Content-Type: application/json; charset=utf-8');
if (pws_who() === null) {
    http_response_code(401);
    echo '{"error":"signed out"}';
    exit;
}
$d = @file_get_contents(PWS_WEB_JSON);
if ($d === false) {
    http_response_code(503);
    echo '{"error":"peer-watch has not written its status yet (/var/lib/peer-watch/web.json)"}';
    exit;
}
echo $d;
