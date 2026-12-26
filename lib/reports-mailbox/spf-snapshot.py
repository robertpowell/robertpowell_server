#!/usr/bin/python3 -I
"""reports-mailbox: record which server addresses each of our domains allows to send its mail.

Reads every own domain's published SPF record (following includes) and writes the result to
/etc/reports-mailbox/authorised.json. The dashboard has no network access, so it uses this file
to tell our own servers from everyone else's. It also records the servers of the known report
senders ("report_senders"), so the parser can confirm a report whose signature is broken. Run daily by cron as root; safe to run by hand.
"""
import ipaddress, json, os, re, sqlite3, subprocess, sys, time

CONF = "/etc/reports-mailbox/config.json"
OUT = "/etc/reports-mailbox/authorised.json"
RESOLVER = "@1.1.1.1"
DB = "/var/lib/reports-mailbox/reports.db"
NAME = re.compile(r"^(?=.{1,253}$)([a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")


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


def report_senders(conf, old):
    """Published servers of each known report sender and of the exact domains it has written from.
    A domain with no SPF record is left out; one that allows nobody is kept as an empty list."""
    orgs = [d for d, label in conf["known_senders"].items() if label != "own domain"]
    names = list(orgs)
    try:
        db = sqlite3.connect("file:%s?mode=ro" % DB, uri=True, timeout=30)
        for (d,) in db.execute("SELECT lower(substr(env_from, instr(env_from,'@')+1)) d FROM messages WHERE "
                               "kind IN ('dmarc','tlsrpt') AND client != 'import' GROUP BY d ORDER BY max(id) DESC LIMIT 500"):
            if d and d not in names and NAME.match(d) and any(d.endswith("." + o) for o in orgs) and len(names) < 100:
                names.append(d)
        db.close()
    except sqlite3.Error as e:
        print("spf-snapshot: records not readable, using the main domains only: %s" % type(e).__name__, file=sys.stderr)
    out = {}
    for d in names:
        nets = spf(d)
        if nets or any(t.lower().startswith("v=spf1") for t in txt(d)):
            out[d] = sorted(nets)
        elif d in old:                  # a failed lookup must not wipe out a sender's list
            out[d] = old[d]
    return out


def main():
    with open(CONF) as f:
        conf = json.load(f)
    doms = conf["own_domains"]
    result = {d: sorted(spf(d)) for d in doms}
    if not any(result.values()):
        print("spf-snapshot: no SPF record could be read for any domain; keeping the existing file", file=sys.stderr)
        return 1
    try:
        with open(OUT) as f:
            saved = json.load(f)
    except (OSError, ValueError):
        saved = {}
    old = saved.get("domains", {})
    for d in doms:                      # a failed lookup must not wipe out a domain's list
        if not result[d] and old.get(d) and not txt(d):
            result[d] = old[d]
    tmp = OUT + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"generated": int(time.time()), "domains": result,
                   "report_senders": report_senders(conf, saved.get("report_senders", {}))}, f, indent=1)
    st = os.stat(CONF)
    os.chown(tmp, st.st_uid, st.st_gid)
    os.chmod(tmp, 0o640)
    os.replace(tmp, OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
