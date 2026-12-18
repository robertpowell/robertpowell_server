#!/bin/sh
# ignore-cached.sh - remember which addresses an ignorecommand has already cleared as
# "not one of ours", so the same address is not looked up again (ROP-376, 6 Dec 2026).
#
#   ignore-cached.sh <ip> <command> [args...]
#   exit status is the command's: 0 = ignore this address, 1 = do not ignore it.
#
# Why: fail2ban runs the jail's ignorecommand for EVERY saved ban when a jail starts, one
# after another, and nothing else in fail2ban moves until that jail is done. The verified-
# Googlebot check starts Python and does a reverse DNS lookup: 0.15-0.3 s per address, so
# 2,900 saved bans in the four web jails that use it took 12 minutes after a reboot.
#
# How: an answer of 1 ("not Googlebot") is written to a small file with the time. For the
# next 30 days the same address gets that answer from the file, in a few milliseconds. An
# answer of 0 (ignore) and any error are never stored: those are always checked live, so
# an address can only ever be remembered as "not exempt", never as exempt.
#
# Installed 644 by f2b-install and run as `/bin/sh /etc/fail2ban/ignore-cached.sh`.
# Shared file: edit in the fail2ban-common repo, never on a box.
set -u
[ $# -ge 2 ] || { echo "usage: ignore-cached.sh <ip> <command> [args...]" >&2; exit 2; }
ip=$1; shift
C=${F2B_IGNORE_CACHE:-/var/lib/fail2ban/ignore-checked}
TTL=${F2B_IGNORE_TTL:-2592000}        # 30 days, the longest ordinary ban
MAX=${F2B_IGNORE_MAX:-20000}          # tidy the file when it passes this many lines

# One process for the usual case (ROP-413): awk reads the clock itself. srand() seeds with the
# time of day and the second call returns that seed, so no separate `date` is started.
if [ -s "$C" ] && awk -v ip="$ip" -v ttl="$TTL" 'BEGIN { srand(); min = srand() - ttl }
        $1 == ip && $2 >= min { f = 1; exit } END { exit !f }' "$C"; then
    exit 1
fi

"$@"; rc=$?
if [ "$rc" -eq 1 ]; then
    now=$(date +%s)
    printf '%s %s\n' "$ip" "$now" >> "$C"
    if [ "$(wc -l < "$C")" -gt "$MAX" ]; then
        # drop expired lines; one tidier at a time, and a line lost in the swap only means
        # that address is looked up once more
        (
            flock -n 9 || exit 0
            awk -v min="$((now - TTL))" '$2 >= min' "$C" > "$C.new" && mv "$C.new" "$C"
        ) 9>>"$C.lock"
    fi
fi
exit "$rc"
