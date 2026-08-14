/* operator_trust.js — dashboard fiabilité aligné page Énergie */
(function () {
  "use strict";

  const PAGE_SIZE = 12;
  const app = document.getElementById("trust-app");
  const skeleton = document.getElementById("trust-skeleton");
  let currentView = "cards";
  let currentPage = 1;
  let statusFilter = "";

  function hideSkeleton() {
    if (app) app.classList.remove("is-loading");
    if (skeleton) skeleton.classList.add("is-hidden");
  }

  function animateCounts() {
    document.querySelectorAll("[data-count]").forEach((el) => {
      const target = Number(el.getAttribute("data-count") || 0);
      const duration = 700;
      const start = performance.now();
      function tick(now) {
        const t = Math.min(1, (now - start) / duration);
        const eased = 1 - Math.pow(1 - t, 3);
        el.textContent = String(Math.round(target * eased));
        if (t < 1) requestAnimationFrame(tick);
      }
      requestAnimationFrame(tick);
    });
  }

  function setGauge() {
    let health = 100;
    try {
      health = Number(JSON.parse(app?.getAttribute("data-kpis") || "{}").health ?? 100);
    } catch (_) {}
    health = Math.max(0, Math.min(100, health));
    const scoreEl = document.getElementById("trust-score");
    const fg = document.getElementById("gauge-fg");
    if (scoreEl) {
      const duration = 800;
      const t0 = performance.now();
      function frame(now) {
        const p = Math.min(1, (now - t0) / duration);
        scoreEl.textContent = String(Math.round(health * (1 - Math.pow(1 - p, 3))));
        if (p < 1) requestAnimationFrame(frame);
      }
      requestAnimationFrame(frame);
    }
    if (fg) {
      const circ = 2 * Math.PI * 52;
      fg.style.strokeDasharray = String(circ);
      fg.style.strokeDashoffset = String(circ * (1 - health / 100));
      fg.style.stroke = health >= 80 ? "#10b981" : health >= 50 ? "#f59e0b" : "#ef4444";
    }
  }

  function formatUpdateTime() {
    const el = document.querySelector("#update-time span");
    if (!el || !app) return;
    const iso = app.getAttribute("data-generated");
    if (!iso) {
      el.textContent = "—";
      return;
    }
    try {
      const d = new Date(iso);
      el.textContent =
        "MAJ " +
        d.toLocaleString("fr-FR", {
          day: "2-digit",
          month: "short",
          hour: "2-digit",
          minute: "2-digit",
        });
    } catch (_) {
      el.textContent = "—";
    }
  }

  function allItems() {
    if (currentView === "table") {
      return [...document.querySelectorAll("#trust-table tbody tr")];
    }
    return [...document.querySelectorAll("#trust-cards .sensor-card")];
  }

  function fillFloorFilter() {
    const select = document.getElementById("filter-floor");
    const items = [
      ...document.querySelectorAll("#trust-cards .sensor-card, #trust-table tbody tr"),
    ];
    if (!select || !items.length) return;
    const floors = new Set();
    items.forEach((el) => {
      const f = el.getAttribute("data-floor");
      if (f !== null && f !== "") floors.add(f);
    });
    [...floors]
      .sort((a, b) => Number(a) - Number(b))
      .forEach((f) => {
        const opt = document.createElement("option");
        opt.value = f;
        opt.textContent = "Étage " + f;
        select.appendChild(opt);
      });
  }

  function sortItems(items) {
    const mode = document.getElementById("filter-sort")?.value || "priority";
    return items.sort((a, b) => {
      if (mode === "score-asc") {
        return Number(a.getAttribute("data-score") || -1) - Number(b.getAttribute("data-score") || -1);
      }
      if (mode === "score-desc") {
        return Number(b.getAttribute("data-score") || -1) - Number(a.getAttribute("data-score") || -1);
      }
      if (mode === "name") {
        return String(a.getAttribute("data-name") || "").localeCompare(
          String(b.getAttribute("data-name") || "")
        );
      }
      return Number(a.getAttribute("data-priority") || 9) - Number(b.getAttribute("data-priority") || 9);
    });
  }

  function applyFilters() {
    const type = document.getElementById("filter-type")?.value || "";
    const floor = document.getElementById("filter-floor")?.value || "";
    const q = (document.getElementById("filter-search")?.value || "").trim().toLowerCase();
    const energyOnly = !!document.getElementById("filter-energy")?.checked;
    const divergeOnly = !!document.getElementById("filter-diverge")?.checked;
    const issuesOnly = !!document.getElementById("filter-issues")?.checked;

    const cards = [...document.querySelectorAll("#trust-cards .sensor-card")];
    const rows = [...document.querySelectorAll("#trust-table tbody tr")];
    const matched = [];

    function matches(el) {
      const rowStatus = el.getAttribute("data-status") || "";
      const rowType = el.getAttribute("data-type") || "";
      const rowFloor = el.getAttribute("data-floor") || "";
      const energy = el.getAttribute("data-energy") === "1";
      const diverge = el.getAttribute("data-diverge") === "1";
      const search = (el.getAttribute("data-search") || "").toLowerCase();
      if (type && rowType !== type) return false;
      if (floor && rowFloor !== floor) return false;
      if (q && !search.includes(q)) return false;
      if (statusFilter && rowStatus !== statusFilter) return false;
      if (energyOnly && !(energy && (rowStatus === "suspect" || rowStatus === "offline"))) return false;
      if (divergeOnly && !diverge) return false;
      if (issuesOnly && rowStatus !== "suspect" && rowStatus !== "offline") return false;
      return true;
    }

    cards.forEach((el) => {
      const ok = matches(el);
      el.classList.toggle("is-filtered-out", !ok);
      if (ok) matched.push(el);
    });
    rows.forEach((el) => {
      const ok = matches(el);
      el.classList.toggle("is-filtered-out", !ok);
    });

    const sortedCards = sortItems(matched);
    const parent = document.getElementById("trust-cards");
    if (parent) sortedCards.forEach((el) => parent.appendChild(el));

    const sortedRows = sortItems(rows.filter((r) => !r.classList.contains("is-filtered-out")));
    const tbody = document.querySelector("#trust-table tbody");
    if (tbody) sortedRows.forEach((el) => tbody.appendChild(el));

    const visibleTotal = currentView === "table" ? sortedRows.length : sortedCards.length;
    const counter = document.getElementById("visible-count");
    if (counter) counter.textContent = String(visibleTotal);

    const empty = document.getElementById("trust-filter-empty");
    if (empty) empty.hidden = visibleTotal > 0;

    currentPage = 1;
    paginate(visibleTotal);
  }

  function paginate(visibleTotal) {
    const pager = document.getElementById("trust-pager");
    const label = document.getElementById("page-label");
    const pages = Math.max(1, Math.ceil(visibleTotal / PAGE_SIZE));
    if (currentPage > pages) currentPage = pages;
    if (pager) pager.hidden = visibleTotal <= PAGE_SIZE;
    if (label) label.textContent = "Page " + currentPage + " / " + pages;

    const start = (currentPage - 1) * PAGE_SIZE;
    const end = start + PAGE_SIZE;
    const items = allItems().filter((el) => !el.classList.contains("is-filtered-out"));
    allItems().forEach((el) => el.classList.add("is-hidden"));
    items.forEach((el, i) => {
      el.classList.toggle("is-hidden", i < start || i >= end);
    });
  }

  function setupChips() {
    document.querySelectorAll(".status-chips .chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        document.querySelectorAll(".status-chips .chip").forEach((c) => c.classList.remove("is-active"));
        chip.classList.add("is-active");
        statusFilter = chip.getAttribute("data-status") || "";
        applyFilters();
      });
    });
  }

  function setupViewToggle() {
    const cardsWrap = document.getElementById("trust-cards");
    const tableWrap = document.getElementById("trust-table-wrap");
    document.querySelectorAll(".view-toggle__btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".view-toggle__btn").forEach((b) => b.classList.remove("is-active"));
        btn.classList.add("is-active");
        currentView = btn.getAttribute("data-view") || "cards";
        if (cardsWrap) cardsWrap.hidden = currentView !== "cards";
        if (tableWrap) tableWrap.hidden = currentView !== "table";
        currentPage = 1;
        applyFilters();
      });
    });
  }

  function exportCsv() {
    const rows = [[
      "code", "type", "piece", "localisation", "score_v1", "statut_v1",
      "v2", "divergence", "diagnostic", "energie",
    ]];
    document.querySelectorAll("#trust-table tbody tr").forEach((tr) => {
      if (tr.classList.contains("is-filtered-out")) return;
      const cells = tr.querySelectorAll("td");
      if (cells.length < 7) return;
      rows.push([
        (cells[0].querySelector(".sensor-code") || {}).textContent || "",
        (cells[0].querySelector(".sensor-meta") || {}).textContent || "",
        (cells[1].querySelector("strong") || {}).textContent || "",
        (cells[1].querySelector(".sensor-meta") || {}).textContent || "",
        (cells[2].querySelector(".score-num") || {}).textContent || "",
        (cells[3].querySelector(".badge-trust") || {}).textContent || "",
        (cells[4].querySelector(".badge-trust") || {}).textContent || "—",
        tr.getAttribute("data-diverge") === "1" ? "oui" : "non",
        [...cells[5].querySelectorAll(".reason-pill")].map((p) => p.textContent.trim()).join(" | "),
        tr.getAttribute("data-energy") === "1" ? "oui" : "non",
      ].map((c) => String(c).replace(/\s+/g, " ").trim()));
    });
    const csv = rows.map((r) => r.map((c) => `"${String(c).replace(/"/g, '""')}"`).join(",")).join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "fiabilite_capteurs.csv";
    a.click();
    URL.revokeObjectURL(url);
  }

  document.getElementById("btn-refresh")?.addEventListener("click", () => window.location.reload());
  document.getElementById("btn-export")?.addEventListener("click", exportCsv);
  ["filter-type", "filter-floor", "filter-sort"].forEach((id) => {
    document.getElementById(id)?.addEventListener("change", applyFilters);
  });
  document.getElementById("filter-search")?.addEventListener("input", applyFilters);
  ["filter-energy", "filter-diverge", "filter-issues"].forEach((id) => {
    document.getElementById(id)?.addEventListener("change", applyFilters);
  });
  document.getElementById("page-prev")?.addEventListener("click", () => {
    if (currentPage > 1) {
      currentPage -= 1;
      const visible = allItems().filter((el) => !el.classList.contains("is-filtered-out")).length;
      paginate(visible);
    }
  });
  document.getElementById("page-next")?.addEventListener("click", () => {
    const visible = allItems().filter((el) => !el.classList.contains("is-filtered-out")).length;
    if (currentPage * PAGE_SIZE < visible) {
      currentPage += 1;
      paginate(visible);
    }
  });

  window.addEventListener("load", () => {
    hideSkeleton();
    animateCounts();
    setGauge();
    formatUpdateTime();
    fillFloorFilter();
    setupChips();
    setupViewToggle();
    applyFilters();
  });
})();
