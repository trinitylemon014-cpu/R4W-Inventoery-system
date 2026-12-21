self.addEventListener('notificationclick', function (e) {
  e.notification.close();
  e.waitUntil(clients.matchAll({type: 'window', includeUncontrolled: true}).then(function (list) {
    if (list.length) return list[0].focus().then(function (w) { return w.navigate(e.notification.data); });
    return clients.openWindow(e.notification.data);
  }));
});
