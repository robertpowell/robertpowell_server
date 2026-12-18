#!/bin/sh
# Mark that Apache must reload to serve a renewed certificate (ROP-395, 9 Dec 2026 on ropo.uk;
# installed on robertpowell.net 18 Dec 2026).
#
# certbot runs every deploy hook once PER renewed certificate. This hook used to reload
# Apache itself, so a run that renewed 6 certificates did 6 graceful restarts in 50 s, and
# on 9 Dec 01:50 UTC one of them cut off 4 in-flight WSGI requests (RP-20261209-021702-5E18).
# Now it only leaves a flag; ../post/reload-apache.sh reloads ONCE at the end of the run.
# The flag lives in /run (tmpfs): a reboot clears it, and a reboot starts Apache afresh anyway.
FLAG=${CERTBOT_RELOAD_FLAG:-/run/certbot-apache-reload-needed}   # override: tests only
echo "${RENEWED_LINEAGE:-unknown}" >> "$FLAG"
logger -t certbot-deploy -p mail.info "reload-apache: ${RENEWED_LINEAGE:-unknown} renewed; Apache reload deferred to the end of this certbot run"
exit 0
