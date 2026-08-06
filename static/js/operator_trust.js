/* operator_trust.js — dashboard fiabilité / Trust Score */
(function () {
  "use strict";

  const app = document.getElementById("trust-app");
  const skeleton = document.getElementById("trust-skeleton");

  function hideSkeleton() {
    if (app) app.classList.remove("is-loading");
    if (skeleton) skeleton.classList.add("is-hidden");
  }

  function animateCounts() {
    document.querySelectorAll("[data-count]").forEach((el) => {
      const target = Number(el.getAttribute("data-count") || 0);
      const duration = 650;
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
      el.textContent = d.toLocaleString("fr-FR", {
        day: "2-digit",
        month: "short",
        hour: "2-digit",
        minute: "2-digit",
      });
    } catch (_) {
      el.textContent = "—";
    }
  }

  function fillFloorFilter() {
    const select = document.getElementById("filter-floor");
    const rows = document.querySelectorAll("#trust-table tbody tr");
    if (!select || !rows.length) return;
    const floors = new Set();
    rows.forEach((r) => {
      const f = r.getAttribute("data-floor");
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

  function currentStatusFilter() {
    const active = document.querySelector(".chip.is-active");
    return active ? active.getAttribute("data-status") || "" : "";
  }

  function applyFilters() {
    const type = (document.getElementById("filter-type") || {}).value || "";
    const floor = (document.getElementById("filter-floor") || {}).value || "";
    const q = ((document.getElementById("filter-search") || {}).value || "")
      .trim()
      .toLowerCase();
    const status = currentStatusFilter();
    let visible = 0;

    document.querySelectorAll("#trust-table tbody tr").forEach((row) => {
      const rowStatus = row.getAttribute("data-status") || "";
      const rowType = row.getAttribute("data-type") || "";
      const rowFloor = row.getAttribute("data-floor") || "";
      const energy = row.getAttribute("data-energy") === "1";
      const diverge = row.getAttribute("data-diverge") === "1";
      const search = (row.getAttribute("data-search") || "").toLowerCase();

      let ok = true;
      if (type && rowType !== type) ok = false;
      if (floor && rowFloor !== floor) ok = false;
      if (q && !search.includes(q)) ok = false;
      if (status === "energy") {
        if (!energy || (rowStatus !== "suspect" && rowStatus !== "offline")) ok = false;
      } else if (status === "diverge") {
        if (!diverge) ok = false;
      } else if (status && rowStatus !== status) {
        ok = false;
      }

      row.classList.toggle("is-hidden", !ok);
      if (ok) visible += 1;
    });

    const counter = document.getElementById("visible-count");
    if (counter) counter.textContent = String(visible);

    const empty = document.getElementById("trust-filter-empty");
    const table = document.querySelector("#trust-table")?.closest(".table-responsive");
    if (empty) empty.hidden = visible > 0;
    if (table) table.hidden = visible === 0;
  }

  function setupChips() {
    document.querySelectorAll(".chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        document.querySelectorAll(".chip").forEach((c) => c.classList.remove("is-active"));
        chip.classList.add("is-active");
        const input = chip.querySelector("input");
        if (input) input.checked = true;
        applyFilters();
      });
    });
  }

  function exportCsv() {
    const rows = [
      [
        "code",
        "type",
        "piece",
        "localisation",
        "score_v1",
        "statut_v1",
        "v2",
        "divergence",
        "diagnostic",
        "action",
        "energie",
      ],
    ];
    document.querySelectorAll("#trust-table tbody tr").forEach((tr) => {
      if (tr.classList.contains("is-hidden")) return;
      const cells = tr.querySelectorAll("td");
      if (cells.length < 7) return;
      const code = (cells[0].querySelector(".sensor-code") || {}).textContent || "";
      const type = (cells[0].querySelector(".sensor-meta") || {}).textContent || "";
      const room = (cells[1].querySelector("strong") || {}).textContent || "";
      const loc = (cells[1].querySelector(".sensor-meta") || {}).textContent || "";
      const score = (cells[2].querySelector(".score-num") || {}).textContent || "";
      const status = (cells[3].querySelector(".badge-trust") || {}).textContent || "";
      const v2 = (cells[4].querySelector(".badge-trust") || {}).textContent || "—";
      const diverge = tr.getAttribute("data-diverge") === "1" ? "oui" : "non";
      const reasons = [...cells[5].querySelectorAll(".reason-pill")]
        .map((p) => p.textContent.trim())
        .join(" | ");
      const action = (cells[6].querySelector(".btn-room") || {}).textContent || "";
      const energy = tr.getAttribute("data-energy") === "1" ? "oui" : "non";
      rows.push([
        code.trim(),
        type.trim(),
        room.trim(),
        loc.trim(),
        score.trim(),
        status.replace(/\s+/g, " ").trim(),
        v2.replace(/\s+/g, " ").trim(),
        diverge,
        reasons,
        action.replace(/\s+/g, " ").trim(),
        energy,
      ]);
    });
    const csv = rows
      .map((r) => r.map((c) => `"${String(c).replace(/"/g, '""')}"`).join(","))
      .join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "fiabilite_capteurs.csv";
    a.click();
    URL.revokeObjectURL(url);
  }

  document.getElementById("btn-refresh")?.addEventListener("click", () => {
    window.location.reload();
  });
  document.getElementById("btn-export")?.addEventListener("click", exportCsv);
  document.getElementById("filter-type")?.addEventListener("change", applyFilters);
  document.getElementById("filter-floor")?.addEventListener("change", applyFilters);
  document.getElementById("filter-search")?.addEventListener("input", applyFilters);

  window.addEventListener("load", () => {
    hideSkeleton();
    animateCounts();
    formatUpdateTime();
    fillFloorFilter();
    setupChips();
    applyFilters();
  });
})();
