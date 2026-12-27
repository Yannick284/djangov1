// Chronomètre basé sur l'horloge : il reste juste si le téléphone se verrouille.
(() => {
  const form = document.getElementById('breast');
  const key = form.dataset.key;
  const empty = () => ({ L: 0, R: 0, side: '', since: 0, first: '', start: 0 });
  let s = empty();
  try { s = JSON.parse(localStorage.getItem(key)) || s; } catch (e) {}
  const save = () => { try { localStorage.setItem(key, JSON.stringify(s)); } catch (e) {} };
  const ms = (side) => s[side] + (s.side === side ? Date.now() - s.since : 0);
  const secs = (side) => Math.floor(ms(side) / 1000);
  const fmt = (n) => Math.floor(n / 60) + ':' + String(n % 60).padStart(2, '0');
  const draw = () => {
    document.getElementById('left').textContent = fmt(secs('L'));
    document.getElementById('right').textContent = fmt(secs('R'));
    document.getElementById('total').textContent = fmt(secs('L') + secs('R'));
    document.querySelectorAll('.side').forEach((b) => b.setAttribute('aria-pressed', b.dataset.side === s.side));
  };
  const pause = () => { if (s.side) { s[s.side] = ms(s.side); s.side = ''; } };
  document.querySelectorAll('.side').forEach((button) => button.addEventListener('click', () => {
    const side = button.dataset.side;
    const wasRunning = s.side === side;
    pause();
    if (!wasRunning) {
      s.side = side; s.since = Date.now();
      s.first = s.first || side; s.start = s.start || Date.now();
    }
    save(); draw();
  }));
  document.getElementById('reset').addEventListener('click', () => {
    if (confirm('Remettre le chronomètre à zéro ?')) { s = empty(); save(); draw(); }
  });
  form.addEventListener('submit', (event) => {
    pause(); save(); draw();
    if (!s.first) { event.preventDefault(); return; }
    form.elements.left.value = secs('L');
    form.elements.right.value = secs('R');
    form.elements.first_side.value = s.first;
    form.elements.elapsed.value = Math.floor((Date.now() - s.start) / 1000);
  });
  draw(); setInterval(draw, 500);
})();
