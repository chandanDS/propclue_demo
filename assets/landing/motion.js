(() => {
  const root = document.querySelector('.st-key-public-landing');
  if (window.__pcLandingCleanup) window.__pcLandingCleanup();
  if (!root || !('IntersectionObserver' in window) || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  const frames = new Set();
  const schedule = (fn) => {
    const id = requestAnimationFrame((time) => { frames.delete(id); fn(time); });
    frames.add(id);
  };
  const observer = new IntersectionObserver(entries => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      const node = entry.target;
      node.classList.add('pc-visible');
      if (node.classList.contains('pc-count')) {
        const target = Number(node.dataset.count);
        if (Number.isFinite(target) && target >= 0) {
          const start = performance.now();
          const tick = now => {
            if (!node.isConnected) return;
            const progress = Math.min((now - start) / 3200, 1);
            const eased = 1 - Math.pow(1 - progress, 3);
            node.textContent = Math.round(target * eased).toLocaleString('en-IN');
            if (progress < 1) schedule(tick);
          };
          schedule(tick);
        }
      }
      observer.unobserve(node);
    }
  }, { threshold: 0.18 });
  const cleanup = () => {
    observer.disconnect();
    detached.disconnect();
    frames.forEach(cancelAnimationFrame);
    frames.clear();
    root.classList.remove('pc-motion-ready');
    root.querySelectorAll('.pc-count').forEach(node => { node.textContent = Number(node.dataset.count).toLocaleString('en-IN'); });
    if (window.__pcLandingCleanup === cleanup) delete window.__pcLandingCleanup;
  };
  const detached = new MutationObserver(() => { if (!root.isConnected) cleanup(); });
  detached.observe(document.body, { childList: true, subtree: true });
  root.querySelectorAll('.pc-reveal, .pc-count').forEach(node => observer.observe(node));
  root.classList.add('pc-motion-ready');
  window.__pcLandingCleanup = cleanup;
})();
