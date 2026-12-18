#!/bin/sh
# nft-queue.sh - apply fail2ban's bans and unbans to nftables in batches (ROP-376, 6 Dec 2026).
#
# Why: every `nft` command first reads the whole firewall, including the country filter's
# ~46,000 ranges, which takes about half a second. fail2ban issues one command per address,
# one after another, so restoring 4,600 saved bans after a reboot took 40 minutes, and until
# it finished fail2ban answered nothing and half its jails had not started.
#
# How: fail2ban's ban/unban commands (action.d/nftables.local) call this script, which only
# appends one line to a queue and returns at once. The first caller also leaves a short-lived
# background worker that applies everything queued with ONE `nft -f`, and repeats until the
# queue is empty. A burst of thousands of bans becomes a handful of nft calls: the first
# batch goes after 0.3 s, each further one 3 s after the last (ROP-413).
#
#   nft-queue.sh add    <family> <table> <set> <ip>    queue a ban
#   nft-queue.sh delete <family> <table> <set> <ip>    queue an unban
#   nft-queue.sh flush                                 apply what is queued NOW and wait
#                                                      (fail2ban calls this before it flushes
#                                                      or removes a set, to keep the order)
#
# Order is kept: lines are applied in the order fail2ban issued them. An unban is written as
# `destroy element`, which is not an error when the address is already gone. If a batch is
# refused (say a set was removed meanwhile) it is halved until the bad line is found; that
# line is logged to syslog (tag f2b-nft-queue) and dropped, and every other line is applied.
#
# Installed 644 by f2b-install and run as `/bin/sh /etc/fail2ban/nft-queue.sh`.
# Shared file: edit in the fail2ban-common repo, never on a box.
set -u
DIR=${F2B_NFTQ_DIR:-/run/fail2ban}
NFT=${F2B_NFTQ_NFT:-nft}
GATHER=${F2B_NFTQ_GATHER:-0.3}      # seconds the worker waits for more lines before its first batch
BURST=${F2B_NFTQ_BURST:-3}          # seconds it waits before each further batch while lines keep coming
PAUSE=0                             # set to $BURST by the worker only; flush never waits
Q=$DIR/nft-queue                    # lines waiting
B=$DIR/nft-queue.batch              # lines being applied
WLOCK=$DIR/nft-queue.wlock          # held for one append, or for taking the queue
ALOCK=$DIR/nft-queue.alock          # held by whoever is applying

log() { logger -t f2b-nft-queue -p daemon.warning -- "$*" 2>/dev/null || :; }

# apply_file <file>: one nft call; on refusal halve the file until the bad line is alone.
apply_file() {
    $NFT -f "$1" 2>/dev/null && return 0
    n=$(wc -l < "$1")
    if [ "$n" -le 1 ]; then
        log "dropped (nft refused it): $(cat "$1") :: $($NFT -f "$1" 2>&1 | head -n 1)"
        return 0
    fi
    h=$((n / 2))
    head -n "$h" "$1" > "$1.a"; tail -n "+$((h + 1))" "$1" > "$1.b"
    # each half is finished and removed before the other starts, so the names never clash
    apply_file "$1.a"; rm -f "$1.a"
    # n and h were overwritten by the recursion; the second half's name is still "$1.b"
    apply_file "$1.b"; rm -f "$1.b"
    return 0
}

# apply_all: with ALOCK held (fd 9). Take the queue, apply it, until nothing is waiting.
apply_all() {
    while :; do
        # a batch left by a worker that was killed: finish it first (lines are idempotent)
        if [ ! -s "$B" ]; then
            flock 8
            if [ -s "$Q" ]; then mv "$Q" "$B"; else flock -u 8; return 0; fi
            flock -u 8
        fi
        apply_file "$B"
        rm -f "$B"
        # ROP-413 (18 Dec 2026): during a burst (a restart restoring thousands of saved bans) the
        # worker used to apply batch after batch without a break. Each nft call costs about a
        # quarter of a second of CPU whatever its size, so on a one-CPU box it competed with
        # fail2ban for the whole restore. A lone ban is still applied after $GATHER; only the
        # batches that follow it wait.
        [ "$PAUSE" = 0 ] || [ ! -s "$Q" ] || sleep "$PAUSE"
    done
}

cmd=${1:-}
case "$cmd" in
    add|delete)
        [ $# -eq 5 ] || { echo "usage: nft-queue.sh add|delete <family> <table> <set> <ip>" >&2; exit 2; }
        verb=add; [ "$cmd" = delete ] && verb=destroy
        exec 8>>"$WLOCK" || exit 1
        flock 8
        printf '%s element %s %s %s { %s }\n' "$verb" "$2" "$3" "$4" "$5" >> "$Q" || { flock -u 8; exit 1; }
        flock -u 8
        exec 9>>"$ALOCK" || exit 1
        flock -n 9 || exit 0            # a worker is running; it will take this line
        (
            PAUSE=$BURST
            while :; do
                sleep "$GATHER"
                apply_all
                flock -u 9
                # a line queued while we held the lock found it busy and left: look again
                [ -s "$Q" ] || exit 0
                flock -n 9 || exit 0
            done
        ) < /dev/null > /dev/null 2>&1 &
        exit 0
        ;;
    flush)
        exec 8>>"$WLOCK" || exit 1
        exec 9>>"$ALOCK" || exit 1
        flock 9
        apply_all
        exit 0
        ;;
    *)
        echo "usage: nft-queue.sh add|delete <family> <table> <set> <ip> | flush" >&2
        exit 2
        ;;
esac
