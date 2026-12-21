self.addEventListener('push', function (e) {
  var d = e.data.json();
  // Always show it: iPhones can cancel alerts for an app that receives pushes without showing them.
  e.waitUntil(self.registration.showNotification(d.title,
    {body: d.body, icon: '/static/images/favicon.png', tag: d.url, renotify: true, data: d.url}));
});
self.addEventListener('notificationclick', function (e) {
  e.notification.close();
  e.waitUntil(clients.openWindow(e.notification.data));
});
