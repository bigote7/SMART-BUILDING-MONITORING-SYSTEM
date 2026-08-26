/* Smart Building — Rooms management JS */
(function () {
  "use strict";

  const dataEl = document.getElementById("rooms-dashboard-data");
  if (!dataEl) return;

  const dashboard = JSON.parse(dataEl.textContent);
  const rooms = Array.isArray(dashboard.rooms) ? dashboard.rooms : [];
  const kpis = dashboard.kpis || {};
  const COLORS = {
    primary: "#2563eb",
    danger: "#ef4444",
    warning: "#f59e0b",
    success: "#10b981",
  };

  let viewMode = localStorage.getItem("sb_rooms_view") || "grid";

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
    document.getElementById("rooms-skeleton")?.classList.add("is-hidden");
    document.getElementById("rooms-app")?.classList.remove("is-loading");
  }

  function populateTypes() {
    const select = document.getElementById("filter-type");
    if (!select) return;
    (dashboard.room_types || []).forEach((t) => {
      const opt = document.createElement("option");
      opt.value = t;
      opt.textContent = t;
      select.appendChild(opt);
    });
  }

  function getFilters() {
    return {
      search: (document.getElementById("filter-search")?.value || "").trim().toLowerCase(),
      type: document.getElementById("filter-type")?.value || "",
      status: document.getElementById("filter-status")?.value || "",
      riskOnly: document.getElementById("filter-risk")?.checked,
      alertsOnly: document.getElementById("filter-alerts")?.checked,
      sort: document.getElementById("filter-sort")?.value || "name",
    };
  }

  function filtered() {
    const f = getFilters();
    let list = rooms.filter((r) => {
      if (f.type && r.type !== f.type) return false;
      if (f.status && r.status !== f.status) return false;
      if (f.riskOnly && !r.at_risk) return false;
      if (f.alertsOnly && !(r.open_alerts > 0)) return false;
      if (f.search) {
        const blob = `${r.name} ${r.type}`.toLowerCase();
        if (!blob.includes(f.search)) return false;
      }
      return true;
    });

    return list.slice().sort((a, b) => {
      if (f.sort === "temp") {
        return (b.temperature ?? -999) - (a.temperature ?? -999);
      }
      if (f.sort === "alerts") return (b.open_alerts || 0) - (a.open_alerts || 0);
      if (f.sort === "health") return (a.health || 0) - (b.health || 0);
      return String(a.name || "").localeCompare(String(b.name || ""), "fr");
    });
  }

  function renderCard(room, index) {
    const temp =
      room.temperature == null
        ? `<div class="room-temp-big is-empty">— °C</div>`
        : `<div class="room-temp-big">${Number(room.temperature).toFixed(1)}°C</div>`;
    const healthClass =
      room.health >= 80 ? "" : room.health >= 50 ? "is-mid" : "is-low";
    const risk = room.at_risk
      ? `<span class="risk-flag"><i class="fa-solid fa-bolt"></i> Risque énergie</span>`
      : "";
    const trustWarn = room.trust_issues
      ? `<span class="risk-flag risk-flag--trust"><i class="fa-solid fa-heart-pulse"></i> ${room.trust_issues} capteur(s) à vérifier</span>`
      : "";

    return `
      <article class="room-mgmt-card glass-card status-${escapeHtml(room.status)}" role="listitem" style="animation-delay:${index * 35}ms">
        <div>
          <div class="room-mgmt-card__top">
            <div class="room-mgmt-card__title">
              <span class="room-mgmt-card__icon"><i class="fa-solid fa-door-open"></i></span>
              <div>
                <h3>${escapeHtml(room.name)}</h3>
                <small>${escapeHtml(room.type)} · #${room.id}</small>
              </div>
            </div>
            <span class="status-pill ${escapeHtml(room.status)}">${statusLabel(room.status)}</span>
          </div>
          ${temp}
          ${risk}
          ${trustWarn}
          <div class="bld-stats" style="grid-template-columns:repeat(3,minmax(0,1fr));margin-top:12px">
            <div class="bld-stat"><strong>${room.sensors_count || 0}</strong><span>Capteurs</span></div>
            <div class="bld-stat"><strong>${room.open_alerts || 0}</strong><span>Alertes</span></div>
            <div class="bld-stat"><strong>${room.health || 0}%</strong><span>Santé</span></div>
          </div>
          <div class="bld-health">
            <div class="bld-health__label"><span>Santé pièce</span><span>${room.health || 0} %</span></div>
            <div class="bld-health__bar ${healthClass}" data-health="${room.health || 0}"><span></span></div>
          </div>
        </div>
        <div class="bld-actions">
          <a class="btn-energy btn-energy--primary" href="${escapeHtml(room.detail_url)}">
            <i class="fa-solid fa-microchip"></i> Capteurs
          </a>
          <a class="btn-energy btn-energy--soft" href="${escapeHtml(room.detail_url)}">
            <i class="fa-solid fa-eye"></i> Détail
          </a>
          <a class="btn-energy btn-energy--warn" href="${escapeHtml(dashboard.energy_url || "#")}">
            <i class="fa-solid fa-bolt"></i> Énergie
          </a>
        </div>
      </article>
    `;
  }

  function renderRooms() {
    const list = filtered();
    const grid = document.getElementById("rooms-grid");
    const empty = document.getElementById("rooms-empty");
    const count = document.getElementById("rooms-count");
    if (count) count.textContent = String(list.length);

    if (!rooms.length) {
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
        empty.querySelector("p").textContent = "Modifiez vos filtres de recherche.";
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
    grid.classList.toggle("is-list", viewMode === "list");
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
    const maxRef = Math.max(Number(kpis.sensors) || 1, Number(kpis.rooms) || 1, 1);
    const setBar = (id, value, color) => {
      const el = document.getElementById(id);
      if (!el) return;
      el.style.background = color;
      requestAnimationFrame(() => {
        el.style.width = `${Math.min(100, (Number(value) / maxRef) * 100 || 8)}%`;
      });
    };
    setBar("prog-rooms", kpis.rooms, COLORS.primary);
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

  function exportCsv() {
    const list = filtered();
    const headers = ["id", "name", "type", "sensors", "open_alerts", "at_risk", "temperature", "health", "status"];
    const lines = [headers.join(",")];
    list.forEach((r) => {
      lines.push(
        [
          r.id,
          csv(r.name),
          csv(r.type),
          r.sensors_count,
          r.open_alerts,
          r.at_risk ? 1 : 0,
          r.temperature ?? "",
          r.health,
          r.status,
        ].join(",")
      );
    });
    const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `pieces-etage-${dashboard.floor?.number || "x"}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  function csv(v) {
    return `"${String(v ?? "").replace(/"/g, '""')}"`;
  }

  function setView(mode) {
    viewMode = mode;
    localStorage.setItem("sb_rooms_view", mode);
    document.querySelectorAll(".view-switch__btn").forEach((btn) => {
      const active = btn.dataset.view === mode;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    });
    renderRooms();
  }

  function bindEvents() {
    document.getElementById("btn-refresh")?.addEventListener("click", () => location.reload());
    document.getElementById("btn-refresh-empty")?.addEventListener("click", () => location.reload());
    document.getElementById("btn-export")?.addEventListener("click", exportCsv);

    ["filter-search", "filter-type", "filter-status", "filter-risk", "filter-alerts", "filter-sort"].forEach((id) => {
      const el = document.getElementById(id);
      if (!el) return;
      el.addEventListener(id === "filter-search" ? "input" : "change", renderRooms);
    });

    document.querySelectorAll(".view-switch__btn").forEach((btn) => {
      btn.addEventListener("click", () => setView(btn.dataset.view || "grid"));
    });
  }

  function init() {
    const t = document.querySelector("#update-time span");
    if (t) t.textContent = "MAJ " + formatDate(dashboard.generated_at);
    populateTypes();
    initKpis();
    setView(viewMode);
    bindEvents();
    setTimeout(hideSkeleton, 400);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
