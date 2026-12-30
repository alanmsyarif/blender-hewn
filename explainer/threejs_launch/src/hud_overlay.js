/**
 * Crisp 2D Canvas Motion-Graphics & STYLE3 Typography Overlay Layer (Round-2 Polished)
 * Matches `explainer/diagrams/hf2d/STYLE3.md` & `caption3.py` verbatim:
 *  - Bricolage Grotesque Bold (sentence case, -0.025em tracking, zero outline, 2-layer shadow)
 *  - JetBrains Mono (mobile-legible 24-28px callouts & verbatim Blender 5.3 v0.4.9 UI)
 *  - Mathematically exact B05-B08 cross-section cutaway (16:9 horizontal + 9:16 strictly UPWARD!)
 *  - Real Blender 5.3 Cycles B09 horizontal pixel-locked wipe on `fig_limb@2x.jpg` (8,316 vs 20,979,708 tris!)
 *  - Verbatim Blender 5.0+ v0.4.9 UI walkthrough (`__init__.py` exact labels + `Hewn` shader node live Depth!)
 */

const C_CHALK = '#F2F3F5';
const C_MUTED = '#CBD0D8';
const C_ORANGE = '#EA855D';
const C_SKY = '#8FC6E8';
const C_EMERALD = '#6ED6A6';

const clamp = (x, lo = 0, hi = 1) => Math.min(hi, Math.max(lo, x));
const p3 = (u) => 1 - Math.pow(1 - clamp(u), 3);
const easeInOut = (u) => {
  const x = clamp(u);
  return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2;
};

function roundRect(ctx, x, y, w, h, r) {
  ctx.beginPath();
  ctx.roundRect(x, y, w, h, r);
}

/**
 * STYLE3 Caption renderer (`caption3.py` exact parity: staggered words, power3.out 14px slide,
 * zero outline, two-layer shadow, bottom basalt scrim).
 * Portrait captions locked cleanly at y = 70.5% (above 24% bottom UI, well below S04/S07 visuals!).
 */
export function drawCaption3(ctx, W, H, parts, tRel, dur, { isPortrait = false, scrim = true, yFrac = null } = {}) {
  if (!parts || parts.length === 0 || tRel < 0 || (dur != null && tRel > dur + 0.28)) return;
  const k = Math.min(W, H) / 1080.0;
  const fontSize = Math.round((isPortrait ? 72 : 84) * k);
  const baseline = (yFrac != null ? yFrac : isPortrait ? 0.715 : 0.882) * H;

  let exitA = 1.0;
  let exitDy = 0.0;
  if (dur != null && tRel > dur) {
    const u = clamp((tRel - dur) / 0.24);
    exitA = 1.0 - easeInOut(u);
    exitDy = -6 * k * easeInOut(u);
  }
  const enterScrim = p3(tRel / 0.25) * exitA;

  if (scrim && enterScrim > 0.01) {
    ctx.save();
    if (isPortrait) {
      const grad = ctx.createLinearGradient(0, H * 0.58, 0, H * 0.83);
      grad.addColorStop(0.0, 'rgba(11,12,14,0)');
      grad.addColorStop(0.42, `rgba(11,12,14,${0.66 * enterScrim})`);
      grad.addColorStop(0.75, `rgba(11,12,14,${0.60 * enterScrim})`);
      grad.addColorStop(1.0, 'rgba(11,12,14,0)');
      ctx.fillStyle = grad;
      ctx.fillRect(0, H * 0.58, W, H * 0.25);
    } else {
      const grad = ctx.createLinearGradient(0, H * 0.58, 0, H);
      grad.addColorStop(0.0, 'rgba(11,12,14,0)');
      grad.addColorStop(0.50, `rgba(11,12,14,${0.44 * enterScrim})`);
      grad.addColorStop(1.0, `rgba(11,12,14,${0.78 * enterScrim})`);
      ctx.fillStyle = grad;
      ctx.fillRect(0, H * 0.58, W, H * 0.42);
    }
    ctx.restore();
  }

  ctx.save();
  ctx.font = `700 ${fontSize}px "Bricolage Grotesque", sans-serif`;
  ctx.textBaseline = 'alphabetic';
  const tracking = -0.02 * fontSize;

  const measureTracked = (str) => {
    let w = 0;
    for (let i = 0; i < str.length; i++) {
      w += ctx.measureText(str[i]).width + (i < str.length - 1 ? tracking : 0);
    }
    return w;
  };
  const drawTracked = (str, x, y) => {
    let cx = x;
    for (let i = 0; i < str.length; i++) {
      ctx.fillText(str[i], cx, y);
      cx += ctx.measureText(str[i]).width + tracking;
    }
  };

  const lines = [[]];
  for (const [txt, col] of parts) {
    const segs = txt.split('\n');
    segs.forEach((seg, si) => {
      if (si > 0) lines.push([]);
      const tokens = seg.match(/\S+|\s+/g) || [];
      for (const tok of tokens) lines[lines.length - 1].push({ tok, col: col || C_CHALK });
    });
  }

  const lineH = fontSize * 1.12;
  let wordIdx = 0;
  lines.forEach((line, li) => {
    const fullStr = line.map((t) => t.tok).join('');
    const totalW = measureTracked(fullStr);
    let x = (W - totalW) * 0.5;
    const y = baseline - (lines.length - 1 - li) * lineH;

    for (const item of line) {
      const tw = measureTracked(item.tok);
      if (item.tok.trim().length > 0) {
        const wRel = tRel - wordIdx * 0.065;
        const aIn = p3(wRel / 0.30);
        const alpha = aIn * exitA;
        if (alpha > 0.01) {
          const dy = 14 * k * (1 - aIn) + exitDy;
          ctx.save();
          ctx.globalAlpha = alpha;
          ctx.shadowColor = 'rgba(8, 9, 10, 0.58)';
          ctx.shadowOffsetX = 0;
          ctx.shadowOffsetY = 6 * k;
          ctx.shadowBlur = 24 * k;
          ctx.fillStyle = item.col;
          drawTracked(item.tok, x, y + dy);
          ctx.shadowOffsetY = 2 * k;
          ctx.shadowBlur = 4 * k;
          drawTracked(item.tok, x, y + dy);
          ctx.restore();
        }
        wordIdx++;
      }
      x += tw;
    }
  });
  ctx.restore();
}

/**
 * Source Honesty Badge — ONLY shown on verified Blender 5.3 Cycles proof, Cutaway, Workflow, & CTA
 * (Never shows confusing "WEBGL SHADER" jargon to Blender beginners!).
 */
export function drawSourceBadge(ctx, W, H, text, { tone = 'blender', alpha = 1.0, isPortrait = false } = {}) {
  if (!text || alpha <= 0.01) return;
  const k = Math.min(W, H) / 1080.0;
  ctx.save();
  ctx.globalAlpha = clamp(alpha);
  const fs = Math.round((isPortrait ? 24 : 23) * k);
  ctx.font = `600 ${fs}px "JetBrains Mono", monospace`;
  const tw = ctx.measureText(text).width;
  const padX = 20 * k;
  const bw = tw + padX * 2;
  const bh = 46 * k;
  const x = isPortrait ? 44 * k : 42 * k;
  const y = isPortrait ? H * 0.155 : 34 * k;

  const isBlender = tone === 'blender';
  const isCutaway = tone === 'cutaway';
  ctx.fillStyle = isBlender ? 'rgba(13, 32, 24, 0.90)' : 'rgba(15, 18, 24, 0.88)';
  ctx.strokeStyle = isBlender ? 'rgba(110, 214, 166, 0.78)' : isCutaway ? 'rgba(143, 198, 232, 0.65)' : 'rgba(203, 208, 216, 0.38)';
  ctx.lineWidth = 1.8 * k;
  roundRect(ctx, x, y, bw, bh, 9 * k);
  ctx.fill();
  ctx.stroke();

  ctx.fillStyle = isBlender ? C_EMERALD : isCutaway ? C_SKY : C_CHALK;
  ctx.textBaseline = 'middle';
  ctx.fillText(text, x + padX, y + bh * 0.52);
  ctx.restore();
}

function drawPill(ctx, x, y, text, { k = 1, fg = C_CHALK, border = 'rgba(203,208,216,0.48)', bg = 'rgba(14,17,22,0.90)', fontSize = 26, align = 'left' } = {}) {
  ctx.save();
  ctx.font = `600 ${Math.round(fontSize * k)}px "JetBrains Mono", monospace`;
  const tw = ctx.measureText(text).width;
  const px = 18 * k, py = 11 * k;
  const bw = tw + px * 2, bh = fontSize * k + py * 2;
  const bx = align === 'center' ? x - bw * 0.5 : align === 'right' ? x - bw : x;
  const by = y - bh * 0.5;

  ctx.fillStyle = bg;
  ctx.strokeStyle = border;
  ctx.lineWidth = 1.8 * k;
  roundRect(ctx, bx, by, bw, bh, 9 * k);
  ctx.fill();
  ctx.stroke();

  ctx.fillStyle = fg;
  ctx.textBaseline = 'middle';
  ctx.fillText(text, bx + px, y + 1 * k);
  ctx.restore();
}

/**
 * B04 Triangle Explosion Telemetry Card (`20M triangles · vs 8K smooth tube · 2,523× heavier`).
 */
