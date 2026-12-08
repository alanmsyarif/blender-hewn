(() => {
  'use strict';

  // Mobile navigation drawer
  const menuBtn = document.getElementById('menu-btn');
  const navLinks = document.getElementById('nav-links');
  if (menuBtn && navLinks) {
    menuBtn.addEventListener('click', () => {
      const open = navLinks.getAttribute('data-open') === 'true';
      navLinks.setAttribute('data-open', String(!open));
      menuBtn.setAttribute('aria-expanded', String(!open));
    });
  }

  // Mobile docs table-of-contents toggle
  const tocBtn = document.getElementById('toc-toggle');
  const tocNav = document.getElementById('toc-nav');
  if (tocBtn && tocNav) {
    const syncToc = () => {
      const narrow = window.matchMedia('(max-width: 1080px)').matches;
      if (!narrow) {
        tocNav.setAttribute('data-collapsed', 'false');
        tocBtn.setAttribute('aria-expanded', 'true');
      } else if (!tocBtn.dataset.userToggled) {
        tocNav.setAttribute('data-collapsed', 'true');
        tocBtn.setAttribute('aria-expanded', 'false');
      }
    };
    syncToc();
    window.addEventListener('resize', syncToc);
    tocBtn.addEventListener('click', () => {
      tocBtn.dataset.userToggled = '1';
      const collapsed = tocNav.getAttribute('data-collapsed') === 'true';
      tocNav.setAttribute('data-collapsed', String(!collapsed));
      tocBtn.setAttribute('aria-expanded', String(collapsed));
    });
    tocNav.querySelectorAll('a').forEach((link) => {
      link.addEventListener('click', () => {
        if (window.matchMedia('(max-width: 1080px)').matches) {
          tocNav.setAttribute('data-collapsed', 'true');
          tocBtn.setAttribute('aria-expanded', 'false');
        }
      });
    });
  }

  // Interactive hero comparison plate
  const compare = document.getElementById('compare');
  const slider = document.getElementById('slider');
  if (compare && slider) {
    const setPos = (value) => {
      slider.value = value;
      compare.style.setProperty('--pos', value + '%');
    };
    let t0;
    let sweep = window.matchMedia('(prefers-reduced-motion: reduce)').matches
      ? 0
      : requestAnimationFrame(function step(now) {
          t0 = t0 ?? now;
          const t = Math.min((now - t0) / 3200, 1);
          setPos(60 + 28 * Math.sin(2 * Math.PI * t) * (1 - t));
          sweep = t < 1 ? requestAnimationFrame(step) : 0;
        });
    const stop = () => {
      if (sweep) cancelAnimationFrame(sweep);
      sweep = 0;
    };
    slider.addEventListener('pointerdown', stop);
    slider.addEventListener('keydown', stop);
    slider.addEventListener('input', (e) => {
      stop();
      compare.style.setProperty('--pos', e.target.value + '%');
    });

    const baselines = {
      plain: {
        src: 'img/page_hero_plain.jpg',
        tag: 'Plain parallax + alpha mask (5.93 px)',
        alt: 'The same scene with ordinary parallax and an alpha mask. The patch is a flat cut-out: its edge slices through pebbles, there is no sand between them and its shadow is one flat shape.',
        caption: 'Comparing Hewn (2 triangles, 0.19 px edge error) against ordinary parallax with an alpha mask (5.93 px edge error). EEVEE, Blender 5.3.'
      },
      displacement: {
        src: 'img/page_hero_displacement.jpg',
        tag: 'True displacement (1,685,268 tris)',
        alt: 'The same scene with the height map as real geometry on a dense mesh of 1,685,268 triangles. It matches Hewn pebble for pebble.',
        caption: 'Comparing Hewn (2 triangles, 98.7% coverage match) against true displacement on a 2 mm dense mesh (1,685,268 triangles). EEVEE, Blender 5.3.'
      }
    };

    document.querySelectorAll('input[name="left"]').forEach((radio) => {
      radio.addEventListener('change', (e) => {
        const info = baselines[e.target.value];
        if (!info) return;
        const before = document.getElementById('before');
        const tagLeft = document.getElementById('plate-tag-left');
        const cap = document.getElementById('plate-caption');
        if (before) {
          before.src = info.src;
          before.alt = info.alt;
        }
        if (tagLeft) tagLeft.textContent = info.tag;
        if (cap) cap.textContent = info.caption;
      });
    });
  }

  // Interactive specimen tabs (index.html)
  const tabList = document.querySelector('[role="tablist"]');
  if (tabList) {
    const tabs = Array.from(tabList.querySelectorAll('[role="tab"]'));
    const activate = (tab, moveFocus) => {
      tabs.forEach((t) => {
        const active = t === tab;
        t.setAttribute('aria-selected', String(active));
        t.tabIndex = active ? 0 : -1;
        const panel = document.getElementById(t.getAttribute('aria-controls'));
        if (panel) panel.hidden = !active;
      });
      if (moveFocus) tab.focus();
    };
    tabs.forEach((tab, idx) => {
      tab.addEventListener('click', () => activate(tab, false));
      tab.addEventListener('keydown', (e) => {
        if (e.key === 'ArrowRight' || e.key === 'ArrowDown') {
          e.preventDefault();
          activate(tabs[(idx + 1) % tabs.length], true);
        } else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') {
          e.preventDefault();
          activate(tabs[(idx - 1 + tabs.length) % tabs.length], true);
        } else if (e.key === 'Home') {
          e.preventDefault();
          activate(tabs[0], true);
        } else if (e.key === 'End') {
          e.preventDefault();
          activate(tabs[tabs.length - 1], true);
        }
      });
    });
  }

  // Copy-to-clipboard buttons
  document.querySelectorAll('.copy-btn').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const box = btn.closest('.code-box');
      const pre = box ? box.querySelector('pre') : null;
      if (!pre) return;
      const text = pre.innerText;
      const label = btn.querySelector('.copy-label') || btn;
      const orig = label.textContent;
      try {
        await navigator.clipboard.writeText(text);
        label.textContent = 'Copied';
      } catch {
        const ta = document.createElement('textarea');
        ta.value = text;
        ta.style.position = 'fixed';
        ta.style.opacity = '0';
        document.body.appendChild(ta);
        ta.select();
        document.execCommand('copy');
        document.body.removeChild(ta);
        label.textContent = 'Copied';
      }
      setTimeout(() => { label.textContent = orig; }, 1800);
    });
  });

  // Troubleshooting live filter (guide.html)
  const msgFilter = document.getElementById('msg-filter');
  const msgTable = document.getElementById('msg-table');
  const msgCount = document.getElementById('msg-count');
  if (msgFilter && msgTable) {
    const rows = Array.from(msgTable.querySelectorAll('tbody tr'));
    const updateFilter = () => {
      const q = msgFilter.value.trim().toLowerCase();
      let shown = 0;
      rows.forEach((row) => {
        const match = !q || row.textContent.toLowerCase().includes(q);
        row.hidden = !match;
        if (match) shown++;
      });
      if (msgCount) {
        msgCount.textContent = q
          ? `${shown} of ${rows.length} messages matching "${msgFilter.value.trim()}"`
          : `${rows.length} messages`;
      }
    };
    msgFilter.addEventListener('input', updateFilter);
    updateFilter();
  }

  // Sidebar TOC active section tracking (guide.html, reference.html)
  const tocLinks = Array.from(document.querySelectorAll('.toc-list a[href^="#"]'));
  if (tocLinks.length && 'IntersectionObserver' in window) {
    const sections = tocLinks
      .map((a) => ({ link: a, el: document.getElementById(a.getAttribute('href').slice(1)) }))
      .filter((item) => item.el);
    const setActive = (id) => {
      sections.forEach(({ link, el }) => {
        link.classList.toggle('active', el.id === id);
      });
    };
    const observer = new IntersectionObserver(
      (entries) => {
        const visible = entries
          .filter((e) => e.isIntersecting)
          .sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
        if (visible.length) setActive(visible[0].target.id);
      },
      { rootMargin: '-80px 0px -65% 0px', threshold: 0 }
    );
    sections.forEach(({ el }) => observer.observe(el));
    if (sections.length) setActive(sections[0].el.id);
  }
})();
