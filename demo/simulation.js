(() => {
  const storageKey = 'ghostscreen-demo-cover-v1';
  const button = document.querySelector('[data-simulation-toggle]');
  let enabled = false;

  function render() {
    document.body.dataset.demoCover = enabled ? 'on' : 'off';
    button.textContent = enabled ? 'Cover: ON' : 'Cover: OFF';
    button.setAttribute('aria-pressed', String(enabled));
  }

  function toggle() {
    enabled = !enabled;
    render();
    try { localStorage.setItem(storageKey, enabled ? 'on' : 'off'); } catch (_) {}
  }

  try { enabled = localStorage.getItem(storageKey) === 'on'; } catch (_) {}
  button.addEventListener('click', toggle);
  document.addEventListener('keydown', (event) => {
    const target = event.target;
    if (event.repeat || event.ctrlKey || event.altKey || event.metaKey ||
        target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName)) return;
    if (event.key.toLowerCase() === 's') {
      event.preventDefault();
      toggle();
    }
  });
  window.addEventListener('storage', (event) => {
    if (event.key === storageKey) {
      enabled = event.newValue === 'on';
      render();
    }
  });
  render();
})();
