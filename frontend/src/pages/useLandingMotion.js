import { useRef } from 'react';
import { useGSAP } from '@gsap/react';
import gsap from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import Lenis from 'lenis';

gsap.registerPlugin(useGSAP, ScrollTrigger);

function revealPage() {
  const intro = gsap.timeline({
    defaults: {
      duration: 0.62,
      ease: 'power2.out',
      clearProps: 'opacity,transform',
    },
  });
  intro
    .from('header .wrap', { y: -12, opacity: 0.35 }, 0)
    .from('.eyebrow, .hero h1 > *', { y: 18, opacity: 0, stagger: 0.105 }, 0.05)
    .from(
      '.hero > p, .hero > .row',
      { y: 12, opacity: 0.2, stagger: 0.09 },
      0.32,
    );

  // Start only on entry. Content has no hidden initial styles.
  function reveal(targets, trigger, stagger = 0) {
    gsap.from(targets, {
      scrollTrigger: { trigger, start: 'top 96%', once: true },
      immediateRender: false,
      y: 16,
      opacity: 0.15,
      ease: 'power2.out',
      duration: 0.62,
      stagger,
      clearProps: 'opacity,transform',
    });
  }
  reveal('.preview', '.preview');
  reveal('.sample .finding', '.sample .finding');
  gsap.from('.sample mark', {
    backgroundColor: 'transparent',
    duration: 0.65,
    ease: 'power1.out',
    immediateRender: false,
    clearProps: 'backgroundColor',
    scrollTrigger: { trigger: '.sample mark', start: 'top 96%', once: true },
  });
  for (const band of gsap.utils.toArray('.band')) {
    reveal(band.querySelectorAll('small, h2'), band, 0.09);
    const cards = band.querySelector('.three');
    if (cards)
      reveal(cards.children, cards, band.id === 'how-it-works' ? 0.14 : 0.1);
  }
}

export function useLandingMotion() {
  const page = useRef(null);
  useGSAP(
    () => {
      if (!window.matchMedia) return;
      const preference = window.matchMedia('(prefers-reduced-motion: reduce)');
      let dispose;
      function sync() {
        dispose?.();
        dispose = undefined;
        if (preference.matches) return;

        const effects = gsap.context(() => {}, page);
        let lenis;
        const tick = (seconds) => lenis.raf(seconds * 1000);
        dispose = () => {
          gsap.ticker.remove(tick);
          lenis?.destroy();
          effects.revert();
        };
        try {
          effects.add(revealPage);
          lenis = new Lenis({
            autoRaf: false,
            lerp: 0.15,
            anchors: true,
            syncTouch: false,
            prevent: (node) =>
              node.matches?.(
                'dialog, [role="dialog"], iframe, embed, object, [data-lenis-prevent]',
              ),
          });
          lenis.on('scroll', ScrollTrigger.update);
          gsap.ticker.add(tick);
        } catch (error) {
          dispose();
          dispose = undefined;
          console.warn('Landing motion unavailable', error);
        }
      }
      sync();
      preference.addEventListener('change', sync);
      return () => {
        preference.removeEventListener('change', sync);
        dispose?.();
      };
    },
    { scope: page },
  );
  return page;
}
