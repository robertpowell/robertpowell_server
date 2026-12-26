#!/usr/bin/python3 -I
"""reports-mailbox processor: turns spooled mail into rows in reports.db.

Runs as the unprivileged user reportsmail from a systemd unit with no network and a read-only
system (see reports-mailbox-process.service). Every message is attacker-controlled input:
  * nothing in a message is ever executed, fetched, or followed;
  * only strict, size-capped parsers touch the content (DMARC aggregate XML, TLS-RPT JSON);
  * mail to an address that is not defined, or from a sender that is not known and
    DKIM-authenticated, is recorded (headers and size only) and the body is deleted;
  * one exception (RP, 26 Dec 2026): a DMARC or TLS report from a known sender whose signature is
    BROKEN is accepted, marked "signature bad", if it came from a server that sender publishes.
"""
import calendar, email, email.policy, email.utils, gzip, hashlib, html, io, ipaddress, json, os, re, sqlite3, sys, time, zipfile, zlib

from defusedxml import ElementTree as DET

BASE = "/var/lib/reports-mailbox"
CONF = "/etc/reports-mailbox/config.json"
AUTH = "/etc/reports-mailbox/authorised.json"      # written daily by spf-snapshot.py
SPOOL_NEW = BASE + "/spool/new"
DB = BASE + "/reports.db"

MAX_PAYLOAD = 60 * 1024 * 1024      # decompressed report size cap
MAX_PARTS = 20
MAX_ROWS = 50000
BATCH = 500                          # messages per run

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY, received INTEGER NOT NULL, queue_id TEXT, client TEXT, env_from TEXT,
  rcpt TEXT, kind TEXT, from_addr TEXT, from_domain TEXT, dkim TEXT, dkim_domains TEXT,
  sender_name TEXT, size INTEGER, sha256 TEXT, subject TEXT, message_id TEXT,
  disposition TEXT NOT NULL, detail TEXT, stored TEXT);
CREATE INDEX IF NOT EXISTS messages_received ON messages(received);
CREATE INDEX IF NOT EXISTS messages_disposition ON messages(disposition);
CREATE TABLE IF NOT EXISTS dmarc_reports (
  id INTEGER PRIMARY KEY, message_id INTEGER REFERENCES messages(id), org TEXT, org_email TEXT,
  report_id TEXT, date_begin INTEGER, date_end INTEGER, domain TEXT, adkim TEXT, aspf TEXT,
  p TEXT, sp TEXT, pct INTEGER, UNIQUE(org, report_id, domain));
CREATE TABLE IF NOT EXISTS dmarc_rows (
  id INTEGER PRIMARY KEY, report INTEGER NOT NULL REFERENCES dmarc_reports(id) ON DELETE CASCADE,
  source_ip TEXT, count INTEGER, disposition TEXT, dkim TEXT, spf TEXT, header_from TEXT,
  envelope_from TEXT, auth_dkim TEXT, auth_spf TEXT);
CREATE INDEX IF NOT EXISTS dmarc_rows_report ON dmarc_rows(report);
CREATE TABLE IF NOT EXISTS tls_reports (
  id INTEGER PRIMARY KEY, message_id INTEGER REFERENCES messages(id), org TEXT, report_id TEXT,
  date_begin INTEGER, date_end INTEGER, contact TEXT, UNIQUE(org, report_id));
CREATE TABLE IF NOT EXISTS tls_policies (
  id INTEGER PRIMARY KEY, report INTEGER NOT NULL REFERENCES tls_reports(id) ON DELETE CASCADE,
  policy_type TEXT, policy_domain TEXT, mx_hosts TEXT, ok INTEGER, failed INTEGER);
CREATE TABLE IF NOT EXISTS tls_failures (
  id INTEGER PRIMARY KEY, policy INTEGER NOT NULL REFERENCES tls_policies(id) ON DELETE CASCADE,
  result_type TEXT, sending_ip TEXT, receiving_mx TEXT, receiving_ip TEXT, count INTEGER, detail TEXT);
CREATE TABLE IF NOT EXISTS cert_alerts (
  id INTEGER PRIMARY KEY, message_id INTEGER REFERENCES messages(id), zone TEXT, log_date INTEGER,
  issuer TEXT, not_before INTEGER, not_after INTEGER, names TEXT,
  UNIQUE(zone, not_before, not_after, names));
