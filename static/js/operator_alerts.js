/* operator_alerts.js — file de traitement opérateur */
(function () {
  "use strict";

  const app = document.getElementById("alerts-app");
  const skeleton = document.getElementById("alerts-skeleton");
  let kindFilter = "";

  function hideSkeleton() {
    app?.classList.remove("is-loading");
    skeleton?.classList.add("is-hidden");
  }

  function animateCounts() {
    document.querySelectorAll(".kpi-premium__value[data-count]").forEach((el) => {
      const target = Number(el.getAttribute("data-count") || 0);
      const t0 = performance.now();
      function tick(now) {
        const p = Math.min(1, (now - t0) / 650);
        el.textContent = String(Math.round(target * (1 - Math.pow(1 - p, 3))));
        if (p < 1) requestAnimationFrame(tick);
      }
      requestAnimationFrame(tick);
    });
  }

  function formatUpdateTime() {
    const el = document.querySelector("#update-time span");
    if (!el || !app) return;
    const iso = app.getAttribute("data-generated");
    if (!iso) return;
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
    } catch (_) {}
  }

  function applyFilters() {
    const severity = document.getElementById("filter-severity")?.value || "";
    const q = (document.getElementById("filter-search")?.value || "").trim().toLowerCase();
    const openOnly = !!document.getElementById("filter-open")?.checked;
    let visible = 0;

    const matches = (el) => {
      const kind = el.getAttribute("data-kind") || "";
      const status = el.getAttribute("data-status") || "";
      const search = (el.getAttribute("data-search") || "").toLowerCase();
      if (kindFilter && kind !== kindFilter) return false;
      if (severity && el.getAttribute("data-severity") !== severity) return false;
      if (openOnly && status !== "open" && status !== "live") return false;
      if (q && !search.includes(q)) return false;
      return true;
    };

    document.querySelectorAll("#alerts-list .op-item").forEach((el) => {
      const ok = matches(el);
      el.classList.toggle("is-hidden", !ok);
      if (ok) visible += 1;
    });
    document.querySelectorAll("#alerts-table tbody tr").forEach((el) => {
      el.classList.toggle("is-hidden", !matches(el));
    });

    const counter = document.getElementById("visible-count");
    if (counter) counter.textContent = String(visible);
    const empty = document.getElementById("alerts-filter-empty");
    if (empty) empty.hidden = visible > 0;
  }

  function setupChips() {
    document.querySelectorAll(".op-chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        document.querySelectorAll(".op-chip").forEach((c) => {
          c.classList.remove("is-active");
        });
        chip.classList.add("is-active");
        kindFilter = chip.getAttribute("data-kind") || "";
        applyFilters();
      });
    });
  }

  function exportCsv() {
    const rows = [["type", "piece", "gravite", "message", "conseil", "statut", "heure"]];
    document.querySelectorAll("#alerts-table tbody tr").forEach((tr) => {
      if (tr.classList.contains("is-hidden")) return;
      const cells = [...tr.querySelectorAll("td")].map((td) =>
        td.innerText.replace(/\s+/g, " ").trim()
      );
      rows.push(cells.slice(0, 7));
    });
    const csv = rows
      .map((r) => r.map((c) => `"${String(c).replace(/"/g, '""')}"`).join(","))
      .join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "alertes_operateur.csv";
    a.click();
    URL.revokeObjectURL(url);
  }

  document.getElementById("btn-refresh")?.addEventListener("click", () => window.location.reload());
  document.getElementById("btn-export")?.addEventListener("click", exportCsv);
  ["filter-severity", "filter-open"].forEach((id) => {
    document.getElementById(id)?.addEventListener("change", applyFilters);
  });
  document.getElementById("filter-search")?.addEventListener("input", applyFilters);

  window.addEventListener("load", () => {
    hideSkeleton();
    animateCounts();
    formatUpdateTime();
    setupChips();
    applyFilters();
  });
})();
