(() => {
  const items = [...document.querySelectorAll('[data-demo-sensitive]')];
  const page = location.pathname.endsWith('/bank.html') ? 'bank' : 'chat';
  let connected = false;
  let covered = false;
  let inFlight = false;
  let timer = null;
  let start = 0;
  let elapsed = 0;
  let count = 0;
  function stop() {
    clearInterval(timer);
    timer = null;
  }
  function setCover(next, immediate = false) {
    if (next === covered && !(next && immediate && timer)) return;
    stop();
    covered = next;
    count = 0;
    elapsed = 0;
    items.forEach(item => item.removeAttribute('data-covered'));
    if (!next) return;
    start = performance.now();
    function step() {
      items[count].setAttribute('data-covered', 'true');
      count++;
      elapsed = Math.round(performance.now() - start);
      if (count === items.length) stop();
    }
    if (!items.length) return;
    if (immediate) {
      while (count < items.length) step();
    } else {
      step();
      if (count < items.length) timer = setInterval(step, 80);
    }
  }
  async function poll() {
    if (inFlight) return;
    inFlight = true;
    const params = new URLSearchParams({page, count, elapsed, running: timer ? 1 : 0});
    try {
      const response = await fetch(`http://127.0.0.1:8765/state?${params}`, {
        cache: 'no-store', signal: AbortSignal.timeout(1000)
      });
      if (!response.ok) throw new Error('unavailable');
      const state = await response.json();
      if (typeof state.covered !== 'boolean') throw new Error('invalid');
      connected = true;
      setCover(state.covered);
    } catch (_) {
      if (connected) setCover(true, true);
    } finally {
      inFlight = false;
    }
  }
  poll();
  setInterval(poll, 150);
})();