CREATE TABLE IF NOT EXISTS expected (
  id INTEGER PRIMARY KEY, name TEXT UNIQUE, kind TEXT, sender TEXT, domain TEXT,
  every_hours INTEGER, last_seen INTEGER, note TEXT);
"""

DOMAIN_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
ENUMS = {
    "disposition": {"none", "quarantine", "reject"},
    "result": {"pass", "fail"},
    "align": {"r", "s"},
    "dkim_result": {"none", "pass", "fail", "policy", "neutral", "temperror", "permerror"},
    "spf_result": {"none", "neutral", "pass", "fail", "softfail", "temperror", "permerror", "unknown"},
}


class Reject(Exception):
    """The message does not parse as what its address expects; kept in quarantine and flagged."""


def text(v, n=200):
    """Free text from a message: one line, printable, capped. Stored as data, never acted on."""
    if v is None:
        return None
    v = "".join(ch if ch.isprintable() else " " for ch in str(v))
    return " ".join(v.split())[:n]


def dom(v):
    v = (v or "").strip().lower().rstrip(".")
    return v if DOMAIN_RE.match(v) else None


def ip(v):
    try:
        return str(ipaddress.ip_address((v or "").strip()))
    except ValueError:
        return None


def enum(v, kind):
    v = (v or "").strip().lower()
    return v if v in ENUMS[kind] else None


def num(v, lo=0, hi=2**40):
    try:
        n = int(str(v).strip())
    except (TypeError, ValueError):
        return None
    return n if lo <= n <= hi else None


def under(domain, org):
    return domain == org or domain.endswith("." + org)


# ---------- authentication -------------------------------------------------------------------

def our_auth_results(msg, authserv):
    """DKIM results recorded by OUR mail server. OpenDKIM strips any incoming header carrying our
    name, and its own header sits above everything the sender wrote, so only headers that come
    before the second Received line are believed."""
    out, received = [], 0
    for name, value in msg.raw_items():
        lname = name.lower()
        if lname == "received":
            received += 1
            if received >= 2:
                break
        elif lname == "authentication-results":
            v = " ".join(str(value).split())
            v = re.sub(r"\([^()]*\)", " ", v)          # comments may hold ';' (e.g. "2048-bit key; unprotected")
            if v.split(";", 1)[0].strip().lower() != authserv:
                continue
            for part in v.split(";")[1:]:
                m = re.match(r"\s*dkim=([a-z]+)\b", part)
                d = re.search(r"\bheader\.d=([^\s;]+)", part)
                if m:
                    out.append((m.group(1), dom(d.group(1)) if d else None))
    return out


NEW_SENDER = "new sender: "


def classify_sender(conf, env, msg):
    """-> (sender_name or None, from_addr, from_domain, dkim summary, passing domains)"""
    frm = email.utils.getaddresses([str(msg.get("From", ""))])
    from_addr = frm[0][1].lower() if len(frm) == 1 else ""
    from_domain = dom(from_addr.rsplit("@", 1)[-1]) if "@" in from_addr else None
    results = our_auth_results(msg, conf["authserv_id"].lower())
    passing = sorted({d for r, d in results if r == "pass" and d})
    summary = ",".join(sorted({r for r, _ in results})) or "none"
    if env["client"] == "import":
        # put into the spool by import.py, run by root on this box from files RP supplied; the
        # network can never produce this value, because Postfix always passes the real client address
        return "imported", from_addr, from_domain, "import", passing
    if env["client"] in ("", "local", "127.0.0.1", "::1"):
        # injected on this box (sendmail/pickup); never reaches us from the network this way
        return ("this box" if conf.get("trust_local") and from_domain in conf["own_domains"] else None,
                from_addr, from_domain, "local", passing)
    if not from_domain:
        return None, from_addr, None, summary, passing
    for org, label in conf["known_senders"].items():
        if under(from_domain, org) and any(under(d, org) for d in passing):
            return label, from_addr, from_domain, summary, passing
    # Not on the list, but the message is validly signed by the domain it claims to be from.
    # run() accepts these for the report addresses only, marked as a new sender for review.
    if any(under(from_domain, d) or under(d, from_domain) for d in passing):
        return NEW_SENDER + from_domain, from_addr, from_domain, summary, passing
    return None, from_addr, from_domain, summary, passing


BAD_SIG = "signature bad, sender confirmed by server; "      # render.py looks for this text


def confirmed_by_server(conf, env, from_domain):
    """For a report whose signature is broken: the known sender's name if the message came straight
    from a server that sender publishes (SPF), and both the From and the envelope sender are that
    sender's; otherwise None. Uses the saved lists, never the network; no list means no."""
    env_domain = dom((env.get("sender") or "").rsplit("@", 1)[-1])
    client = ip(env.get("client"))
    if not (from_domain and env_domain and client):
        return None
    client = ipaddress.ip_address(client)
    lists = conf.get("sender_servers", {})
    for org, label in conf["known_senders"].items():
        if label == "own domain" or not (under(from_domain, org) and under(env_domain, org)):
            continue
        for n in lists.get(env_domain, lists.get(org, [])):
            net = ipaddress.ip_network(n, strict=False)
            if net.version == client.version and client in net:
                return label
    return None


