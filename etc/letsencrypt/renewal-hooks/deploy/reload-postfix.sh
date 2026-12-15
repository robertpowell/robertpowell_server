#!/bin/sh
# Reports mailbox (ROP-401, 15 Dec 2026): the public mail listener serves the
# mx.reports.robertpowell.co certificate, so Postfix is reloaded when that one renews.
case "${RENEWED_LINEAGE:-}" in
  */mx.reports.robertpowell.co) systemctl reload postfix && logger -t certbot-deploy "Reloaded postfix after renewal of ${RENEWED_DOMAINS:-unknown}" ;;
esac