export function drawB04Telemetry(ctx, W, H, progress, isPortrait) {
  const k = Math.min(W, H) / 1080.0;
  const a = p3(progress / 0.18);
  ctx.save();
  ctx.globalAlpha = a;

  const cw = (isPortrait ? 520 : 540) * k;
  const ch = 212 * k;
  const cx = isPortrait ? 44 * k : W - cw - 48 * k;
  const cy = isPortrait ? H * 0.21 : 86 * k;

  ctx.fillStyle = 'rgba(14, 17, 22, 0.90)';
  ctx.strokeStyle = 'rgba(234, 133, 93, 0.62)';
  ctx.lineWidth = 1.8 * k;
  roundRect(ctx, cx, cy, cw, ch, 14 * k);
  ctx.fill();
  ctx.stroke();

  const u = easeInOut(clamp((progress - 0.08) / 0.64));
  const tris = Math.round(8316 * Math.pow(20979708 / 8316, u));
  const labelTris = tris >= 1000000 ? `${Math.min(20, Math.round(tris / 1e6))}M` : `${(tris / 1e3).toFixed(1)}K`;

  ctx.textBaseline = 'top';
  ctx.font = `600 ${Math.round(21 * k)}px "JetBrains Mono", monospace`;
  ctx.fillStyle = C_MUTED;
  ctx.fillText('TRUE DISPLACEMENT COST', cx + 26 * k, cy + 20 * k);

  ctx.font = `700 ${Math.round(52 * k)}px "Bricolage Grotesque", sans-serif`;
  ctx.fillStyle = C_ORANGE;
  ctx.fillText(labelTris, cx + 26 * k, cy + 50 * k);
  const numW = ctx.measureText(labelTris).width;
  ctx.fillStyle = C_CHALK;
  ctx.font = `700 ${Math.round(32 * k)}px "Bricolage Grotesque", sans-serif`;
  ctx.fillText(' triangles', cx + 28 * k + numW, cy + 65 * k);

  ctx.font = `600 ${Math.round(22 * k)}px "JetBrains Mono", monospace`;
  ctx.fillStyle = C_MUTED;
  ctx.fillText('vs 8K smooth tube (2,523×)', cx + 26 * k, cy + 114 * k);

  const barX = cx + 26 * k, barY = cy + 148 * k, barW = cw - 52 * k, barH = 14 * k;
  ctx.fillStyle = 'rgba(255,255,255,0.10)';
  roundRect(ctx, barX, barY, barW, barH, 7 * k);
  ctx.fill();
  ctx.fillStyle = C_ORANGE;
  roundRect(ctx, barX, barY, barW * (0.04 + 0.90 * u), barH, 7 * k);
  ctx.fill();

  ctx.font = `600 ${Math.round(20 * k)}px "JetBrains Mono", monospace`;
  ctx.fillStyle = C_ORANGE;
  ctx.fillText('heavy RAM  ·  viewport stall', cx + 26 * k, cy + 174 * k);
  ctx.restore();
}

/**
 * B05–B08 Exact STYLE3 Cutaway Engine (driven by REAL heightmap slice profile!).
 * Round-2 fixes:
 *  - B05: Full 0% jet-black -> 100% pure-white heightmap ribbon contrast!
 *  - B06: Extended left arc so 100% of rays land squarely on orange smooth curve + "assumes flat wall"!
 *  - 9:16 S04: Stone in upper half, camera strip cleanly below rock, ALL 6 rays firing strictly UPWARD!
 *  - +35% larger mobile-legible mono callouts (24-28 px at 1080p)!
 */