# ---------- payload extraction ---------------------------------------------------------------

def bounded_gunzip(data):
    d = zlib.decompressobj(16 + zlib.MAX_WBITS)
    out = d.decompress(data, MAX_PAYLOAD + 1)
    if len(out) > MAX_PAYLOAD or d.unconsumed_tail:
        raise Reject("decompressed report too large")
    return out


def bounded_unzip(data):
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise Reject("bad zip")
    files = [i for i in z.infolist() if not i.is_dir()]
    if len(files) != 1:
        raise Reject("zip must hold exactly one file")
    if files[0].file_size > MAX_PAYLOAD:
        raise Reject("decompressed report too large")
    with z.open(files[0]) as f:
        out = f.read(MAX_PAYLOAD + 1)
    if len(out) > MAX_PAYLOAD:
        raise Reject("decompressed report too large")
    return out


def payloads(msg):
    """Candidate report bodies, decompressed, as bytes."""
    found = []
    for i, part in enumerate(msg.walk()):
        if i > MAX_PARTS:
            raise Reject("too many MIME parts")
        if part.is_multipart():
            continue
        try:
            data = part.get_payload(decode=True) or b""
        except Exception:
            continue
        if not data:
            continue
        if data[:2] == b"\x1f\x8b":
            found.append(bounded_gunzip(data))
        elif data[:4] == b"PK\x03\x04":
            found.append(bounded_unzip(data))
        elif len(data) <= MAX_PAYLOAD:
            found.append(data)
    return found


# ---------- DMARC aggregate report -----------------------------------------------------------

def parse_dmarc(conf, msg):
    for data in payloads(msg):
        head = data[:4096].lstrip(b"\xef\xbb\xbf \t\r\n")
        if not head.startswith(b"<") or b"<feedback" not in data[:65536]:
            continue
        try:
            root = DET.fromstring(data, forbid_dtd=True, forbid_entities=True, forbid_external=True)
        except Exception as e:
            raise Reject("XML refused: %s" % type(e).__name__)
        if root.tag.split("}")[-1] != "feedback":
            raise Reject("not a DMARC feedback document")
        return dmarc_fields(conf, strip_ns(root))
    raise Reject("no DMARC XML found")


def strip_ns(root):
    for el in root.iter():
        if isinstance(el.tag, str):
            el.tag = el.tag.split("}")[-1]
    return root


def dmarc_fields(conf, root):
    g = lambda el, path: (el.findtext(path) if el is not None else None)
    meta, pol = root.find("report_metadata"), root.find("policy_published")
    domain = dom(g(pol, "domain"))
    if domain is None or not any(under(domain, d) for d in conf["own_domains"]):
        raise Reject("report is not about one of our domains")
    rep = {
        "org": text(g(meta, "org_name"), 120), "org_email": text(g(meta, "email"), 200),
        "report_id": text(g(meta, "report_id"), 200),
        "date_begin": num(g(meta, "date_range/begin")), "date_end": num(g(meta, "date_range/end")),
        "domain": domain, "adkim": enum(g(pol, "adkim"), "align"), "aspf": enum(g(pol, "aspf"), "align"),
        "p": enum(g(pol, "p"), "disposition"), "sp": enum(g(pol, "sp"), "disposition"),
        "pct": num(g(pol, "pct"), 0, 100),
    }
    if not rep["org"] or not rep["report_id"] or rep["date_begin"] is None or rep["date_end"] is None:
        raise Reject("report metadata incomplete")
    rows = []
    for rec in root.findall("record"):
        if len(rows) >= MAX_ROWS:
            raise Reject("too many records")
        src = ip(g(rec, "row/source_ip"))
        count = num(g(rec, "row/count"), 0, 10**9)
        if src is None or count is None:
            raise Reject("record without a valid source address or count")
        ad = [{"domain": dom(a.findtext("domain")), "selector": text(a.findtext("selector"), 80),
               "result": enum(a.findtext("result"), "dkim_result")}
              for a in rec.findall("auth_results/dkim")][:20]
        asp = [{"domain": dom(a.findtext("domain")), "scope": text(a.findtext("scope"), 20),
                "result": enum(a.findtext("result"), "spf_result")}
               for a in rec.findall("auth_results/spf")][:20]
        rows.append((src, count, enum(g(rec, "row/policy_evaluated/disposition"), "disposition"),
                     enum(g(rec, "row/policy_evaluated/dkim"), "result"),
                     enum(g(rec, "row/policy_evaluated/spf"), "result"),
                     dom(g(rec, "identifiers/header_from")), dom(g(rec, "identifiers/envelope_from")),
                     json.dumps(ad), json.dumps(asp)))
    return rep, rows


