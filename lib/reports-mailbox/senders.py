"""reports-mailbox: one place that decides what a sending server is.

Used by the dashboard (sandboxed, no network), the abuse-report drafter and the hourly watcher,
so all three always agree. Nothing here touches the network; server names come from the
watcher's saved lookups (sender-notes.json).

Every reported sending address falls into exactly one kind:
  ours          on the domain's own list of allowed servers (its SPF record)
  forwarded     not ours, but the mail still carried our valid signature: genuine mail passed on
  former        a server we used to send from, during the time it was ours
  former_late   that same server, sending after we retired it
  testing       our own test mail, listed by hand in config.json "explained" (domain, addresses, dates)
  forwarder     a known forwarding service passing on mail of ours that was not signed
  filter        a recipient's own mail-security filter that re-sent our mail and broke the signature
  forger        everything else: someone sending as our domain
"""
import ipaddress, json, time
from datetime import datetime, timezone

AUTH = "/etc/reports-mailbox/authorised.json"       # written daily by spf-snapshot.py
NOTES = "/etc/reports-mailbox/sender-notes.json"    # written by sender-watch.py: server names, drafts
OWN_FAILED = ("former", "former_late", "forwarder", "filter", "testing")


def load_json(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def load_authorised():
    doms = load_json(AUTH, {}).get("domains")
    if doms is None:
        return None
    out = {}
    for d, nets in doms.items():
        out[d] = []
        for n in nets:
            try:
                out[d].append(ipaddress.ip_network(n, strict=False))
            except ValueError:
                pass
    return out


def is_ours(auth, domain, ip):
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(a.version == n.version and a in n for n in auth.get(domain, ()))


def half_failed(dkim, spf):
    """For mail from one of our own servers: which check failed, '' if both passed.
    Such mail still passes DMARC on the other check and is delivered, so nothing else flags it."""
    bad = [name for name, res in (("signature", dkim), ("SPF", spf)) if res != "pass"]
    return " and ".join(bad)


class Sorter:
    def __init__(self, conf):
        self.auth = load_authorised()
        self.notes = load_json(NOTES, {})
        self.ptr = self.notes.get("ptr", {})
        self.former = {}
        for f in conf.get("former_servers", []):
            until = int(datetime.strptime(f["until"], "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()) if f.get("until") else None
            self.former[f["ip"]] = (f.get("label", "former server"), until)
        day = lambda v: int(datetime.strptime(v, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())
        self.explained = [(e["domain"], set(e["ips"]), day(e["from"]), day(e["until"]), e["label"])
                          for e in conf.get("explained", [])]
        # Looked into by hand: shown amber, not red, for mail sent before "until". Anything later is new and red again.
        self.reviewed = [(e["domain"], set(e["ips"]), day(e["until"]), e.get("note", ""))
                         for e in conf.get("reviewed", [])]
        # Of those, the ones whose cause has been fixed ("fixed": the day of the fix): shown green, not amber.
        self.fixed = [(e["domain"], set(e["ips"]), day(e["until"]), day(e["fixed"]))
                      for e in conf.get("reviewed", []) if e.get("fixed")]
        self.relays = [(r["suffix"].lower(), r["kind"], r["label"]) for r in conf.get("relays", [])]

    def name(self, ip):
        return self.ptr.get(ip, "")

    def looked_at(self, domain, ip, when):
        """True if RP has had this address looked into and the mail was sent before the review's cut-off."""
        return any(domain == d and ip in ips and when < until for d, ips, until, _ in self.reviewed)

    def fixed_on(self, domain, ip, when):
        """The day the cause was fixed, for mail covered by a review marked fixed; None otherwise."""
        return max((fixed for d, ips, until, fixed in self.fixed if domain == d and ip in ips and when < until), default=None)

    def kind(self, domain, ip, dkim_pass, when):
        """-> (kind, label). label is a short description for the dashboard, '' if none."""
        if self.auth is None or is_ours(self.auth, domain, ip):
            return "ours", ""
        for d, ips, start, end, label in self.explained:
            if domain == d and ip in ips and start <= when < end:
                return "testing", label
        if ip in self.former:
            label, until = self.former[ip]
            if until is None or when < until:
                return "former", label
            return "former_late", label + ", sending after it was retired"
        if dkim_pass:
            return "forwarded", ""
        name = self.name(ip).lower()
        for suffix, kind, label in self.relays:
            if name == suffix or name.endswith("." + suffix):
                return kind, label
        return "forger", ""


# Mail that reached the mailbox and is NOT one of the reports it exists for: sent to an address that
# does not exist, from a sender that could not be proved, unreadable (quarantined), or accepted at a
# real address but not something the box knows how to read. The box's own heartbeat and files RP
# imported are not counted. Used by the dashboard and by the watcher's push alert, so they agree.
UNEXPECTED = ("client != 'import' AND (disposition LIKE 'dropped%' OR disposition LIKE 'quarantined%' OR "
              "(disposition = 'accepted' AND detail LIKE '%stored, no%' AND coalesce(subject,'') NOT LIKE '[HEARTBEAT]%'))")
