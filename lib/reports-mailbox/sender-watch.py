#!/usr/bin/python3 -I
"""reports-mailbox watcher: names the servers that sent as our domains, alerts on a new forger,
and drafts abuse reports for RP to approve. Run as root; the only part with network access.

  sender-watch.py              the real run (does nothing unless the reports have changed)
  sender-watch.py --no-push    do everything except send the push alert
  sender-watch.py --force      run in full even if nothing has changed

Started by systemd (sender-watch.service) each time the report parser finishes, so an alert
follows a report within seconds. The parser also runs hourly, which retries a failed lookup or push.

What it does, in order:
  1. Looks up the name (reverse DNS) of every not-ours address the dashboard has not seen named,
     and saves it, so the sandboxed dashboard can tell forwarders and mail filters from forgers.
  2. Sends ONE push the first time a new forging server is seen (reports from the last few days
     only), and one if a retired server of ours is seen sending again.
  3. Runs abuse-draft.py for forging servers active in the window, once per server. Drafts only:
     nothing is ever sent from here.
  4. Lists the drafts for the dashboard.
Settings: "abuse", "relays", "former_servers" in /etc/reports-mailbox/config.json.
State: /var/lib/sender-watch/state.json. Output for the dashboard: /etc/reports-mailbox/sender-notes.json.
"""
import json, os, re, sqlite3, subprocess, sys, time, urllib.parse, urllib.request
sys.path.insert(0, "/usr/local/lib/reports-mailbox")
import senders, certcheck

CONF = "/etc/reports-mailbox/config.json"
DB = "/var/lib/reports-mailbox/reports.db"
STATE_DIR, STATE = "/var/lib/sender-watch", "/var/lib/sender-watch/state.json"
DRAFTS = "/root/abuse-drafts"
CREDS = "/etc/reboot-manager-pushover.env"
LOOKUPS_PER_RUN = 400


def log(msg):
    print(time.strftime("%Y-%m-%d %H:%M:%SZ", time.gmtime()), msg, flush=True)


def rdns(ip):
    try:
        out = subprocess.run(["dig", "+short", "+time=3", "+tries=1", "-x", ip, "@1.1.1.1"],
                             capture_output=True, text=True, timeout=15).stdout.strip().splitlines()
        if any(l.startswith(";") for l in out):
            return None                  # dig printed an error, not an answer: try again next run
        out = [l for l in out if not l.rstrip(".").endswith(".arpa")] or out[-1:]   # skip delegation aliases
        name = out[-1].rstrip(".")[:200] if out else ""
        return "" if name.endswith(".arpa") else name
    except Exception:
        return None                      # lookup itself failed: try again next run


def pushover(title, message):
    try:
        creds = dict(l.strip().split("=", 1) for l in open(CREDS) if "=" in l and not l.startswith("#"))
        f = {"token": creds["PUSHOVER_TOKEN"].strip("'\""), "user": creds["PUSHOVER_USER"].strip("'\""),
             "title": title[:250], "message": message[:1000], "url": "https://reports.robertpowell.co/",
             "url_title": "Open the reports dashboard"}
        with urllib.request.urlopen("https://api.pushover.net/1/messages.json",
                                    data=urllib.parse.urlencode(f).encode(), timeout=20) as r:
            ok = json.load(r).get("status") == 1
        log("pushover %s: %s" % ("sent" if ok else "REJECTED", title))
        return ok
    except Exception as e:
        log("pushover FAILED (%s): %s" % (type(e).__name__, title))
        return False


def write_notes(notes, path=senders.NOTES):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(notes, f, indent=1, sort_keys=True)
    st = os.stat(CONF)
    os.chown(tmp, st.st_uid, st.st_gid)
    os.chmod(tmp, 0o640)
    os.replace(tmp, path)


def rerender():
    subprocess.run(["systemctl", "start", "--no-block", "reports-mailbox-process.service"], timeout=30)


def list_drafts():
    out = []
    if not os.path.isdir(DRAFTS):
        return out
    for name in sorted(os.listdir(DRAFTS), reverse=True)[:40]:
        folder = os.path.join(DRAFTS, name)
        try:
            head = open(os.path.join(folder, "report.txt")).read(1500)
            lines = sum(1 for _ in open(os.path.join(folder, "evidence.csv"))) - 1
        except OSError:
            continue
        get = lambda k: (re.search(r"^%s:\s*(.+)$" % k, head, re.M) or [None, ""])[1].strip()
        status = "sample" if name.startswith("SAMPLE") else ("sent" if os.path.exists(os.path.join(folder, "SENT")) else "waiting")
        if get("To").startswith("NO-ABUSE"):
            status = "no address"
        out.append({"folder": name, "to": get("To"), "subject": get("Subject"), "evidence_lines": lines,
                    "created": int(os.path.getmtime(os.path.join(folder, "report.txt"))), "status": status})
    return out