def store_dmarc(db, mid, rep, rows):
    cur = db.execute(
        "INSERT OR IGNORE INTO dmarc_reports (message_id,org,org_email,report_id,date_begin,date_end,"
        "domain,adkim,aspf,p,sp,pct) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (mid, rep["org"], rep["org_email"], rep["report_id"], rep["date_begin"], rep["date_end"],
         rep["domain"], rep["adkim"], rep["aspf"], rep["p"], rep["sp"], rep["pct"]))
    if cur.rowcount == 0:
        return "duplicate report"
    db.executemany("INSERT INTO dmarc_rows (report,source_ip,count,disposition,dkim,spf,header_from,"
                   "envelope_from,auth_dkim,auth_spf) VALUES (?,?,?,?,?,?,?,?,?,?)",
                   [(cur.lastrowid,) + r for r in rows])
    return "%d rows, %d messages" % (len(rows), sum(r[1] for r in rows))


# ---------- TLS report (RFC 8460) ------------------------------------------------------------

def rfc3339(v):
    m = re.match(r"^(\d{4})-(\d\d)-(\d\d)[Tt ](\d\d):(\d\d):(\d\d)(?:\.\d+)?(Z|z|[+-]\d\d:\d\d)$", str(v or ""))
    if not m:
        return None
    import calendar
    t = calendar.timegm(tuple(int(x) for x in m.groups()[:6]) + (0, 0, 0))
    z = m.group(7)
    if z not in ("Z", "z"):
        off = (int(z[1:3]) * 3600 + int(z[4:6]) * 60) * (1 if z[0] == "+" else -1)
        t -= off
    return t


def parse_tls(conf, msg):
    for data in payloads(msg):
        if not data[:64].lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"{"):
            continue
        try:
            doc = json.loads(data.decode("utf-8"))
        except Exception as e:
            raise Reject("JSON refused: %s" % type(e).__name__)
        if not isinstance(doc, dict) or "policies" not in doc:
            continue
        dr = doc.get("date-range") if isinstance(doc.get("date-range"), dict) else {}
        rep = {"org": text(doc.get("organization-name"), 120), "report_id": text(doc.get("report-id"), 200),
               "date_begin": rfc3339(dr.get("start-datetime")), "date_end": rfc3339(dr.get("end-datetime")),
               "contact": text(doc.get("contact-info"), 200)}
        if not rep["org"] or not rep["report_id"]:
            raise Reject("report metadata incomplete")
        pols = []
        plist = doc["policies"] if isinstance(doc["policies"], list) else []
        if not plist or len(plist) > 200:
            raise Reject("no policies, or too many")
        for p in plist:
            if not isinstance(p, dict):
                raise Reject("malformed policy")
            pol = p.get("policy") if isinstance(p.get("policy"), dict) else {}
            summ = p.get("summary") if isinstance(p.get("summary"), dict) else {}
            pdom = dom(pol.get("policy-domain"))
            if pdom is None or not any(under(pdom, d) for d in conf["own_domains"]):
                raise Reject("report is not about one of our domains")
            mx = pol.get("mx-host") if isinstance(pol.get("mx-host"), list) else []
            fails = []
            fl = p.get("failure-details") if isinstance(p.get("failure-details"), list) else []
            if len(fl) > 5000:
                raise Reject("too many failure details")
            for f in fl:
                if isinstance(f, dict):
                    fails.append((text(f.get("result-type"), 60), ip(f.get("sending-mta-ip")),
                                  text(f.get("receiving-mx-hostname"), 255), ip(f.get("receiving-ip")),
                                  num(f.get("failed-session-count"), 0, 10**9),
                                  text(f.get("failure-reason-code") or f.get("additional-information"), 300)))
            pols.append((text(pol.get("policy-type"), 20), pdom,
                         json.dumps([text(m, 255) for m in mx[:20]]),
                         num(summ.get("total-successful-session-count"), 0, 10**12) or 0,
                         num(summ.get("total-failure-session-count"), 0, 10**12) or 0, fails))
        return rep, pols
    raise Reject("no TLS report JSON found")


