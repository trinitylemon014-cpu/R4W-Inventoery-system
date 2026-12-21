(function () {
  var cfg = document.getElementById('chatCfg').dataset, box = document.getElementById('msgs');
  var peer = box ? box.dataset.peer : '', after = 0, busy = false, key = 'chatNotified:' + cfg.uid;
  var bell = document.getElementById('notifyBtn'), canNotify = 'Notification' in window;
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js');

  bell.addEventListener('click', function () {
    if (!canNotify) return alert('This browser does not support notifications.');
    Notification.requestPermission().then(function (p) {
      alert(p === 'granted' ? 'Notifications are on for this device.' : 'Notifications are blocked. Allow them in your browser’s site settings.');
    });
  });

  function el(tag, cls, text) {
    var e = document.createElement(tag); e.className = cls; e.textContent = text; return e;
  }
  function notify(m) {
    if (!canNotify || Notification.permission !== 'granted' || !navigator.serviceWorker) return;
    navigator.serviceWorker.ready.then(function (r) {
      r.showNotification(m.peer === 'all' ? m.name + ' (Everyone)' : m.name,
        {body: m.text, icon: cfg.icon, tag: 'chat-' + m.id, data: '/chat?with=' + m.peer});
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
          if (peer === 'all' && !m.mine) b.appendChild(el('strong', '', m.name));
          b.appendChild(el('span', '', m.text));
          b.appendChild(el('small', '', m.time));
          box.appendChild(b); after = m.id; box.scrollTop = box.scrollHeight;
        });
        var total = 0;
        for (var p in d.unread) total += d.unread[p];
        bell.querySelector('.dot').hidden = !total;
        document.querySelectorAll('[data-unread]').forEach(function (s) {
          var n = d.unread[s.dataset.unread] || 0; s.textContent = n; s.hidden = !n;
        });
        var last = Number(localStorage.getItem(key) || 0);
        d.incoming.forEach(function (m) {
          if (m.id <= last) return;
          if (!(seen && m.peer === peer)) notify(m);
          localStorage.setItem(key, m.id);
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
