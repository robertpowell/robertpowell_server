"""reports-mailbox: is a certificate Cloudflare told us about one of ours?

Cloudflare watches the public certificate logs and emails when a certificate is issued for one of
our domains. With 6-day certificates on every box that is several emails a day, nearly all of them
our own renewals. This decides which is which, so only the others reach RP. Used by sender-watch.py
(root, has the network); the dashboard only reads the verdicts it writes.

A certificate is OURS when it was issued by Let's Encrypt AND either
  * this box holds a certificate with exactly the same validity (certbot's archive), or
  * one of its names is serving a certificate with exactly that validity right now
    (a TLS handshake on port 443, over IPv4; works for the ropo and FFC boxes too, with no access
    to them: every certificate name in the estate answers on 443 with its own certificate).
Anything else is a PROBLEM after GRACE (a renewal can take a little while to go live), at once if
the issuer is not Let's Encrypt. A notice that was already old when it arrived is recorded only.
"""
import glob, json, os, socket, ssl, time

NOTES = "/etc/reports-mailbox/cert-notes.json"
ARCHIVE = "/etc/letsencrypt/archive/*/cert*.pem"
GRACE = 3 * 3600
OLD = 2 * 86400


def load():
    try:
        with open(NOTES) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"verdicts": {}, "pushed": []}


def local_validities(now):
    out = set()
    for path in glob.glob(ARCHIVE):
        try:
            if os.path.getmtime(path) < now - 12 * 86400:
                continue
            c = ssl._ssl._test_decode_cert(path)
            out.add((ssl.cert_time_to_seconds(c["notBefore"]), ssl.cert_time_to_seconds(c["notAfter"])))
        except Exception:
            pass
    return out


def live_validity(name):
    """-> (not_before, not_after) of the certificate the name serves on 443, or a short reason."""
    try:
        addr = socket.getaddrinfo(name, 443, socket.AF_INET, socket.SOCK_STREAM)[0][4]
        with socket.create_connection(addr, timeout=10) as raw:
            with ssl.create_default_context().wrap_socket(raw, server_hostname=name) as s:
                c = s.getpeercert()
        return ssl.cert_time_to_seconds(c["notBefore"]), ssl.cert_time_to_seconds(c["notAfter"])
    except Exception as e:
        return "%s: %s" % (name, type(e).__name__)


def same(a, b):
    return abs(a[0] - b[0]) <= 2 and abs(a[1] - b[1]) <= 2


def day(t):
    return time.strftime("%d %b %H:%M", time.gmtime(t))


def check(alerts, notes, now):
    """alerts: rows (id, zone, log_date, issuer, not_before, not_after, names_json, received).
    Updates notes["verdicts"]; returns (changed, pending, problems-not-yet-pushed)."""
    v = notes.setdefault("verdicts", {})
    changed, pending, local = False, False, None
    for aid, zone, logged, issuer, nb, na, names, received in alerts:
        key = str(aid)
        if key in v and v[key]["v"] != "pending":
            continue
        names = json.loads(names)
        if "Let's Encrypt" not in (issuer or ""):
            new = ("problem", "issued by %s, not by Let's Encrypt" % issuer)
        elif received - logged > OLD or na < now:
            new = ("old", "notice was already old when it arrived, not checked")
        else:
            if local is None:
                local = local_validities(now)
            if any(same((nb, na), x) for x in local):
                new = ("ok", "this box holds this certificate")
            else:
                seen = [live_validity(n) for n in [n for n in names if not n.startswith("*")][:5]]
                if any(isinstance(x, tuple) and same((nb, na), x) for x in seen):
                    new = ("ok", "the site is serving this certificate")
                else:
                    why = "; ".join(x if isinstance(x, str) else "serving one valid from " + day(x[0]) for x in seen[:3]) or "no name to test"
                    if now - received < GRACE:
                        new = ("pending", "not confirmed yet (%s)" % why)
                    else:
                        new = ("problem", "no box of ours has this certificate (%s)" % why)
        if new[0] == "pending":
            pending = True
        if key not in v or (v[key]["v"], v[key]["how"]) != new:
            v[key] = {"v": new[0], "how": new[1][:300], "t": now}
            changed = True
    todo = [k for k, x in v.items() if x["v"] == "problem" and k not in notes.setdefault("pushed", [])]
    return changed, pending, todo