def store_tls(db, mid, rep, pols):
    cur = db.execute("INSERT OR IGNORE INTO tls_reports (message_id,org,report_id,date_begin,date_end,contact)"
                     " VALUES (?,?,?,?,?,?)",
                     (mid, rep["org"], rep["report_id"], rep["date_begin"], rep["date_end"], rep["contact"]))
    if cur.rowcount == 0:
        return "duplicate report"
    rid = cur.lastrowid
    for p in pols:
        c = db.execute("INSERT INTO tls_policies (report,policy_type,policy_domain,mx_hosts,ok,failed)"
                       " VALUES (?,?,?,?,?,?)", (rid,) + p[:5])
        db.executemany("INSERT INTO tls_failures (policy,result_type,sending_ip,receiving_mx,receiving_ip,"
                       "count,detail) VALUES (?,?,?,?,?,?,?)", [(c.lastrowid,) + f for f in p[5]])
    return "%d policies, %d ok, %d failed" % (len(pols), sum(p[3] for p in pols), sum(p[4] for p in pols))


# ---------- main loop ------------------------------------------------------------------------

def keep(src, sub, name):
    d = os.path.join(BASE, sub, time.strftime("%Y/%m", time.gmtime()))
    os.makedirs(d, mode=0o750, exist_ok=True)
    dst = os.path.join(d, name)
    os.rename(src, dst)
    return os.path.relpath(dst, BASE)


# ---------- Cloudflare "new certificate activity" notices ------------------------------------

CERT_TS = r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) UTC"


def text_parts(msg, limit=400000, depth=0):
    """The readable text of every part of a message, one string per part. Attached emails are opened
    too (a notice forwarded as an attachment), whether attached as an email or as a plain .eml file."""
    n = 0
    for part in msg.walk():
        ct = part.get_content_type()
        if ct in ("text/plain", "text/html"):
            data = part.get_payload(decode=True) or b""
            t = data[:limit].decode(part.get_content_charset() or "utf-8", "replace")
            if ct == "text/html":
                t = re.sub(r"\s+\n", "\n", html.unescape(re.sub(r"<[^>]{0,2000}>", "\n", t)))
            yield ct, t
        elif depth == 0 and str(part.get_filename() or "").lower().endswith(".eml") and not part.is_multipart():
            data = part.get_payload(decode=True) or b""
            if len(data) <= 2000000:
                yield from text_parts(email.message_from_bytes(data, policy=email.policy.compat32), limit, 1)
        n += 1
        if n > 300:
            return


def utc_ts(v):
    return calendar.timegm(time.strptime(v, "%Y-%m-%d %H:%M:%S"))


