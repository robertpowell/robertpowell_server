#!/bin/sh
# The ONE Apache reload after any certificate renewal (5 Dec 2026, short-lived certificates;
# same as ropo.uk). Replaces the per-certificate renew_hook lines and the apache installer,
# so each renewal reloads Apache exactly once.
systemctl reload apache2 && logger -t certbot-deploy "Reloaded apache2 after renewal of ${RENEWED_DOMAINS:-unknown}"
