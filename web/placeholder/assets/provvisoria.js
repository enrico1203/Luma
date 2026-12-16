// Controlla che /api raggiunga il backend. Nessuna dipendenza esterna.
fetch('/api/v1/health', { cache: 'no-store' })
  .then((r) => (r.ok ? 'raggiungibile' : 'risponde con errore ' + r.status))
  .catch(() => 'non raggiungibile')
  .then((testo) => {
    document.getElementById('stato').textContent = testo;
  });