def parse_cert_notice(msg):
    """-> list of (zone, log_date, issuer, not_before, not_after, [names]); [] if there is none.
    Works on the notice itself, on a copy forwarded by hand, and on notices attached to a message
    (several at once is fine). The same certificate found twice is kept once."""
    out, seen, plain_had = [], set(), False
    for ct, body in text_parts(msg):
        if ct == "text/html" and plain_had:
            plain_had = False            # the HTML copy of the notice just read from its plain copy
            continue
        plain_had = False
        if "Log date" not in body or "Issuer" not in body:
            continue
        plain_had = ct == "text/plain"
        m = re.search(r"Zone:\s*\**\s*([A-Za-z0-9.-]{3,253})", body) or re.search(
            r"certificate activity for\s+([A-Za-z0-9.-]{3,253})", body + " " + str(msg.get("Subject", "")))
        zone = dom(m.group(1)) if m else None
        for block in re.split(r"Log date:", body)[1:21]:
            block = block[:6000]
            when = re.match(r"\s*\**\s*" + CERT_TS, block)
            issuer = re.search(r"Issuer:\s*\**\s*([^\n]{1,300})", block)
            valid = re.search(r"Validity:\s*\**\s*" + CERT_TS + r"\s*-\s*" + CERT_TS, block)
            names = re.search(r"DNS names:\s*\**\s*([^\n]{1,4000})", block)
            if not (when and issuer and valid and names):
                continue                 # the HTML copy of a notice can split a line; the plain copy has it
            found = sorted({x.strip().lower() for x in names.group(1).split(",") if dom(x.strip().lstrip("*."))})[:100]
            key = (zone, valid.group(1), valid.group(2), tuple(found))
            if not found or key in seen:
                continue
            seen.add(key)
            out.append((zone, utc_ts(when.group(1)), text(issuer.group(1).strip(), 200),
                        utc_ts(valid.group(1)), utc_ts(valid.group(2)), found))
            if len(out) >= 200:
                return out
    return out


def store_certs(db, mid, certs):
    new = 0
    for zone, logged, issuer, nb, na, names in certs:
        cur = db.execute("INSERT OR IGNORE INTO cert_alerts (message_id, zone, log_date, issuer, not_before, not_after, names) "
                         "VALUES (?,?,?,?,?,?,?)", (mid, zone, logged, issuer, nb, na, json.dumps(names)))
        new += cur.rowcount
    z = certs[0][0] or "?"
    return "certificate notice for %s: %d certificate%s%s" % (
        z, len(certs), "" if len(certs) == 1 else "s", "" if new == len(certs) else " (%d already on record)" % (len(certs) - new))


