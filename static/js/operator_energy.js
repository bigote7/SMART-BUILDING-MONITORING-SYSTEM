/* Smart Building — Energy Dashboard JS */
(function () {
  "use strict";

  const overviewEl = document.getElementById("energy-overview-data");
  const metaEl = document.getElementById("energy-meta");
  if (!overviewEl || !metaEl) return;

  const overview = JSON.parse(overviewEl.textContent);
  const meta = JSON.parse(metaEl.textContent);

  const riskRooms = Array.isArray(overview.rooms_at_risk) ? overview.rooms_at_risk : [];
  const predictedRooms = Array.isArray(overview.predicted_waste_rooms)
    ? overview.predicted_waste_rooms
    : [];
  const monitoredRooms = Array.isArray(overview.rooms_monitored)
    ? overview.rooms_monitored
    : [];
  const rooms = (() => {
    const map = new Map();
    [...monitoredRooms, ...riskRooms, ...predictedRooms].forEach((r) => {
      if (r && r.room_id != null) map.set(r.room_id, r);
    });
    return Array.from(map.values());
  })();
  const topRooms = Array.isArray(overview.top_rooms_7d) ? overview.top_rooms_7d : [];
  const kpis = overview.kpis || {};
  const rules = overview.rules || {};
  const anticipation = overview.anticipation || {};

  const COLORS = {
    primary: "#2563eb",
    danger: "#ef4444",
    warning: "#f59e0b",
    success: "#10b981",
    muted: "#94a3b8",
    grid: "rgba(148, 163, 184, 0.25)",
  };

  let currentView = "cards";

  function roomUrl(id) {
    return String(meta.roomDetailBase || "").replace("999999999", String(id));
  }

  function formatDate(iso) {
    if (!iso) return "—";
    try {
      const d = new Date(iso);
      return d.toLocaleString("fr-FR", {
        day: "2-digit",
        month: "short",
        hour: "2-digit",
        minute: "2-digit",
      });
    } catch (_) {
      return iso;
    }
  }

  function severityClass(sev) {
    const s = (sev || "medium").toLowerCase();
    if (s === "high") return "high";
    if (s === "low") return "low";
    return "medium";
  }

  function hideSkeleton() {
    const sk = document.getElementById("energy-skeleton");
    const app = document.getElementById("energy-app");
    if (sk) sk.classList.add("is-hidden");
    if (app) app.classList.remove("is-loading");
  }

  function animateCount(el, target, duration) {
    const end = Number(target) || 0;
    const start = 0;
    const t0 = performance.now();
    function frame(now) {
      const p = Math.min(1, (now - t0) / duration);
      const eased = 1 - Math.pow(1 - p, 3);
      el.textContent = String(Math.round(start + (end - start) * eased));
      if (p < 1) requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  }

  function setUpdateTime() {
    const el = document.querySelector("#update-time span");
    if (!el) return;
    const raw = overview.generated_at || new Date().toISOString();
    el.textContent = "MAJ " + formatDate(raw);
  }

  function setGauge() {
    const risk = Number(kpis.rooms_at_risk) || 0;
    const open = Number(kpis.open_alerts) || 0;
    const score = Math.max(0, Math.min(100, 100 - risk * 12 - open * 8));
    const scoreEl = document.getElementById("energy-score");
    const fg = document.getElementById("gauge-fg");
    if (scoreEl) animateCount(scoreEl, score, 900);
    if (fg) {
      const circ = 2 * Math.PI * 52;
      fg.style.strokeDasharray = String(circ);
      fg.style.strokeDashoffset = String(circ * (1 - score / 100));
      fg.style.stroke =
        score >= 80 ? COLORS.success : score >= 50 ? COLORS.warning : COLORS.danger;
    }
    const normalEl = document.getElementById("stat-normal");
    if (normalEl) normalEl.textContent = score >= 80 ? "OK" : "À surveiller";
  }

  function populateFloorFilter() {
    const select = document.getElementById("filter-floor");
    if (!select) return;
    const floors = [...new Set(rooms.map((r) => r.floor_number).filter((v) => v != null))].sort(
      (a, b) => a - b
    );
    floors.forEach((f) => {
      const opt = document.createElement("option");
      opt.value = String(f);
      opt.textContent = "Étage " + f;
      select.appendChild(opt);
    });
  }

  function getFilters() {
    return {
      floor: document.getElementById("filter-floor")?.value || "",
      severity: document.getElementById("filter-severity")?.value || "",
      search: (document.getElementById("filter-search")?.value || "").trim().toLowerCase(),
      tempMin: document.getElementById("filter-temp-min")?.value,
      tempMax: document.getElementById("filter-temp-max")?.value,
      openOnly: document.getElementById("filter-open-only")?.checked,
      allRooms: document.getElementById("filter-all-rooms")?.checked,
      predicted: document.getElementById("filter-predicted")?.checked,
      trustOk: document.getElementById("filter-trust-ok")?.checked,
    };
  }

  function filterRooms() {
    const f = getFilters();
    return rooms.filter((room) => {
      const isPredicted = !!(room.predicted_waste || (room.waste_proba != null && room.waste_proba >= 0.45));
      const isCurrentRisk = !!(room.at_risk_now || room.alert_id);
      if (!f.allRooms && !isCurrentRisk && !(f.predicted && isPredicted)) return false;
      if (f.predicted === false && isPredicted && !isCurrentRisk) return false;
      if (f.trustOk && (room.trust_status === "suspect" || room.trust_status === "offline" || room.trust_blocks_prediction)) {
        return false;
      }
      if (f.floor !== "" && String(room.floor_number) !== f.floor) return false;
      if (f.severity && (room.severity || "").toLowerCase() !== f.severity) return false;
      if (f.openOnly && !room.alert_id) return false;
      if (f.tempMin !== "" && f.tempMin != null) {
        if (room.temperature == null || room.temperature < Number(f.tempMin)) return false;
      }
      if (f.tempMax !== "" && f.tempMax != null) {
        if (room.temperature == null || room.temperature > Number(f.tempMax)) return false;
      }
      if (f.search) {
        const blob = `${room.room_name || ""} ${room.building_name || ""} ${room.message || ""}`.toLowerCase();
        if (!blob.includes(f.search)) return false;
      }
      return true;
    });
  }

  function renderRoomCard(room, index) {
    const sev = severityClass(room.severity);
    const temp =
      room.temperature == null ? "—°C" : `${Number(room.temperature).toFixed(1)}°C`;
    const emptyLabel = room.empty_for_label || (room.empty_for_seconds != null ? `${room.empty_for_seconds}s` : "—");
    const occClass = room.is_empty ? "is-empty" : "is-busy";
    const occText = room.is_empty ? "Vide" : "Occupée / récente";
    const alertLine = room.alert_id
      ? `Alerte #${room.alert_id} ouverte`
      : room.predicted_waste
        ? "Risque anticipé (pas encore d’alerte)"
        : "Condition détectée (pas encore d’alerte persistée)";

    const proba = room.waste_proba != null ? Math.round(Number(room.waste_proba) * 100) : null;
    const predBadge = proba != null
      ? `<span class="pred-badge ${room.predicted_waste ? "is-hot" : ""}">Anticipé ${proba}% · T→ ${room.temp_pred != null ? Number(room.temp_pred).toFixed(1) + "°C" : "—"}</span>`
      : "";
    const trustBadge = room.trust_status_label
      ? `<span class="trust-chip trust-${escapeHtml(room.trust_status || "unknown")}">${escapeHtml(room.trust_status_label)}${room.trust_score != null ? " (" + room.trust_score + ")" : ""}</span>`
      : "";

    return `
      <article class="room-card glass-card is-${sev}" role="listitem" style="animation-delay:${index * 40}ms">
        <div class="room-card__top">
          <div class="room-card__title">
            <span class="room-card__icon" aria-hidden="true"><i class="fa-solid fa-door-open"></i></span>
            <div>
              <h3>${escapeHtml(room.room_name || "Pièce")}</h3>
              <small>#${room.room_id} · Étage ${room.floor_number ?? "—"}</small>
            </div>
          </div>
          <span class="severity-badge ${sev}">${escapeHtml(room.severity || "medium")}</span>
        </div>
        <p class="room-meta"><i class="fa-solid fa-building" aria-hidden="true"></i> ${escapeHtml(room.building_name || "—")}</p>
        <div class="room-temp">${temp}</div>
        <p class="room-meta">
          <i class="fa-solid fa-clock" aria-hidden="true"></i> Absence : ${escapeHtml(emptyLabel)}
          <span class="occupancy ${occClass}">${occText}</span>
        </p>
        <div class="room-badges">${predBadge}${trustBadge}</div>
        <p class="room-meta">${escapeHtml(room.message || "")}</p>
        <p class="room-meta"><strong>${escapeHtml(alertLine)}</strong></p>
        <div class="room-actions">
          <a class="btn-energy btn-energy--primary" href="${roomUrl(room.room_id)}" aria-label="Voir la pièce ${escapeHtml(room.room_name || "")}">
            <i class="fa-solid fa-eye" aria-hidden="true"></i> Voir
          </a>
          <a class="btn-energy btn-energy--soft" href="${roomUrl(room.room_id)}#alerts" aria-label="Historique">
            <i class="fa-solid fa-clock-rotate-left" aria-hidden="true"></i> Historique
          </a>
          <button type="button" class="btn-energy btn-energy--warn btn-ticket"
            data-room="${escapeHtml(room.room_name || "")}"
            data-msg="${escapeHtml(room.message || "")}"
            aria-label="Créer un ticket">
            <i class="fa-solid fa-ticket" aria-hidden="true"></i> Créer ticket
          </button>
        </div>
      </article>
    `;
  }

  function renderPlanTile(room) {
    const sev = severityClass(room.severity);
    const temp = room.temperature == null ? "—" : `${Number(room.temperature).toFixed(1)}°`;
    return `
      <a class="plan-tile sev-${sev}" href="${roomUrl(room.room_id)}" role="listitem"
         aria-label="Pièce ${escapeHtml(room.room_name || "")}">
        <strong>${escapeHtml(room.room_name || "Pièce")}</strong>
        <span>${temp}</span>
        <small>Étage ${room.floor_number ?? "—"}</small>
      </a>
    `;
  }

  function renderHeatTile(room) {
    const sev = severityClass(room.severity);
    const risk = room.temperature != null ? Number(room.temperature) : 0;
    return `
      <a class="heat-tile sev-${sev}" href="${roomUrl(room.room_id)}" role="listitem"
         style="opacity:${Math.min(1, 0.55 + risk / 80)}"
         aria-label="Heatmap ${escapeHtml(room.room_name || "")}">
        <strong>${escapeHtml(room.room_name || "Pièce")}</strong>
        <span>${room.temperature == null ? "—" : Number(room.temperature).toFixed(1) + "°C"}</span>
        <small>${escapeHtml(room.severity || "medium")}</small>
      </a>
    `;
  }

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function renderRooms() {
    const filtered = filterRooms();
    const cards = document.getElementById("rooms-cards");
    const plan = document.getElementById("rooms-plan");
    const heat = document.getElementById("rooms-heatmap");
    const empty = document.getElementById("rooms-empty");
    const count = document.getElementById("rooms-count");

    if (count) count.textContent = String(filtered.length);

    const showEmpty = filtered.length === 0;
    if (empty) empty.hidden = !showEmpty;
    if (cards) cards.hidden = showEmpty || currentView !== "cards";
    if (plan) plan.hidden = showEmpty || currentView !== "plan";
    if (heat) heat.hidden = showEmpty || currentView !== "heatmap";

    if (showEmpty) return;

    if (cards && currentView === "cards") {
      cards.innerHTML = filtered.map(renderRoomCard).join("");
    }
    if (plan && currentView === "plan") {
      plan.innerHTML = filtered.map(renderPlanTile).join("");
    }
    if (heat && currentView === "heatmap") {
      heat.innerHTML = filtered.map(renderHeatTile).join("");
    }

    document.querySelectorAll(".btn-ticket").forEach((btn) => {
      btn.addEventListener("click", () => {
        const payload = `Ticket énergie — ${btn.dataset.room}\n${btn.dataset.msg}`;
        if (navigator.clipboard?.writeText) {
          navigator.clipboard.writeText(payload).then(() => {
            btn.innerHTML = '<i class="fa-solid fa-check"></i> Copié';
            setTimeout(() => {
              btn.innerHTML = '<i class="fa-solid fa-ticket"></i> Créer ticket';
            }, 1600);
          });
        } else {
          window.alert("Ticket (copie manuelle) :\n" + payload);
        }
      });
    });
  }

  function renderTop() {
    const list = document.getElementById("top-rooms");
    const empty = document.getElementById("top-empty");
    if (!list) return;
    if (!topRooms.length) {
      list.innerHTML = "";
      if (empty) empty.hidden = false;
      return;
    }
    if (empty) empty.hidden = true;
    list.innerHTML = topRooms
      .map(
        (row, i) => `
      <li>
        <span class="rank">${i + 1}</span>
        <div class="meta">
          <strong>${escapeHtml(row.room_name || "")}</strong>
          <span>${escapeHtml(row.building_name || "")}</span>
        </div>
        <span class="top-badge">${row.alert_count ?? 0}</span>
      </li>`
      )
      .join("");
  }

  function initKpis() {
    document.querySelectorAll(".kpi-premium__value[data-count]").forEach((el) => {
      animateCount(el, el.dataset.count, 900);
    });

    const max7 = Math.max(Number(kpis.alerts_7d) || 1, 1);
    const setProgress = (id, value, color) => {
      const el = document.getElementById(id);
      if (!el) return;
      el.style.background = color;
      requestAnimationFrame(() => {
        el.style.width = `${Math.min(100, (Number(value) / max7) * 100)}%`;
      });
    };
    setProgress("progress-open", kpis.open_alerts, COLORS.danger);
    setProgress("progress-risk", kpis.rooms_at_risk, COLORS.warning);
    setProgress("progress-24h", kpis.alerts_24h, COLORS.primary);
    setProgress("progress-7d", kpis.alerts_7d, COLORS.success);

    const d24 = Number(kpis.alerts_24h) || 0;
    const d7 = Number(kpis.alerts_7d) || 0;
    const avg = d7 / 7;
    const delta = d24 - avg;
    const deltaText = (n) =>
      `${n >= 0 ? "▲" : "▼"} ${Math.abs(n).toFixed(1)} vs moy. jour (7j)`;
    const setDelta = (id, n) => {
      const el = document.getElementById(id);
      if (el) el.textContent = deltaText(n);
    };
    setDelta("delta-open", Number(kpis.open_alerts) - avg);
    setDelta("delta-risk", Number(kpis.rooms_at_risk) - avg);
    setDelta("delta-24h", delta);
    setDelta("delta-7d", d7 - avg * 7);
  }

  function exportCsv() {
    const filtered = filterRooms();
    const headers = [
      "room_id",
      "room_name",
      "building",
      "floor",
      "temperature",
      "empty_for_seconds",
      "severity",
      "alert_id",
      "message",
    ];
    const lines = [headers.join(",")];
    filtered.forEach((r) => {
      lines.push(
        [
          r.room_id,
          csv(r.room_name),
          csv(r.building_name),
          r.floor_number,
          r.temperature,
          r.empty_for_seconds,
          r.severity,
          r.alert_id || "",
          csv(r.message),
        ].join(",")
      );
    });
    const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "energie-pieces-risque.csv";
    a.click();
    URL.revokeObjectURL(url);
  }

  function csv(v) {
    const s = String(v ?? "");
    return `"${s.replace(/"/g, '""')}"`;
  }

  /* --- Comparaison des modèles d'anticipation (axe 3) --- */
  const MODEL_LABELS = {
    persistence: "Persistance",
    logistic_regression: "Régression logistique",
    random_forest: "Random Forest",
    rf_multitask: "RF multi-tâches",
    gru_multitask: "GRU multi-tâches",
  };

  function num(value, digits, suffix) {
    if (value == null) return "—";
    const n = Number(value);
    return `${digits != null ? n.toFixed(digits) : n}${suffix || ""}`;
  }

  function renderModelComparison(data) {
    const rows = Object.entries(data.comparison || {});
    if (!rows.length) {
      return `<p class="model-compare__empty">Aucune comparaison enregistrée — relancer
              <code>manage.py train_energy_waste</code>.</p>`;
    }

    // Le F1 sur les débuts d'épisode est la colonne décisive : la persistance
    // y tombe à zéro alors que son F1 global reste flatteur.
    const body = rows
      .map(([kind, m]) => {
        const waste = m.waste || {};
        const onset = m.waste_onset || {};
        const ant = m.anticipation || {};
        const isChampion = kind === data.champion;
        return `
          <tr class="${isChampion ? "is-champion" : ""}">
            <th scope="row">
              ${escapeHtml(MODEL_LABELS[kind] || kind)}
              ${isChampion ? '<span class="champion-tag">servi</span>' : ""}
            </th>
            <td>${num(waste.f1, 3)}</td>
            <td class="is-key">${num(onset.f1, 3)}</td>
            <td>${num(waste.precision, 3)}</td>
            <td>${num(waste.recall, 3)}</td>
            <td>${num(waste.pr_auc, 3)}</td>
            <td class="is-key">${num(ant.lead_mean_min, null, " min")}</td>
            <td>${num(ant.anticipated_pct, null, " %")}</td>
            <td>${num(m.temp_mae, 3)}</td>
            <td>${num(m.occ_mae, 3)}</td>
          </tr>`;
      })
      .join("");

    const ds = data.dataset || {};
    const split = data.split || {};
    return `
      <table class="model-compare__table">
        <caption>
          Évaluation sur le segment de test (${split.n_test ?? "—"} fenêtres jamais vues),
          découpage chronologique purgé par pièce.
          Jeu : ${ds.rows ?? "—"} fenêtres, ${ds.groups ?? "—"} pièces,
          ${ds.positive_rate != null ? Math.round(ds.positive_rate * 100) + " % de positifs" : "—"}.
        </caption>
        <thead>
          <tr>
            <th scope="col">Modèle</th>
            <th scope="col">F1</th>
            <th scope="col">F1 débuts</th>
            <th scope="col">Précision</th>
            <th scope="col">Rappel</th>
            <th scope="col">PR-AUC</th>
            <th scope="col">Délai</th>
            <th scope="col">Anticipés</th>
            <th scope="col">MAE T</th>
            <th scope="col">MAE occ.</th>
          </tr>
        </thead>
        <tbody>${body}</tbody>
      </table>
      <p class="model-compare__note">
        « F1 débuts » ne retient que les instants où la pièce n’est pas encore en
        gaspillage : la persistance y est nulle par construction, ce qui isole
        l’apport réel de l’anticipation.
      </p>`;
  }

  let modelLoaded = false;

  async function toggleModelCompare() {
    const box = document.getElementById("model-compare");
    const btn = document.getElementById("btn-model-compare");
    if (!box || !btn) return;

    const willOpen = box.hidden;
    box.hidden = !willOpen;
    btn.setAttribute("aria-expanded", String(willOpen));
    if (!willOpen || modelLoaded) return;

    box.innerHTML = '<p class="model-compare__empty">Chargement…</p>';
    try {
      const res = await fetch(meta.modelApiUrl, {
        headers: { "X-Requested-With": "XMLHttpRequest" },
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      box.innerHTML = renderModelComparison(await res.json());
      modelLoaded = true;
    } catch (err) {
      box.innerHTML = `<p class="model-compare__empty">Comparaison indisponible (${escapeHtml(
        String(err.message || err)
      )}).</p>`;
    }
  }

  function bindEvents() {
    document.getElementById("btn-refresh")?.addEventListener("click", () => location.reload());
    document.getElementById("btn-refresh-empty")?.addEventListener("click", () => location.reload());
    document.getElementById("btn-export")?.addEventListener("click", exportCsv);
    document.getElementById("btn-model-compare")?.addEventListener("click", toggleModelCompare);

    ["filter-floor", "filter-severity", "filter-temp-min", "filter-temp-max", "filter-open-only", "filter-all-rooms", "filter-predicted", "filter-trust-ok"].forEach(
      (id) => {
        document.getElementById(id)?.addEventListener("change", renderRooms);
      }
    );
    document.getElementById("filter-search")?.addEventListener("input", renderRooms);

    document.querySelectorAll(".view-toggle__btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".view-toggle__btn").forEach((b) => {
          b.classList.remove("is-active");
          b.setAttribute("aria-selected", "false");
        });
        btn.classList.add("is-active");
        btn.setAttribute("aria-selected", "true");
        currentView = btn.dataset.view || "cards";
        renderRooms();
      });
    });
  }

  function init() {
    setUpdateTime();
    populateFloorFilter();
    initKpis();
    setGauge();
    renderRooms();
    renderTop();
    bindEvents();
    setTimeout(hideSkeleton, 450);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