export function drawCutawayDiagram(ctx, W, H, {
  phase,
  localT,
  dur,
  alpha = 1.0,
  profile,
  isPortrait = false,
}) {
  if (alpha <= 0.01) return;
  const k = Math.min(W, H) / 1080.0;
  ctx.save();
  ctx.globalAlpha = clamp(alpha);

  // Normalize profile min..max cleanly to full [0..1] for unmistakable jet-black valleys & bright-white peaks!
  let pMin = 1, pMax = 0;
  if (profile && profile.length) {
    for (let i = 0; i < profile.length; i++) {
      if (profile[i] < pMin) pMin = profile[i];
      if (profile[i] > pMax) pMax = profile[i];
    }
  }
  const pSpan = Math.max(pMax - pMin, 0.05);
  const sampleH = (u) => {
    if (!profile || profile.length === 0) return 0.5;
    const idx = clamp(u, 0, 0.9999) * (profile.length - 1);
    const i0 = Math.floor(idx), i1 = Math.min(profile.length - 1, i0 + 1);
    const raw = profile[i0] * (1 - (idx - i0)) + profile[i1] * (idx - i0);
    return clamp((raw - pMin) / pSpan, 0.0, 1.0);
  };

  if (isPortrait) {
    drawPortraitUpwardCutaway(ctx, W, H, k, localT, dur, sampleH);
    ctx.restore();
    return;
  }

  // --- 16:9 Basalt STYLE3 Cutaway Ground ---
  const bg = ctx.createRadialGradient(W * 0.52, H * 0.48, H * 0.05, W * 0.52, H * 0.48, W * 0.65);
  bg.addColorStop(0, '#1B2028');
  bg.addColorStop(1, '#101216');
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, W, H);

  const zoom = phase === 'b07' ? 1.0 + 0.22 * easeInOut(clamp(localT / 1.4)) : 1.0;
  const panX = phase === 'b07' ? -95 * k * easeInOut(clamp(localT / 1.4)) : 0;
  const panY = phase === 'b07' ? -12 * k * easeInOut(clamp(localT / 1.4)) : 0;

  ctx.save();
  ctx.translate(W * 0.54 + panX, H * 0.52 + panY);
  ctx.scale(zoom, zoom);
  ctx.translate(-W * 0.54, -H * 0.52);

  const cx = W * 0.64;
  const cy = H * 1.56;
  const R = H * 1.14;
  const carveMax = H * 0.26;

  // Extended left angle (-0.80*PI) so every single ray from top to bottom hits the smooth arc cleanly!
  const angStart = -Math.PI * 0.80;
  const angEnd = -Math.PI * 0.36;
  const N = 160;
  const extrudeT = phase === 'b05' ? easeInOut(clamp((localT - 0.75) / 1.55)) : 1.0;

  const outerPt = (u) => {
    const a = angStart + (angEnd - angStart) * u;
    return [cx + Math.cos(a) * R, cy + Math.sin(a) * R, a];
  };
  const carvedPt = (u) => {
    const a = angStart + (angEnd - angStart) * u;
    const h = sampleH(u);
    const rc = R - (1.0 - h) * carveMax * extrudeT;
    return [cx + Math.cos(a) * rc, cy + Math.sin(a) * rc, a, h];
  };

  const intersectOuterAtY = (yRay) => {
    const dy = yRay - cy;
    const dx2 = R * R - dy * dy;
    if (dx2 <= 0) return null;
    const xHit = cx - Math.sqrt(dx2);
    // Verify hit angle lies inside [angStart, angEnd]
    const ang = Math.atan2(dy, xHit - cx);
    if (ang < angStart || ang > angEnd) return null;
    return xHit;
  };

  const carvedPts = [];
  for (let i = 0; i <= N; i++) carvedPts.push(carvedPt(i / N));

  const intersectCarvedAtY = (yRay) => {
    let bestX = Infinity;
    for (let i = 0; i < N; i++) {
      const [x0, y0] = carvedPts[i];
      const [x1, y1] = carvedPts[i + 1];
      if ((y0 <= yRay && y1 >= yRay) || (y1 <= yRay && y0 >= yRay)) {
        const denom = y1 - y0;
        if (Math.abs(denom) > 1e-6) {
          const t = (yRay - y0) / denom;
          const xh = x0 + (x1 - x0) * t;
          if (xh < bestX) bestX = xh;
        }
      }
    }
    return bestX < Infinity ? bestX : null;
  };

  // 1. Oxide-hatched empty air pocket
  const peelHatch = phase === 'b07' ? easeInOut(clamp((localT - 2.2) / 1.4)) : phase === 'b08' ? 1.0 : 0.0;
  if (extrudeT > 0.02 && peelHatch < 0.99) {
    ctx.save();
    ctx.beginPath();
    for (let i = 0; i <= N; i++) {
      const [ox, oy] = outerPt(i / N);
      if (i === 0) ctx.moveTo(ox, oy); else ctx.lineTo(ox, oy);
    }
    for (let i = N; i >= 0; i--) ctx.lineTo(carvedPts[i][0], carvedPts[i][1]);
    ctx.closePath();
    ctx.clip();

    ctx.fillStyle = `rgba(168, 62, 26, ${0.26 * (1 - peelHatch)})`;
    ctx.fillRect(0, 0, W, H);
    ctx.strokeStyle = `rgba(234, 133, 93, ${0.38 * (1 - peelHatch)})`;
    ctx.lineWidth = 1.8 * k;
    ctx.beginPath();
    for (let d = -H; d < W + H; d += 18 * k) {
      ctx.moveTo(d, H);
      ctx.lineTo(d + H * 0.72, 0);
    }
    ctx.stroke();
    ctx.restore();
  }

  // 2. Solid carved stone body
  ctx.save();
  ctx.beginPath();
  for (let i = 0; i <= N; i++) {
    const [px, py] = carvedPts[i];
    if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
  }
  ctx.lineTo(carvedPts[N][0], H + 80);
  ctx.lineTo(carvedPts[0][0], H + 80);
  ctx.closePath();
  const rockGrad = ctx.createLinearGradient(0, H * 0.42, 0, H);
  rockGrad.addColorStop(0, '#60584E');
  rockGrad.addColorStop(0.45, '#3C3833');
  rockGrad.addColorStop(1, '#1B1C1E');
  ctx.fillStyle = rockGrad;
  ctx.fill();
  ctx.strokeStyle = 'rgba(242, 243, 245, 0.72)';
  ctx.lineWidth = 2.2 * k;
  ctx.stroke();
  ctx.restore();

  // 3. Smooth outer tube arc
  ctx.save();
  ctx.beginPath();
  for (let i = 0; i <= N; i++) {
    const [ox, oy] = outerPt(i / N);
    if (i === 0) ctx.moveTo(ox, oy); else ctx.lineTo(ox, oy);
  }
  if (phase === 'b07' || phase === 'b08') {
    ctx.setLineDash([12 * k, 9 * k]);
    ctx.strokeStyle = 'rgba(234, 133, 93, 0.56)';
    ctx.lineWidth = 2.6 * k;
  } else {
    ctx.strokeStyle = phase === 'b06' ? C_ORANGE : 'rgba(242, 243, 245, 0.90)';
    ctx.lineWidth = (phase === 'b06' ? 4.4 : 2.8) * k;
  }
  ctx.stroke();
  ctx.restore();

  if (phase === 'b05') {
    // Full 0% jet-black -> 100% pure-white heightmap ribbon!
    const ribbonR = R + 112 * k;
    const ribbonThick = 28 * k;
    const ribbonA = p3(clamp((localT - 0.12) / 0.45));
    const uMinRib = 0.16, uMaxRib = 0.96;
    ctx.save();
    ctx.globalAlpha *= ribbonA;
    for (let i = 0; i < N; i++) {
      const u0 = i / N, u1 = (i + 1) / N;
      if (u1 < uMinRib || u0 > uMaxRib) continue;
      const a0 = angStart + (angEnd - angStart) * u0;
      const a1 = angStart + (angEnd - angStart) * u1;
      // Nonlinear S-contrast push so black=deep hits true #050507 and white=high hits pure #FFFFFF!
      const h = sampleH((u0 + u1) * 0.5);
      const hC = clamp(Math.pow(h, 1.45), 0, 1);
      const lum = Math.round(hC * 255);
      ctx.strokeStyle = `rgb(${lum},${lum},${lum})`;
      ctx.lineWidth = ribbonThick;
      ctx.lineCap = 'butt';
      ctx.beginPath();
      ctx.arc(cx, cy, ribbonR, a0, a1 + 0.003);
      ctx.stroke();
    }
    ctx.strokeStyle = 'rgba(242,243,245,0.48)';
    ctx.lineWidth = 1.6 * k;
    const aR0 = angStart + (angEnd - angStart) * uMinRib;
    const aR1 = angStart + (angEnd - angStart) * uMaxRib;
    ctx.beginPath(); ctx.arc(cx, cy, ribbonR + ribbonThick * 0.5, aR0, aR1); ctx.stroke();
    ctx.beginPath(); ctx.arc(cx, cy, ribbonR - ribbonThick * 0.5, aR0, aR1); ctx.stroke();

    // Exact highest peak & 3 deepest valleys inside [uMinRib..uMaxRib]
    let bestPeakU = 0.5, bestPeakH = -1;
    for (let s = 0; s <= 120; s++) {
      const u = 0.24 + (0.78 - 0.24) * (s / 120);
      const h = sampleH(u);
      if (h > bestPeakH) { bestPeakH = h; bestPeakU = u; }
    }
    const valleyBins = [[0.22, 0.42], [0.46, 0.68], [0.72, 0.90]];
    const valleys = valleyBins.map(([lo, hi]) => {
      let bu = (lo + hi) * 0.5, bh = 2;
      for (let s = 0; s <= 40; s++) {
        const u = lo + (hi - lo) * (s / 40);
        const h = sampleH(u);
        if (h < bh) { bh = h; bu = u; }
      }
      return bu;
    });

    if (extrudeT > 0.08) {
      for (const vu of valleys) {
        const a = angStart + (angEnd - angStart) * vu;
        const sx = cx + Math.cos(a) * (ribbonR - ribbonThick * 0.65);
        const sy = cy + Math.sin(a) * (ribbonR - ribbonThick * 0.65);
        const [ex, ey] = carvedPt(vu);
        const tx = sx + (ex - sx) * extrudeT;
        const ty = sy + (ey - sy) * extrudeT;
        ctx.strokeStyle = C_SKY;
        ctx.lineWidth = 3.0 * k;
        ctx.beginPath(); ctx.moveTo(sx, sy); ctx.lineTo(tx, ty); ctx.stroke();
        const ang = Math.atan2(ty - sy, tx - sx);
        ctx.fillStyle = C_SKY;
        ctx.beginPath();
        ctx.moveTo(tx, ty);
        ctx.lineTo(tx - 15 * k * Math.cos(ang - 0.42), ty - 15 * k * Math.sin(ang - 0.42));
        ctx.lineTo(tx - 15 * k * Math.cos(ang + 0.42), ty - 15 * k * Math.sin(ang + 0.42));
        ctx.closePath(); ctx.fill();
      }
    }

    const aPeak = angStart + (angEnd - angStart) * bestPeakU;
    drawCallout(ctx, cx + Math.cos(aPeak) * ribbonR, cy + Math.sin(aPeak) * ribbonR,
      cx + Math.cos(aPeak) * ribbonR - 170 * k, cy + Math.sin(aPeak) * ribbonR - 105 * k,
      'white = high', C_CHALK, k, 'left');

    const aVal = angStart + (angEnd - angStart) * valleys[1];
    drawCallout(ctx, cx + Math.cos(aVal) * ribbonR, cy + Math.sin(aVal) * ribbonR,
      cx + Math.cos(aVal) * ribbonR + 100 * k, cy + Math.sin(aVal) * ribbonR - 115 * k,
      'black = deep', C_SKY, k, 'right');

    const [ox, oy] = outerPt(0.88);
    drawCallout(ctx, ox, oy, ox + 105 * k, oy - 90 * k, 'smooth tube', C_MUTED, k, 'right');
    ctx.restore();
  }

  if (phase === 'b06' || phase === 'b07' || phase === 'b08') {
    const camX = W * 0.095;
    const topY = cy - R - 20 * k;
    const nPix = 8;
    const stepY = 48 * k;

    ctx.font = `600 ${Math.round(26 * k)}px "JetBrains Mono", monospace`;
    ctx.fillStyle = C_MUTED;
    ctx.textBaseline = 'bottom';
    ctx.fillText('camera', camX - 30 * k, topY - 26 * k);

    let minCarvedY = Infinity;
    for (let i = 0; i <= N; i++) minCarvedY = Math.min(minCarvedY, carvedPts[i][1]);

    if (phase === 'b06') {
      ctx.font = `600 ${Math.round(24 * k)}px "JetBrains Mono", monospace`;
      ctx.fillStyle = C_CHALK;
      ctx.fillText('line of sight →', camX + 64 * k, topY + 26 * k);

      const activeRays = clamp(localT / 2.0, 0, 1) * nPix;
      for (let i = 0; i < nPix; i++) {
        const y = topY + i * stepY;
        const xOuter = intersectOuterAtY(y);
        const rayProg = clamp(activeRays - i, 0, 1);
        const hitOuter = xOuter !== null && rayProg > 0.85;

        ctx.fillStyle = hitOuter ? '#756355' : '#1A1E25';
        ctx.strokeStyle = hitOuter ? C_ORANGE : 'rgba(203,208,216,0.5)';
        ctx.lineWidth = 2.0 * k;
        ctx.fillRect(camX - 13 * k, y - 14 * k, 26 * k, 28 * k);
        ctx.strokeRect(camX - 13 * k, y - 14 * k, 26 * k, 28 * k);

        if (xOuter !== null && rayProg > 0.02) {
          const ex = camX + 20 * k + (xOuter - (camX + 20 * k)) * p3(rayProg);
          ctx.strokeStyle = 'rgba(242, 243, 245, 0.88)';
          ctx.lineWidth = 2.5 * k;
          ctx.beginPath(); ctx.moveTo(camX + 20 * k, y); ctx.lineTo(ex, y); ctx.stroke();
          if (rayProg > 0.85) drawDiamond(ctx, xOuter, y, 9 * k, C_ORANGE);
        }
      }
      // Point callout cleanly INSIDE the orange-hatched empty air pocket!
      const [ox, oy] = outerPt(0.62);
      const [cxP, cyP] = carvedPt(0.62);
      const midX = (ox + cxP) * 0.5, midY = (oy + cyP) * 0.5;
      drawCallout(ctx, midX, midY, ox + 115 * k, oy - 125 * k, 'painted, not there', C_ORANGE, k, 'right', 'assumes flat wall');
      if (localT > 1.1) {
        drawPill(ctx, W * 0.67, H * 0.72, 'tap · tap · tap — every ray paints stone', {
          k, fg: C_ORANGE, border: 'rgba(234,133,93,0.55)', fontSize: 24, align: 'center',
        });
      }
    }

    if (phase === 'b07') {
      const heroY = (cy - R) + (minCarvedY - (cy - R)) * 0.55;
      const beamProg = easeInOut(clamp((localT - 0.5) / 1.8));
      const xStart = camX + 20 * k;
      const xEnd = W * 0.94;
      const xCur = xStart + (xEnd - xStart) * beamProg;

      const cleared = beamProg > 0.65;
      ctx.fillStyle = cleared ? 'rgba(143, 198, 232, 0.25)' : '#1C222B';
      ctx.strokeStyle = C_SKY;
      ctx.lineWidth = 2.5 * k;
      ctx.fillRect(camX - 15 * k, heroY - 16 * k, 30 * k, 32 * k);
      ctx.strokeRect(camX - 15 * k, heroY - 16 * k, 30 * k, 32 * k);

      const bGrad = ctx.createLinearGradient(xStart, heroY, xCur, heroY);
      bGrad.addColorStop(0.0, C_CHALK);
      bGrad.addColorStop(0.48, C_CHALK);
      bGrad.addColorStop(0.66, C_SKY);
      bGrad.addColorStop(1.0, '#D1EEFF');

      ctx.save();
      ctx.strokeStyle = 'rgba(143, 198, 232, 0.36)';
      ctx.lineWidth = 16 * k;
      ctx.beginPath(); ctx.moveTo(xStart, heroY); ctx.lineTo(xCur, heroY); ctx.stroke();
      ctx.strokeStyle = bGrad;
      ctx.lineWidth = 4.6 * k;
      ctx.beginPath(); ctx.moveTo(xStart, heroY); ctx.lineTo(xCur, heroY); ctx.stroke();
      ctx.restore();

      if (beamProg > 0.08) {
        ctx.fillStyle = '#D1EEFF';
        ctx.beginPath();
        ctx.moveTo(xCur + 12 * k, heroY);
        ctx.lineTo(xCur - 14 * k, heroY - 9 * k);
        ctx.lineTo(xCur - 14 * k, heroY + 9 * k);
        ctx.closePath(); ctx.fill();
      }

      drawPill(ctx, xStart + 210 * k, heroY - 46 * k, 'line of sight', { k, fg: C_CHALK, fontSize: 23, align: 'center' });
      if (beamProg > 0.52) {
        drawPill(ctx, W * 0.72, heroY - 48 * k, 'slips past →', {
          k, fg: C_SKY, border: 'rgba(143,198,232,0.8)', bg: 'rgba(12,24,34,0.92)', fontSize: 26, align: 'center',
        });
      }
      const [ox, oy] = outerPt(0.40);
      drawCallout(ctx, ox, oy, ox - 85 * k, oy - 78 * k, 'old smooth edge', C_ORANGE, k, 'left');
    }

    if (phase === 'b08') {
      const volleyN = 10;
      const vStep = 40 * k;
      const vTop = cy - R - 20 * k;
      const sweep = clamp(localT / 1.4, 0, 1) * volleyN;

      for (let i = 0; i < volleyN; i++) {
        const y = vTop + i * vStep;
        const xRock = intersectCarvedAtY(y);
        const rp = clamp(sweep - i * 0.7, 0, 1);
        const missed = xRock === null;

        if (rp > 0.7) {
          ctx.fillStyle = missed ? 'rgba(143, 198, 232, 0.28)' : '#736355';
          ctx.strokeStyle = missed ? C_SKY : 'rgba(242,243,245,0.68)';
        } else {
          ctx.fillStyle = '#181C22';
          ctx.strokeStyle = 'rgba(203,208,216,0.45)';
        }
        ctx.lineWidth = 2.0 * k;
        ctx.fillRect(camX - 13 * k, y - 13 * k, 26 * k, 26 * k);
        ctx.strokeRect(camX - 13 * k, y - 13 * k, 26 * k, 26 * k);

        if (rp > 0.02) {
          const targetX = missed ? W * 0.94 : xRock;
          const ex = camX + 20 * k + (targetX - (camX + 20 * k)) * p3(rp);
          ctx.strokeStyle = missed ? 'rgba(143, 198, 232, 0.92)' : 'rgba(242, 243, 245, 0.76)';
          ctx.lineWidth = (missed ? 3.0 : 2.1) * k;
          ctx.beginPath(); ctx.moveTo(camX + 20 * k, y); ctx.lineTo(ex, y); ctx.stroke();
          if (!missed && rp > 0.8) drawDiamond(ctx, xRock, y, 7 * k, C_CHALK);
        }
      }
      drawPill(ctx, W * 0.72, H * 0.25, 'empty gap → see-through', {
        k, fg: C_SKY, border: 'rgba(143,198,232,0.78)', bg: 'rgba(12,24,34,0.90)', fontSize: 26, align: 'center',
      });
    }
  }

  ctx.restore();
  ctx.restore();
}

