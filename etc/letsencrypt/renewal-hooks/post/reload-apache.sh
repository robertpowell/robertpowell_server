#!/bin/sh
# Reload Apache ONCE after a certbot run that renewed anything (ROP-395, 9 Dec 2026).
#
# certbot runs post hooks once per `renew` run, after every deploy hook. The deploy hook
# ../deploy/reload-apache.sh leaves /run/certbot-apache-reload-needed (one line per renewed
# certificate); no flag = nothing was renewed = no reload.
# If the reload fails, the flag is KEPT so the next certbot run tries again, and the old
# certificate stays served: cert-renewal-check on ropo.uk (live handshake, every 6 h) then turns RED.
FLAG=${CERTBOT_RELOAD_FLAG:-/run/certbot-apache-reload-needed}   # override: tests only
[ -s "$FLAG" ] || exit 0
N=$(wc -l < "$FLAG")
NAMES=$(sed 's#.*/##' "$FLAG" | tr '\n' ' ')
if systemctl reload apache2; then
    rm -f "$FLAG"
    logger -t certbot-deploy -p mail.info "reload-apache: Apache reloaded once for $N renewed certificate(s): $NAMES"
    exit 0
fi
# Fail better: one more try before calling it a failure.
sleep 5
if systemctl reload apache2; then
    rm -f "$FLAG"
    logger -t certbot-deploy -p mail.warning "reload-apache: Apache reload failed once, worked on the second try ($N certificate(s): $NAMES)"
    exit 0
fi
logger -t certbot-deploy -p mail.crit "reload-apache: Apache did NOT reload after renewing $N certificate(s): $NAMES - still serving the old ones; the flag is kept for the next run"
exit 1
