(function () {
  var cfg = document.getElementById('chatCfg').dataset, box = document.getElementById('msgs');
  var peer = box ? box.dataset.peer : '', after = 0, busy = false;
  var bell = document.getElementById('notifyBtn'), canNotify = 'Notification' in window;
  var ready = canNotify && 'serviceWorker' in navigator && 'PushManager' in window;

  function subscribe() {
    return navigator.serviceWorker.register('/sw.js').then(function () { return navigator.serviceWorker.ready; })
      .then(function (reg) {
        var raw = atob(cfg.key.replace(/-/g, '+').replace(/_/g, '/'));
        var bytes = Uint8Array.from(raw, function (c) { return c.charCodeAt(0); });
        return reg.pushManager.getSubscription().then(function (s) {
          var fresh = function () { return reg.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: bytes}); };
          if (!s) return fresh();
          if (String(new Uint8Array(s.options.applicationServerKey)) === String(bytes)) return s;
          return s.unsubscribe().then(fresh);   // the server's key changed
        });
      })
      .then(function (s) {
        var data = new FormData();
        data.append('_csrf', cfg.csrf); data.append('sub', JSON.stringify(s));
        return fetch('/chat/subscribe', {method: 'POST', body: data});
      })
      .then(function (r) { if (!r.ok) throw new Error('not saved'); });
  }
  if (ready && Notification.permission === 'granted') subscribe().catch(function () {});

  bell.addEventListener('click', function () {
    if (!ready) return alert('This browser cannot show notifications. On iPhone, add the app to your Home Screen and open it from there.');
    Notification.requestPermission().then(function (p) {
      if (p !== 'granted') return alert('Notifications are blocked. Allow them in your browser’s site settings.');
      subscribe().then(function () { alert('Notifications are on for this device.'); })
        .catch(function () { alert('Could not turn on notifications. Check your connection and try again.'); });
    });
  });

  function el(tag, cls, text) {
    var e = document.createElement(tag); e.className = cls; e.textContent = text; return e;
  }
  var menu = document.getElementById('msgMenu'), picked = null;
  var form = document.getElementById('chatForm'), bar = document.getElementById('replyBar');
  var note = document.getElementById('chatNote'), noteTimer = null, replyTo = null, skipClick = false;

  function markDeleted(b) {
    b.classList.add('gone'); b.querySelector('.txt').textContent = 'This message was deleted';
    var q = b.querySelector('.quote'); if (q) q.remove();
    quotesOf(b.dataset.id).forEach(function (x) { x.classList.add('muted'); x.querySelector('.qt').textContent = 'This message was deleted'; });
  }
  function quotesOf(id) { return box ? Array.prototype.slice.call(box.querySelectorAll('.quote[data-ref="' + id + '"]')) : []; }
  function showNote(text) {
    note.textContent = text; note.hidden = false; clearTimeout(noteTimer);
    noteTimer = setTimeout(function () { note.hidden = true; }, 2500);
  }
  function snippet(b) {
    var t = b.querySelector('.txt'), s = t ? t.textContent : '';
    return s.length > 100 ? s.slice(0, 100) + '…' : s;
  }
  function startReply(b) {
    if (!b || b.classList.contains('gone')) return;
    replyTo = b.dataset.id;
    bar.querySelector('strong').textContent = b.classList.contains('mine') ? 'You' : (b.dataset.name || '');
    bar.querySelector('span').textContent = snippet(b);
    bar.hidden = false; form.elements.text.focus();
  }
  function clearReply() { replyTo = null; if (bar) bar.hidden = true; }
  function jumpTo(id) {
    var t = box.querySelector('.msg[data-id="' + id + '"]');
    if (!t) return showNote('That message is no longer available here.');
    t.scrollIntoView({behavior: 'smooth', block: 'center'});
    t.classList.remove('flash'); void t.offsetWidth; t.classList.add('flash');
    setTimeout(function () { t.classList.remove('flash'); }, 1600);
  }
  function quoteEl(r) {
    var q = el('div', 'quote', ''); q.dataset.ref = String(parseInt(r.id, 10)); q.tabIndex = 0;
    q.setAttribute('role', 'button'); q.setAttribute('aria-label', 'Go to the original message');
    if (r.missing) { q.classList.add('muted'); q.appendChild(el('span', 'qt', 'Original message unavailable')); return q; }
    q.appendChild(el('strong', '', r.mine ? 'You' : r.name));
    q.appendChild(el('span', 'qt', r.deleted ? 'This message was deleted' : r.text));
    if (r.deleted) q.classList.add('muted');
    return q;
  }

  if (box) {
    box.addEventListener('click', function (e) {
      if (skipClick) { skipClick = false; return; }
      var q = e.target.closest('.quote');
      if (q) return jumpTo(q.dataset.ref);          // tap the quote: go to the original
      var b = e.target.closest('.msg');
      if (!b) return;
      picked = b; menu.hidden = false;
      menu.querySelector('[data-scope=reply]').hidden = b.classList.contains('gone');
      menu.querySelector('[data-scope=everyone]').hidden = !b.classList.contains('mine') || b.classList.contains('gone');
    });
    box.addEventListener('keydown', function (e) { if (e.key === 'Enter') e.target.click(); });
    menu.addEventListener('click', function (e) {
      var scope = e.target.closest('[data-scope]') && e.target.closest('[data-scope]').dataset.scope;
      if (!scope) return;
      menu.hidden = true;
      if (scope === 'cancel') return;
      if (scope === 'reply') return startReply(picked);
      var target = picked, data = new FormData(document.getElementById('chatForm'));
      data.delete('text'); data.delete('reply_to'); data.append('id', target.dataset.id); data.append('scope', scope);
      fetch('/chat/delete', {method: 'POST', body: data}).then(function (r) {
        if (!r.ok) throw 0;
        if (scope === 'me') target.remove(); else markDeleted(target);
      }).catch(function () { alert('Could not delete. Check your connection and try again.'); });
    });
    document.getElementById('replyX').addEventListener('click', clearReply);
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape') { clearReply(); menu.hidden = true; } });

    // Swipe a message to the right to reply (phones and tablets), like WhatsApp.
    var sw = null, sx = 0, sy = 0, dx = 0, moving = false;
    box.addEventListener('touchstart', function (e) {
      var b = e.target.closest('.msg');
      if (!b || e.touches.length !== 1) return;
      sw = b; sx = e.touches[0].clientX; sy = e.touches[0].clientY; dx = 0; moving = false;
    }, {passive: true});
    box.addEventListener('touchmove', function (e) {
      if (!sw) return;
      var x = e.touches[0].clientX - sx, y = e.touches[0].clientY - sy;
      if (!moving) {
        if (Math.abs(y) > 10 && Math.abs(y) > Math.abs(x)) { sw = null; return; }   // it is a scroll
        if (x > 10 && x > Math.abs(y)) moving = true; else return;
      }
      dx = Math.max(0, Math.min(x, 80)); sw.style.transition = 'none'; sw.style.transform = 'translateX(' + dx + 'px)';
    }, {passive: true});
    box.addEventListener('touchend', function () {
      if (!sw) return;
      var b = sw; sw = null; b.style.transition = ''; b.style.transform = '';
      if (moving && dx >= 56) { skipClick = true; setTimeout(function () { skipClick = false; }, 400); startReply(b); }
      moving = false;
    });
  }
  function poll() {
    if (busy) return;
    busy = true;
    var seen = document.visibilityState === 'visible' ? 1 : 0;
    fetch('/chat/poll?with=' + encodeURIComponent(peer) + '&after=' + after + '&seen=' + seen)
      .then(function (r) { return r.json(); })
      .then(function (d) {
        d.messages.forEach(function (m) {
          var b = el('div', 'msg' + (m.mine ? ' mine' : ''), '');
          b.dataset.id = m.id; b.dataset.name = m.name; b.tabIndex = 0;
          if (peer === 'all' && !m.mine) b.appendChild(el('strong', '', m.name));
          if (m.reply && !m.deleted) b.appendChild(quoteEl(m.reply));
          b.appendChild(el('span', 'txt', m.text));
          b.appendChild(el('small', '', m.time));
          if (m.deleted) markDeleted(b);
          box.appendChild(b); after = m.id; box.scrollTop = box.scrollHeight;
        });
        if (box) {
          d.deleted.concat(d.hidden).forEach(function (id) {
            var b = box.querySelector('[data-id="' + id + '"]');
            if (!b) return;
            if (d.hidden.indexOf(id) > -1) b.remove(); else markDeleted(b);
          });
        }
        var total = 0;
        for (var p in d.unread) total += d.unread[p];
        bell.querySelector('.dot').hidden = !total;
        document.querySelectorAll('[data-unread]').forEach(function (s) {
          var n = d.unread[s.dataset.unread] || 0; s.textContent = n; s.hidden = !n;
        });
      })
      .catch(function () {})
      .finally(function () { busy = false; });
  }
  if (form) form.addEventListener('submit', function (e) {
    e.preventDefault();
    var input = form.elements.text, data = new FormData(form);
    if (!input.value.trim()) return;
    if (replyTo) data.append('reply_to', replyTo);
    fetch('/chat/send', {method: 'POST', body: data}).then(function (r) {
      if (!r.ok) throw 0;
      input.value = ''; clearReply(); poll();
    }).catch(function () { alert('Message not sent. Refresh the page and try again.'); });
  });
  poll();
  setInterval(poll, 4000);
})();
