// Liquid glass façon iOS 26, pour la tab bar et sa bulle.
// Réfraction : carte de déplacement calculée par la loi de Snell sur un bord "convex squircle" (kube.io/blog/liquid-glass-css-svg).
// Aberration chromatique : R, G et B déplacés d'un écart différent puis recombinés, sur le bord seulement (rdev/liquid-glass-react).
// Bulle : lentille de verre qui suit le doigt et glisse d'un onglet à l'autre sur un ressort, étirée selon sa vitesse.
// Seul Chromium accepte un filtre SVG en backdrop-filter : ailleurs la bulle bouge pareil, avec un simple flou.
(() => {
  const CHROMIUM = !!window.chrome;
  const N = 1.5;                                                   // indice du verre (air = 1)
  const squircle = x => Math.pow(1 - Math.pow(1 - x, 4), 1 / 4);   // hauteur du bord : 0 au bord, 1 à la fin du biseau

  // amplitude du déplacement selon la distance au bord (normalisée), rayon vertical, une seule réfraction
  const SAMPLES = 128, profile = new Float32Array(SAMPLES);
  for (let i = 0; i < SAMPLES; i++) {
    const x = i / (SAMPLES - 1), d = 0.001;
    const slope = (squircle(Math.min(1, x + d)) - squircle(Math.max(0, x - d))) / (2 * d);
    const theta = Math.atan(slope), refracted = Math.asin(Math.sin(theta) / N);
    profile[i] = Math.tan(theta - refracted) * squircle(x);
  }
  const peak = Math.max(...profile);
  for (let i = 0; i < SAMPLES; i++) profile[i] /= peak;

  // trois images à la taille de l'élément : déplacement (R = x, G = y), masque du bord, reflet
  function maps(w, h, r, bezel) {
    const mk = () => { const c = document.createElement('canvas'); c.width = w; c.height = h; return c; };
    const [disp, edge, spec] = [mk(), mk(), mk()];
    const D = disp.getContext('2d').createImageData(w, h), E = edge.getContext('2d').createImageData(w, h),
      S = spec.getContext('2d').createImageData(w, h);
    const cx = w / 2, cy = h / 2, hx = cx - r, hy = cy - r, light = [-0.6, -0.8];
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
      const px = x + 0.5 - cx, py = y + 0.5 - cy, qx = Math.abs(px) - hx, qy = Math.abs(py) - hy;
      let nx, ny, dist;                                            // normale sortante et distance au bord du rectangle arrondi
      if (qx > 0 && qy > 0) { const l = Math.hypot(qx, qy); nx = qx / l; ny = qy / l; dist = r - l; }
      else if (qx > qy) { nx = 1; ny = 0; dist = r - qx; } else { nx = 0; ny = 1; dist = r - qy; }
      nx *= Math.sign(px) || 1; ny *= Math.sign(py) || 1;
      const k = 4 * (y * w + x);
      const m = dist >= 0 && dist < bezel ? profile[Math.min(SAMPLES - 1, Math.round(dist / bezel * (SAMPLES - 1)))] : 0;
      D.data[k] = 128 - nx * m * 127; D.data[k + 1] = 128 - ny * m * 127; D.data[k + 2] = 128; D.data[k + 3] = 255;
      E.data[k] = E.data[k + 1] = E.data[k + 2] = 255; E.data[k + 3] = dist >= 0 ? Math.min(1, m * 1.6) * 255 : 0;
      const rim = dist >= 0 && dist < 2.5 ? 1 - dist / 2.5 : 0;
      S.data[k] = S.data[k + 1] = S.data[k + 2] = 255;
      S.data[k + 3] = rim * (0.35 + 0.65 * Math.abs(nx * light[0] + ny * light[1])) * 210;
    }
    disp.getContext('2d').putImageData(D, 0, 0); edge.getContext('2d').putImageData(E, 0, 0); spec.getContext('2d').putImageData(S, 0, 0);
    return [disp.toDataURL(), edge.toDataURL(), spec.toDataURL()];
  }

  const NS = 'http://www.w3.org/2000/svg';
  const holder = document.createElementNS(NS, 'svg');
  holder.setAttribute('width', 0); holder.setAttribute('height', 0);
  holder.style.cssText = 'position:absolute;width:0;height:0;pointer-events:none';
  document.body.appendChild(holder);

  const channel = (i, name) => `<feColorMatrix in="${name}D" type="matrix" result="${name}C" values="${
    [0, 1, 2].map(r => [0, 1, 2].map(c => (r === i && c === i ? 1 : 0)).join(' ') + ' 0 0').join(' ')} 0 0 0 1 0"/>`;

  // filtre : flou léger, réfraction des trois canaux à des échelles un peu différentes (aberration) sur le bord, centre net, reflet
  function filter(id, w, h, [d, e, s], { scale, blur, aberration, saturate }) {
    holder.querySelector('#' + id)?.remove();
    const img = (href, res) => `<feImage href="${href}" x="0" y="0" width="${w}" height="${h}" preserveAspectRatio="none" result="${res}"/>`;
    holder.insertAdjacentHTML('beforeend', `
      <filter id="${id}" x="0" y="0" width="${w}" height="${h}" filterUnits="userSpaceOnUse" color-interpolation-filters="sRGB">
        <feGaussianBlur in="SourceGraphic" stdDeviation="${blur}" result="soft"/>
        ${img(d, 'map')}${img(e, 'edge')}${img(s, 'spec')}
        <feDisplacementMap in="soft" in2="map" scale="${scale}" xChannelSelector="R" yChannelSelector="G" result="RD"/>
        <feDisplacementMap in="soft" in2="map" scale="${scale * (1 - aberration)}" xChannelSelector="R" yChannelSelector="G" result="GD"/>
        <feDisplacementMap in="soft" in2="map" scale="${scale * (1 - 2 * aberration)}" xChannelSelector="R" yChannelSelector="G" result="BD"/>
        ${channel(0, 'R')}${channel(1, 'G')}${channel(2, 'B')}
        <feBlend in="GC" in2="BC" mode="screen" result="GB"/>
        <feBlend in="RC" in2="GB" mode="screen" result="rgb"/>
        <feComposite in="rgb" in2="edge" operator="in" result="rim"/>
        <feComposite in="soft" in2="edge" operator="out" result="core"/>
        <feComposite in="rim" in2="core" operator="over" result="glass"/>
        <feColorMatrix in="glass" type="saturate" values="${saturate}" result="vivid"/>
        <feBlend in="spec" in2="vivid" mode="screen"/>
      </filter>`);
  }

  // le filtre ne suit pas la taille de l'élément : on le recalcule quand elle change
  function glass(el, id, opts, size = () => [el.offsetWidth, el.offsetHeight]) {
    if (!CHROMIUM) return;
    const draw = () => {
      const [w, h] = size().map(Math.round);
      if (!w || !h) return;
      const r = Math.min(parseFloat(getComputedStyle(el).borderTopLeftRadius) || 0, h / 2, w / 2);
      filter(id, w, h, maps(w, h, r, Math.min(opts.bezel, r || opts.bezel)), opts);
      if (!opts.liveOnly) el.style.backdropFilter = el.style.webkitBackdropFilter = `url(#${id})`;
      el.classList.add('lg');
    };
    new ResizeObserver(draw).observe(el);
  }

  const bar = document.querySelector('.tabbar');
  if (!bar) return;
  glass(bar, 'lg-tabbar', { bezel: 14, scale: 28, blur: 6, aberration: 0.06, saturate: 1.5 });

  // ---------- la bulle ----------
  document.head.insertAdjacentHTML('beforeend', `<style>
    .tabbar.has-lens button[aria-current=page]::before{display:none}
    .lens{position:absolute;z-index:2;top:4px;left:0;height:calc(100% - 8px);border-radius:999px;pointer-events:none;
      background:rgba(0,0,0,.075);transform-origin:center;will-change:transform;
      transition:background-color .25s ease,box-shadow .25s ease}
    .lens.live:not(.lg){-webkit-backdrop-filter:blur(2px);backdrop-filter:blur(2px)}
    .lens.lg.live{-webkit-backdrop-filter:url(#lg-lens);backdrop-filter:url(#lg-lens)}
    .lens.live{background:rgba(255,255,255,.06);
      box-shadow:inset 0 0 0 .5px rgba(255,255,255,.7),inset 0 1px 2px rgba(255,255,255,.6),0 6px 18px rgba(0,0,0,.14)}
  </style>`);
  const lens = document.createElement('span');
  lens.className = 'lens';
  lens.setAttribute('aria-hidden', 'true');
  bar.appendChild(lens);
  bar.classList.add('has-lens');
  const buttons = () => [...bar.querySelectorAll('button')];
  const slot = b => ({ x: b.offsetLeft - 2, w: b.offsetWidth + 4 });
  const LIVE_SCALE = 1.16;                                         // la bulle gonfle quand on la déplace, comme sur iOS 26

  let x = 0, v = 0, target = 0, w = 0, grow = 0, growTarget = 0, raf = 0, dragging = false;
  const place = () => {
    const stretch = Math.min(0.22, Math.abs(v) / 4000);           // étirement selon la vitesse (px/s)
    const s = 1 + (LIVE_SCALE - 1) * grow;
    lens.style.width = w + 'px';
    const sy = 1 + 0.07 * grow;                                    // en hauteur, la bulle reste presque dans la barre : au-delà il n'y a rien à réfracter
    lens.style.transform = `translateX(${x}px) scale(${s * (1 + stretch)}, ${sy * (1 - stretch / 2)})`;
  };
  // ressort amorti, intégré à chaque image : rapide, avec un léger rebond
  let last = 0;
  const tick = t => {
    const dt = Math.min(0.032, (t - (last || t)) / 1000 || 0.016); last = t;
    if (!dragging) { const a = 520 * (target - x) - 32 * v; v += a * dt; x += v * dt; }
    grow += (growTarget - grow) * Math.min(1, dt * 14);
    place();
    const settled = !dragging && Math.abs(target - x) < 0.3 && Math.abs(v) < 8 && Math.abs(growTarget - grow) < 0.01;
    if (settled) { x = target; v = 0; grow = growTarget; place(); lens.classList.toggle('live', false); raf = 0; last = 0; return; }
    raf = requestAnimationFrame(tick);
  };
  const run = () => { if (!raf) { last = 0; raf = requestAnimationFrame(tick); } };

  function goTo(b, animate = true) {
    const s = slot(b);
    target = s.x; w = s.w;
    if (!animate) { x = target; v = 0; place(); return; }
    lens.classList.add('live'); growTarget = 1;
    run();
    setTimeout(() => { if (!dragging) growTarget = 0; }, 180);       // gonfle pendant le trajet, se pose en capsule à l'arrivée
  }
  const current = () => bar.querySelector('button[aria-current=page]') || buttons()[0];
  new MutationObserver(() => goTo(current())).observe(bar, { subtree: true, attributes: true, attributeFilter: ['aria-current'] });
  new ResizeObserver(() => goTo(current(), false)).observe(bar);
  goTo(current(), false);
  glass(lens, 'lg-lens', { bezel: 22, scale: 20, blur: 1.2, aberration: 0.03, saturate: 1.4, liveOnly: true }, () => [w, lens.offsetHeight]);

  // glisser la bulle au doigt : elle suit, puis se pose sur l'onglet le plus proche
  let start = null;
  bar.addEventListener('pointerdown', e => { start = { x: e.clientX, lx: x }; });
  bar.addEventListener('pointermove', e => {
    if (!start) return;
    if (!dragging && Math.abs(e.clientX - start.x) < 6) return;
    if (!dragging) { dragging = true; lens.classList.add('live'); growTarget = 1; bar.setPointerCapture(e.pointerId); run(); }
    const nx = Math.max(0, Math.min(bar.clientWidth - w, start.lx + e.clientX - start.x));
    v = (nx - x) / 0.016; x = nx;
  });
  const end = () => {
    if (!start) return;
    const wasDragging = dragging; start = null; dragging = false;
    if (!wasDragging) return;                                      // simple tap : le clic natif change l'onglet
    const mid = x + w / 2;
    const b = buttons().reduce((a, c) => Math.abs(c.offsetLeft + c.offsetWidth / 2 - mid) < Math.abs(a.offsetLeft + a.offsetWidth / 2 - mid) ? c : a);
    if (b === current()) goTo(b); else b.click();
  };
  bar.addEventListener('pointerup', end);
  bar.addEventListener('pointercancel', end);
})();
