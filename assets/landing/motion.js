(() => {
  const root = document.querySelector('.st-key-public-landing');
  if (window.__pcLandingCleanup) window.__pcLandingCleanup();
  if (!root || !('IntersectionObserver' in window) || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  const frames = new Set();
  let active = true;
  const flip = root.querySelector('.pc-word-flip');
  const measureWords = () => {
    if (!active || !root.isConnected || !flip) return;
    const buying = flip.querySelector('.pc-flip-buy');
    const investing = flip.querySelector('.pc-flip-invest');
    if (!buying || !investing || !buying.offsetWidth || !investing.offsetWidth) return;
    // Measure natural layout widths after Inter loads, independent of the 3D
    // transforms. Animate the slot too, so the shorter word leaves no dead gap.
    flip.style.setProperty('--pc-buy-width', buying.offsetWidth + 'px');
    flip.style.setProperty('--pc-invest-width', investing.offsetWidth + 'px');
    flip.classList.add('pc-flip-ready');
  };
  if (document.fonts) document.fonts.ready.then(measureWords);
  else measureWords();
  window.addEventListener('resize', measureWords);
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
    active = false;
    window.removeEventListener('resize', measureWords);
    if (flip) {
      flip.classList.remove('pc-flip-ready');
      flip.style.removeProperty('--pc-buy-width');
      flip.style.removeProperty('--pc-invest-width');
    }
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