def main():
    push = "--no-push" not in sys.argv[1:]
    conf = json.load(open(CONF))
    ab = conf.get("abuse", {})
    now = int(time.time())
    notes = senders.load_json(senders.NOTES, {})
    ptr = notes.setdefault("ptr", {})
    auth = senders.load_authorised()
    if auth is None:
        log("no list of our own servers yet (authorised.json); nothing done")
        return 1
    db = sqlite3.connect("file:%s?mode=ro" % DB, uri=True, timeout=30)
    # Started after every parser run. Nothing new in the reports and nothing left over from last
    # time (a failed lookup or push) means there is nothing to do: refresh the drafts list and stop.
    sig = list(db.execute("SELECT count(*), coalesce(max(id),0) FROM dmarc_rows").fetchone()) + list(
        db.execute("SELECT count(*), coalesce(max(id),0) FROM cert_alerts").fetchone()) + list(
        db.execute("SELECT count(*), coalesce(max(id),0) FROM messages WHERE " + senders.UNEXPECTED).fetchone())
    before = json.dumps([notes.get("ptr"), notes.get("drafts")], sort_keys=True)
    prev = senders.load_json(STATE, {})
    last_full = prev.get("last_full", 0)
    if prev.get("seen_rows") == sig and not prev.get("pending") and "--force" not in sys.argv[1:] and now - last_full < 6 * 3600:
        db.close()
        drafts = list_drafts()
        if drafts != notes.get("drafts"):
            notes["drafts"] = drafts
            write_notes(notes)
            rerender()
        return 0
    rows = db.execute(
        "SELECT r.domain, w.source_ip, coalesce(w.count,0), coalesce(w.dkim,''), coalesce(w.disposition,'?'), r.org, "
        "r.date_begin, r.date_end, coalesce(w.spf,'') FROM dmarc_rows w JOIN dmarc_reports r ON r.id=w.report "
        "WHERE r.date_begin>?", (now - 400 * 86400,)).fetchall()
    last_seen = {k: v or 0 for k, v in db.execute(
        "SELECT kind, max(received) FROM messages WHERE disposition='accepted' GROUP BY kind")}
    dmarc_last = {k: v or 0 for k, v in db.execute(
        "SELECT r.domain, max(m.received) FROM dmarc_reports r JOIN messages m ON m.id=r.message_id GROUP BY r.domain")}
    seen_id = prev.get("unexpected_seen")
    if seen_id is None:                  # first run with this check: start from now, no alert for old mail
        seen_id = db.execute("SELECT coalesce(max(id),0) FROM messages").fetchone()[0]
    odd = db.execute("SELECT id, from_addr, rcpt, disposition, detail, subject FROM messages WHERE id>? AND "
                     + senders.UNEXPECTED + " ORDER BY id", (seen_id,)).fetchall()
    certs = db.execute("SELECT c.id, c.zone, c.log_date, c.issuer, c.not_before, c.not_after, c.names, m.received "
                       "FROM cert_alerts c JOIN messages m ON m.id=c.message_id WHERE m.received>?", (now - 30 * 86400,)).fetchall()
    db.close()

    # 0. certificate notices from Cloudflare: ours, or not?
    cnotes = certcheck.load()
    cert_changed, cert_pending, cert_todo = certcheck.check(certs, cnotes, now)
    if cert_todo:
        byid = {str(c[0]): c for c in certs}
        lines = ["%s (%s): %s" % (byid[k][1] if k in byid else "?", ", ".join(json.loads(byid[k][6]))[:120] if k in byid else "",
                                  cnotes["verdicts"][k]["how"]) for k in cert_todo[:5]]
        title = "Reports: %d unexpected certificate%s for our domains" % (len(cert_todo), "" if len(cert_todo) == 1 else "s")
        if not push or pushover(title, "\n".join(lines)):
            cnotes["pushed"] += cert_todo
            cert_changed = True
        else:
            cert_pending = True
    if cert_changed:
        write_notes(cnotes, certcheck.NOTES)
        log("certificates: %d notice(s) on record, %d problem(s), %d not confirmed yet" % (
            len(certs), sum(1 for x in cnotes["verdicts"].values() if x["v"] == "problem"),
            sum(1 for x in cnotes["verdicts"].values() if x["v"] == "pending")))

    # 0b. silence: an expected arrival that has stopped. Since 2026-12-17 the reports mailbox is the
    # ONLY address in every domain's DMARC and TLS-RPT record, so a domain's DMARC reports going quiet
    # is pushed too (one push for all the domains that have just gone quiet, not one each).
    silent = state_silent = senders.load_json(STATE, {}).get("silent", {})
    quiet = []
    for x in conf.get("expected", []):
        if x.get("kind") == "dmarc":
            last = dmarc_last.get(x["domain"], 0)
        elif x.get("kind") in ("certs", "alerts"):
            last = last_seen.get(x["kind"], 0)
        else:
            continue
        last = max(last, x.get("since", 0))
        late = now - last > x["every_hours"] * 3600
        if late and x["name"] not in silent:
            if x["kind"] == "dmarc":
                quiet.append((x, last))
            elif not push or pushover("Reports: nothing received - " + x["name"],
                                      "Expected at least every %d hours; the last one was %d hours ago."
                                      % (x["every_hours"], (now - last) // 3600)):
                silent[x["name"]] = now
                log("silence alert: %s" % x["name"])
        elif not late:
            silent.pop(x["name"], None)
    if quiet:
        title = "Reports: no DMARC report for %d domain%s" % (len(quiet), "" if len(quiet) == 1 else "s")
        lines = ["%s: last one %d hours ago (expected every %d)" % (x["domain"], (now - last) // 3600, x["every_hours"])
                 for x, last in quiet[:12]]
        if not push or pushover(title, "\n".join(lines)):
            for x, last in quiet:
                silent[x["name"]] = now
            log("silence alert: DMARC reports stopped for " + ", ".join(x["domain"] for x, last in quiet))

    # 0c. mail that is not one of the reports this mailbox exists for. One push for the batch, and at
    # most one an hour, so a burst of junk cannot become a burst of alerts (the rest waits for the next run).
    odd_pending = False
    if odd:
        if now - prev.get("unexpected_pushed", 0) < 3600:
            odd_pending = True
        else:
            lines = ["%s -> %s: %s (%s)" % (f or "no sender", (r or "?").split("@")[0][:24],
                                           (d if d.startswith(("dropped", "quarantined")) else (det or d)).replace("dropped: ", "")[:50],
                                           (subj or "no subject")[:50]) for _, f, r, d, det, subj in odd[:5]]
            more = "" if len(odd) <= 5 else "\n+ %d more on the dashboard" % (len(odd) - 5)
            title = "Reports: %d unexpected message%s received" % (len(odd), "" if len(odd) == 1 else "s")
            if not push or pushover(title, "\n".join(lines) + more):
                seen_id = odd[-1][0]
                prev["unexpected_pushed"] = now
                log("unexpected mail: %d message(s) alerted" % len(odd))
            else:
                odd_pending = True

    # 1. names
    want = []
    for dom, ip, n, dk, disp, org, t0, t1, _sp in sorted(rows, key=lambda r: -r[6]):
        if ip not in ptr and ip not in want and not senders.is_ours(auth, dom, ip):
            want.append(ip)
    looked = 0
    tries = notes.setdefault("tries", {})
    for ip in want[:LOOKUPS_PER_RUN]:
        name = rdns(ip)
        if name is None:                 # no answer at all: three tries, then recorded as having no name
            tries[ip] = tries.get(ip, 0) + 1
            if tries[ip] < 3:
                continue
            name = ""
        tries.pop(ip, None)
        ptr[ip] = name
        looked += 1
    notes["checked"] = now
    write_notes(notes)
    pending = len(want) > looked

    # 2. sort, then alert on anything new
    sorter = senders.Sorter(conf)
    seen = {}
    halves = {}      # our own servers' mail that passed on one check only (delivered, so nothing else flags it)
    for dom, ip, n, dk, disp, org, t0, t1, sp in rows:
        kind, label = sorter.kind(dom, ip, dk == "pass", t0)
        if kind == "ours" and sorter.auth is not None and senders.half_failed(dk, sp):
            h = halves.setdefault("%s %s %s" % (dom, ip, senders.half_failed(dk, sp)), {"n": 0, "last": t1})
            h["n"] += n
            h["last"] = max(h["last"], t1)
        if kind not in ("forger", "former_late") or ip not in ptr and kind == "forger":
            continue                      # an address not yet named is left for the next run
        s = seen.setdefault((kind, ip), {"doms": set(), "n": 0, "first": t0, "last": t1, "did": {}, "label": label})
        s["doms"].add(dom)
        s["n"] += n
        s["did"][disp] = s["did"].get(disp, 0) + n
        s["first"], s["last"] = min(s["first"], t0), max(s["last"], t1)
    first_run = not os.path.exists(STATE)
    state = senders.load_json(STATE, {"alerted": {}, "drafted": {}})
    recent = now - ab.get("alert_within_days", 7) * 86400
    fresh = [(k, s) for k, s in seen.items() if s["last"] >= recent and "%s %s" % k not in state["alerted"]]
    if fresh and not first_run:
        did = {"reject": "rejected", "quarantine": "sent to spam", "none": "DELIVERED"}
        lines = []
        for (kind, ip), s in sorted(fresh, key=lambda x: -x[1]["n"])[:6]:
            what = "RETIRED SERVER SENDING" if kind == "former_late" else (sorter.name(ip) or "no name")
            lines.append("%s as %s: %d msg, %s (%s)" % (ip, ", ".join(sorted(s["doms"])), s["n"],
                         ", ".join("%s %d" % (did.get(a, a), c) for a, c in s["did"].items()), what))
        more = "" if len(fresh) <= 6 else "\n+ %d more on the dashboard" % (len(fresh) - 6)
        title = "Reports: %d new server%s sending as our domains" % (len(fresh), "" if len(fresh) == 1 else "s")
        if not push or pushover(title, "\n".join(lines) + more):
            for k, _ in fresh:
                state["alerted"]["%s %s" % k] = now
        else:
            pending = True
    elif first_run:
        for k, s in seen.items():
            state["alerted"]["%s %s" % k] = now       # first run: learn what is already known, no alert

    # 2b. our own servers failing one check: one push per (domain, server, check). A case that
    # goes quiet for 14 days and then comes back alerts again. The first run with this check
    # learns what is already on record without alerting.
    learning = "half" not in state
    known = state.setdefault("half", {})
    fresh_half = []
    for key, h in halves.items():
        if h["last"] < recent:
            continue
        if not learning and h["last"] - known.get(key, 0) > 14 * 86400:
            fresh_half.append((key, h))
        else:
            known[key] = max(known.get(key, 0), h["last"])
    if fresh_half:
        lines = []
        for key, h in sorted(fresh_half, key=lambda x: -x[1]["n"])[:6]:
            dom, ip, what = key.split(" ", 2)
            lines.append("%s from %s (%s): %s failed, %d msg, still delivered" % (dom, ip, sorter.name(ip) or "our server", what, h["n"]))
        title = "Reports: our own mail is failing one check (%d case%s)" % (len(fresh_half), "" if len(fresh_half) == 1 else "s")
        if not push or pushover(title, "\n".join(lines)):
            for key, h in fresh_half:
                known[key] = h["last"]
        else:
            pending = True

    # 3. drafts for forgers active in the window (once per server)
    window = now - ab.get("window_days", 14) * 86400
    todo = sorted(ip for (kind, ip), s in seen.items() if kind == "forger" and s["last"] >= window and ip not in state["drafted"])
    if todo and not first_run:
        cmd = ["/usr/local/lib/reports-mailbox/abuse-draft.py", "--days", str(ab.get("window_days", 14)),
               "--min", str(ab.get("min_messages", 5)), "--min-days", str(ab.get("min_days", 2))]
        for ip in todo[:60]:
            cmd += ["--ip", ip]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=1200)
        log("drafting for %d server(s): %s" % (len(todo), (r.stdout.strip().splitlines() or ["no output"])[-1]))
        for ip in todo[:60]:
            state["drafted"][ip] = now
    elif first_run:
        for (kind, ip), s in seen.items():
            if kind == "forger":
                state["drafted"][ip] = now

    state["silent"], state["last_full"] = silent, now
    state["unexpected_seen"], state["unexpected_pushed"] = seen_id, prev.get("unexpected_pushed", 0)
    state["seen_rows"], state["pending"] = sig, pending or cert_pending or odd_pending
    os.makedirs(STATE_DIR, mode=0o700, exist_ok=True)
    with open(STATE + ".tmp", "w") as f:
        json.dump(state, f)
    os.replace(STATE + ".tmp", STATE)

    # 4. drafts list for the dashboard
    notes = senders.load_json(senders.NOTES, notes)
    notes["drafts"] = list_drafts()
    write_notes(notes)
    if cert_changed or json.dumps([notes.get("ptr"), notes.get("drafts")], sort_keys=True) != before:
        rerender()                       # new names or drafts: rebuild the dashboard now, not in an hour
    waiting = sum(1 for d in notes["drafts"] if d["status"] == "waiting")
    log("ok: %d names looked up (%d still to do), %d forging servers on record, %d new, %d draft(s) waiting%s"
        % (looked, max(0, len(want) - LOOKUPS_PER_RUN), sum(1 for k in seen if k[0] == "forger"), len(fresh),
           waiting, " (first run: learned the existing ones, no alert)" if first_run else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
