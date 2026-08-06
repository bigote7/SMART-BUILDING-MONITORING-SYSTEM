/* Smart Building — Buildings hub JS */
(function () {
  "use strict";

  const dataEl = document.getElementById("buildings-dashboard-data");
  if (!dataEl) return;

  const dashboard = JSON.parse(dataEl.textContent);
  const buildings = Array.isArray(dashboard.buildings) ? dashboard.buildings : [];
  const kpis = dashboard.kpis || {};

  const COLORS = {
    primary: "#2563eb",
    danger: "#ef4444",
    warning: "#f59e0b",
    success: "#10b981",
  };

  let viewMode = localStorage.getItem("sb_buildings_view") || "grid";

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function formatDate(iso) {
    if (!iso) return "—";
    try {
      return new Date(iso).toLocaleString("fr-FR", {
        day: "2-digit",
        month: "short",
        hour: "2-digit",
        minute: "2-digit",
      });
    } catch (_) {
      return iso;
    }
  }

  function statusLabel(status) {
    if (status === "critical") return "Critique";
    if (status === "watch") return "Surveillance";
    return "Sain";
  }

  function animateCount(el, target, duration) {
    const end = Number(target) || 0;
    const t0 = performance.now();
    function frame(now) {
      const p = Math.min(1, (now - t0) / duration);
      const eased = 1 - Math.pow(1 - p, 3);
      el.textContent = String(Math.round(end * eased));
      if (p < 1) requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  }

  function hideSkeleton() {
    document.getElementById("buildings-skeleton")?.classList.add("is-hidden");
    document.getElementById("buildings-app")?.classList.remove("is-loading");
  }

  function getFilters() {
    return {
      search: (document.getElementById("filter-search")?.value || "").trim().toLowerCase(),
      status: document.getElementById("filter-status")?.value || "",
      floorsMin: document.getElementById("filter-floors")?.value,
      sort: document.getElementById("filter-sort")?.value || "name",
    };
  }

  function filteredBuildings() {
    const f = getFilters();
    let list = buildings.filter((b) => {
      if (f.status && b.status !== f.status) return false;
      if (f.floorsMin !== "" && f.floorsMin != null) {
        if ((b.floors_count || 0) < Number(f.floorsMin)) return false;
      }
      if (f.search) {
        const blob = `${b.name} ${b.address}`.toLowerCase();
        if (!blob.includes(f.search)) return false;
      }
      return true;
    });

    list = list.slice().sort((a, b) => {
      if (f.sort === "alerts") return (b.open_alerts || 0) - (a.open_alerts || 0);
      if (f.sort === "risk") return (b.rooms_at_risk || 0) - (a.rooms_at_risk || 0);
      if (f.sort === "health") return (a.health || 0) - (b.health || 0);
      return String(a.name || "").localeCompare(String(b.name || ""), "fr");
    });
    return list;
  }

  function heatCells(b) {
    const total = Math.max(6, Math.min(12, (b.rooms_count || 6)));
    const risk = b.rooms_at_risk || 0;
    const alerts = b.open_alerts || 0;
    let html = "";
    for (let i = 0; i < total; i++) {
      let cls = "";
      if (i < risk) cls = "danger";
      else if (i < risk + Math.min(alerts, 3)) cls = "warn";
      else if ((b.rooms_count || 0) === 0) cls = "muted";
      html += `<span class="${cls}"></span>`;
    }
    return html;
  }

  function renderCard(b, index) {
    const healthClass =
      b.health >= 80 ? "" : b.health >= 50 ? "is-mid" : "is-low";
    return `
      <article class="bld-card glass-card status-${escapeHtml(b.status)}" role="listitem" style="animation-delay:${index * 40}ms">
        <div>
          <div class="bld-card__top">
            <div class="bld-card__identity">
              <span class="bld-card__icon" aria-hidden="true"><i class="fa-solid fa-building"></i></span>
              <div>
                <h3>${escapeHtml(b.name)}</h3>
                <p><i class="fa-solid fa-location-dot"></i> ${escapeHtml(b.address || "Adresse non renseignée")}</p>
              </div>
            </div>
            <span class="status-pill ${escapeHtml(b.status)}">${statusLabel(b.status)}</span>
          </div>

          <div class="bld-stats">
            <div class="bld-stat"><strong>${b.floors_count || 0}</strong><span>Étages</span></div>
            <div class="bld-stat"><strong>${b.rooms_count || 0}</strong><span>Pièces</span></div>
            <div class="bld-stat"><strong>${b.sensors_count || 0}</strong><span>Capteurs</span></div>
            <div class="bld-stat"><strong>${b.open_alerts || 0}</strong><span>Alertes</span></div>
            <div class="bld-stat"><strong>${b.rooms_at_risk || 0}</strong><span>Risque</span></div>
            <div class="bld-stat"><strong>${b.health || 0}%</strong><span>Santé</span></div>
          </div>

          <div class="bld-health">
            <div class="bld-health__label">
              <span>Santé du bâtiment</span>
              <span>${b.health || 0} %</span>
            </div>
            <div class="bld-health__bar ${healthClass}" data-health="${b.health || 0}">
              <span></span>
            </div>
          </div>

          <div class="mini-heat" aria-hidden="true">${heatCells(b)}</div>
        </div>

        <div class="bld-actions">
          <a class="btn-energy btn-energy--primary" href="${escapeHtml(b.floors_url)}" aria-label="Entrer dans ${escapeHtml(b.name)}">
            <i class="fa-solid fa-arrow-right-to-bracket"></i> Entrer
          </a>
          <a class="btn-energy btn-energy--soft" href="${escapeHtml(b.floors_url)}">
            <i class="fa-solid fa-layer-group"></i> Étages
          </a>
          <a class="btn-energy btn-energy--soft" href="${escapeHtml(b.energy_url)}">
            <i class="fa-solid fa-bolt"></i> Énergie
          </a>
          <a class="btn-energy btn-energy--soft" href="${escapeHtml(b.trust_url)}">
            <i class="fa-solid fa-heart-pulse"></i> Fiabilité
          </a>
        </div>
      </article>
    `;
  }

  function renderBuildings() {
    const list = filteredBuildings();
    const grid = document.getElementById("buildings-grid");
    const empty = document.getElementById("buildings-empty");
    const count = document.getElementById("buildings-count");

    if (count) count.textContent = String(list.length);

    if (!buildings.length) {
      if (empty) empty.hidden = false;
      if (grid) {
        grid.innerHTML = "";
        grid.hidden = true;
      }
      return;
    }

    if (!list.length) {
      if (empty) {
        empty.hidden = false;
        empty.querySelector("h3").textContent = "Aucun résultat";
        empty.querySelector("p").textContent = "Modifiez vos filtres de recherche.";
      }
      if (grid) {
        grid.innerHTML = "";
        grid.hidden = true;
      }
      return;
    }

    if (empty) empty.hidden = true;
    if (!grid) return;
    grid.hidden = false;
    grid.classList.toggle("is-list", viewMode === "list");
    grid.innerHTML = list.map(renderCard).join("");

    requestAnimationFrame(() => {
      grid.querySelectorAll(".bld-health__bar").forEach((bar) => {
        const value = Number(bar.dataset.health || 0);
        const fill = bar.querySelector("span");
        if (fill) fill.style.width = `${value}%`;
      });
    });
  }

  function initKpis() {
    document.querySelectorAll("[data-count]").forEach((el) => {
      animateCount(el, el.dataset.count, 900);
    });

    const maxRef = Math.max(
      Number(kpis.rooms) || 1,
      Number(kpis.sensors) || 1,
      Number(kpis.floors) || 1,
      1
    );
    const setBar = (id, value, color) => {
      const el = document.getElementById(id);
      if (!el) return;
      el.style.background = color;
      requestAnimationFrame(() => {
        el.style.width = `${Math.min(100, (Number(value) / maxRef) * 100 || 8)}%`;
      });
    };
    setBar("prog-floors", kpis.floors, COLORS.primary);
    setBar("prog-rooms", kpis.rooms, "#0ea5e9");
    setBar("prog-sensors", kpis.sensors, "#8b5cf6");
    setBar("prog-alerts", kpis.open_alerts, COLORS.danger);
    setBar("prog-risk", kpis.rooms_at_risk, COLORS.warning);
    const healthEl = document.getElementById("prog-health");
    if (healthEl) {
      healthEl.style.background = COLORS.success;
      requestAnimationFrame(() => {
        healthEl.style.width = `${Number(kpis.health) || 0}%`;
      });
    }
  }

  function exportCsv() {
    const list = filteredBuildings();
    const headers = [
      "id",
      "name",
      "address",
      "floors",
      "rooms",
      "sensors",
      "open_alerts",
      "rooms_at_risk",
      "health",
      "status",
    ];
    const lines = [headers.join(",")];
    list.forEach((b) => {
      lines.push(
        [
          b.id,
          csv(b.name),
          csv(b.address),
          b.floors_count,
          b.rooms_count,
          b.sensors_count,
          b.open_alerts,
          b.rooms_at_risk,
          b.health,
          b.status,
        ].join(",")
      );
    });
    const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "batiments.csv";
    a.click();
    URL.revokeObjectURL(url);
  }

  function csv(v) {
    return `"${String(v ?? "").replace(/"/g, '""')}"`;
  }

  function setView(mode) {
    viewMode = mode;
    localStorage.setItem("sb_buildings_view", mode);
    document.querySelectorAll(".view-switch__btn").forEach((btn) => {
      const active = btn.dataset.view === mode;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    });
    renderBuildings();
  }

  function bindEvents() {
    document.getElementById("btn-refresh")?.addEventListener("click", () => location.reload());
    document.getElementById("btn-refresh-empty")?.addEventListener("click", () => location.reload());
    document.getElementById("btn-export")?.addEventListener("click", exportCsv);

    ["filter-search", "filter-status", "filter-floors", "filter-sort"].forEach((id) => {
      const el = document.getElementById(id);
      if (!el) return;
      el.addEventListener(id === "filter-search" ? "input" : "change", renderBuildings);
    });

    document.querySelectorAll(".view-switch__btn").forEach((btn) => {
      btn.addEventListener("click", () => setView(btn.dataset.view || "grid"));
    });
  }

  function init() {
    const t = document.querySelector("#update-time span");
    if (t) t.textContent = "MAJ " + formatDate(dashboard.generated_at);

    initKpis();
    setView(viewMode);
    bindEvents();
    setTimeout(hideSkeleton, 420);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
