self.addEventListener('push', function (e) {
  var d = e.data.json();
  e.waitUntil(clients.matchAll({type: 'window', includeUncontrolled: true}).then(function (list) {
    var reading = list.some(function (w) { return w.focused && w.url.endsWith(d.url); });
    if (reading) return;   // the chat is already open in front of the person
    return self.registration.showNotification(d.title,
      {body: d.body, icon: '/static/images/favicon.png', tag: d.url, renotify: true, data: d.url});
  }));
});
self.addEventListener('notificationclick', function (e) {
  e.notification.close();
  e.waitUntil(clients.openWindow(e.notification.data));
});
