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
  function markDeleted(b) {
    b.classList.add('gone'); b.querySelector('span').textContent = 'This message was deleted';
  }
  if (box) {
    box.addEventListener('click', function (e) {
      var b = e.target.closest('.msg');
      if (!b) return;
      picked = b; menu.hidden = false;
      menu.querySelector('[data-scope=everyone]').hidden = !b.classList.contains('mine') || b.classList.contains('gone');
    });
    box.addEventListener('keydown', function (e) { if (e.key === 'Enter') e.target.click(); });
    menu.addEventListener('click', function (e) {
      var scope = e.target.dataset.scope;
      if (!scope) return;
      menu.hidden = true;
      if (scope === 'cancel') return;
      var target = picked, data = new FormData(document.getElementById('chatForm'));
      data.delete('text'); data.append('id', target.dataset.id); data.append('scope', scope);
      fetch('/chat/delete', {method: 'POST', body: data}).then(function (r) {
        if (!r.ok) throw 0;
        if (scope === 'me') target.remove(); else markDeleted(target);
      }).catch(function () { alert('Could not delete. Check your connection and try again.'); });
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
          b.dataset.id = m.id; b.tabIndex = 0;
          if (peer === 'all' && !m.mine) b.appendChild(el('strong', '', m.name));
          b.appendChild(el('span', '', m.text));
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
  var form = document.getElementById('chatForm');
  if (form) form.addEventListener('submit', function (e) {
    e.preventDefault();
    var input = form.elements.text, data = new FormData(form);
    if (!input.value.trim()) return;
    fetch('/chat/send', {method: 'POST', body: data}).then(function (r) {
      if (!r.ok) throw 0;
      input.value = ''; poll();
    }).catch(function () { alert('Message not sent. Refresh the page and try again.'); });
  });
  poll();
  setInterval(poll, 4000);
})();