/**
 * 90-degree rotated UPWARD cutaway built natively for 9:16 Vertical Short!
 * Round-2 fix: Rock cleanly in upper half (y = 18%..48%), camera pixel strip cleanly BELOW rock
 * at y = 55%, ALL 6 rays firing strictly UPWARD (zero downward rays, zero caption overlap!).
 */
function drawPortraitUpwardCutaway(ctx, W, H, k, localT, dur, sampleH) {
  const bg = ctx.createRadialGradient(W * 0.5, H * 0.34, W * 0.1, W * 0.5, H * 0.38, H * 0.58);
  bg.addColorStop(0, '#1B222C');
  bg.addColorStop(1, '#101216');
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, W, H);

  // Curved rock occupies upper-left quadrant [x=0..0.64*W, y=0.20*H..0.48*H]
  // Smooth outer circle centered left of frame at (-0.42*W, 0.34*H), radius R = 1.06*W
  // Crest sits at x = cx + R = 0.64*W, y = 0.34*H!
  const cx = -W * 0.42;
  const cy = H * 0.34;
  const R = W * 1.06;
  const carveMax = W * 0.22;
  const a0 = -0.36, a1 = 0.36; // strictly spans y in [0.22*H .. 0.46*H] -> WELL ABOVE camera at y = 0.55*H!
  const N = 100;

  const isPlainPhase = localT < 2.5;
  const slipProg = clamp((localT - 2.5) / 1.6, 0, 1);

  const outerPt = (u) => {
    const a = a0 + (a1 - a0) * u;
    return [cx + Math.cos(a) * R, cy + Math.sin(a) * R];
  };
  const carvedPts = [];
  let maxCarvedX = -Infinity;
  for (let i = 0; i <= N; i++) {
    const u = i / N;
    const a = a0 + (a1 - a0) * u;
    const h = sampleH(u);
    const rc = R - (1 - h) * carveMax;
    const px = cx + Math.cos(a) * rc;
    const py = cy + Math.sin(a) * rc;
    carvedPts.push([px, py]);
    if (px > maxCarvedX) maxCarvedX = px;
  }

  // Intersect vertical UPWARD ray at x = rx against carved rock polygon -> highest Y (lowest on screen, first hit!)
  const hitCarvedFromBelow = (rx) => {
    let bestY = -Infinity; // closest to camera at bottom (largest Y)
    for (let i = 0; i < N; i++) {
      const [x0, y0] = carvedPts[i];
      const [x1, y1] = carvedPts[i + 1];
      if ((x0 <= rx && x1 >= rx) || (x1 <= rx && x0 >= rx)) {
        const dx = x1 - x0;
        if (Math.abs(dx) > 1e-6) {
          const yHit = y0 + (y1 - y0) * ((rx - x0) / dx);
          if (yHit > bestY) bestY = yHit;
        }
      }
    }
    return bestY > -Infinity ? bestY : null;
  };
  // Intersect vertical UPWARD ray at x = rx against smooth outer arc -> lower arc crossing (first hit!)
  const hitOuterFromBelow = (rx) => {
    const dx = rx - cx;
    if (dx >= R || dx <= 0) return null;
    const dy = Math.sqrt(R * R - dx * dx);
    const yHit = cy + dy;
    const ang = Math.atan2(dy, dx);
    return ang <= a1 ? yHit : null;
  };

  // Hatched empty air pocket
  if (slipProg < 0.96) {
    ctx.save();
    ctx.beginPath();
    for (let i = 0; i <= N; i++) {
      const [ox, oy] = outerPt(i / N);
      if (i === 0) ctx.moveTo(ox, oy); else ctx.lineTo(ox, oy);
    }
    for (let i = N; i >= 0; i--) ctx.lineTo(carvedPts[i][0], carvedPts[i][1]);
    ctx.closePath();
    ctx.clip();
    ctx.fillStyle = `rgba(168, 62, 26, ${0.30 * (1 - slipProg)})`;
    ctx.fillRect(0, 0, W, H);
    ctx.restore();
  }

  // Carved stone body
  ctx.beginPath();
  for (let i = 0; i <= N; i++) {
    if (i === 0) ctx.moveTo(carvedPts[i][0], carvedPts[i][1]); else ctx.lineTo(carvedPts[i][0], carvedPts[i][1]);
  }
  ctx.lineTo(0, carvedPts[N][1]);
  ctx.lineTo(0, carvedPts[0][1]);
  ctx.closePath();
  ctx.fillStyle = '#534C44';
  ctx.fill();
  ctx.strokeStyle = 'rgba(242,243,245,0.75)';
  ctx.lineWidth = 2.6 * k;
  ctx.stroke();

  // Outer smooth arc
  ctx.save();
  ctx.beginPath();
  for (let i = 0; i <= N; i++) {
    const [ox, oy] = outerPt(i / N);
    if (i === 0) ctx.moveTo(ox, oy); else ctx.lineTo(ox, oy);
  }
  if (!isPlainPhase) ctx.setLineDash([12 * k, 9 * k]);
  ctx.strokeStyle = isPlainPhase ? C_ORANGE : 'rgba(234,133,93,0.56)';
  ctx.lineWidth = (isPlainPhase ? 4.4 : 2.6) * k;
  ctx.stroke();
  ctx.restore();

  // Camera pixel row strictly BELOW rock at y = 55.5%, well ABOVE caption at y = 71.5%!
  const camY = H * 0.555;
  // Place 6 rays: 3 hit stone, 2 cross inside outer arc [maxCarvedX .. cx+R] and SLIP PAST, 1 open air!
  const crestX = cx + R;
  const xs = [
    maxCarvedX - W * 0.24,
    maxCarvedX - W * 0.14,
    maxCarvedX - W * 0.05,
    maxCarvedX + (crestX - maxCarvedX) * 0.36,
    maxCarvedX + (crestX - maxCarvedX) * 0.76,
    crestX + W * 0.07,
  ];

  ctx.font = `600 ${Math.round(25 * k)}px "JetBrains Mono", monospace`;
  ctx.fillStyle = C_MUTED;
  ctx.textBaseline = 'top';
  ctx.fillText('camera', xs[0] - 18 * k, camY + 22 * k);

  for (let i = 0; i < xs.length; i++) {
    const rx = xs[i];
    const yOuter = hitOuterFromBelow(rx);
    const yRock = hitCarvedFromBelow(rx);
    const isSlipHero = !isPlainPhase && yOuter !== null && yRock === null;
    const isOpen = yOuter === null;

    let destY = H * 0.18; // exits out top into glowing open air!
    if (isPlainPhase && yOuter !== null) destY = yOuter;
    else if (!isPlainPhase && yRock !== null) destY = yRock;
    // Clamp strictly UPWARD (never shoot downward below camera!)
    destY = Math.min(destY, camY - 40 * k);

    const pRay = isPlainPhase
      ? p3(clamp((localT - i * 0.12) / 0.52))
      : p3(clamp((localT - 2.5 - i * 0.07) / 0.52));
    const startY = camY - 18 * k;
    const curY = startY - (startY - destY) * (isPlainPhase ? pRay : Math.max(0.35, pRay));

    // Pixel box
    ctx.fillStyle = isSlipHero || isOpen ? 'rgba(143,198,232,0.28)' : '#736355';
    ctx.strokeStyle = isSlipHero ? C_SKY : isPlainPhase && yOuter !== null ? C_ORANGE : 'rgba(203,208,216,0.55)';
    ctx.lineWidth = 2.2 * k;
    ctx.fillRect(rx - 15 * k, camY - 13 * k, 30 * k, 26 * k);
    ctx.strokeRect(rx - 15 * k, camY - 13 * k, 30 * k, 26 * k);

    // Beam
    ctx.strokeStyle = isSlipHero ? C_SKY : 'rgba(242,243,245,0.84)';
    ctx.lineWidth = (isSlipHero ? 4.8 : 2.6) * k;
    ctx.beginPath(); ctx.moveTo(rx, startY); ctx.lineTo(rx, curY); ctx.stroke();

    if (isPlainPhase && yOuter !== null && pRay > 0.85) drawDiamond(ctx, rx, destY, 9 * k, C_ORANGE);
    if (!isPlainPhase && yRock !== null && pRay > 0.85) drawDiamond(ctx, rx, destY, 7 * k, C_CHALK);
    if (isSlipHero && pRay > 0.65) {
      ctx.fillStyle = C_SKY;
      ctx.beginPath();
      ctx.moveTo(rx, curY - 14 * k);
      ctx.lineTo(rx - 10 * k, curY + 10 * k);
      ctx.lineTo(rx + 10 * k, curY + 10 * k);
      ctx.closePath(); ctx.fill();
    }
  }

  if (isPlainPhase) {
    drawPill(ctx, W * 0.50, H * 0.21, 'assumes flat wall', { k, fg: C_ORANGE, border: 'rgba(234,133,93,0.7)', fontSize: 25, align: 'center' });
  } else {
    drawPill(ctx, W * 0.56, H * 0.20, 'slips past → see-through', { k, fg: C_SKY, border: 'rgba(143,198,232,0.8)', fontSize: 25, align: 'center' });
  }
}

