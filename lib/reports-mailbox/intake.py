#!/usr/bin/python3 -I
"""reports-mailbox intake: run by Postfix's pipe(8) as the unprivileged user reportsmail.

Does one thing: copies the message on stdin into the spool, with the envelope Postfix gave us.
It makes NO decisions and parses nothing; process.py (sandboxed, no network) does that.

Exit codes: 0 = taken (or deliberately discarded); 75 = temporary failure, Postfix retries later.
Nothing here ever causes a bounce to the sender.
"""
import json, os, secrets, sys, syslog, time

BASE = "/var/lib/reports-mailbox"
SPOOL_NEW, SPOOL_TMP = BASE + "/spool/new", BASE + "/spool/tmp"
SPOOL_CAP = 300 * 1024 * 1024      # stop taking mail if the unprocessed spool is this big
MSG_CAP = 16 * 1024 * 1024         # Postfix already limits size; second line of defence


def spool_bytes():
    total = 0
    for d in (SPOOL_NEW, SPOOL_TMP):
        with os.scandir(d) as it:
            for e in it:
                try:
                    total += e.stat().st_size
                except OSError:
                    pass
    return total


def main():
    syslog.openlog("reports-mailbox-intake", syslog.LOG_PID, syslog.LOG_MAIL)
    a = sys.argv[1:]
    if len(a) != 4:
        syslog.syslog(syslog.LOG_ERR, "wrong argument count %d" % len(a))
        return 75
    queue_id, client, sender, rcpt = (x[:320] for x in a)
    try:
        if spool_bytes() > SPOOL_CAP:
            syslog.syslog(syslog.LOG_WARNING, "spool over cap, discarding %s" % queue_id)
            sys.stdin.buffer.read()
            return 0
        name = "%d-%s" % (time.time_ns(), secrets.token_hex(6))
        tmp = os.path.join(SPOOL_TMP, name + ".eml")
        size = 0
        with open(tmp, "xb") as f:
            while True:
                chunk = sys.stdin.buffer.read(65536)
                if not chunk:
                    break
                size += len(chunk)
                if size > MSG_CAP:
                    break
                f.write(chunk)
            f.flush()
            os.fsync(f.fileno())
        if size > MSG_CAP:
            os.unlink(tmp)
            sys.stdin.buffer.read()
            syslog.syslog(syslog.LOG_WARNING, "oversize message discarded %s" % queue_id)
            return 0
        env = {"received": int(time.time()), "queue_id": queue_id, "client": client,
               "sender": sender, "rcpt": rcpt, "size": size}
        envtmp = os.path.join(SPOOL_TMP, name + ".json")
        with open(envtmp, "x") as f:
            json.dump(env, f)
            f.flush()
            os.fsync(f.fileno())
        # the .eml is renamed first; the processor only picks up a message once its .json exists
        os.rename(tmp, os.path.join(SPOOL_NEW, name + ".eml"))
        os.rename(envtmp, os.path.join(SPOOL_NEW, name + ".json"))
        return 0
    except Exception as e:                       # disk full etc: let Postfix retry
        syslog.syslog(syslog.LOG_ERR, "intake failed for %s: %s" % (queue_id, type(e).__name__))
        return 75


if __name__ == "__main__":
    sys.exit(main())
