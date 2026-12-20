/* Pure SVG Visualization Suite — BoardGames DB Studio */
(function () {
  "use strict";

  const PALETTE = [
    "#1b7a4a",
    "#0f766e",
    "#2563eb",
    "#b45309",
    "#7c3aed",
    "#db2777",
    "#475569",
    "#059669",
  ];

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function polar(cx, cy, r, deg) {
    const rad = ((deg - 90) * Math.PI) / 180;
    return { x: cx + r * Math.cos(rad), y: cy + r * Math.sin(rad) };
  }

  function arcPath(cx, cy, rOuter, rInner, startDeg, endDeg) {
    const s = endDeg - startDeg >= 359.99 ? 359.98 : endDeg - startDeg;
    const e = startDeg + s;
    const large = s > 180 ? 1 : 0;
    const p1 = polar(cx, cy, rOuter, startDeg);
    const p2 = polar(cx, cy, rOuter, e);
    const p3 = polar(cx, cy, rInner, e);
    const p4 = polar(cx, cy, rInner, startDeg);
    return `M ${p1.x.toFixed(2)} ${p1.y.toFixed(2)} A ${rOuter} ${rOuter} 0 ${large} 1 ${p2.x.toFixed(2)} ${p2.y.toFixed(2)} L ${p3.x.toFixed(2)} ${p3.y.toFixed(2)} A ${rInner} ${rInner} 0 ${large} 0 ${p4.x.toFixed(2)} ${p4.y.toFixed(2)} Z`;
  }

  /* 1. Interactive Domain Donut Chart */
  function renderDomainDonut(domains, selectedId) {
    const total = domains.reduce((s, d) => s + Number(d.game_count), 0) || 1;
    let angle = 0;
    const slices = domains.map((d, i) => {
      const val = Number(d.game_count);
      const span = (val / total) * 360;
      const start = angle;
      angle += span;
      const color = PALETTE[i % PALETTE.length];
      const dim = selectedId !== "" && String(selectedId) !== String(d.domain_id) ? " dimmed" : "";
      return `<path class="donut-slice${dim}" data-domain="${d.domain_id}" d="${arcPath(76, 76, 68, 44, start, start + span - 1.1)}" fill="${color}"><title>${esc(d.domain_name)}: ${val.toLocaleString()} games (★${Number(d.avg_rating).toFixed(2)})</title></path>`;
    }).join("");

    const activeDom = selectedId !== "" ? domains.find((d) => String(d.domain_id) === String(selectedId)) : null;
    const centerBig = activeDom ? Number(activeDom.game_count).toLocaleString() : total.toLocaleString();
    const centerSub = activeDom ? (activeDom.domain_name.split(" ")[0]) : "domain tags";

    const legend = domains.map((d, i) => {
      const color = PALETTE[i % PALETTE.length];
      const active = String(selectedId) === String(d.domain_id) ? " active" : "";
      return `
        <button type="button" class="legend-item${active}" data-domain="${d.domain_id}">
          <span class="legend-dot" style="background:${color}"></span>
          <span class="legend-name">${esc(d.domain_name.replace(" Games", ""))}</span>
          <span class="legend-count">${Number(d.game_count).toLocaleString()}</span>
        </button>
      `;
    }).join("");

    return `
      <div class="donut-layout">
        <svg class="donut-svg" viewBox="0 0 152 152" role="img" aria-label="Games by domain">
          ${slices}
          <text x="76" y="73" text-anchor="middle" font-size="16" font-weight="800" fill="#0f172a">${esc(centerBig)}</text>
          <text x="76" y="90" text-anchor="middle" font-size="10.5" fill="#64748b" font-weight="600">${esc(centerSub)}</text>
        </svg>
        <div class="donut-legend">${legend}</div>
      </div>
    `;
  }

  /* 2. RQ1 Bubble Scatter Chart (Votes vs Mean Rating) */
  function renderBubbleChart(items) {
    const W = 560, H = 260, pL = 48, pR = 24, pT = 18, pB = 38;
    const plotW = W - pL - pR, plotH = H - pT - pB;
    const votes = items.map((d) => Number(d.votes));
    const ratings = items.map((d) => Number(d.avg_rating));
    const games = items.map((d) => Number(d.games));

    const maxX = Math.max(...votes, 1) * 1.18;
    const minY = Math.floor((Math.min(...ratings, 5.5) - 0.30) * 10) / 10;
    const maxY = Math.ceil((Math.max(...ratings, 7.2) + 0.28) * 10) / 10;
    const maxG = Math.max(...games, 1);

    const sx = (v) => pL + (v / maxX) * plotW;
    const sy = (r) => pT + plotH - ((r - minY) / Math.max(maxY - minY, 0.2)) * plotH;
    const sr = (g) => 9 + Math.sqrt(g / maxG) * 18;

    const yTicks = 4;
    let grid = "";
    for (let i = 0; i <= yTicks; i++) {
      const rv = minY + ((maxY - minY) * i) / yTicks;
      const y = sy(rv);
      grid += `<line x1="${pL}" y1="${y.toFixed(1)}" x2="${W - pR}" y2="${y.toFixed(1)}" stroke="#e6ece8" stroke-dasharray="3 3" />`;
      grid += `<text x="${pL - 7}" y="${(y + 3.5).toFixed(1)}" text-anchor="end" font-size="10.5" fill="#64748b">${rv.toFixed(1)}</text>`;
    }
    const xTicks = [0, 0.33, 0.66, 1];
    xTicks.forEach((t) => {
      const xv = maxX * t;
      const x = sx(xv);
      const lbl = xv >= 1e6 ? `${(xv / 1e6).toFixed(1)}M` : (xv === 0 ? "0" : `${Math.round(xv / 1000)}k`);
      grid += `<text x="${x.toFixed(1)}" y="${H - 18}" text-anchor="middle" font-size="10" fill="#64748b">${lbl}</text>`;
    });

    const labelPos = (name, cx, cy, r) => {
      // Explicit collision-free label placements for the 8 domains & 6 mechanics
      const posMap = {
        "Wargames":               { x: cx,         y: cy - r - 6,  a: "middle" },
        "Customizable Games":     { x: cx - r + 2, y: cy - r - 6,  a: "start"  },
        "Abstract Games":         { x: cx,         y: cy + r + 13, a: "middle" },
        "Party Games":            { x: cx + r + 6, y: cy + 4,      a: "start"  },
        "Children's Games":       { x: cx + r + 6, y: cy + 4,      a: "start"  },
        "Thematic Games":         { x: cx,         y: cy - r - 6,  a: "middle" },
        "Family Games":           { x: cx,         y: cy + r + 13, a: "middle" },
        "Strategy Games":         { x: cx - r - 7, y: cy + 4,      a: "end"    },
        "End Game Bonuses":       { x: cx + r + 6, y: cy - 1,      a: "start"  },
        "Solo / Solitaire Game":  { x: cx + r + 6, y: cy + 4,      a: "start"  },
        "Drafting":               { x: cx,         y: cy + r + 13, a: "middle" },
        "Variable Player Powers": { x: cx,         y: cy - r - 6,  a: "middle" },
        "Dice Rolling":           { x: cx,         y: cy + r + 13, a: "middle" },
        "Hand Management":        { x: cx + 10,    y: cy - r - 7,  a: "end"    },
      };
      if (posMap[name]) return posMap[name];
      return {
        x: cx > W - 140 ? cx - r - 6 : cx,
        y: cy - r - 6,
        a: cx > W - 140 ? "end" : "middle",
      };
    };

    const circles = items.map((d, i) => {
      const cx = sx(Number(d.votes));
      const cy = sy(Number(d.avg_rating));
      const r = sr(Number(d.games));
      const fill = d.rank1 ? "#b45309" : PALETTE[i % PALETTE.length];
      return `
        <circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${r.toFixed(1)}" fill="${fill}" fill-opacity="0.80" stroke="#fff" stroke-width="1.6">
          <title>${esc(d.label)}: ★${Number(d.avg_rating).toFixed(3)} · ${Number(d.votes).toLocaleString()} votes · ${Number(d.games).toLocaleString()} games</title>
        </circle>
      `;
    }).join("");

    const labels = items.map((d) => {
      const cx = sx(Number(d.votes));
      const cy = sy(Number(d.avg_rating));
      const r = sr(Number(d.games));
      const p = labelPos(d.label, cx, cy, r);
      const short = d.label.replace(" Games", "").replace(" / Solitaire Game", "");
      return `
        <text x="${p.x.toFixed(1)}" y="${p.y.toFixed(1)}" text-anchor="${p.a}" font-size="10.2" font-weight="700" fill="#0f172a" stroke="#ffffff" stroke-width="3.4" stroke-linejoin="round" paint-order="stroke">${esc(short)}</text>
      `;
    }).join("");

    return `
      <div class="chart-svg-wrap">
        <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Votes versus mean rating bubble chart">
          ${grid}
          <line x1="${pL}" y1="${pT + plotH}" x2="${W - pR}" y2="${pT + plotH}" stroke="#94a3b8" />
          <line x1="${pL}" y1="${pT}" x2="${pL}" y2="${pT + plotH}" stroke="#94a3b8" />
          ${circles}
          ${labels}
          <text x="${(pL + W - pR) / 2}" y="${H - 4}" text-anchor="middle" font-size="10.5" fill="#64748b" font-weight="600">Total Votes (size = games)</text>
          <text x="13" y="${pT + plotH / 2}" text-anchor="middle" font-size="10.5" fill="#64748b" font-weight="600" transform="rotate(-90 13 ${pT + plotH / 2})">Mean Rating</text>
        </svg>
      </div>
    `;
  }

  /* 3. RQ2 Dual-Axis Chart (Bars = Rating, Line = Avg Owners) */
  function renderDualAxisRQ2(rows) {
    const W = 560, H = 260, pL = 44, pR = 54, pT = 28, pB = 38;
    const plotW = W - pL - pR, plotH = H - pT - pB;
    const minR = 5.0, maxR = 8.0;
    const minO = 1000, maxO = 2200;
    const step = plotW / rows.length;
    const barW = Math.min(58, step * 0.56);

    const syR = (v) => pT + plotH - ((v - minR) / (maxR - minR)) * plotH;
    const syO = (v) => pT + plotH - ((v - minO) / (maxO - minO)) * plotH;

    let grid = "";
    [5.0, 6.0, 7.0, 8.0].forEach((r) => {
      const y = syR(r);
      grid += `<line x1="${pL}" y1="${y.toFixed(1)}" x2="${W - pR}" y2="${y.toFixed(1)}" stroke="#e6ece8" stroke-dasharray="3 3" />`;
      grid += `<text x="${pL - 7}" y="${(y + 3.5).toFixed(1)}" text-anchor="end" font-size="10" fill="#1b7a4a" font-weight="600">${r.toFixed(1)}</text>`;
    });
    [1000, 1400, 1800, 2200].forEach((o) => {
      const y = syO(o);
      grid += `<text x="${W - pR + 7}" y="${(y + 3.5).toFixed(1)}" font-size="10" fill="#b45309" font-weight="600">${(o / 1000).toFixed(1)}k</text>`;
    });

    const bars = rows.map((d, i) => {
      const cx = pL + step * i + step / 2;
      const y = syR(Number(d.avg_rating));
      const h = pT + plotH - y;
      return `
        <rect x="${(cx - barW / 2).toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${h.toFixed(1)}" rx="6" fill="#1b7a4a" fill-opacity="0.82" />
        <text x="${cx.toFixed(1)}" y="${(pT + plotH - 8).toFixed(1)}" text-anchor="middle" font-size="11" font-weight="800" fill="#ffffff">${Number(d.avg_rating).toFixed(2)}</text>
        <text x="${cx.toFixed(1)}" y="${H - 18}" text-anchor="middle" font-size="11.5" font-weight="700" fill="#0f172a">${esc(d.weight_band)}</text>
        <text x="${cx.toFixed(1)}" y="${H - 4}" text-anchor="middle" font-size="9.5" fill="#64748b">${Number(d.games).toLocaleString()} games</text>
      `;
    }).join("");

    const pts = rows.map((d, i) => ({
      x: pL + step * i + step / 2,
      y: syO(Number(d.avg_owners)),
      v: Number(d.avg_owners),
      peak: d.weight_band === "3 to <4",
    }));
    const poly = pts.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");
    const dots = pts.map((p) => {
      const txt = Math.round(p.v).toLocaleString();
      const pw = Math.max(38, txt.length * 6.8 + 10);
      return `
        <circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="${p.peak ? 6.5 : 5}" fill="#b45309" stroke="#fff" stroke-width="2" />
        <rect x="${(p.x - pw / 2).toFixed(1)}" y="${(p.y - 25).toFixed(1)}" width="${pw.toFixed(1)}" height="16" rx="4" fill="#fffbeb" stroke="#fcd34d" stroke-width="1" />
        <text x="${p.x.toFixed(1)}" y="${(p.y - 13.5).toFixed(1)}" text-anchor="middle" font-size="10.2" font-weight="800" fill="#92400e">${txt}</text>
      `;
    }).join("");

    return `
      <div class="chart-svg-wrap">
        <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Complexity versus rating and ownership dual axis chart">
          <rect x="${pL}" y="5" width="12" height="10" rx="2" fill="#1b7a4a" />
          <text x="${pL + 16}" y="14" font-size="10.5" fill="#0f172a" font-weight="700">Mean Rating (left)</text>
          <circle cx="${pL + 135}" cy="10" r="4.5" fill="#b45309" />
          <text x="${pL + 144}" y="14" font-size="10.5" fill="#0f172a" font-weight="700">Avg Owners (right)</text>
          ${grid}
          ${bars}
          <polyline fill="none" stroke="#b45309" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round" points="${poly}" />
          ${dots}
        </svg>
      </div>
    `;
  }

  /* 4. RQ3 Combo Chart (Volume Bars + Mean Play-Time Line) */
  function renderComboDecadeRQ3(rows, mode = "all") {
    const W = 560, H = 260, pL = 44, pR = 46, pT = 28, pB = 34;
    const plotW = W - pL - pR, plotH = H - pT - pB;
    const step = plotW / rows.length;
    const barW = Math.min(44, step * 0.58);

    const maxTitles = Math.max(...rows.map((r) => Number(r.titles)), 1) * 1.15;
    const times = rows.map((r) => (mode === "capped" ? Number(r.mean_up_to_600) : Number(r.mean_min)));
    const maxTime = Math.max(...times, 1) * 1.22;

    const syT = (v) => pT + plotH - (v / maxTitles) * plotH;
    const syM = (v) => pT + plotH - (v / maxTime) * plotH;

    let grid = "";
    [0, 0.5, 1].forEach((t) => {
      const y = pT + plotH * (1 - t);
      grid += `<line x1="${pL}" y1="${y.toFixed(1)}" x2="${W - pR}" y2="${y.toFixed(1)}" stroke="#e6ece8" stroke-dasharray="3 3" />`;
      grid += `<text x="${pL - 6}" y="${(y + 3.5).toFixed(1)}" text-anchor="end" font-size="9.5" fill="#64748b">${Math.round(maxTitles * t).toLocaleString()}</text>`;
      grid += `<text x="${W - pR + 6}" y="${(y + 3.5).toFixed(1)}" font-size="9.5" fill="${mode === "all" ? "#b45309" : "#1b7a4a"}" font-weight="600">${Math.round(maxTime * t)}m</text>`;
    });

    const bars = rows.map((r, i) => {
      const cx = pL + step * i + step / 2;
      const y = syT(Number(r.titles));
      const h = pT + plotH - y;
      return `
        <rect x="${(cx - barW / 2).toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${h.toFixed(1)}" rx="5" fill="#dbe6df">
          <title>${r.decade}s: ${Number(r.titles).toLocaleString()} titles</title>
        </rect>
        <text x="${cx.toFixed(1)}" y="${H - 12}" text-anchor="middle" font-size="11" font-weight="700" fill="#0f172a">${r.decade}s</text>
      `;
    }).join("");

    const pts = rows.map((r, i) => ({
      x: pL + step * i + step / 2,
      y: syM(times[i]),
      v: times[i],
      outlier: r.decade === 1970 && mode === "all",
    }));
    const lineColor = mode === "all" ? "#b45309" : "#1b7a4a";
    const poly = pts.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");
    const dots = pts.map((p) => `
      <circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="${p.outlier ? 6.5 : 4.5}" fill="${p.outlier ? "#b91c1c" : lineColor}" stroke="#fff" stroke-width="2" />
      <text x="${p.x.toFixed(1)}" y="${(p.y - 9).toFixed(1)}" text-anchor="middle" font-size="10" font-weight="800" fill="${p.outlier ? "#b91c1c" : "#0f172a"}">${p.v.toFixed(0)}m</text>
    `).join("");

    return `
      <div class="chart-svg-wrap">
        <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Decade volume and play time combo chart">
          <rect x="${pL}" y="5" width="12" height="10" rx="2" fill="#dbe6df" />
          <text x="${pL + 16}" y="14" font-size="10.5" fill="#475569" font-weight="700">Games Released (left)</text>
          <circle cx="${pL + 150}" cy="10" r="4.5" fill="${lineColor}" />
          <text x="${pL + 159}" y="14" font-size="10.5" fill="#0f172a" font-weight="700">${mode === "all" ? "Avg Minutes — All" : "Avg Minutes (≤ 600m)"}</text>
          ${grid}
          ${bars}
          <polyline fill="none" stroke="${lineColor}" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" points="${poly}" />
          ${dots}
        </svg>
      </div>
    `;
  }

  /* 5. RQ4 Horizontal Lollipop Chart */
  function renderLollipopChart(rows) {
    const W = 560, rowH = 24, pT = 8, pB = 10, labelW = 148, pR = 64;
    const H = pT + rows.length * rowH + pB;
    const maxV = Math.max(...rows.map((r) => Number(r.avg_owners)), 1);
    const barW = W - labelW - pR;

    const items = rows.map((r, i) => {
      const y = pT + i * rowH + rowH / 2;
      const v = Number(r.avg_owners);
      const xEnd = labelW + (v / maxV) * barW;
      const c = i === 0 ? "#b45309" : "#1b7a4a";
      return `
        <text x="${labelW - 10}" y="${y + 4}" text-anchor="end" font-size="11.2" font-weight="${i === 0 ? 800 : 600}" fill="#0f172a">${r.min_players}–${r.max_players}p · ${r.min_age}+</text>
        <line x1="${labelW}" y1="${y}" x2="${xEnd.toFixed(1)}" y2="${y}" stroke="${c}" stroke-width="3" stroke-linecap="round" />
        <circle cx="${xEnd.toFixed(1)}" cy="${y}" r="${i === 0 ? 6.2 : 5}" fill="${c}" stroke="#fff" stroke-width="1.5" />
        <text x="${(xEnd + 10).toFixed(1)}" y="${y + 4}" font-size="10.8" font-weight="700" fill="${i === 0 ? "#92400e" : "#0f172a"}">${Math.round(v).toLocaleString()}</text>
      `;
    }).join("");

    return `
      <div class="chart-svg-wrap">
        <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Top 10 player and age formats lollipop chart">
          <line x1="${labelW}" y1="${pT}" x2="${labelW}" y2="${H - pB}" stroke="#cbd5cf" />
          ${items}
        </svg>
      </div>
    `;
  }

  /* 6. Redundancy Reduction Donut Ring (-68.1%) */
  function renderRedundancyRing() {
    const r = 56, cx = 74, cy = 74;
    const circ = 2 * Math.PI * r;
    const pct = 0.681;
    const dash = circ * pct;
    return `
      <svg width="148" height="148" viewBox="0 0 148 148" role="img" aria-label="68.1 percent scalar redundancy eliminated">
        <circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="#e5ebe7" stroke-width="14" />
        <circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="#1b7a4a" stroke-width="14"
          stroke-dasharray="${dash.toFixed(1)} ${circ.toFixed(1)}" stroke-linecap="round"
          transform="rotate(-90 ${cx} ${cy})" />
        <text x="${cx}" y="${cy - 2}" text-anchor="middle" font-size="24" font-weight="900" fill="#1b7a4a">−68.1%</text>
        <text x="${cx}" y="${cy + 17}" text-anchor="middle" font-size="10.5" font-weight="600" fill="#64748b">scalar cells</text>
      </svg>
      <div class="small muted">764,172 → <strong>243,924</strong> cells</div>
    `;
  }

  /* 7. Flat 1NF vs BCNF Row Count Bars */
  function renderNormBarChart() {
    const items = [
      { label: "Flat R_1NF", value: 63681, color: "#b91c1c" },
      { label: "game_mechanics", value: 56748, color: "#1b7a4a" },
      { label: "raw_data (UNF)", value: 20343, color: "#64748b" },
      { label: "games", value: 20327, color: "#1b7a4a" },
      { label: "game_metrics", value: 20327, color: "#1b7a4a" },
      { label: "game_domains", value: 11689, color: "#0f766e" },
      { label: "mechanics", value: 182, color: "#2563eb" },
      { label: "domains", value: 8, color: "#2563eb" },
    ];
    const W = 520, rowH = 22, labelW = 115, pR = 56, maxV = 65000;
    const H = 10 + items.length * rowH;
    const barMax = W - labelW - pR;
    const rows = items.map((d, i) => {
      const y = 6 + i * rowH;
      const w = Math.max(3, (d.value / maxV) * barMax);
      return `
        <text x="${labelW - 8}" y="${y + 13}" text-anchor="end" font-size="11" font-weight="600" fill="#1e293b">${esc(d.label)}</text>
        <rect x="${labelW}" y="${y + 3}" width="${barMax}" height="13" rx="4" fill="#edf2ef" />
        <rect x="${labelW}" y="${y + 3}" width="${w.toFixed(1)}" height="13" rx="4" fill="${d.color}" />
        <text x="${labelW + w + 6}" y="${y + 13}" font-size="10.5" font-weight="700" fill="#0f172a">${d.value.toLocaleString()}</text>
      `;
    }).join("");
    return `<div class="chart-svg-wrap"><div class="card-title" style="margin-bottom:6px">Row Counts After Normalization</div><svg viewBox="0 0 ${W} ${H}">${rows}</svg></div>`;
  }

  /* 8. Interactive 6-Table ER Diagram */
  function renderERDiagram(tables, selectedName) {
    const byName = Object.fromEntries(tables.map((t) => [t.name, t]));
    const cnt = (n) => (byName[n] ? byName[n].row_count.toLocaleString() : "0");

    const box = (name, x, y, w, h, hdr, fields) => {
      const sel = selectedName === name ? " selected" : "";
      const fSvg = fields.map((f, i) => `
        <text x="${x + 10}" y="${y + 44 + i * 16}" font-size="9.8" font-weight="700" fill="${f.c || "#1b7a4a"}">${esc(f.k)}</text>
        <text x="${x + 54}" y="${y + 44 + i * 16}" font-size="10.8" fill="#0f172a">${esc(f.n)}</text>
        <text x="${x + w - 8}" y="${y + 44 + i * 16}" text-anchor="end" font-size="9.2" fill="#64748b">${esc(f.t)}</text>
      `).join("");
      return `
        <g class="er-node${sel}" data-er-table="${esc(name)}">
          <rect class="er-card-bg" x="${x}" y="${y}" width="${w}" height="${h}" rx="8" fill="#fff" stroke="#cbd5cf" stroke-width="1.5" />
          <rect x="${x}" y="${y}" width="${w}" height="28" rx="8" fill="${hdr}" />
          <rect x="${x}" y="${y + 20}" width="${w}" height="8" fill="${hdr}" />
          <text x="${x + 10}" y="${y + 18}" font-size="12" font-weight="700" fill="#fff">${esc(name)}</text>
          <text x="${x + w - 8}" y="${y + 18}" text-anchor="end" font-size="10" fill="rgba(255,255,255,0.88)">${cnt(name)}</text>
          ${fSvg}
        </g>
      `;
    };

    return `
      <svg viewBox="0 0 940 390" role="img" aria-label="6-table ER diagram">
        <line x1="340" y1="70" x2="255" y2="70" stroke="#64748b" stroke-width="1.8" />
        <text x="325" y="63" font-size="10.5" font-weight="700" fill="#0f172a">1</text>
        <text x="262" y="63" font-size="10.5" font-weight="700" fill="#0f172a">0..N</text>
        <line x1="138" y1="120" x2="138" y2="210" stroke="#64748b" stroke-width="1.8" />
        <text x="145" y="138" font-size="10.5" font-weight="700" fill="#0f172a">0..N</text>
        <text x="145" y="202" font-size="10.5" font-weight="700" fill="#0f172a">1</text>
        <line x1="600" y1="70" x2="685" y2="70" stroke="#64748b" stroke-width="1.8" />
        <text x="606" y="63" font-size="10.5" font-weight="700" fill="#0f172a">1</text>
        <text x="652" y="63" font-size="10.5" font-weight="700" fill="#0f172a">0..N</text>
        <line x1="802" y1="120" x2="802" y2="210" stroke="#64748b" stroke-width="1.8" />
        <text x="809" y="138" font-size="10.5" font-weight="700" fill="#0f172a">0..N</text>
        <text x="809" y="202" font-size="10.5" font-weight="700" fill="#0f172a">1</text>
        <line x1="470" y1="168" x2="470" y2="210" stroke="#1b7a4a" stroke-width="2.2" />
        <text x="478" y="182" font-size="10.5" font-weight="700" fill="#1b7a4a">1</text>
        <text x="478" y="204" font-size="10.5" font-weight="700" fill="#1b7a4a">0..1</text>
        <line x1="138" y1="298" x2="138" y2="332" stroke="#94a3b8" stroke-dasharray="4 3" stroke-width="1.5" />

        ${box("game_mechanics", 20, 32, 235, 88, "#1e3a5f", [
          { k: "PK/FK", n: "game_id", t: "INT", c: "#1d4ed8" },
          { k: "PK/FK", n: "mechanic_id", t: "INT", c: "#1d4ed8" },
        ])}
        ${box("games", 340, 20, 260, 148, "#0f172a", [
          { k: "PK", n: "game_id", t: "INT" },
          { k: "NN", n: "name", t: "TEXT", c: "#b45309" },
          { k: "", n: "year_published", t: "INT" },
          { k: "", n: "min / max_players", t: "INT" },
          { k: "", n: "play_time", t: "INT" },
          { k: "", n: "min_age", t: "INT" },
        ])}
        ${box("game_domains", 685, 32, 235, 88, "#1e3a5f", [
          { k: "PK/FK", n: "game_id", t: "INT", c: "#1d4ed8" },
          { k: "PK/FK", n: "domain_id", t: "INT", c: "#1d4ed8" },
        ])}
        ${box("mechanics", 20, 210, 235, 88, "#1b7a4a", [
          { k: "PK", n: "mechanic_id", t: "INT" },
          { k: "UQ", n: "mechanic_name", t: "TEXT", c: "#b45309" },
        ])}
        ${box("game_metrics", 340, 210, 260, 134, "#1b7a4a", [
          { k: "PK/FK", n: "game_id", t: "INT", c: "#1d4ed8" },
          { k: "NN", n: "users_rated", t: "INT", c: "#b45309" },
          { k: "NN", n: "rating_average", t: "REAL", c: "#b45309" },
          { k: "UQ NN", n: "bgg_rank", t: "INT", c: "#b45309" },
          { k: "", n: "complexity_average", t: "REAL" },
          { k: "", n: "owned_users", t: "INT" },
        ])}
        ${box("domains", 685, 210, 235, 88, "#1b7a4a", [
          { k: "PK", n: "domain_id", t: "INT" },
          { k: "UQ", n: "domain_name", t: "TEXT", c: "#b45309" },
        ])}
        ${box("raw_data", 20, 332, 250, 48, "#64748b", [
          { k: "UNF", n: "Original CSV (14 cols)", t: "raw", c: "#475569" },
        ])}
        <text x="340" y="368" font-size="10.2" fill="#64748b">BoardGames_Final.db · Click any table to inspect keys, closures &amp; rows · 10 CHECK constraints</text>
      </svg>
    `;
  }

  window.StudioCharts = {
    renderDomainDonut,
    renderBubbleChart,
    renderDualAxisRQ2,
    renderComboDecadeRQ3,
    renderLollipopChart,
    renderRedundancyRing,
    renderNormBarChart,
    renderERDiagram,
  };
})();