function drawCallout(ctx, x0, y0, x1, y1, text, color, k, align = 'left', subtext = null) {
  ctx.save();
  ctx.strokeStyle = color;
  ctx.lineWidth = 2.2 * k;
  ctx.beginPath();
  ctx.moveTo(x0, y0);
  ctx.lineTo(x1, y1);
  const tailLen = 210 * k;
  const tailX = align === 'left' ? x1 - tailLen : x1 + tailLen;
  ctx.lineTo(tailX, y1);
  ctx.stroke();

  ctx.fillStyle = color;
  ctx.beginPath();
  ctx.arc(x0, y0, 5.5 * k, 0, Math.PI * 2);
  ctx.fill();

  ctx.font = `600 ${Math.round(27 * k)}px "JetBrains Mono", monospace`;
  ctx.textBaseline = 'bottom';
  const tx = align === 'left' ? tailX : x1 + 8 * k;
  ctx.fillText(text, tx, y1 - 8 * k);
  if (subtext) {
    ctx.font = `500 ${Math.round(22 * k)}px "JetBrains Mono", monospace`;
    ctx.fillStyle = C_MUTED;
    ctx.textBaseline = 'top';
    ctx.fillText(subtext, tx, y1 + 10 * k);
  }
  ctx.restore();
}

function drawDiamond(ctx, x, y, r, color) {
  ctx.save();
  ctx.fillStyle = color;
  ctx.beginPath();
  ctx.moveTo(x, y - r);
  ctx.lineTo(x + r, y);
  ctx.lineTo(x, y + r);
  ctx.lineTo(x - r, y);
  ctx.closePath();
  ctx.fill();
  ctx.restore();
}

/**
 * B09 Real Blender 5.3 Cycles Verified Proof Wipe on ACTUAL `docs/img/fig_limb@2x.jpg`!
 * Exact repo Cycles 8K benchmark: Panel 1 (`x=1064..2116`) = Hewn 8,316 tris vs Panel 2 (`x=2130..3182`) = Real 20,979,708 tris!
 * Pixel-locked to 0.0 px horizontal registration; full-bleed vertical in 9:16!
 */
export function drawB09CyclesLoupe(ctx, W, H, localT, dur, proofImgs, isPortrait) {
  const k = Math.min(W, H) / 1080.0;
  const limb = proofImgs.figLimb;
  if (!limb) return;

  // Measured exact pixel bounds in 3184x1408 fig_limb@2x.jpg (dx-corrected to 0.0 px!)
  const pW = 1052, pH = 1408;
  const xHewn = 1064;
  const xGt = 2130;

  // 9:16 = full-bleed vertical! 16:9 = sleek wide basalt gallery evidence frame!
  const lx = isPortrait ? 0 : 120 * k;
  const ly = isPortrait ? 0 : 94 * k;
  const lw = isPortrait ? W : W - 240 * k;
  const lh = isPortrait ? H : H - 176 * k;

  if (!isPortrait) {
    const bg = ctx.createRadialGradient(W * 0.5, H * 0.5, H * 0.05, W * 0.5, H * 0.5, W * 0.72);
    bg.addColorStop(0, '#1B2028');
    bg.addColorStop(1, '#0D0F13');
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, W, H);
  }

  // Slow 1.00x -> 1.10x push focused tightly on the backlit stone silhouette rim!
  const push = 1.0 + 0.10 * easeInOut(clamp(localT / dur));
  const drawPanel = (panelX0) => {
    // Aspect-preserving crop centered on the jagged stone rim inside the 1052x1408 panel
    const dstAsp = lw / lh;
    let cw, ch;
    if (isPortrait) {
      ch = pH / push;
      cw = ch * dstAsp;
      if (cw > pW) { cw = pW; ch = cw / dstAsp; }
    } else {
      cw = pW / push;
      ch = cw / dstAsp;
      if (ch > pH) { ch = pH; cw = ch * dstAsp; }
    }
    const sx = panelX0 + (pW - cw) * 0.52;
    const sy = (pH - ch) * 0.48;
    ctx.drawImage(limb, sx, sy, cw, ch, lx, ly, lw, lh);
  };

  const wipeFrac = 0.48 + 0.22 * Math.sin((localT / dur) * Math.PI * 2.1 - 0.5);
  const splitY = ly + lh * wipeFrac;

  ctx.save();
  if (!isPortrait) {
    roundRect(ctx, lx, ly, lw, lh, 16 * k);
    ctx.clip();
  }

  // Bottom half: Real 20,979,708 tris Cycles
  drawPanel(xGt);

  // Top half: Hewn 8,316 tris Cycles (clipped strictly above splitY)
  ctx.save();
  ctx.beginPath();
  ctx.rect(lx, ly, lw, splitY - ly);
  ctx.clip();
  drawPanel(xHewn);
  ctx.restore();

  // Gentle edge vignette to harmonize bright daylight Cycles rim with dark basalt stage
  const vGrad = ctx.createRadialGradient(lx + lw * 0.5, ly + lh * 0.5, lw * 0.30, lx + lw * 0.5, ly + lh * 0.5, lw * 0.78);
  vGrad.addColorStop(0, 'rgba(14,16,20,0)');
  vGrad.addColorStop(1, 'rgba(10,12,16,0.44)');
  ctx.fillStyle = vGrad;
  ctx.fillRect(lx, ly, lw, lh);

  // Crisp glowing glacier-sky horizontal wipe line
  ctx.strokeStyle = C_SKY;
  ctx.lineWidth = 3.6 * k;
  ctx.shadowColor = 'rgba(143,198,232,0.9)';
  ctx.shadowBlur = 14 * k;
  ctx.beginPath();
  ctx.moveTo(lx, splitY);
  ctx.lineTo(lx + lw, splitY);
  ctx.stroke();
  ctx.restore();

  if (!isPortrait) {
    ctx.save();
    ctx.strokeStyle = 'rgba(110, 214, 166, 0.58)';
    ctx.lineWidth = 2.2 * k;
    roundRect(ctx, lx, ly, lw, lh, 16 * k);
    ctx.stroke();
    ctx.restore();
  }

  const lblX = isPortrait ? 44 * k : lx + 28 * k;
  drawPill(ctx, lblX, Math.max(ly + (isPortrait ? H * 0.24 : 42 * k), splitY - 44 * k), '▲ Hewn · 8,316 tris', {
    k, fg: C_SKY, border: 'rgba(143,198,232,0.75)', fontSize: isPortrait ? 23 : 24,
  });
  drawPill(ctx, lblX, Math.min(ly + lh - (isPortrait ? H * 0.35 : 42 * k), splitY + 44 * k), '▼ Real · 20.98M tris', {
    k, fg: C_CHALK, border: 'rgba(242,243,245,0.6)', fontSize: isPortrait ? 23 : 24,
  });
  if (!isPortrait) {
    drawPill(ctx, lx + lw - 28 * k, ly + 42 * k, 'same camera · same light', {
      k, fg: C_EMERALD, border: 'rgba(110,214,166,0.6)', fontSize: 22, align: 'right',
    });
  }
}

