/* Launch Anatomy · tiny dependency-free SVG line charts with crosshair tooltips */
(function () {
  const NS = "http://www.w3.org/2000/svg";
  const el = (n, a = {}, p) => { const e = document.createElementNS(NS, n); for (const k in a) e.setAttribute(k, a[k]); if (p) p.appendChild(e); return e; };

  function niceTicks(min, max, n) {
    const span = max - min || 1, step0 = span / n, mag = Math.pow(10, Math.floor(Math.log10(step0)));
    const step = [1, 2, 2.5, 5, 10].map(m => m * mag).find(s => span / s <= n) || mag * 10;
    const out = []; for (let v = Math.ceil(min / step) * step; v <= max + 1e-9; v += step) out.push(+v.toFixed(10));
    return out;
  }

  /**
   * lineChart(container, {
   *   series: [{name, color, values:[...], lo?:[...], hi?:[...]}],
   *   xs: [...] (same length as values), xFmt, yFmt, yMin, yMax, xTicks:[...], ref:{y,label},
   *   height, tipTitle:(x)=>string, area:false
   * })
   */
  function lineChart(box, o) {
    box.innerHTML = "";
    const W = o.width || 720, H = o.height || 320, m = { t: 14, r: 18, b: 34, l: 54 };
    const iw = W - m.l - m.r, ih = H - m.t - m.b;
    const xs = o.xs, n = xs.length;
    let yMin = o.yMin, yMax = o.yMax;
    if (yMin == null || yMax == null) {
      const all = o.series.flatMap(s => [...s.values, ...(s.lo || []), ...(s.hi || [])]).filter(v => v != null);
      yMin = yMin ?? Math.min(...all); yMax = yMax ?? Math.max(...all);
      const pad = (yMax - yMin) * 0.06; yMin -= pad; yMax += pad;
    }
    const X = i => m.l + (iw * (xs[i] - xs[0])) / (xs[n - 1] - xs[0] || 1);
    const Xv = v => m.l + (iw * (v - xs[0])) / (xs[n - 1] - xs[0] || 1);
    const Y = v => m.t + ih * (1 - (v - yMin) / (yMax - yMin || 1));
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": o.aria || "" }, box);

    const g = el("g", { class: "grid" }, svg), ax = el("g", { class: "axis" }, svg);
    for (const t of niceTicks(yMin, yMax, 5)) {
      el("line", { x1: m.l, x2: W - m.r, y1: Y(t), y2: Y(t) }, g);
      const tx = el("text", { x: m.l - 8, y: Y(t) + 4, "text-anchor": "end" }, ax); tx.textContent = (o.yFmt || String)(t);
    }
    for (const t of (o.xTicks || niceTicks(xs[0], xs[n - 1], 6))) {
      const tx = el("text", { x: Xv(t), y: H - 10, "text-anchor": "middle" }, ax); tx.textContent = (o.xFmt || String)(t);
    }
    el("line", { x1: m.l, x2: W - m.r, y1: m.t + ih, y2: m.t + ih, stroke: "var(--line2)" }, svg);
    if (o.ref) {
      el("line", { x1: m.l, x2: W - m.r, y1: Y(o.ref.y), y2: Y(o.ref.y), stroke: "var(--line2)", "stroke-width": 1 }, svg);
      const t = el("text", { x: W - m.r, y: Y(o.ref.y) - 6, "text-anchor": "end", class: "lbl" }, svg); t.textContent = o.ref.label;
    }
    for (const s of o.series) {
      if (s.lo && s.hi) {
        let d = s.hi.map((v, i) => `${i ? "L" : "M"}${X(i)},${Y(v)}`).join("");
        d += s.lo.map((v, i) => [i, v]).reverse().map(([i, v]) => `L${X(i)},${Y(v)}`).join("") + "Z";
        el("path", { d, fill: s.color, "fill-opacity": 0.1, stroke: "none" }, svg);
      }
      if (o.area) {
        const d = s.values.map((v, i) => `${i ? "L" : "M"}${X(i)},${Y(v)}`).join("") + `L${X(n - 1)},${Y(yMin)}L${X(0)},${Y(yMin)}Z`;
        el("path", { d, fill: s.color, "fill-opacity": 0.1 }, svg);
      }
      const d = s.values.map((v, i) => `${i ? "L" : "M"}${X(i)},${Y(v)}`).join("");
      el("path", { d, fill: "none", stroke: s.color, "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" }, svg);
      if (s.endLabel !== false) {
        const yv = s.values[n - 1];
        el("circle", { cx: X(n - 1), cy: Y(yv), r: 4, fill: s.color, stroke: "var(--panel)", "stroke-width": 2 }, svg);
      }
    }
    // marker annotations [{x, y, label}]
    for (const a of (o.marks || [])) {
      el("circle", { cx: Xv(a.x), cy: Y(a.y), r: 4.5, fill: a.color, stroke: "var(--panel)", "stroke-width": 2 }, svg);
      const t = el("text", { x: Xv(a.x) + (a.dx ?? 8), y: Y(a.y) + (a.dy ?? -8), class: "lbl", "text-anchor": a.anchor || "start" }, svg);
      t.textContent = a.label;
    }

    // crosshair + tooltip
    const cross = el("line", { y1: m.t, y2: m.t + ih, stroke: "var(--muted)", "stroke-width": 1, opacity: 0 }, svg);
    const dots = o.series.map(s => el("circle", { r: 4, fill: s.color, stroke: "var(--panel)", "stroke-width": 2, opacity: 0 }, svg));
    const tip = document.createElement("div"); tip.className = "tip"; box.appendChild(tip);
    const hit = el("rect", { x: m.l, y: m.t, width: iw, height: ih, fill: "transparent", tabindex: 0 }, svg);
    let idx = n - 1;
    function show(i) {
      idx = Math.max(0, Math.min(n - 1, i));
      const x = X(idx); cross.setAttribute("x1", x); cross.setAttribute("x2", x); cross.setAttribute("opacity", 0.6);
      tip.textContent = "";
      const tt = document.createElement("div"); tt.className = "t"; tt.textContent = o.tipTitle ? o.tipTitle(xs[idx]) : String(xs[idx]); tip.appendChild(tt);
      o.series.forEach((s, k) => {
        const v = s.values[idx];
        dots[k].setAttribute("cx", x); dots[k].setAttribute("cy", Y(v)); dots[k].setAttribute("opacity", v == null ? 0 : 1);
        const row = document.createElement("div"); row.className = "row";
        const key = document.createElement("i"); key.style.background = s.color;
        const b = document.createElement("b"); b.textContent = v == null ? "–" : (o.tipFmt || o.yFmt || String)(v);
        const nm = document.createElement("span"); nm.textContent = s.name;
        row.append(key, b, nm); tip.appendChild(row);
      });
      const r = box.getBoundingClientRect(), sx = r.width / W;
      tip.style.opacity = 1;
      const left = x * sx + 14, tw = tip.offsetWidth;
      tip.style.left = (left + tw > r.width ? x * sx - tw - 14 : left) + "px";
      tip.style.top = (m.t * sx + 4) + "px";
    }
    function hide() { cross.setAttribute("opacity", 0); dots.forEach(d => d.setAttribute("opacity", 0)); tip.style.opacity = 0; }
    function fromEvent(e) {
      const r = svg.getBoundingClientRect(), px = ((e.clientX - r.left) / r.width) * W;
      let best = 0, bd = Infinity; for (let i = 0; i < n; i++) { const d = Math.abs(X(i) - px); if (d < bd) { bd = d; best = i; } }
      return best;
    }
    hit.addEventListener("pointermove", e => show(fromEvent(e)));
    hit.addEventListener("pointerleave", hide);
    hit.addEventListener("focus", () => show(idx));
    hit.addEventListener("blur", hide);
    hit.addEventListener("keydown", e => { if (e.key === "ArrowRight") show(idx + 1); if (e.key === "ArrowLeft") show(idx - 1); });
    return { svg };
  }

  function spark(box, values, color, w = 120, h = 28) {
    box.innerHTML = "";
    const min = Math.min(...values), max = Math.max(...values), n = values.length;
    const svg = el("svg", { viewBox: `0 0 ${w} ${h}`, width: w, height: h }, box);
    const d = values.map((v, i) => `${i ? "L" : "M"}${(w - 4) * i / (n - 1) + 2},${h - 3 - (h - 6) * (v - min) / (max - min || 1)}`).join("");
    el("path", { d, fill: "none", stroke: color, "stroke-width": 1.6, "stroke-linejoin": "round" }, svg);
  }

  function table(box, headers, rows) {
    const t = document.createElement("table"), tr = document.createElement("tr");
    headers.forEach(h => { const th = document.createElement("th"); th.textContent = h; tr.appendChild(th); });
    const th = document.createElement("thead"); th.appendChild(tr); t.appendChild(th);
    const tb = document.createElement("tbody");
    rows.forEach(r => { const row = document.createElement("tr"); r.forEach(c => { const td = document.createElement("td"); td.textContent = c; row.appendChild(td); }); tb.appendChild(row); });
    t.appendChild(tb); box.appendChild(t);
  }

  window.LA = { lineChart, spark, table };
})();
