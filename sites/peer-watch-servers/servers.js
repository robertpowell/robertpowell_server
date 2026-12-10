/* peer-watch /servers page (ROP-393 v.6; v.10 own tile). Reads status.json (peer-watch's web.json, written every
   2 minutes by root). Every value goes in with textContent: no innerHTML, no inline handlers. */
(function () {
  'use strict';
  var STALE_MIN = 6;

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) { e.className = cls; }
    if (text !== undefined && text !== null) { e.textContent = String(text); }
    return e;
  }
  function parse(s) { var d = s ? new Date(s) : null; return d && !isNaN(d) ? d : null; }
  function ukTime(d) {
    return d ? d.toLocaleString('en-GB', { timeZone: 'Europe/London', hour: '2-digit', minute: '2-digit',
                                           day: 'numeric', month: 'short' }) : '–';
  }
  function ago(d) {
    if (!d) { return '–'; }
    var m = Math.round((Date.now() - d.getTime()) / 60000);
    if (m < 1) { return 'just now'; }
    if (m < 60) { return m + ' min ago'; }
    var h = Math.floor(m / 60);
    return h < 48 ? h + ' h ' + (m % 60) + ' min ago' : Math.floor(h / 24) + ' days ago';
  }
  /* "2w 3d 4h", "3d 4h 10m", "4h 46m", "12m": the three largest units, so the detail shrinks as it grows */
  function rel(ms) {
    var m = Math.floor(ms / 60000);
    if (m < 1) { return 'just now'; }
    var parts = [['w', Math.floor(m / 10080)], ['d', Math.floor(m / 1440) % 7], ['h', Math.floor(m / 60) % 24], ['m', m % 60]];
    var i = 0;
    while (i < parts.length - 1 && parts[i][1] === 0) { i++; }
    return parts.slice(i, i + 3).map(function (p) { return p[1] + p[0]; }).join(' ') + ' ago';
  }
  /* Same order on every page (RoPo): ropo.uk, FFC, robertpowell.net */
  var ORDER = ['ropo', 'ffc', 'net'];
  function ordered(boxes) {
    return (boxes || []).slice().sort(function (a, b) { return ORDER.indexOf(a.id) - ORDER.indexOf(b.id); });
  }
  // v.9: the same facts for every box - this one's from its own run, a peer's from its self.json
  function facts(t, f, now) {
    var boot = parse(f.boot);
    row(t, 'Last booted', boot ? rel(now - boot.getTime()) : '–');
    row(t, 'Booted at', boot ? ukTime(boot) + ' UK' : '–');
    row(t, 'Kernel', f.kernel || '–');
    row(t, 'Load', f.load || '–');
    row(t, "Reboot manager's last entry", f.last_reboot || '–');
    row(t, 'peer-watch', f.version || '–');
  }

  function row(parent, label, value, cls) {
    var r = el('div', 'row');
    r.appendChild(el('span', null, label));
    r.appendChild(el('strong', cls || null, value));
    parent.appendChild(r);
  }
  function yesNo(v) { return v === true ? ['yes', 'yes'] : (v === false ? ['no', 'no'] : ['–', null]); }

  /* v.10: this box's own tile gets the same rows as a peer's. A box cannot test its own addresses or
     Tailscale ping from inside, so those rows come from how the OTHER boxes last reported seeing it
     (their self.json, fetched every 15 min): "yes" if every box that reported says yes, else
     "no (from X)". */
  function fromOthers(seen, pick) {
    var said = [], bad = [];
    (seen || []).forEach(function (s) {
      var v = s.view ? pick(s.view) : undefined;
      if (typeof v === 'boolean') { said.push(s.name); if (!v) { bad.push(s.name); } }
    });
    if (!said.length) { return ['–', null]; }
    return bad.length ? ['no (from ' + bad.join(', ') + ')', 'no'] : ['yes', 'yes'];
  }
  function seenState(s) {
    if (!s.view) { return [s.version ? 'not reported (it runs peer-watch ' + s.version + ')' : 'not reported yet', null]; }
    var when = s.at ? ' (' + ago(parse(s.at)) + ')' : '';
    if (!s.view.up) { return ['not answering' + when, 'no']; }
    if (s.view.partial) { return ['partly reachable' + when, 'warn']; }
    return ['answering' + when, 'yes'];
  }
  function selfRows(t, b) {
    (b.addrs || []).forEach(function (a) {
      var yn = fromOthers(b.seen_by, function (v) {
        var m = (v.addrs || []).filter(function (x) { return x.addr === a.addr; })[0];
        return m ? m.ok : undefined;
      });
      row(t, a.family, yn[0], yn[1]);
      t.appendChild(el('div', 'addr', a.addr));
    });
    var tp = fromOthers(b.seen_by, function (v) { return v.tsping; }), to = yesNo(b.ts_online);
    row(t, 'Tailscale ping', tp[0], tp[1]);
    row(t, 'Tailscale says online', to[0], to[1]);
    row(t, 'DigitalOcean', (b.do_status || '–') + (b.do_checked ? ' (' + ago(parse(b.do_checked)) + ')' : ''));
    (b.seen_by || []).forEach(function (s) {
      var st = seenState(s);
      row(t, 'Seen by ' + s.name, st[0], st[1]);
      if (s.view && s.view.up && s.view.partial) { t.appendChild(el('div', 'note', 'Not on: ' + s.view.partial.join(', '))); }
    });
  }

  function markNav() {
    var links = document.querySelectorAll('nav a[data-host]');
    for (var i = 0; i < links.length; i++) {
      if (links[i].getAttribute('data-host') === location.hostname) {
        links[i].setAttribute('aria-current', 'page');
      }
    }
  }

  function render(d) {
    var now = Date.now(), me = null, quietMap = {};
    (d.quiet || []).forEach(function (q) { quietMap[q.id] = q; });
    (d.boxes || []).forEach(function (b) { if (b.self) { me = b; } });
    var meName = me ? me.name : 'this box';
    document.getElementById('title').textContent = 'Servers, as ' + meName + ' sees them';
    document.title = 'Servers – ' + meName;
    document.getElementById('me').textContent = meName;
    var last = parse(d.last_run);
    document.getElementById('checked').textContent = 'Checked ' + ago(last) + ' (peer-watch ' + (d.version || '?') + ')';

    var banner = document.getElementById('banner');
    banner.className = 'banner';
    banner.hidden = true;
    if (!last || now - last.getTime() > STALE_MIN * 60000) {
      banner.textContent = 'peer-watch on ' + meName + ' has not run since ' + ukTime(last) +
        ' UK. What you see below is old. Check the other two pages.';
      banner.hidden = false;
    } else if (d.cannot_judge) {
      banner.classList.add('warn');
      banner.textContent = meName + ' cannot reach the other boxes or DigitalOcean: it may be the one cut off, so it sends no alerts. Check the other two pages.';
      banner.hidden = false;
    }

    var tiles = document.getElementById('tiles');
    tiles.textContent = '';
    ordered(d.boxes).forEach(function (b) {
      var q = quietMap[b.id], cls = 'tile', state;
      var t = el('article', null);
      var head = el('div', 'tile-head');
      head.appendChild(el('span', 'tile-name', b.name));
      if (b.self) { head.appendChild(el('span', 'tag', 'this box')); }
      t.appendChild(head);
      if (b.self) {
        // v.10: amber, like a peer's tile, when another box reports a path to this one failing
        if ((b.seen_by || []).some(function (s) { return s.view && (!s.view.up || s.view.partial); })) { cls += ' partial'; }
        t.appendChild(el('div', 'state', 'Up'));
        selfRows(t, b);
        facts(t, b, now);
      } else {
        if (!b.up) { cls += ' bad'; state = 'NOT ANSWERING since ' + ukTime(parse(b.down_since)) + ' UK'; }
        else if (b.partial) { cls += ' partial'; state = 'Partly reachable'; }
        else { state = 'Answering'; }
        if (q) { cls += ' quieted'; }
        t.appendChild(el('div', 'state', state));
        if (b.up && b.partial) {
          t.appendChild(el('div', 'note', 'Since ' + ukTime(parse(b.partial_since)) + ' UK, not on: ' + b.partial.join(', ')));
        }
        if (q) { t.appendChild(el('div', 'note', 'Quiet until ' + ukTime(parse(q.until)) + ' UK' + (q.by ? ' (by ' + q.by + ')' : ''))); }
        (b.addrs || []).forEach(function (a) {
          var yn = yesNo(a.ok);
          row(t, a.family, yn[0], yn[1]);
          t.appendChild(el('div', 'addr', a.addr));
        });
        var tp = yesNo(b.tsping), to = yesNo(b.ts_online);
        row(t, 'Tailscale ping', tp[0], tp[1]);
        row(t, 'Tailscale says online', to[0], to[1]);
        row(t, 'DigitalOcean', (b.do_status || '–') + (b.do_checked ? ' (' + ago(parse(b.do_checked)) + ')' : ''));
        row(t, 'Last answered', ago(parse(b.last_ok)));
        if (b.remote) {
          facts(t, b.remote, now);
          row(t, 'Details from', ago(parse(b.remote_at)));
        }
        if (b.remote_error) {
          t.appendChild(el('div', 'note', (b.remote ? 'Latest fetch of its details failed: ' : 'Its details are not available: ')
            + b.remote_error));
        } else if (!b.remote) {
          row(t, 'Details', 'not fetched yet');
        }
      }
      t.className = cls;
      tiles.appendChild(t);
    });

    var ql = document.getElementById('quiet');
    ql.textContent = '';
    if (!(d.quiet || []).length) { ql.appendChild(el('li', null, 'Nothing is quieted.')); }
    (d.quiet || []).forEach(function (q) {
      ql.appendChild(el('li', null, q.name + ': until ' + ukTime(parse(q.until)) + ' UK' + (q.by ? ' (by ' + q.by + ')' : '')));
    });
  }

  function load() {
    fetch('status.php', { cache: 'no-store', credentials: 'same-origin' })
      .then(function (r) {
        if (r.status === 401) { throw new Error('signed out - reload this page to sign in again'); }
        if (!r.ok) { throw new Error('HTTP ' + r.status); }
        return r.json();
      })
      .then(render)
      .catch(function (e) {
        var banner = document.getElementById('banner');
        banner.className = 'banner';
        banner.textContent = 'Could not read this box\'s status (' + e.message + '). Try one of the other two pages.';
        banner.hidden = false;
        document.getElementById('checked').textContent = 'Not loaded';
        var ql = document.getElementById('quiet');
        ql.textContent = '';
        ql.appendChild(el('li', null, 'Not known (status not loaded).'));
      });
  }

  document.addEventListener('DOMContentLoaded', function () {
    markNav();
    load();
    setInterval(load, 60000);
  });
}());