/**
 * B10c Top-Right Real Blender 5.3 Contact + Blend Proof Inset (16:9 ONLY, zero white gutter!).
 * Crops strictly inside Panel 3 (`u = 0.686..0.990`) of `fig_contact_blend@2x.jpg`!
 */
export function drawB10BlenderProofInset(ctx, W, H, alpha, proofImgs, isPortrait) {
  if (isPortrait) return; // keep 9:16 clean & bold without tiny PIP clutter!
  const img = proofImgs.contactBlend;
  if (!img || alpha <= 0.01) return;
  const k = Math.min(W, H) / 1080.0;
  ctx.save();
  ctx.globalAlpha = clamp(alpha);
  const bw = 396 * k;
  const bh = 236 * k;
  const bx = W - bw - 44 * k;
  const by = 34 * k;

  ctx.save();
  roundRect(ctx, bx, by, bw, bh, 12 * k);
  ctx.clip();
  const iw = img.naturalWidth, ih = img.naturalHeight;
  // Strictly inside Panel 3 of the 3-panel triptych (zero white vertical divider!)
  ctx.drawImage(img, iw * 0.686, ih * 0.14, iw * 0.304, ih * 0.84, bx, by, bw, bh);
  ctx.fillStyle = 'rgba(12, 24, 18, 0.88)';
  ctx.fillRect(bx, by + bh - 42 * k, bw, 42 * k);
  ctx.restore();

  ctx.strokeStyle = 'rgba(110, 214, 166, 0.78)';
  ctx.lineWidth = 2.2 * k;
  roundRect(ctx, bx, by, bw, bh, 12 * k);
  ctx.stroke();

  ctx.font = `600 ${Math.round(19 * k)}px "JetBrains Mono", monospace`;
  ctx.fillStyle = C_EMERALD;
  ctx.textBaseline = 'middle';
  ctx.fillText('BLENDER 5.3 · REAL PROOF', bx + 16 * k, by + bh - 21 * k);
  ctx.restore();
}

/**
 * B12 Honest Catch Overlay: Vertical dotted `smooth tube` boundary LOCKED to exact projected
 * screen X of R=0.24m so ZERO pixels of Hewn (bottom) cross right of it, while crisp displaced
 * top half clearly juts outward!
 */
export function drawB12HonestCatch(ctx, W, H, localT, smoothLimbX, splitScreenY, isPortrait) {
  const k = Math.min(W, H) / 1080.0;
  const a = p3(localT / 0.35);
  ctx.save();
  ctx.globalAlpha = a;

  const lineX = smoothLimbX * W;
  const midY = splitScreenY * H;

  // Vertical dotted chalk smooth-tube boundary flush with Hewn's outer smooth cylinder!
  ctx.strokeStyle = 'rgba(242, 243, 245, 0.92)';
  ctx.lineWidth = 2.8 * k;
  ctx.setLineDash([11 * k, 8 * k]);
  ctx.beginPath();
  ctx.moveTo(lineX, 88 * k);
  ctx.lineTo(lineX, H - 172 * k);
  ctx.stroke();
  ctx.setLineDash([]);

  // Clean 2 px hairline divider between True displacement (top) and Hewn (bottom)
  ctx.strokeStyle = 'rgba(203, 208, 216, 0.45)';
  ctx.lineWidth = 2.0 * k;
  ctx.beginPath();
  ctx.moveTo(W * 0.06, midY);
  ctx.lineTo(W * 0.94, midY);
  ctx.stroke();

  drawPill(ctx, lineX + 20 * k, 122 * k, 'smooth tube', { k, fg: C_CHALK, fontSize: 23 });
  drawPill(ctx, Math.min(W - 44 * k, lineX + 54 * k), midY - 125 * k, 'True displacement · juts outward', {
    k, fg: C_ORANGE, border: 'rgba(234,133,93,0.72)', fontSize: 23,
  });
  drawPill(ctx, Math.min(W - 44 * k, lineX + 54 * k), midY + 115 * k, 'Hewn · carves inward only', {
    k, fg: C_SKY, border: 'rgba(143,198,232,0.72)', fontSize: 23,
  });

  // Compact unified catch card on left
  if (localT > 0.5) {
    const pCard = p3((localT - 0.5) / 0.35);
    ctx.globalAlpha = a * pCard;
    const cx = 44 * k, cy = 128 * k, cw = 435 * k, ch = 132 * k;
    ctx.fillStyle = 'rgba(16, 18, 23, 0.92)';
    ctx.strokeStyle = 'rgba(234, 133, 93, 0.65)';
    ctx.lineWidth = 2 * k;
    roundRect(ctx, cx, cy, cw, ch, 12 * k);
    ctx.fill(); ctx.stroke();

    ctx.textBaseline = 'middle';
    ctx.font = `700 ${Math.round(25 * k)}px "JetBrains Mono", monospace`;
    ctx.fillStyle = C_ORANGE;
    ctx.fillText('1. Carves inward only', cx + 22 * k, cy + 42 * k);
    ctx.fillStyle = C_CHALK;
    ctx.fillText('2. No rigged meshes yet', cx + 22 * k, cy + 92 * k);
  }
  ctx.restore();
}

/**
 * B13 Verbatim Blender 5.0+ v0.4.9 UI Walkthrough (`__init__.py` exact labels!).
 * Round-2 fixes:
 *  - Verbatim header `Contact (auto: objects in the relief)`
 *  - Includes `Invert relief`, `Normal Map`, `Relief Shadows`
 *  - `Blend into floor` UNCHECKED on vertical stone column (`__init__.py:170` default)
 *  - Live `Depth` slider shown on the `Hewn` Shader Node (`docs/user-guide.md:155`)
 *  - Lifted Step 1 card +44px clear of caption; 9:16 S07 lifted to y=33%..53% with highlighted Step 3!
 */