def handle(conf, db, name):
    eml, envf = os.path.join(SPOOL_NEW, name + ".eml"), os.path.join(SPOOL_NEW, name + ".json")
    with open(envf) as f:
        env = json.load(f)
    with open(eml, "rb") as f:
        raw = f.read()
    msg = email.message_from_bytes(raw, policy=email.policy.compat32)
    local, _, rdom = env["rcpt"].lower().rpartition("@")
    kind = conf["addresses"].get(local) if rdom == conf["domain"] else None
    forwarded = False
    fwd = conf.get("forward")
    if kind is None and fwd and rdom == fwd["domain"] and local == fwd["local"]:
        # Sent on by the Fastmail rule (mail Fastmail kept in-house, or took while this box was
        # down). The address it was first sent to is read from To/Cc; the sender check below is
        # the same as for direct mail, because forwarding keeps the original signature.
        forwarded = True
        for _, addr in email.utils.getaddresses([str(v) for v in (msg.get_all("To") or []) + (msg.get_all("Cc") or [])])[:50]:
            l2, _, d2 = addr.lower().rpartition("@")
            if d2 == conf["domain"] and l2 in conf["addresses"]:
                kind = conf["addresses"][l2]
                break
    sender, from_addr, from_domain, dkim, passing = classify_sender(conf, env, msg)
    bad_sig = False
    if sender is None and kind in ("dmarc", "tlsrpt") and not forwarded and not passing and dkim not in ("none", "local", "import"):
        sender = confirmed_by_server(conf, env, from_domain)
        bad_sig = sender is not None
    row = {"received": env["received"], "queue_id": env["queue_id"], "client": text(env["client"], 60),
           "env_from": text(env["sender"], 320), "rcpt": text(env["rcpt"], 320), "kind": kind,
           "from_addr": text(from_addr, 320), "from_domain": from_domain, "dkim": dkim,
           "dkim_domains": ",".join(passing)[:500], "sender_name": sender, "size": env["size"],
           "sha256": hashlib.sha256(raw).hexdigest(), "subject": text(msg.get("Subject"), 200),
           "message_id": text(msg.get("Message-ID"), 200), "detail": None, "stored": None}
    if sender == "imported" and kind not in ("dmarc", "tlsrpt"):
        sender = row["sender_name"] = None
    if sender and sender.startswith(NEW_SENDER) and not (
            conf.get("accept_new_report_senders") and kind in ("dmarc", "tlsrpt")):
        sender = row["sender_name"] = None
    if kind is None:
        row["disposition"] = "dropped: address not defined"
    elif sender is None:
        row["disposition"] = "dropped: sender not known" if not passing else "dropped: sender not on the list"
    else:
        row["disposition"] = "accepted"
    cols = list(row)
    cur = db.execute("INSERT INTO messages (%s) VALUES (%s)" % (",".join(cols), ",".join("?" * len(cols))),
                     [row[c] for c in cols])
    mid = cur.lastrowid
    if row["disposition"] != "accepted":
        os.unlink(eml)                                   # headers and size are recorded; body is not kept
    else:
        try:
            if kind in ("dmarc", "tlsrpt"):
                # The file decides what a report is, not the address it was sent to: a TLS report
                # sent to dmarc@ (or the other way round) is read as what it is and filed as that.
                order = ("dmarc", "tlsrpt") if kind == "dmarc" else ("tlsrpt", "dmarc")
                for n, k in enumerate(order):
                    try:
                        if k == "dmarc":
                            detail = store_dmarc(db, mid, *parse_dmarc(conf, msg))
                        else:
                            detail = store_tls(db, mid, *parse_tls(conf, msg))
                    except Reject as e:
                        if n == 0 and str(e).startswith("no "):
                            continue
                        if n == 1 and str(e).startswith("no "):
                            raise Reject("no DMARC or TLS report found")
                        raise
                    if k != kind:
                        kind = k
                        db.execute("UPDATE messages SET kind=? WHERE id=?", (kind, mid))
                    break
            elif kind in ("certs", "alerts"):
                # a certificate notice is recognised by what it says, so one forwarded by hand to
                # the alerts address is filed the same way as one sent straight to the certs address
                certs = parse_cert_notice(msg)
                if certs:
                    detail = store_certs(db, mid, certs)
                    if kind != "certs":
                        kind = "certs"
                        db.execute("UPDATE messages SET kind=? WHERE id=?", (kind, mid))
                elif sender == "Cloudflare" and re.match(r"\[Confirmation\] CT monitoring enabled for [A-Za-z0-9.-]+$", row["subject"] or ""):
                    # Cloudflare's acknowledgement that a zone's notices now come to this address
                    detail = "Cloudflare confirmed certificate monitoring for " + row["subject"].rsplit(" ", 1)[-1]
                    kind = "certs"
                    db.execute("UPDATE messages SET kind=? WHERE id=?", (kind, mid))
                else:
                    detail = "stored, not a certificate notice" if kind == "certs" else "stored, no parser for this address yet"
            else:
                detail = "stored, no parser for this address yet"
            stored = keep(eml, "store/" + kind, name + ".eml")
            if forwarded:
                detail = "forwarded by Fastmail; " + detail
            if bad_sig:
                detail = BAD_SIG + detail
            db.execute("UPDATE messages SET detail=?, stored=? WHERE id=?", (detail, stored, mid))
        except Reject as e:
            stored = keep(eml, "quarantine", name + ".eml")
            db.execute("UPDATE messages SET disposition='quarantined: did not parse', detail=?, stored=? WHERE id=?",
                       (text(str(e), 200), stored, mid))
    db.commit()
    os.unlink(envf)
    return row["disposition"]


def main():
    with open(CONF) as f:
        conf = json.load(f)
    conf["own_domains"] = [d.lower() for d in conf["own_domains"]]
    try:
        with open(AUTH) as f:
            conf["sender_servers"] = json.load(f).get("report_senders", {})
    except (OSError, ValueError):
        conf["sender_servers"] = {}          # no list: badly signed reports are refused, as before
    db = sqlite3.connect(DB, timeout=30)
    db.executescript(SCHEMA)
    db.execute("PRAGMA foreign_keys=ON")
    names = sorted(n[:-5] for n in os.listdir(SPOOL_NEW) if n.endswith(".json"))[:BATCH]
    counts = {}
    for name in names:
        try:
            d = handle(conf, db, name)
        except Exception as e:                           # never let one message stop the rest
            db.rollback()
            d = "error: " + type(e).__name__
            for ext in (".eml", ".json"):
                try:
                    os.rename(os.path.join(SPOOL_NEW, name + ext),
                              os.path.join(BASE, "quarantine", name + ext + ".error"))
                except OSError:
                    pass
        counts[d] = counts.get(d, 0) + 1
    if counts:
        print("processed %d: %s" % (len(names), "; ".join("%s x%d" % kv for kv in sorted(counts.items()))))
    db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
