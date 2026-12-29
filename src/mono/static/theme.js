// Runs before the page is drawn, so it never flashes in the other colours. The choice is kept in this browser only: a phone may want another than the computer.
try { const t = localStorage.getItem('theme'); if (t === 'light' || t === 'dark') document.documentElement.dataset.theme = t } catch { /* the system decides */ }