export function drawB13BlenderUI(ctx, W, H, localT, dur, liveDepthMeters, isPortrait) {
  const k = Math.min(W, H) / 1080.0;
  ctx.save();

  const clickNodeT = 0.65;
  const clickTabT = 1.35;
  const clickGenT = 2.05;
  const bakeEndT = 3.25;

  const nodeActive = localT >= clickNodeT;
  const tabActive = localT >= clickTabT;
  const genPressed = localT >= clickGenT && localT < clickGenT + 0.22;
  const isBaking = localT >= clickGenT && localT < bakeEndT;
  const bakedDone = localT >= bakeEndT;
  const bakeFrac = clamp((localT - clickGenT) / (bakeEndT - clickGenT));

  if (isPortrait) {
    // Stacked vertical 3-step card well ABOVE `3 CLICKS IN BLENDER 5.` (y=71.5%)!
    const px = 44 * k, py = H * 0.34, pw = W * 0.78, ph = H * 0.195;
    ctx.fillStyle = 'rgba(20, 23, 29, 0.94)';
    ctx.strokeStyle = 'rgba(143, 198, 232, 0.58)';
    ctx.lineWidth = 2.2 * k;
    roundRect(ctx, px, py, pw, ph, 16 * k);
    ctx.fill();
    ctx.stroke();

    const rows = [
      ['1', 'Click colour Image Texture', nodeActive, C_ORANGE, false],
      ['2', 'Open Sidebar (N) · Hewn tab', tabActive, C_SKY, false],
      ['3', 'Generate Hewn Material', true, C_SKY, true], // highlighted active Blender-blue CTA button!
    ];
    rows.forEach(([num, lbl, on, col, isBtn], idx) => {
      const ry = py + (28 + idx * 108) * k;
      if (isBtn) {
        ctx.fillStyle = '#3B75B5';
        ctx.strokeStyle = C_SKY;
        ctx.lineWidth = 2 * k;
        roundRect(ctx, px + 20 * k, ry - 4 * k, pw - 40 * k, 78 * k, 12 * k);
        ctx.fill(); ctx.stroke();
      }
      ctx.fillStyle = on ? col : 'rgba(255,255,255,0.18)';
      ctx.beginPath(); ctx.arc(px + 54 * k, ry + 35 * k, 22 * k, 0, Math.PI * 2); ctx.fill();
      ctx.font = `700 ${Math.round(24 * k)}px "JetBrains Mono", monospace`;
      ctx.fillStyle = '#0D1014';
      ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.fillText(num, px + 54 * k, ry + 36 * k);
      ctx.textAlign = 'left';
      ctx.fillStyle = '#FFFFFF';
      ctx.font = `700 ${Math.round(27 * k)}px "Bricolage Grotesque", sans-serif`;
      ctx.fillText(lbl, px + 92 * k, ry + 36 * k);
    });
    ctx.restore();
    return;
  }

  // --- 16:9 Verbatim Blender 5.0+ v0.4.9 Shading Layout ---
  const topH = 54 * k;
  const panelW = W * 0.32;
  const panelX = W - panelW;

  ctx.fillStyle = '#1D2025';
  ctx.fillRect(0, 0, W, topH);
  ctx.strokeStyle = '#2F353F';
  ctx.lineWidth = 1.4 * k;
  ctx.beginPath(); ctx.moveTo(0, topH); ctx.lineTo(W, topH); ctx.stroke();

  ctx.font = `600 ${Math.round(20 * k)}px "JetBrains Mono", monospace`;
  ctx.textBaseline = 'middle';
  ctx.fillStyle = C_ORANGE;
  ctx.beginPath(); ctx.arc(W * 0.33, topH * 0.5, 6 * k, 0, Math.PI * 2); ctx.fill();
  ctx.fillStyle = C_CHALK;
  ctx.fillText('Shading · Sidebar (N)', W * 0.33 + 16 * k, topH * 0.52);
  ctx.fillStyle = C_SKY;
  ctx.textAlign = 'right';
  ctx.fillText('EEVEE  ·  Cycles', W - 28 * k, topH * 0.52);
  ctx.textAlign = 'left';

  // Step 1 Floating Active Image Texture Node Card (lifted +44px clear of caption!)
  const nx = 42 * k, ny = H - 355 * k, nw = 445 * k, nh = 112 * k;
  ctx.fillStyle = 'rgba(22, 25, 31, 0.94)';
  ctx.strokeStyle = nodeActive ? C_ORANGE : 'rgba(203,208,216,0.38)';
  ctx.lineWidth = (nodeActive ? 2.8 : 1.6) * k;
  roundRect(ctx, nx, ny, nw, nh, 12 * k);
  ctx.fill(); ctx.stroke();

  ctx.fillStyle = nodeActive ? C_SKY : 'rgba(143,198,232,0.4)';
  ctx.beginPath(); ctx.arc(nx + 38 * k, ny + nh * 0.5, 21 * k, 0, Math.PI * 2); ctx.fill();
  ctx.fillStyle = '#0D1014'; ctx.font = `700 ${Math.round(22 * k)}px "JetBrains Mono", monospace`;
  ctx.textAlign = 'center'; ctx.fillText('1', nx + 38 * k, ny + nh * 0.52); ctx.textAlign = 'left';
  ctx.fillStyle = C_CHALK; ctx.font = `700 ${Math.round(22 * k)}px "JetBrains Mono", monospace`;
  ctx.fillText('Image Texture (Colour)', nx + 74 * k, ny + 38 * k);
  ctx.fillStyle = '#C8CDD6'; ctx.font = `500 ${Math.round(19 * k)}px "JetBrains Mono", monospace`;
  ctx.fillText('stone_diff_2k.jpg  ·  active', nx + 74 * k, ny + 76 * k);

  // Live `Hewn` Shader Node card (appears once generated, showing real live Depth tweak per user-guide.md:155!)
  if (bakedDone) {
    const hnx = panelX - 310 * k, hny = topH + 34 * k, hnw = 282 * k, hnh = 112 * k;
    ctx.fillStyle = 'rgba(24, 30, 38, 0.94)';
    ctx.strokeStyle = C_SKY;
    ctx.lineWidth = 2.0 * k;
    roundRect(ctx, hnx, hny, hnw, hnh, 10 * k);
    ctx.fill(); ctx.stroke();
    ctx.fillStyle = '#2E567E';
    ctx.beginPath(); ctx.roundRect(hnx, hny, hnw, 34 * k, [10 * k, 10 * k, 0, 0]); ctx.fill();
    ctx.fillStyle = C_CHALK; ctx.font = `700 ${Math.round(18 * k)}px "JetBrains Mono", monospace`;
    ctx.fillText('Hewn  (Shader Node)', hnx + 14 * k, hny + 18 * k);
    // Live Depth slider bar inside Hewn node
    const df = clamp((liveDepthMeters - 0.01) / 0.08);
    ctx.fillStyle = '#333A46';
    roundRect(ctx, hnx + 14 * k, hny + 50 * k, hnw - 28 * k, 42 * k, 6 * k);
    ctx.fill();
    ctx.fillStyle = 'rgba(143, 198, 232, 0.36)';
    roundRect(ctx, hnx + 14 * k, hny + 50 * k, (hnw - 28 * k) * df, 42 * k, 6 * k);
    ctx.fill();
    ctx.fillStyle = C_CHALK; ctx.font = `600 ${Math.round(19 * k)}px "JetBrains Mono", monospace`;
    ctx.fillText('Depth', hnx + 24 * k, hny + 72 * k);
    ctx.textAlign = 'right';
    ctx.fillText(`${liveDepthMeters.toFixed(3)} m`, hnx + hnw - 24 * k, hny + 72 * k);
    ctx.textAlign = 'left';
  }

  // Right Sidebar (N) > Hewn Panel (exact verbatim `__init__.py` controls!)
  ctx.fillStyle = '#23262C';
  ctx.fillRect(panelX, topH, panelW, H - topH);
  ctx.strokeStyle = '#363C47';
  ctx.beginPath(); ctx.moveTo(panelX, topH); ctx.lineTo(panelX, H); ctx.stroke();

  const ix = panelX + 26 * k;
  const iw = panelW - 52 * k;
  let y = topH + 28 * k;

  ctx.font = `600 ${Math.round(20 * k)}px "JetBrains Mono", monospace`;
  ctx.fillStyle = C_MUTED;
  ctx.fillText('Node', ix + 6 * k, y + 20 * k);
  ctx.fillText('Tool', ix + 98 * k, y + 20 * k);
  ctx.fillStyle = tabActive ? '#3D648F' : '#2E343D';
  roundRect(ctx, ix + 184 * k, y - 4 * k, 152 * k, 46 * k, 8 * k);
  ctx.fill();
  ctx.fillStyle = C_SKY;
  ctx.beginPath(); ctx.arc(ix + 210 * k, y + 19 * k, 15 * k, 0, Math.PI * 2); ctx.fill();
  ctx.fillStyle = '#0D1014'; ctx.font = `700 ${Math.round(18 * k)}px "JetBrains Mono", monospace`;
  ctx.textAlign = 'center'; ctx.fillText('2', ix + 210 * k, y + 20 * k); ctx.textAlign = 'left';
  ctx.fillStyle = C_CHALK; ctx.font = `700 ${Math.round(20 * k)}px "JetBrains Mono", monospace`;
  ctx.fillText('Hewn', ix + 236 * k, y + 20 * k);

  y += 66 * k;
  // Panel Depth (default 0.054 m before Generate)
  ctx.fillStyle = '#323741'; roundRect(ctx, ix, y, iw, 44 * k, 7 * k); ctx.fill();
  ctx.fillStyle = C_CHALK; ctx.font = `500 ${Math.round(19 * k)}px "JetBrains Mono", monospace`;
  ctx.fillText('Depth', ix + 14 * k, y + 23 * k);
  ctx.textAlign = 'right'; ctx.fillText('0.054 m', ix + iw - 14 * k, y + 23 * k); ctx.textAlign = 'left';

  y += 54 * k;
  ctx.fillStyle = '#2C313A'; roundRect(ctx, ix, y, iw, 44 * k, 7 * k); ctx.fill();
  ctx.fillStyle = C_MUTED; ctx.fillText('Quality', ix + 14 * k, y + 23 * k);
  ctx.fillStyle = C_CHALK; ctx.textAlign = 'right'; ctx.fillText('High ▼', ix + iw - 14 * k, y + 23 * k); ctx.textAlign = 'left';

  y += 56 * k;
  drawCheckbox(ctx, ix, y, 'Seamless (tile)', true, k);
  y += 40 * k;
  drawCheckbox(ctx, ix, y, 'Invert relief', false, k);
  y += 42 * k;
  ctx.fillStyle = '#2C313A'; roundRect(ctx, ix, y, iw, 40 * k, 6 * k); ctx.fill();
  ctx.fillStyle = C_MUTED; ctx.font = `500 ${Math.round(18 * k)}px "JetBrains Mono", monospace`;
  ctx.fillText('Normal Map', ix + 14 * k, y + 21 * k);
  ctx.fillStyle = C_CHALK; ctx.textAlign = 'right'; ctx.fillText('Auto ▼', ix + iw - 14 * k, y + 21 * k); ctx.textAlign = 'left';
  y += 48 * k;
  drawCheckbox(ctx, ix, y, 'Relief Shadows', true, k);

  y += 48 * k;
  // (3) Generate Hewn Material primary button
  const btnH = 66 * k;
  const btnGrad = ctx.createLinearGradient(ix, y, ix, y + btnH);
  btnGrad.addColorStop(0, genPressed ? '#5BA3D6' : '#4C82B5');
  btnGrad.addColorStop(1, genPressed ? '#3A74A4' : '#35608C');
  ctx.fillStyle = btnGrad; ctx.strokeStyle = C_SKY; ctx.lineWidth = (genPressed ? 3.2 : 2.0) * k;
  roundRect(ctx, ix, y, iw, btnH, 10 * k); ctx.fill(); ctx.stroke();

  ctx.fillStyle = C_SKY;
  ctx.beginPath(); ctx.arc(ix + 34 * k, y + btnH * 0.5, 18 * k, 0, Math.PI * 2); ctx.fill();
  ctx.fillStyle = '#0D1014'; ctx.font = `700 ${Math.round(20 * k)}px "JetBrains Mono", monospace`;
  ctx.textAlign = 'center'; ctx.fillText('3', ix + 34 * k, y + btnH * 0.52); ctx.textAlign = 'left';
  ctx.fillStyle = C_CHALK; ctx.font = `700 ${Math.round(22 * k)}px "Bricolage Grotesque", sans-serif`;
  ctx.fillText('Generate Hewn Material', ix + 64 * k, y + btnH * 0.52);

  y += btnH + 18 * k;
  if (isBaking) {
    ctx.fillStyle = '#2E343E'; roundRect(ctx, ix, y, iw, 12 * k, 6 * k); ctx.fill();
    ctx.fillStyle = C_SKY; roundRect(ctx, ix, y, iw * bakeFrac, 12 * k, 6 * k); ctx.fill();
    ctx.font = `500 ${Math.round(17 * k)}px "JetBrains Mono", monospace`;
    ctx.fillStyle = C_SKY;
    ctx.fillText(`~17 s 4K bake (4×) · ${Math.round(bakeFrac * 100)}%`, ix, y + 30 * k);
  } else {
    ctx.font = `500 ${Math.round(17 * k)}px "JetBrains Mono", monospace`;
    ctx.fillStyle = bakedDone ? C_EMERALD : C_MUTED;
    ctx.fillText(bakedDone ? '✓ Hewn material generated (~17 s 4K)' : '~17 s 4K bake · EEVEE & Cycles', ix, y + 12 * k);
  }

  y += 54 * k;
  ctx.strokeStyle = '#363C47';
  ctx.beginPath(); ctx.moveTo(ix, y - 12 * k); ctx.lineTo(ix + iw, y - 12 * k); ctx.stroke();
  // Verbatim `__init__.py:492` header!
  ctx.font = `600 ${Math.round(17 * k)}px "JetBrains Mono", monospace`;
  ctx.fillStyle = C_MUTED;
  ctx.fillText('Contact (auto: objects in the relief)', ix, y + 8 * k);
  drawCheckbox(ctx, ix, y + 34 * k, 'Settle objects', false, k);
  drawCheckbox(ctx, ix, y + 74 * k, 'Auto update', true, k);
  drawCheckbox(ctx, ix, y + 114 * k, 'Blend into floor', false, k); // OFF by default on vertical column!

  // Smooth cursor gliding: Step 1 -> Step 2 -> Step 3 Generate -> Hewn Shader Node live Depth!
  let curX = nx + 240 * k, curY = ny + 54 * k;
  if (localT < clickTabT) {
    const u = easeInOut(clamp((localT - 0.75) / 0.55));
    curX = (nx + 240 * k) * (1 - u) + (ix + 260 * k) * u;
    curY = (ny + 54 * k) * (1 - u) + (topH + 46 * k) * u;
  } else if (localT < bakeEndT) {
    const u = easeInOut(clamp((localT - clickTabT) / 0.6));
    curX = (ix + 260 * k) * (1 - u) + (ix + iw - 54 * k) * u;
    curY = (topH + 46 * k) * (1 - u) + (topH + 455 * k) * u;
  } else {
    const u = easeInOut(clamp((localT - bakeEndT) / 0.45));
    const df = clamp((liveDepthMeters - 0.01) / 0.08);
    const hnx = panelX - 310 * k, hnw = 282 * k;
    curX = (ix + iw - 54 * k) * (1 - u) + (hnx + 14 * k + (hnw - 28 * k) * df) * u;
    curY = (topH + 455 * k) * (1 - u) + (topH + 105 * k) * u;
  }
  drawCursor(ctx, curX, curY, k);
  ctx.restore();
}

