(() => {
  let connected = false;
  let covered = false;
  let inFlight = false;
  function render() {
    document.body.dataset.demoCover = covered ? 'on' : 'off';
  }
  async function poll() {
    if (inFlight) return;
    inFlight = true;
    try {
      const response = await fetch('http://127.0.0.1:8765/state', {
        cache: 'no-store', signal: AbortSignal.timeout(1000)
      });
      if (!response.ok) throw new Error('unavailable');
      const state = await response.json();
      if (typeof state.covered !== 'boolean') throw new Error('invalid');
      connected = true;
      covered = state.covered;
    } catch (_) {
      if (connected) covered = true;
    } finally {
      render();
      inFlight = false;
    }
  }
  render();
  poll();
  setInterval(poll, 150);
})();
