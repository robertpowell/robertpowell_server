#!/usr/bin/python3 -I
"""reports-mailbox: record which server addresses each of our domains allows to send its mail.

Reads every own domain's published SPF record (following includes) and writes the result to
/etc/reports-mailbox/authorised.json. The dashboard has no network access, so it uses this file
to tell our own servers from everyone else's. Run daily by cron as root; safe to run by hand.
"""
import ipaddress, json, os, re, subprocess, sys, time

CONF = "/etc/reports-mailbox/config.json"
OUT = "/etc/reports-mailbox/authorised.json"
RESOLVER = "@1.1.1.1"


def txt(name):
    out = subprocess.run(["dig", "+short", "+time=4", "+tries=2", "TXT", name, RESOLVER],
                         capture_output=True, text=True, timeout=30).stdout
    return ["".join(re.findall(r'"([^"]*)"', line)) for line in out.splitlines()]


def spf(name, depth=0, seen=None):
    seen = set() if seen is None else seen
    nets = set()
    if name in seen or depth > 8:
        return nets
    seen.add(name)
    for t in txt(name):
        if not t.lower().startswith("v=spf1"):
            continue
        for m in t.split()[1:]:
            m = m.lstrip("+")
            if m[:4].lower() in ("ip4:", "ip6:"):
                try:
                    nets.add(str(ipaddress.ip_network(m[4:], strict=False)))
                except ValueError:
                    pass
            elif m.lower().startswith("include:"):
                nets |= spf(m[8:], depth + 1, seen)
            elif m.lower().startswith("redirect="):
                nets |= spf(m[9:], depth + 1, seen)
    return nets


def main():
    with open(CONF) as f:
        doms = json.load(f)["own_domains"]
    result = {d: sorted(spf(d)) for d in doms}
    if not any(result.values()):
        print("spf-snapshot: no SPF record could be read for any domain; keeping the existing file", file=sys.stderr)
        return 1
    try:
        with open(OUT) as f:
            old = json.load(f).get("domains", {})
    except (OSError, ValueError):
        old = {}
    for d in doms:                      # a failed lookup must not wipe out a domain's list
        if not result[d] and old.get(d) and not txt(d):
            result[d] = old[d]
    tmp = OUT + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"generated": int(time.time()), "domains": result}, f, indent=1)
    st = os.stat(CONF)
    os.chown(tmp, st.st_uid, st.st_gid)
    os.chmod(tmp, 0o640)
    os.replace(tmp, OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