function drawCheckbox(ctx, x, y, label, checked, k) {
  const s = 24 * k;
  ctx.fillStyle = checked ? '#4C82B5' : '#2C313A';
  ctx.strokeStyle = checked ? C_SKY : '#4F5766';
  ctx.lineWidth = 1.5 * k;
  roundRect(ctx, x, y, s, s, 5 * k);
  ctx.fill(); ctx.stroke();
  if (checked) {
    ctx.strokeStyle = C_CHALK; ctx.lineWidth = 2.5 * k;
    ctx.beginPath();
    ctx.moveTo(x + 5 * k, y + 12 * k);
    ctx.lineTo(x + 10 * k, y + 18 * k);
    ctx.lineTo(x + 19 * k, y + 6 * k);
    ctx.stroke();
  }
  ctx.fillStyle = C_CHALK;
  ctx.font = `500 ${Math.round(18 * k)}px "JetBrains Mono", monospace`;
  ctx.textBaseline = 'middle';
  ctx.fillText(label, x + s + 12 * k, y + s * 0.52);
}

function drawCursor(ctx, x, y, k) {
  ctx.save();
  ctx.translate(x, y);
  ctx.fillStyle = '#FFFFFF';
  ctx.strokeStyle = '#0B0C0E';
  ctx.lineWidth = 2.5 * k;
  ctx.beginPath();
  ctx.moveTo(0, 0); ctx.lineTo(0, 32 * k); ctx.lineTo(9 * k, 24 * k);
  ctx.lineTo(16 * k, 37 * k); ctx.lineTo(22 * k, 34 * k);
  ctx.lineTo(15 * k, 21 * k); ctx.lineTo(25 * k, 20 * k);
  ctx.closePath();
  ctx.fill(); ctx.stroke();
  ctx.restore();
}

/**
 * B14 End-Card Left-Third Architectural Lockup (`Hewn · Free & Open Source · GPL-3.0`).
 */
export function drawB14EndCard(ctx, W, H, localT, isPortrait) {
  if (isPortrait) return;
  const k = Math.min(W, H) / 1080.0;
  const a = p3(clamp((localT - 1.25) / 0.65));
  if (a <= 0.01) return;

  ctx.save();
  const sc = ctx.createLinearGradient(0, 0, W * 0.52, 0);
  sc.addColorStop(0.0, `rgba(11, 13, 17, ${0.88 * a})`);
  sc.addColorStop(0.66, `rgba(11, 13, 17, ${0.56 * a})`);
  sc.addColorStop(1.0, 'rgba(11, 13, 17, 0)');
  ctx.fillStyle = sc;
  ctx.fillRect(0, 0, W * 0.52, H);

  ctx.globalAlpha = a;
  const x = 84 * k;
  const dy = 18 * k * (1 - a);

  ctx.textBaseline = 'top';
  ctx.font = `800 ${Math.round(132 * k)}px "Bricolage Grotesque", sans-serif`;
  ctx.fillStyle = C_CHALK;
  ctx.fillText('Hewn', x, 224 * k + dy);

  ctx.font = `700 ${Math.round(46 * k)}px "Bricolage Grotesque", sans-serif`;
  ctx.fillStyle = C_SKY;
  ctx.fillText('Free & Open Source', x, 372 * k + dy);

  ctx.font = `500 ${Math.round(24 * k)}px "JetBrains Mono", monospace`;
  ctx.fillStyle = C_MUTED;
  ctx.fillText('Blender 5.0+  ·  EEVEE & Cycles  ·  118 KB', x, 448 * k + dy);

  ctx.strokeStyle = 'rgba(143, 198, 232, 0.58)';
  ctx.lineWidth = 2.2 * k;
  ctx.beginPath();
  ctx.moveTo(x, 506 * k + dy);
  ctx.lineTo(x + 420 * k * a, 506 * k + dy);
  ctx.stroke();

  // Verified GPL-3.0 licence (`readme.md:134`, `LICENSE:1-2`)!
  drawPill(ctx, x, 566 * k + dy, 'Download Free · GPL-3.0 ↓', {
    k, fg: C_CHALK, border: 'rgba(143,198,232,0.78)', bg: 'rgba(16, 28, 38, 0.92)', fontSize: 24,
  });
  ctx.restore();
}
