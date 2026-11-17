const REVEAL_SELECTOR = [
  '.main-content .panel',
  '.main-content .kpi-card',
  '.main-content .session-card',
  '.main-content .infra-card',
  '.main-content .v-schema-field',
  '.main-content .metric-card',
  '.main-content .v-pos-kpi-card',
].join(', ');

/**
 * Attaches one-shot viewport reveal transitions to below-the-fold cards inside `.main-content`.
 * Elements already visible on mount stay visible immediately; reduced-motion users skip motion.
 */
export function setupScrollReveal(): () => void {
  if (typeof window === 'undefined' || typeof IntersectionObserver === 'undefined') {
    return () => {};
  }

  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    return () => {};
  }

  const elements = Array.from(document.querySelectorAll<HTMLElement>(REVEAL_SELECTOR));
  const viewportCutoff = window.innerHeight * 0.94;
  const toObserve: HTMLElement[] = [];

  for (const el of elements) {
    el.classList.remove('v-scroll-reveal', 'is-revealed');
    el.style.transitionDelay = '';
    const rect = el.getBoundingClientRect();
    if (rect.top > viewportCutoff) {
      el.classList.add('v-scroll-reveal');
      toObserve.push(el);
    }
  }

  if (toObserve.length === 0) {
    return () => {};
  }

  const observer = new IntersectionObserver(
    (entries) => {
      let batchIdx = 0;
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        const target = entry.target as HTMLElement;
        target.style.transitionDelay = `${Math.min(batchIdx * 40, 160)}ms`;
        batchIdx++;
        requestAnimationFrame(() => {
          target.classList.add('is-revealed');
        });
        observer.unobserve(target);
      }
    },
    {
      threshold: 0.06,
      rootMargin: '0px 0px -24px 0px',
    }
  );

  for (const el of toObserve) {
    observer.observe(el);
  }

  return () => observer.disconnect();
}
