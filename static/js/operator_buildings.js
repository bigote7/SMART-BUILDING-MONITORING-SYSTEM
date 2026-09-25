/* Smart Building — Hub bâtiments : recherche, tri et rendu des cartes */
(function () {
  "use strict";

  const dataEl = document.getElementById("buildings-dashboard-data");
  if (!dataEl) return;

  const dashboard = JSON.parse(dataEl.textContent);
  const buildings = Array.isArray(dashboard.buildings) ? dashboard.buildings : [];

  const STATUS = {
    critical: { label: "Critique", cls: "bg-rose-50 text-rose-700 border-rose-200", dot: "bg-rose-500" },
    watch: { label: "Surveillance", cls: "bg-amber-50 text-amber-700 border-amber-200", dot: "bg-amber-500" },
    healthy: { label: "OK", cls: "bg-emerald-50 text-emerald-700 border-emerald-200", dot: "bg-emerald-500" },
  };

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function healthTone(health) {
    if (health >= 80) return { text: "text-emerald-600", bar: "linear-gradient(90deg,#10b981,#34d399)" };
    if (health >= 50) return { text: "text-amber-600", bar: "linear-gradient(90deg,#d97706,#fbbf24)" };
    return { text: "text-rose-600", bar: "linear-gradient(90deg,#e11d48,#fb7185)" };
  }

  function getFilters() {
    return {
      search: (document.getElementById("filter-search")?.value || "").trim().toLowerCase(),
      status: document.getElementById("filter-status")?.value || "",
      sort: document.getElementById("filter-sort")?.value || "name",
    };
  }

  function filteredBuildings() {
    const f = getFilters();
    const list = buildings.filter((b) => {
      if (f.status && b.status !== f.status) return false;
      if (f.search && !`${b.name} ${b.address}`.toLowerCase().includes(f.search)) return false;
      return true;
    });

    return list.sort((a, b) => {
      if (f.sort === "alerts") return (b.open_alerts || 0) - (a.open_alerts || 0);
      if (f.sort === "risk") return (b.rooms_at_risk || 0) - (a.rooms_at_risk || 0);
      if (f.sort === "health") return (a.health || 0) - (b.health || 0);
      return String(a.name || "").localeCompare(String(b.name || ""), "fr");
    });
  }

  function metric(label, value, tone) {
    return `
      <div class="rounded-xl border border-slate-200/70 bg-white/80 px-2 py-2.5 text-center">
        <p class="text-[17px] leading-none font-extrabold m-0 tabular-nums ${tone || "text-slate-800"}">${value || 0}</p>
        <p class="text-[10px] font-bold uppercase tracking-wide text-slate-400 mt-1.5 m-0">${label}</p>
      </div>`;
  }

  function renderCard(b) {
    const health = Number(b.health ?? 100);
    const tone = healthTone(health);
    const status = STATUS[b.status] || STATUS.healthy;
    const address = b.address || "Adresse non renseignée";

    return `
      <article class="bld-card glass-card flex flex-col overflow-hidden" role="listitem">
        <div class="flex items-start justify-between gap-3 p-5 border-b border-slate-200/60">
          <div class="min-w-0">
            <h2 class="text-[17px] font-extrabold tracking-tight text-slate-900 m-0 truncate">${escapeHtml(b.name)}</h2>
            <p class="flex items-center gap-1.5 text-xs text-slate-500 mt-1.5 m-0 truncate">
              <i class="fa-solid fa-location-dot text-slate-400 text-[10px]" aria-hidden="true"></i>
              ${escapeHtml(address)}
            </p>
          </div>
          <span class="inline-flex items-center gap-1.5 shrink-0 rounded-full border px-2.5 py-1 text-[11px] font-bold ${status.cls}">
            <span class="w-1.5 h-1.5 rounded-full ${status.dot}"></span>${status.label}
          </span>
        </div>

        <div class="grid grid-cols-5 gap-2 px-4 py-4 bg-slate-50/60 border-b border-slate-200/60">
          ${metric("Étages", b.floors_count)}
          ${metric("Pièces", b.rooms_count)}
          ${metric("Capteurs", b.sensors_count)}
          ${metric("Alertes", b.open_alerts, b.open_alerts > 0 ? "text-rose-600" : "")}
          ${metric("Énergie", b.rooms_at_risk, b.rooms_at_risk > 0 ? "text-amber-600" : "")}
        </div>

        <div class="px-5 py-4 flex-1">
          <div class="flex items-center justify-between mb-2">
            <span class="text-[11px] font-bold uppercase tracking-wider text-slate-500">Indice santé</span>
            <span class="text-sm font-extrabold tabular-nums ${tone.text}">${health}%</span>
          </div>
          <div class="health-bar h-2">
            <span class="block h-full" data-target="${health}%" style="width:0;background:${tone.bar}"></span>
          </div>
        </div>

        <div class="flex flex-wrap items-center gap-2 px-5 py-3.5 bg-slate-50/80 border-t border-slate-200/60">
          <a href="${escapeHtml(b.floors_url)}" class="op-btn op-btn--primary text-xs no-underline">
            <i class="fa-solid fa-arrow-right-to-city" aria-hidden="true"></i> Entrer
          </a>
          <a href="${escapeHtml(b.health_url)}" class="op-btn op-btn--ghost text-xs no-underline">Santé</a>
          <a href="${escapeHtml(b.report_url)}" class="op-btn op-btn--ghost text-xs no-underline">Rapport</a>
          <a href="${escapeHtml(b.energy_url)}" class="op-btn op-btn--ghost text-xs no-underline">Énergie</a>
          <a href="${escapeHtml(b.trust_url)}" class="op-btn op-btn--ghost text-xs no-underline">Fiabilité</a>
        </div>
      </article>`;
  }

  function renderBuildings() {
    const grid = document.getElementById("buildings-grid");
    const empty = document.getElementById("buildings-empty");
    if (!grid || !empty) return;

    const list = filteredBuildings();
    empty.classList.toggle("hidden", list.length > 0);
    grid.innerHTML = list.map(renderCard).join("");

    // Les jauges partent de zéro puis s'animent vers leur valeur cible.
    requestAnimationFrame(() => {
      grid.querySelectorAll("[data-target]").forEach((bar) => {
        bar.style.width = bar.dataset.target;
      });
    });
  }

  function csv(v) {
    return `"${String(v ?? "").replace(/"/g, '""')}"`;
  }

  function exportCsv() {
    const headers = [
      "id", "nom", "adresse", "etages", "pieces", "capteurs",
      "alertes_ouvertes", "zones_a_risque", "sante", "statut",
    ];
    const rows = filteredBuildings().map((b) =>
      [
        b.id, csv(b.name), csv(b.address), b.floors_count, b.rooms_count,
        b.sensors_count, b.open_alerts, b.rooms_at_risk, b.health, b.status,
      ].join(",")
    );

    const blob = new Blob(["\ufeff" + [headers.join(","), ...rows].join("\n")], {
      type: "text/csv;charset=utf-8;",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "batiments.csv";
    a.click();
    URL.revokeObjectURL(url);
  }

  function init() {
    document.getElementById("btn-refresh")?.addEventListener("click", () => location.reload());
    document.getElementById("btn-export")?.addEventListener("click", exportCsv);

    ["filter-search", "filter-status", "filter-sort"].forEach((id) => {
      const el = document.getElementById(id);
      el?.addEventListener(id === "filter-search" ? "input" : "change", renderBuildings);
    });

    renderBuildings();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
