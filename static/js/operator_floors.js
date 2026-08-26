/* Smart Building — Floors page JS */
(function () {
  "use strict";

  const dataEl = document.getElementById("floors-dashboard-data");
  if (!dataEl) return;

  const dashboard = JSON.parse(dataEl.textContent);
  const floors = Array.isArray(dashboard.floors) ? dashboard.floors : [];
  const kpis = dashboard.kpis || {};
  const COLORS = {
    primary: "#2563eb",
    danger: "#ef4444",
    warning: "#f59e0b",
    success: "#10b981",
  };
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
    return "Healthy";
  }

  function animateCount(el, target) {
    const end = Number(target) || 0;
    const t0 = performance.now();
    function frame(now) {
      const p = Math.min(1, (now - t0) / 900);
      el.textContent = String(Math.round(end * (1 - Math.pow(1 - p, 3))));
      if (p < 1) requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  }

  function hideSkeleton() {
    document.getElementById("floors-skeleton")?.classList.add("is-hidden");
    document.getElementById("floors-app")?.classList.remove("is-loading");
  }

  function getFilters() {
    return {
      search: (document.getElementById("filter-search")?.value || "").trim().toLowerCase(),
      status: document.getElementById("filter-status")?.value || "",
      sort: document.getElementById("filter-sort")?.value || "number",
    };
  }

  function filtered() {
    const f = getFilters();
    let list = floors.filter((floor) => {
      if (f.status && floor.status !== f.status) return false;
      if (f.search) {
        const blob = `étage ${floor.number} ${floor.number}`.toLowerCase();
        if (!blob.includes(f.search) && !String(floor.number).includes(f.search)) {
          return false;
        }
      }
      return true;
    });

    return list.slice().sort((a, b) => {
      if (f.sort === "alerts") return (b.open_alerts || 0) - (a.open_alerts || 0);
      if (f.sort === "risk") return (b.rooms_at_risk || 0) - (a.rooms_at_risk || 0);
      if (f.sort === "health") return (a.health || 0) - (b.health || 0);
      return (a.number || 0) - (b.number || 0);
    });
  }

  function renderCard(floor, index) {
    const healthClass =
      floor.health >= 80 ? "" : floor.health >= 50 ? "is-mid" : "is-low";
    const trustWarn = floor.trust_issues
      ? `<p class="floor-trust-hint">${floor.trust_issues} capteur(s) à vérifier</p>`
      : "";
    return `
      <article class="floor-card glass-card status-${escapeHtml(floor.status)}" role="listitem" style="animation-delay:${index * 40}ms">
        <div class="floor-card__top">
          <div class="floor-card__title">
            <span class="floor-card__badge-num" aria-hidden="true">${escapeHtml(floor.number)}</span>
            <div>
              <h3>Étage ${escapeHtml(floor.number)}</h3>
              <small>${escapeHtml(dashboard.building?.name || "")}</small>
            </div>
          </div>
          <span class="status-pill ${escapeHtml(floor.status)}">${statusLabel(floor.status)}</span>
        </div>
        ${trustWarn}

        <div class="floor-stats">
          <div class="bld-stat"><strong>${floor.rooms_count || 0}</strong><span>Pièces</span></div>
          <div class="bld-stat"><strong>${floor.sensors_count || 0}</strong><span>Capteurs</span></div>
          <div class="bld-stat"><strong>${floor.open_alerts || 0}</strong><span>Alertes</span></div>
          <div class="bld-stat"><strong>${floor.rooms_at_risk || 0}</strong><span>Risque</span></div>
        </div>

        <div class="bld-health">
          <div class="bld-health__label">
            <span>Santé de l’étage</span>
            <span>${floor.health || 0} %</span>
          </div>
          <div class="bld-health__bar ${healthClass}" data-health="${floor.health || 0}">
            <span></span>
          </div>
        </div>

        <div class="bld-actions" style="margin-top:14px">
          <a class="btn-energy btn-energy--primary" href="${escapeHtml(floor.rooms_url)}">
            <i class="fa-solid fa-door-open"></i> Pièces
          </a>
          <a class="btn-energy btn-energy--soft" href="${escapeHtml(floor.rooms_url)}">
            <i class="fa-solid fa-eye"></i> Voir
          </a>
          <a class="btn-energy btn-energy--warn" href="${escapeHtml(dashboard.energy_url || "#")}">
            <i class="fa-solid fa-bolt"></i> Énergie
          </a>
        </div>
      </article>
    `;
  }

  function renderFloors() {
    const list = filtered();
    const grid = document.getElementById("floors-grid");
    const empty = document.getElementById("floors-empty");
    const count = document.getElementById("floors-count");
    if (count) count.textContent = String(list.length);

    if (!floors.length) {
      if (empty) empty.hidden = false;
      if (grid) {
        grid.hidden = true;
        grid.innerHTML = "";
      }
      return;
    }

    if (!list.length) {
      if (empty) {
        empty.hidden = false;
        empty.querySelector("h3").textContent = "Aucun résultat";
        empty.querySelector("p").textContent = "Modifiez vos filtres.";
      }
      if (grid) {
        grid.hidden = true;
        grid.innerHTML = "";
      }
      return;
    }

    if (empty) empty.hidden = true;
    if (!grid) return;
    grid.hidden = false;
    grid.innerHTML = list.map(renderCard).join("");
    requestAnimationFrame(() => {
      grid.querySelectorAll(".bld-health__bar").forEach((bar) => {
        const fill = bar.querySelector("span");
        if (fill) fill.style.width = `${Number(bar.dataset.health || 0)}%`;
      });
    });
  }

  function initKpis() {
    document.querySelectorAll("[data-count]").forEach((el) => {
      animateCount(el, el.dataset.count);
    });
    const maxRef = Math.max(Number(kpis.rooms) || 1, Number(kpis.sensors) || 1, 1);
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
    const health = document.getElementById("prog-health");
    if (health) {
      health.style.background = COLORS.success;
      requestAnimationFrame(() => {
        health.style.width = `${Number(kpis.health) || 0}%`;
      });
    }
  }

  function bindEvents() {
    document.getElementById("btn-refresh")?.addEventListener("click", () => location.reload());
    document.getElementById("btn-refresh-empty")?.addEventListener("click", () => location.reload());
    ["filter-search", "filter-status", "filter-sort"].forEach((id) => {
      const el = document.getElementById(id);
      if (!el) return;
      el.addEventListener(id === "filter-search" ? "input" : "change", renderFloors);
    });
  }

  function init() {
    const t = document.querySelector("#update-time span");
    if (t) t.textContent = "MAJ " + formatDate(dashboard.generated_at);
    initKpis();
    renderFloors();
    bindEvents();
    setTimeout(hideSkeleton, 400);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
