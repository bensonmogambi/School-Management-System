// Offline mode for attendance and mark entry.
// Forms marked data-offline-kind are queued on this device when there is no connection, then posted when it returns.
(function () {
  const KEY = 'sms-offline-queue';
  const load = () => JSON.parse(localStorage.getItem(KEY) || '[]');
  const save = (q) => localStorage.setItem(KEY, JSON.stringify(q));

  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.register('/sw.js').catch(() => {});
  }

  function setOfflineClass() {
    document.body.classList.toggle('is-offline', !navigator.onLine);
  }

  function showPending() {
    const n = load().length;
    document.querySelectorAll('[data-pending]').forEach((el) => {
      el.textContent = n ? `${n} saved on this device, waiting to sync` : '';
    });
  }

  function queue(form) {
    const fields = {};
    new FormData(form).forEach((v, k) => { fields[k] = v; });
    const q = load();
    q.push({ url: form.action || location.href, fields, kind: form.dataset.offlineKind, savedAt: new Date().toISOString(),
             label: document.title });
    save(q);
    showPending();
    alert('No connection. Saved on this device; it will be sent automatically when you are back online.');
  }

  async function flush() {
    if (!navigator.onLine) return;
    let q = load();
    if (!q.length) return;
    const remaining = [];
    for (const item of q) {
      try {
        const body = new URLSearchParams(item.fields);
        const resp = await fetch(item.url, { method: 'POST', body, credentials: 'same-origin',
          headers: { 'Content-Type': 'application/x-www-form-urlencoded' } });
        if (!resp.ok || resp.url.includes('/accounts/login')) remaining.push(item);
      } catch (e) {
        remaining.push(item);
      }
    }
    save(remaining);
    showPending();
    if (remaining.length < q.length) {
      const sent = q.length - remaining.length;
      const note = document.createElement('div');
      note.className = 'messages';
      note.innerHTML = `<li class="success">Synced ${sent} offline submission(s).${remaining.length ? ` ${remaining.length} still waiting (sign in again if asked).` : ''}</li>`;
      const main = document.querySelector('.main');
      if (main) main.prepend(note);
    }
  }

  document.addEventListener('submit', (e) => {
    const form = e.target;
    if (!form.dataset || !form.dataset.offlineKind) return;
    if (!navigator.onLine) {
      e.preventDefault();
      queue(form);
    }
  });

  // Warm the cache for registers a teacher is likely to open offline.
  function precache() {
    if (!navigator.onLine) return;
    document.querySelectorAll('a[data-precache]').forEach((a) => fetch(a.href, { credentials: 'same-origin' }).catch(() => {}));
  }

  window.addEventListener('online', () => { setOfflineClass(); flush(); });
  window.addEventListener('offline', setOfflineClass);
  document.addEventListener('DOMContentLoaded', () => { setOfflineClass(); showPending(); flush(); precache(); });
})();
