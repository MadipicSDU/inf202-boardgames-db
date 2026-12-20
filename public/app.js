/* BoardGames DB — Clean Visualization-First Controller */
(function () {
  "use strict";

  const state = {
    domains: [],
    mechanics: [],
    page: 1,
    limit: 20,
    totalPages: 1,
    selectedDomainId: "",
    customOnly: false,
    inspectGameId: null,
    researchLoaded: false,
    researchData: null,
    rq1View: "domains",
    rq3Mode: "all",
    sqlLabLoaded: false,
    sqlLabItems: [],
    sqlLabCat: "All",
    activeQueryId: "Q1",
    schemaLoaded: false,
    schemaData: null,
    selectedTable: "games",
    schemaSubTab: "keys",
    normStep: 4,
  };

  const $ = (id) => document.getElementById(id);

  function esc(val) {
    return String(val ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function fmtInt(n) {
    return n === null || n === undefined || n === "" ? "—" : Number(n).toLocaleString();
  }

  function fmtCompact(n) {
    const v = Number(n || 0);
    if (v >= 1e6) return `${(v / 1e6).toFixed(1)}M`;
    if (v >= 1e3) return `${(v / 1e3).toFixed(1)}k`;
    return String(v);
  }

  function toast(msg, type = "info") {
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.textContent = msg;
    $("toastStack").appendChild(el);
    setTimeout(() => el.remove(), 3400);
  }

  async function api(url, opts = {}) {
    const res = await fetch(url, { headers: { "Content-Type": "application/json" }, ...opts });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  function renderTable(cols, rows, limit = 100) {
    if (!cols || !cols.length) return '<div class="empty-inline">No data.</div>';
    if (!rows.length) return '<div class="empty-inline">0 rows.</div>';
    const th = cols.map((c) => `<th>${esc(c)}</th>`).join("");
    const tb = rows.slice(0, limit).map((r) => `<tr>${r.map((v) => `<td>${v === null ? '<span class="muted">NULL</span>' : esc(v)}</td>`).join("")}</tr>`).join("");
    return `<div class="table-wrap"><table class="data-table small-table"><thead><tr>${th}</tr></thead><tbody>${tb}</tbody></table></div>`;
  }

  function openModal(id) { $(id).classList.remove("hidden"); }
  function closeModal(id) { $(id).classList.add("hidden"); }

  function switchTab(name) {
    document.querySelectorAll(".nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${name}`));
    if (name === "insights" && !state.researchLoaded) loadInsights();
    if (name === "sqlacid" && !state.sqlLabLoaded) loadSqlLab();
    if (name === "database" && !state.schemaLoaded) loadDatabase();
  }

  function switchSubMode(groupAttr, prefix, val) {
    document.querySelectorAll(`[${groupAttr}]`).forEach((b) => b.classList.toggle("active", b.getAttribute(groupAttr) === val));
    document.querySelectorAll(`[id^="${prefix}-"]`).forEach((p) => p.classList.toggle("active", p.id === `${prefix}-${val}`));
  }

  // ---------------------------------------------------------------------------
  // KPIs & Domain Donut
  // ---------------------------------------------------------------------------
  async function loadStats() {
    try {
      const [h, s] = await Promise.all([api("/api/health"), api("/api/stats")]);
      $("connPill").classList.remove("offline");
      $("connText").textContent = `${fmtInt(h.games_count)} games · Live`;
      $("kpiGames").textContent = fmtInt(s.total_games);
      $("kpiRating").textContent = Number(s.avg_rating).toFixed(2);
      $("kpiComplexity").textContent = Number(s.avg_complexity).toFixed(2);
      $("kpiVotes").textContent = fmtCompact(s.total_votes);
    } catch (err) {
      $("connPill").classList.add("offline");
      $("connText").textContent = "Offline";
      toast(err.message, "error");
    }
  }

  async function loadRefs() {
    const [domRes, mechRes] = await Promise.all([api("/api/domains"), api("/api/mechanics")]);
    state.domains = domRes.items || [];
    state.mechanics = mechRes.items || [];
    $("fDomain").innerHTML = `<option value="">All Domains</option>` +
      state.domains.map((d) => `<option value="${d.domain_id}">${esc(d.domain_name)} (${fmtInt(d.game_count)})</option>`).join("");
    $("fMechanic").innerHTML = `<option value="">All (182)</option>` +
      state.mechanics.map((m) => `<option value="${m.mechanic_id}">${esc(m.mechanic_name)}</option>`).join("");
    renderDonut();
    renderFormDomains([]);
    renderFormMechanics("", []);
  }

  function renderDonut() {
    if (!state.domains.length) return;
    $("domainDonutWrap").innerHTML = window.StudioCharts.renderDomainDonut(state.domains, state.selectedDomainId);
  }

  function toggleDomain(did) {
    state.selectedDomainId = String(state.selectedDomainId) === String(did) ? "" : String(did);
    $("fDomain").value = state.selectedDomainId;
    renderDonut();
    loadGames(true);
  }

  // ---------------------------------------------------------------------------
  // Tab 1: Explore (Catalog CRUD)
  // ---------------------------------------------------------------------------
  async function loadGames(resetPage = false) {
    if (resetPage) state.page = 1;
    const p = new URLSearchParams();
    const q = $("fSearch").value.trim();
    if (q) p.set("q", q);
    if ($("fDomain").value) p.set("domain_id", $("fDomain").value);
    if ($("fMechanic").value) p.set("mechanic_id", $("fMechanic").value);
    if ($("fPlayers").value) p.set("players", $("fPlayers").value);
    if ($("fMinRating").value) p.set("min_rating", $("fMinRating").value);
    if ($("fMaxTime").value) p.set("max_play_time", $("fMaxTime").value);
    if ($("fYearFrom").value) p.set("year_from", $("fYearFrom").value);
    if ($("fYearTo").value) p.set("year_to", $("fYearTo").value);
    if (state.customOnly) p.set("custom_only", "1");
    p.set("sort", $("fSort").value);
    p.set("page", String(state.page));
    p.set("limit", String(state.limit));

    try {
      const data = await api(`/api/games?${p.toString()}`);
      state.totalPages = data.total_pages;
      $("catalogCountText").textContent = `${fmtInt(data.total)} games`;
      $("catalogTiming").textContent = `${data.elapsed_ms} ms`;
      $("catalogSqlBox").textContent = data.sql_preview || "";
      $("pageInfo").textContent = `Page ${data.page} / ${data.total_pages}`;
      $("btnPrevPage").disabled = data.page <= 1;
      $("btnNextPage").disabled = data.page >= data.total_pages;

      if (!data.items.length) {
        $("catalogTbody").innerHTML = '<tr><td colspan="7" class="empty-cell">No matching games.</td></tr>';
        return;
      }

      $("catalogTbody").innerHTML = data.items.map((g) => {
        const doms = (g.domains || []).slice(0, 2).map((d) => `<span class="domain-tag">${esc(d.domain_name.replace(" Games", ""))}</span>`).join("");
        const pRange = (g.min_players && g.max_players) ? `${g.min_players}–${g.max_players}p` : "—";
        const pTime = g.play_time ? `${g.play_time}m` : "—";
        const rPct = Math.max(0, Math.min(100, (Number(g.rating_average || 0) / 10) * 100));
        const wNum = g.complexity_average !== null ? Number(g.complexity_average) : null;
        const wLit = wNum !== null ? Math.round(wNum) : 0;
        const wDots = [1, 2, 3, 4, 5].map((i) => `<span class="w-dot${i <= wLit ? " on" : ""}"></span>`).join("");

        return `
          <tr>
            <td><strong>#${fmtInt(g.bgg_rank)}</strong></td>
            <td>
              <div class="game-main">${esc(g.name)}${g.game_id >= 400000 ? '<span class="custom-tag">NEW</span>' : ""}</div>
              <div class="game-sub"><span>${g.year_published ?? "—"}</span><span>·</span><span>#${g.game_id}</span>${doms}</div>
            </td>
            <td class="small">${pRange} · ${pTime}</td>
            <td>
              <div class="meter-cell">
                <div class="mini-bar-track"><div class="mini-bar-fill" style="width:${rPct.toFixed(0)}%"></div></div>
                <strong>${g.rating_average !== null ? Number(g.rating_average).toFixed(2) : "—"}</strong>
              </div>
            </td>
            <td>
              <div class="meter-cell">
                <div class="weight-dots">${wDots}</div>
                <span class="small muted">${wNum !== null ? wNum.toFixed(1) : "—"}</span>
              </div>
            </td>
            <td class="small">${fmtCompact(g.owned_users)}</td>
            <td class="text-right">
              <div class="row-actions">
                <button type="button" class="btn btn-secondary btn-xs" data-act="view" data-id="${g.game_id}">View</button>
                <button type="button" class="btn btn-secondary btn-xs" data-act="edit" data-id="${g.game_id}">Edit</button>
                <button type="button" class="btn btn-danger btn-xs" data-act="del" data-id="${g.game_id}" data-name="${esc(g.name)}">Del</button>
              </div>
            </td>
          </tr>
        `;
      }).join("");
    } catch (err) {
      $("catalogTbody").innerHTML = `<tr><td colspan="7" class="empty-cell">${esc(err.message)}</td></tr>`;
    }
  }

  function resetFilters() {
    ["fSearch", "fDomain", "fMechanic", "fPlayers", "fMinRating", "fMaxTime", "fYearFrom", "fYearTo"].forEach((id) => { $(id).value = ""; });
    $("fSort").value = "bgg_rank_asc";
    state.selectedDomainId = "";
    state.customOnly = false;
    document.querySelectorAll("[data-preset]").forEach((b) => b.classList.remove("active"));
    renderDonut();
    loadGames(true);
  }

  function applyPreset(key) {
    document.querySelectorAll("[data-preset]").forEach((b) => b.classList.toggle("active", b.dataset.preset === key));
    ["fSearch", "fDomain", "fMechanic", "fPlayers", "fMinRating", "fMaxTime", "fYearFrom", "fYearTo"].forEach((id) => { $(id).value = ""; });
    $("fSort").value = "bgg_rank_asc";
    state.selectedDomainId = "";
    state.customOnly = false;

    if (key === "p3_four_hour") { $("fPlayers").value = "4"; $("fMaxTime").value = "60"; }
    else if (key === "p3_gloom") { $("fSearch").value = "Gloomhaven"; }
    else if (key === "elite_strat") {
      const s = state.domains.find((d) => d.domain_name === "Strategy Games");
      if (s) { $("fDomain").value = String(s.domain_id); state.selectedDomainId = String(s.domain_id); }
      $("fMinRating").value = "8.0";
      $("fSort").value = "rating_desc";
    } else if (key === "custom") { state.customOnly = true; $("fSort").value = "year_desc"; }
    renderDonut();
    loadGames(true);
  }

  // Inspect & Add/Edit Modals
  async function openInspect(gid) {
    try {
      const g = await api(`/api/games/${gid}`);
      state.inspectGameId = gid;
      $("inspectTitle").textContent = g.name;
      $("inspectSub").textContent = `ID ${g.game_id} · Rank #${fmtInt(g.bgg_rank)} · ${g.year_published ?? "Unknown year"}`;
      const pp = g.persistence_proof || {};
      const doms = (g.domains || []).map((d) => `<span class="domain-tag">${esc(d.domain_name)}</span>`).join(" ") || '<span class="muted small">None</span>';
      const mechs = (g.mechanics || []).map((m) => `<span class="mech-tag">${esc(m.mechanic_name)}</span>`).join("") || '<span class="muted small">None</span>';
      $("inspectBody").innerHTML = `
        <div class="detail-metrics">
          <div class="dm-box"><span>Rating</span><strong>${Number(g.rating_average).toFixed(2)}</strong></div>
          <div class="dm-box"><span>Weight</span><strong>${g.complexity_average !== null ? Number(g.complexity_average).toFixed(2) : "—"}</strong></div>
          <div class="dm-box"><span>Owned</span><strong>${fmtInt(g.owned_users)}</strong></div>
          <div class="dm-box"><span>Players / Time</span><strong>${g.min_players ?? "?"}–${g.max_players ?? "?"}p · ${g.play_time ?? "?"}m</strong></div>
        </div>
        <div class="mini-label" style="margin-bottom:6px">SQLite Persistence</div>
        <div class="proof-grid">
          <div class="proof-pill">✓ games (${pp.games_rows})</div>
          <div class="proof-pill">✓ game_metrics (${pp.game_metrics_rows})</div>
          <div class="proof-pill">✓ game_domains (${pp.game_domains_rows})</div>
          <div class="proof-pill">✓ game_mechanics (${pp.game_mechanics_rows})</div>
        </div>
        <div class="form-section"><div class="mini-label" style="margin-bottom:6px">Domains</div><div>${doms}</div></div>
        <div class="form-section"><div class="mini-label" style="margin-bottom:6px">Mechanics (${(g.mechanics || []).length})</div><div>${mechs}</div></div>
      `;
      openModal("inspectModal");
    } catch (err) {
      toast(err.message, "error");
    }
  }

  function renderFormDomains(sel = []) {
    const s = new Set(sel.map(Number));
    $("fgDomainsWrap").innerHTML = state.domains.map((d) => `
      <label class="cb-item"><input type="checkbox" name="fg_domain" value="${d.domain_id}" ${s.has(d.domain_id) ? "checked" : ""} /><span>${esc(d.domain_name.replace(" Games", ""))}</span></label>
    `).join("");
  }

  function renderFormMechanics(filter = "", sel = null) {
    const s = sel !== null
      ? new Set(sel.map(Number))
      : new Set(Array.from(document.querySelectorAll('input[name="fg_mech"]:checked')).map((el) => Number(el.value)));
    const q = filter.trim().toLowerCase();
    const list = q ? state.mechanics.filter((m) => m.mechanic_name.toLowerCase().includes(q) || s.has(m.mechanic_id)) : state.mechanics;
    $("fgMechanicsWrap").innerHTML = list.map((m) => `
      <label class="cb-item"><input type="checkbox" name="fg_mech" value="${m.mechanic_id}" ${s.has(m.mechanic_id) ? "checked" : ""} /><span>${esc(m.mechanic_name)}</span></label>
    `).join("");
  }

  function openAdd() {
    $("formModalTitle").textContent = "Add Game";
    $("btnSaveGame").textContent = "Save to SQLite";
    $("fgEditId").value = "";
    $("formErrorBox").classList.add("hidden");
    $("fgName").value = "";
    $("fgRank").value = "";
    $("fgYear").value = "2026";
    $("fgRating").value = "8.25";
    $("fgComplexity").value = "2.80";
    $("fgMinP").value = "2";
    $("fgMaxP").value = "4";
    $("fgTime").value = "60";
    $("fgAge").value = "12";
    $("fgVotes").value = "250";
    $("fgOwned").value = "400";
    $("fgMechSearch").value = "";
    renderFormDomains([]);
    renderFormMechanics("", []);
    openModal("formModal");
  }

  async function openEdit(gid) {
    try {
      const g = await api(`/api/games/${gid}`);
      $("formModalTitle").textContent = `Edit #${g.game_id}`;
      $("btnSaveGame").textContent = "Update";
      $("fgEditId").value = String(g.game_id);
      $("formErrorBox").classList.add("hidden");
      $("fgName").value = g.name || "";
      $("fgRank").value = g.bgg_rank ?? "";
      $("fgYear").value = g.year_published ?? "";
      $("fgRating").value = g.rating_average ?? "";
      $("fgComplexity").value = g.complexity_average ?? "";
      $("fgMinP").value = g.min_players ?? "";
      $("fgMaxP").value = g.max_players ?? "";
      $("fgTime").value = g.play_time ?? "";
      $("fgAge").value = g.min_age ?? "";
      $("fgVotes").value = g.users_rated ?? 0;
      $("fgOwned").value = g.owned_users ?? 0;
      $("fgMechSearch").value = "";
      renderFormDomains((g.domains || []).map((d) => d.domain_id));
      renderFormMechanics("", (g.mechanics || []).map((m) => m.mechanic_id));
      closeModal("inspectModal");
      openModal("formModal");
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function saveGame(e) {
    e.preventDefault();
    const editId = $("fgEditId").value.trim();
    const payload = {
      name: $("fgName").value.trim(),
      bgg_rank: $("fgRank").value || null,
      year_published: $("fgYear").value || null,
      rating_average: $("fgRating").value || null,
      complexity_average: $("fgComplexity").value || null,
      min_players: $("fgMinP").value || null,
      max_players: $("fgMaxP").value || null,
      play_time: $("fgTime").value || null,
      min_age: $("fgAge").value || null,
      users_rated: $("fgVotes").value || 0,
      owned_users: $("fgOwned").value || 0,
      domain_ids: Array.from(document.querySelectorAll('input[name="fg_domain"]:checked')).map((c) => Number(c.value)),
      mechanic_ids: Array.from(document.querySelectorAll('input[name="fg_mech"]:checked')).map((c) => Number(c.value)),
    };
    $("formErrorBox").classList.add("hidden");
    try {
      const saved = editId
        ? await api(`/api/games/${editId}`, { method: "PUT", body: JSON.stringify(payload) })
        : await api("/api/games", { method: "POST", body: JSON.stringify(payload) });
      closeModal("formModal");
      toast(`${editId ? "Updated" : "Added"} '${saved.name}' (#${saved.game_id})`, "success");
      await Promise.all([loadStats(), loadRefs(), loadGames(false)]);
      openInspect(saved.game_id);
    } catch (err) {
      $("formErrorBox").textContent = err.message;
      $("formErrorBox").classList.remove("hidden");
    }
  }

  async function delGame(gid, name) {
    if (!confirm(`Delete '${name}' (#${gid}) from SQLite?`)) return;
    try {
      const res = await api(`/api/games/${gid}`, { method: "DELETE" });
      toast(`Deleted #${gid} · ${fmtInt(res.total_games)} left`, "success");
      await Promise.all([loadStats(), loadRefs(), loadGames(false)]);
    } catch (err) {
      toast(err.message, "error");
    }
  }

  // ---------------------------------------------------------------------------
  // Tab 2: Insights (2×2 Visual Dashboard)
  // ---------------------------------------------------------------------------
  async function loadInsights() {
    try {
      state.researchData = await api("/api/research");
      state.researchLoaded = true;
      renderInsights();
    } catch (err) {
      $("insightsGrid").innerHTML = `<div class="card empty-cell">${esc(err.message)}</div>`;
    }
  }

  function renderInsights() {
    const d = state.researchData;
    if (!d) return;

    const rq1Items = state.rq1View === "domains"
      ? d.rq1.all_domains.map((r) => ({ label: r.domain_name, games: r.games, avg_rating: r.avg_rating, votes: r.votes, rank1: r.domain_name === "Strategy Games" }))
      : d.rq1.rows.filter((r) => r.kind === "Mechanic").map((r) => ({ label: r.label, games: r.games, avg_rating: r.avg_rating, votes: r.votes, rank1: r.score_rank === 1 }));

    const rq1Pills = state.rq1View === "domains"
      ? `<span class="stat-chip accent">★ Strategy 6.958</span><span class="stat-chip">6.8M votes</span><span class="stat-chip">8 domains</span>`
      : `<span class="stat-chip amber">★ End Game Bonuses 7.536</span><span class="stat-chip">Hand Mgmt 6.5M votes</span>`;

    const rq3Pills = state.rq3Mode === "all"
      ? `<span class="stat-chip amber">1970s peak: 235.9m</span><span class="stat-chip">2010s: 10,122 games</span>`
      : `<span class="stat-chip accent">1970s clean: 108.9m</span><span class="stat-chip">2010s: 60.8m</span>`;

    const footerDetails = (rq, cols, rows) => `
      <details class="compact-details">
        <summary>Data &amp; SQL / RA</summary>
        <div class="mt-12">${renderTable(cols, rows)}</div>
        <div class="ra-box">${esc(rq.ra)}</div>
        <pre class="sql-box">${esc(rq.sql)}</pre>
      </details>
    `;

    $("insightsGrid").innerHTML = `
      <div class="card rq-card">
        <div class="row-between">
          <h3 class="card-title" style="margin:0">RQ1 · Leading Labels</h3>
          <div class="segmented sm">
            <button type="button" class="seg-btn${state.rq1View === "domains" ? " active" : ""}" data-rq1="domains">Domains</button>
            <button type="button" class="seg-btn${state.rq1View === "mechanics" ? " active" : ""}" data-rq1="mechanics">Mechanics</button>
          </div>
        </div>
        <div class="rq-stat-pills">${rq1Pills}</div>
        ${window.StudioCharts.renderBubbleChart(rq1Items)}
        ${footerDetails(d.rq1, ["kind", "label", "games", "avg_rating", "votes", "score#", "vol#"], d.rq1.rows.map((r) => [r.kind, r.label, r.games, r.avg_rating, fmtInt(r.votes), r.score_rank, r.volume_rank]))}
      </div>

      <div class="card rq-card">
        <div class="row-between">
          <h3 class="card-title" style="margin:0">RQ2 · Complexity Impact</h3>
          <span class="timing-badge">${d.rq2.elapsed_ms} ms</span>
        </div>
        <div class="rq-stat-pills">
          <span class="stat-chip accent">Rating: 5.99 → 7.55</span>
          <span class="stat-chip amber">Peak owners: 3 to &lt;4 (1,966)</span>
        </div>
        ${window.StudioCharts.renderDualAxisRQ2(d.rq2.rows)}
        ${footerDetails(d.rq2, ["band", "games", "rating", "vs_mean", "owners"], d.rq2.rows.map((r) => [r.weight_band, fmtInt(r.games), r.avg_rating, r.vs_mean, r.avg_owners]))}
      </div>

      <div class="card rq-card">
        <div class="row-between">
          <h3 class="card-title" style="margin:0">RQ3 · Decade Trends</h3>
          <div class="segmented sm">
            <button type="button" class="seg-btn${state.rq3Mode === "all" ? " active" : ""}" data-rq3="all">All</button>
            <button type="button" class="seg-btn${state.rq3Mode === "capped" ? " active" : ""}" data-rq3="capped">≤ 600m</button>
          </div>
        </div>
        <div class="rq-stat-pills">${rq3Pills}</div>
        ${window.StudioCharts.renderComboDecadeRQ3(d.rq3.rows, state.rq3Mode)}
        ${footerDetails(d.rq3, ["decade", "titles", "avg_min", "max_min", ">600m", "≤600m"], d.rq3.rows.map((r) => [`${r.decade}s`, fmtInt(r.titles), r.mean_min, fmtInt(r.max_min), r.over_600, r.mean_up_to_600]))}
      </div>

      <div class="card rq-card">
        <div class="row-between">
          <h3 class="card-title" style="margin:0">RQ4 · Best Formats (Avg Owners)</h3>
          <span class="timing-badge">${d.rq4.elapsed_ms} ms</span>
        </div>
        <div class="rq-stat-pills">
          <span class="stat-chip amber">#1: 1–5p · 12+ (6,287)</span>
          <span class="stat-chip">#2: 1–5p · 14+ (5,157)</span>
        </div>
        ${window.StudioCharts.renderLollipopChart(d.rq4.rows)}
        ${footerDetails(d.rq4, ["players", "age", "games", "avg_owners", "avg_votes"], d.rq4.rows.map((r) => [`${r.min_players}–${r.max_players}`, `${r.min_age}+`, r.games, r.avg_owners, r.avg_votes]))}
      </div>
    `;
  }

  // ---------------------------------------------------------------------------
  // Tab 3: SQL & ACID
  // ---------------------------------------------------------------------------
  async function loadSqlLab() {
    try {
      const data = await api("/api/sql-lab");
      state.sqlLabItems = data.items || [];
      state.sqlLabLoaded = true;
      renderSqlLabSidebar();
      selectQuery(state.activeQueryId, true);
    } catch (err) {
      $("sqlLabDetail").innerHTML = `<div class="empty-cell">${esc(err.message)}</div>`;
    }
  }

  function renderSqlLabSidebar() {
    const cats = ["All", ...new Set(state.sqlLabItems.map((q) => q.category))];
    $("sqlLabCats").innerHTML = cats.map((c) => `<button type="button" class="chip-btn${state.sqlLabCat === c ? " active" : ""}" data-labcat="${esc(c)}">${esc(c)}</button>`).join("");
    const items = state.sqlLabCat === "All" ? state.sqlLabItems : state.sqlLabItems.filter((q) => q.category === state.sqlLabCat);
    $("sqlLabList").innerHTML = items.map((q) => `
      <button type="button" class="lab-item${state.activeQueryId === q.id ? " active" : ""}" data-qid="${esc(q.id)}">
        <div class="lab-item-title">${esc(q.title)}</div>
        <div class="lab-item-meta"><span>${esc(q.category)}</span><span>${fmtInt(q.expected_rows)}</span></div>
      </button>
    `).join("");
  }

  function selectQuery(qid, autoRun = false) {
    state.activeQueryId = qid;
    renderSqlLabSidebar();
    const item = state.sqlLabItems.find((x) => x.id === qid);
    if (!item) return;
    $("sqlLabDetail").innerHTML = `
      <div class="row-between">
        <div>
          <span class="badge badge-green">${esc(item.category)}</span>
          <h3 class="card-title mt-12" style="margin-bottom:2px">${esc(item.title)}</h3>
        </div>
        <button type="button" class="btn btn-primary btn-sm" id="btnRunCurated">▶ Run Live</button>
      </div>
      <div class="ra-box">${esc(item.ra)}</div>
      <pre class="sql-box">${esc(item.sql)}</pre>
      <div id="curatedResultArea" class="mt-12"></div>
    `;
    $("btnRunCurated").addEventListener("click", () => runCurated(qid));
    if (autoRun) runCurated(qid);
  }

  async function runCurated(qid) {
    const area = $("curatedResultArea");
    area.innerHTML = '<div class="muted small">Running…</div>';
    try {
      const res = await api("/api/sql-lab/run", { method: "POST", body: JSON.stringify({ query_id: qid }) });
      const pct = Math.min(100, Math.max(1.5, (res.total_rows / 20327) * 100));
      const qp = (res.query_plan || []).length
        ? `<details class="compact-details"><summary>Query Plan (${res.query_plan.length})</summary><ul class="small" style="margin:6px 0 0;padding-left:18px;font-family:Consolas,monospace">${res.query_plan.map((s) => `<li>${esc(s)}</li>`).join("")}</ul></details>`
        : "";
      area.innerHTML = `
        <div class="row-between" style="margin-bottom:4px">
          <span class="small fw-600">${fmtInt(res.total_rows)} rows ${res.truncated ? "(top 100)" : ""}</span>
          <span class="timing-badge">${res.elapsed_ms} ms</span>
        </div>
        <div class="row-share-bar" title="${pct.toFixed(2)}% of 20,327 games"><div class="row-share-fill" style="width:${pct.toFixed(1)}%"></div></div>
        ${renderTable(res.columns, res.rows, 100)}
        ${qp}
      `;
    } catch (err) {
      area.innerHTML = `<div class="callout-box callout-red">${esc(err.message)}</div>`;
    }
  }

  async function runSandbox() {
    $("sandboxStatus").textContent = "Running…";
    $("sandboxOutput").innerHTML = "";
    try {
      const res = await api("/api/sql-lab/run", { method: "POST", body: JSON.stringify({ custom_sql: $("sandboxSql").value }) });
      $("sandboxStatus").textContent = `${fmtInt(res.total_rows)} rows · ${res.elapsed_ms} ms`;
      $("sandboxOutput").innerHTML = `<div class="mt-12">${renderTable(res.columns, res.rows, 100)}</div>`;
    } catch (err) {
      $("sandboxStatus").textContent = "Blocked";
      $("sandboxOutput").innerHTML = `<div class="callout-box callout-red mt-12">${esc(err.message)}</div>`;
    }
  }

  async function runAcid(demoKey) {
    $("acidResultCard").innerHTML = '<div class="empty-inline">Executing…</div>';
    try {
      const res = await api("/api/acid-demo", { method: "POST", body: JSON.stringify({ demo: demoKey }) });
      const flow = res.steps.map((s, i) => `
        ${i > 0 ? '<div class="flow-arrow">→</div>' : ""}
        <div class="flow-node ${esc(s.status)}">
          <div class="flow-title">${esc(s.step)}</div>
          <div class="flow-res">${esc(s.result)}</div>
        </div>
      `).join("");
      $("acidResultCard").innerHTML = `
        <div class="row-between">
          <div>
            <span class="badge ${res.passed ? "badge-green" : "badge-red"}">${res.passed ? "PASSED" : "FAILED"}</span>
            <span class="fw-600" style="margin-left:8px">${esc(res.title)}</span>
          </div>
          <span class="timing-badge">games: ${fmtInt(res.final_games_count)} · FK err: ${res.fk_violations}</span>
        </div>
        <div class="acid-flow">${flow}</div>
        <details class="compact-details">
          <summary>Executed SQL</summary>
          ${res.steps.map((s) => `<pre class="sql-box">${esc(s.sql)}</pre>`).join("")}
        </details>
      `;
      loadStats();
    } catch (err) {
      $("acidResultCard").innerHTML = `<div class="callout-box callout-red">${esc(err.message)}</div>`;
    }
  }

  // ---------------------------------------------------------------------------
  // Tab 4: Database (ER, Normalization, Views & Indexes)
  // ---------------------------------------------------------------------------
  async function loadDatabase(showToast = false) {
    try {
      const data = await api("/api/schema");
      state.schemaData = data;
      state.schemaLoaded = true;
      const ok = data.integrity_check === "ok" && data.fk_violations.length === 0;
      $("btnIntegrityPill").classList.toggle("error", !ok);
      $("integrityText").textContent = ok ? `Integrity: OK · 0 FK errors` : `Integrity Error`;
      renderER();
      renderSchemaDetail();
      renderNormalization();
      renderViewsIndexes();
      if (showToast) toast(`Integrity: ${data.integrity_check} · ${data.fk_violations.length} FK violations`, "success");
    } catch (err) {
      $("schemaDetailCard").innerHTML = `<div class="callout-box callout-red">${esc(err.message)}</div>`;
    }
  }

  function renderER() {
    if (!state.schemaData) return;
    $("erDiagramWrap").innerHTML = window.StudioCharts.renderERDiagram(state.schemaData.tables, state.selectedTable);
    $("erDiagramWrap").querySelectorAll("[data-er-table]").forEach((n) => {
      n.addEventListener("click", () => { state.selectedTable = n.dataset.erTable; renderER(); renderSchemaDetail(); });
    });
  }

  async function renderSchemaDetail() {
    const tbl = (state.schemaData?.tables || []).find((t) => t.name === state.selectedTable);
    if (!tbl) return;

    const tabs = `
      <div class="row-between">
        <div>
          <strong style="font-size:15.5px"><code>${esc(tbl.name)}</code></strong>
          <span class="badge badge-green" style="margin-left:6px">${fmtInt(tbl.row_count)} rows</span>
          <span class="badge badge-gray" style="margin-left:4px">${esc(tbl.normal_forms)}</span>
        </div>
        <div class="segmented sm">
          <button type="button" class="seg-btn${state.schemaSubTab === "keys" ? " active" : ""}" data-ssub="keys">8 Keys</button>
          <button type="button" class="seg-btn${state.schemaSubTab === "closures" ? " active" : ""}" data-ssub="closures">Closures X⁺</button>
          <button type="button" class="seg-btn${state.schemaSubTab === "sample" ? " active" : ""}" data-ssub="sample">DDL &amp; Sample</button>
        </div>
      </div>
    `;

    let body = "";
    if (state.schemaSubTab === "keys") {
      body = renderTable(["Key Type", "Definition"], Object.entries(tbl.keys || {}));
    } else if (state.schemaSubTab === "closures") {
      body = renderTable(["Set X", "Closure X⁺", "SK?", "Role"], (tbl.closures || []).map((c) => [c.set, c.closure, c.superkey ? "Yes" : "No", c.role]));
    } else {
      body = `<pre class="sql-box" style="margin-top:0">${esc(tbl.sql)}</pre><div id="dbSampleWrap" class="mt-12 muted small">Loading rows…</div>`;
    }

    $("schemaDetailCard").innerHTML = tabs + body;
    $("schemaDetailCard").querySelectorAll("[data-ssub]").forEach((b) => {
      b.addEventListener("click", () => { state.schemaSubTab = b.dataset.ssub; renderSchemaDetail(); });
    });

    if (state.schemaSubTab === "sample") {
      try {
        const s = await api(`/api/schema/sample?table=${encodeURIComponent(tbl.name)}`);
        $("dbSampleWrap").innerHTML = renderTable(s.columns, s.rows, 8);
      } catch (err) {
        $("dbSampleWrap").innerHTML = `<div class="callout-box callout-red">${esc(err.message)}</div>`;
      }
    }
  }

  function renderNormalization() {
    $("redundancyRingWrap").innerHTML = window.StudioCharts.renderRedundancyRing();
    $("normBarWrap").innerHTML = window.StudioCharts.renderNormBarChart();

    const steps = state.schemaData?.normalization_steps || [];
    $("normStepper").innerHTML = steps.map((s, i) => `
      ${i > 0 ? '<span class="step-sep">→</span>' : ""}
      <button type="button" class="step-btn${state.normStep === i ? " active" : ""}" data-nstep="${i}">${esc(s.stage)}</button>
    `).join("");
    const cur = steps[state.normStep];
    if (cur) {
      $("normDetail").innerHTML = `
        <div class="row-between" style="margin-bottom:6px">
          <strong>${esc(cur.title)}</strong>
          <span class="badge badge-blue">${esc(cur.rows_label)}</span>
        </div>
        <div class="small" style="margin-bottom:6px">${esc(cur.action)}</div>
        <div class="pill-row">${cur.tables.map((t) => `<span class="domain-tag">${esc(t)}</span>`).join("")}</div>
      `;
    }

    $("anomalyGrid").innerHTML = (state.schemaData?.anomalies || []).map((a) => `
      <div class="anomaly-card">
        <h4>${esc(a.type)}</h4>
        <div class="anom-row anom-bad">✕ ${esc(a.flat)}</div>
        <div class="anom-row anom-good">✓ ${esc(a.bcnf)}</div>
      </div>
    `).join("");
  }

  function renderViewsIndexes() {
    const d = state.schemaData;
    if (!d) return;
    $("viewsIndexesWrap").innerHTML = `
      <div class="card">
        <h3 class="card-title">Views (${d.views.length})</h3>
        ${d.views.map((v) => `<div style="margin-bottom:10px"><code class="fw-600">${esc(v.name)}</code><pre class="sql-box" style="font-size:11px">${esc(v.sql)}</pre></div>`).join("")}
      </div>
      <div class="card">
        <h3 class="card-title">Secondary Indexes (${d.indexes.length})</h3>
        ${d.indexes.map((ix) => `<div style="margin-bottom:8px"><code>${esc(ix.name)}</code> <span class="muted small">(${esc(ix.tbl_name)})</span><pre class="sql-box" style="font-size:11px;padding:6px 10px">${esc(ix.sql)}</pre></div>`).join("")}
      </div>
    `;
  }

  // ---------------------------------------------------------------------------
  // Events & Boot
  // ---------------------------------------------------------------------------
  function bindEvents() {
    document.querySelectorAll(".nav-btn").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.tab)));
    document.querySelectorAll("[data-sqlmode]").forEach((b) => b.addEventListener("click", () => switchSubMode("data-sqlmode", "sqlmode", b.dataset.sqlmode)));
    document.querySelectorAll("[data-dbmode]").forEach((b) => b.addEventListener("click", () => switchSubMode("data-dbmode", "dbmode", b.dataset.dbmode)));

    document.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", () => closeModal(b.dataset.close)));
    document.querySelectorAll(".modal-backdrop").forEach((bd) => bd.addEventListener("click", (e) => { if (e.target === bd) bd.classList.add("hidden"); }));

    $("btnAddGame").addEventListener("click", openAdd);
    $("btnInspectEdit").addEventListener("click", () => { if (state.inspectGameId !== null) openEdit(state.inspectGameId); });
    $("gameForm").addEventListener("submit", saveGame);
    $("fgMechSearch").addEventListener("input", (e) => renderFormMechanics(e.target.value, null));

    $("domainDonutWrap").addEventListener("click", (e) => {
      const target = e.target.closest("[data-domain]");
      if (target) toggleDomain(target.dataset.domain);
    });

    $("btnToggleFilters").addEventListener("click", () => $("extraFilters").classList.toggle("hidden"));
    $("btnToggleSql").addEventListener("click", () => $("catalogSqlBox").classList.toggle("hidden"));
    $("btnApplyFilters").addEventListener("click", () => { state.selectedDomainId = $("fDomain").value; renderDonut(); loadGames(true); });
    $("btnResetFilters").addEventListener("click", resetFilters);
    $("fSearch").addEventListener("keydown", (e) => { if (e.key === "Enter") loadGames(true); });
    $("fDomain").addEventListener("change", () => { state.selectedDomainId = $("fDomain").value; renderDonut(); loadGames(true); });
    $("fSort").addEventListener("change", () => loadGames(true));
    document.querySelectorAll("[data-preset]").forEach((b) => b.addEventListener("click", () => applyPreset(b.dataset.preset)));

    $("btnPrevPage").addEventListener("click", () => { if (state.page > 1) { state.page--; loadGames(false); } });
    $("btnNextPage").addEventListener("click", () => { if (state.page < state.totalPages) { state.page++; loadGames(false); } });

    $("catalogTbody").addEventListener("click", (e) => {
      const b = e.target.closest("[data-act]");
      if (!b) return;
      const gid = Number(b.dataset.id);
      if (b.dataset.act === "view") openInspect(gid);
      if (b.dataset.act === "edit") openEdit(gid);
      if (b.dataset.act === "del") delGame(gid, b.dataset.name || String(gid));
    });

    // Insights toggles
    $("insightsGrid").addEventListener("click", (e) => {
      const rq1 = e.target.closest("[data-rq1]");
      if (rq1) { state.rq1View = rq1.dataset.rq1; renderInsights(); return; }
      const rq3 = e.target.closest("[data-rq3]");
      if (rq3) { state.rq3Mode = rq3.dataset.rq3; renderInsights(); }
    });

    // SQL Lab & Sandbox
    $("sqlLabCats").addEventListener("click", (e) => {
      const b = e.target.closest("[data-labcat]");
      if (b) { state.sqlLabCat = b.dataset.labcat; renderSqlLabSidebar(); }
    });
    $("sqlLabList").addEventListener("click", (e) => {
      const b = e.target.closest("[data-qid]");
      if (b) selectQuery(b.dataset.qid, true);
    });
    $("btnRunSandbox").addEventListener("click", runSandbox);
    $("btnSbTop5").addEventListener("click", () => {
      $("sandboxSql").value = "SELECT g.game_id, g.name, m.bgg_rank, m.rating_average, m.owned_users\nFROM games g JOIN game_metrics m USING(game_id)\nORDER BY m.bgg_rank ASC LIMIT 5;";
    });
    $("btnSbComma").addEventListener("click", () => {
      $("sandboxSql").value = "SELECT m.mechanic_id, m.mechanic_name, COUNT(gm.game_id) AS games\nFROM mechanics m JOIN game_mechanics gm USING(mechanic_id)\nWHERE m.mechanic_name LIKE '%Worker Placement%'\nGROUP BY m.mechanic_id, m.mechanic_name;";
    });
    $("btnSbBlock").addEventListener("click", () => {
      $("sandboxSql").value = "DELETE FROM games WHERE game_id = 174430;";
      runSandbox();
    });

    // ACID
    document.querySelectorAll("[data-acid]").forEach((b) => b.addEventListener("click", () => runAcid(b.dataset.acid)));

    // Database
    $("btnIntegrityPill").addEventListener("click", () => loadDatabase(true));
    $("normStepper").addEventListener("click", (e) => {
      const b = e.target.closest("[data-nstep]");
      if (b) { state.normStep = Number(b.dataset.nstep); renderNormalization(); }
    });
  }

  async function init() {
    bindEvents();
    await loadStats();
    await loadRefs();
    await loadGames(true);
  }

  init();
})();
