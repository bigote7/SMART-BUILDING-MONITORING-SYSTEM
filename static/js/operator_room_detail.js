/* Smart Building — détail pièce (live + forecast) */
(function () {
  "use strict";

  const metaEl = document.getElementById("room-detail-meta");
  if (!metaEl) return;

  const meta = JSON.parse(metaEl.textContent);
  const ML_TYPES = ["temperature", "humidity", "co2"];
  const FORECAST_BTN_LABEL =
    '<i class="fa-solid fa-wand-magic-sparkles"></i> Prévoir +1 h';

  function getCookie(name) {
    if (!document.cookie) return null;
    const parts = document.cookie.split(";");
    for (let i = 0; i < parts.length; i++) {
      const cookie = parts[i].trim();
      if (cookie.startsWith(name + "=")) {
        return decodeURIComponent(cookie.slice(name.length + 1));
      }
    }
    return null;
  }

  const UNIT_LABELS = { C: "°C", state: "" };

  function unitLabel(unit) {
    return UNIT_LABELS[unit] !== undefined ? UNIT_LABELS[unit] : unit || "";
  }

  function formatSensorValue(sensor) {
    if (sensor.value === null || sensor.value === undefined) return "—";
    if (sensor.sensor_type === "motion") {
      return Number(sensor.value) === 1 ? "Présence" : "Vide";
    }
    if (sensor.sensor_type === "smoke") {
      return Number(sensor.value) === 1 ? "Fumée détectée" : "Aucune fumée";
    }
    const n = Number(sensor.value);
    const formatted = Number.isNaN(n) ? sensor.value : n.toFixed(2);
    return `${formatted} ${unitLabel(sensor.unit)}`.trim();
  }

  function formatTimestamp(timestamp) {
    if (!timestamp) return "Dernière MAJ : aucune donnée";
    try {
      return (
        "Dernière MAJ : " +
        new Date(timestamp).toLocaleString("fr-FR", {
          day: "2-digit",
          month: "short",
          year: "numeric",
          hour: "2-digit",
          minute: "2-digit",
          second: "2-digit",
        })
      );
    } catch (_) {
      return "Dernière MAJ : " + timestamp;
    }
  }

  function levelIcon(level) {
    if (level === "reliable") return "fa-shield";
    if (level === "suspect") return "fa-triangle-exclamation";
    if (level === "offline") return "fa-plug-circle-xmark";
    return "fa-circle-question";
  }

  function levelColor(level) {
    if (level === "reliable") return "#10b981";
    if (level === "suspect") return "#f59e0b";
    if (level === "offline") return "#ef4444";
    return "#94a3b8";
  }

  function buildMlBadge(sensor) {
    if (!ML_TYPES.includes(sensor.sensor_type) || !sensor.ml_available) return "";
    if (sensor.ml_is_anomaly) {
      return '<span class="ml-badge ml-badge--ko"><i class="fa-solid fa-burst"></i> Anomalie</span>';
    }
    return '<span class="ml-badge ml-badge--ok"><i class="fa-solid fa-check"></i> Analyse OK</span>';
  }

  function updateCard(sensor) {
    const code = sensor.sensor_code;
    const card = document.getElementById(`sensor-card-${code}`);
    if (!card) return;

    const level = sensor.level || "unknown";
    ["reliable", "suspect", "offline", "unknown"].forEach((lvl) => {
      card.classList.toggle(`sensor-card--${lvl}`, lvl === level);
    });
    card.setAttribute("data-level", level);

    const valueEl = document.getElementById(`sensor-value-${code}`);
    if (valueEl) valueEl.textContent = formatSensorValue(sensor);

    const tsEl = document.getElementById(`sensor-timestamp-${code}`);
    if (tsEl) tsEl.textContent = formatTimestamp(sensor.timestamp);

    const freshEl = document.getElementById(`sensor-freshness-${code}`);
    if (freshEl) {
      const st = sensor.freshness_status || "offline";
      freshEl.className = `fresh-pill fresh-pill--${st}`;
      freshEl.innerHTML = `<i class="fa-solid fa-signal"></i> ${
        sensor.freshness_message || "Aucune donnée"
      }`;
    }

    const levelEl = document.getElementById(`sensor-level-${code}`);
    if (levelEl) {
      levelEl.className = `badge-level badge-level--${level}`;
      levelEl.innerHTML = `<i class="fa-solid ${levelIcon(level)}"></i> ${
        sensor.level_label || "Non évaluée"
      }`;
    }

    const scoreEl = document.getElementById(`sensor-score-${code}`);
    if (scoreEl) {
      if (sensor.trust_available && sensor.trust_score != null) {
        scoreEl.innerHTML = `
          <div class="score-gauge" title="Trust Score">
            <span style="width:${Number(sensor.trust_score)}%;background:${levelColor(level)}"></span>
          </div>
          <span class="score-num">${sensor.trust_score}/100</span>`;
      } else {
        scoreEl.innerHTML = `
          <div class="score-gauge"><span style="width:0%"></span></div>
          <span class="score-num">—</span>`;
      }
    }

    const mlEl = document.getElementById(`ml-badge-${code}`);
    if (mlEl) mlEl.innerHTML = buildMlBadge(sensor);

    const recoEl = document.getElementById(`sensor-reco-${code}`);
    if (recoEl) {
      if (level === "suspect" || level === "offline") {
        recoEl.hidden = false;
        if (!recoEl.textContent.trim()) {
          recoEl.innerHTML =
            '<i class="fa-solid fa-lightbulb"></i> Vérifier ce capteur avant de faire confiance aux alertes.';
        }
      } else {
        recoEl.hidden = true;
      }
    }
  }

  function updateRoomState(sensors) {
    const temp = sensors.find(
      (s) => s.sensor_type === "temperature" && s.value !== null && s.value !== undefined
    );
    const tempEl = document.getElementById("room-state-temp");
    if (tempEl && temp) {
      tempEl.textContent = `${Number(temp.value).toFixed(1)} ${
        unitLabel(temp.unit) || "°C"
      }`;
    }

    const motion = sensors.find((s) => s.sensor_type === "motion");
    const presenceEl = document.getElementById("room-state-presence");
    if (presenceEl && motion && motion.value !== null && motion.value !== undefined) {
      presenceEl.textContent =
        Number(motion.value) === 1 ? "Occupée maintenant" : "Aucune présence détectée";
    }
  }

  function fetchRoomData() {
    fetch(meta.dataUrl)
      .then((r) => r.json())
      .then((data) => {
        const sensors = data || [];
        sensors.forEach(updateCard);
        updateRoomState(sensors);
      })
      .catch((err) => console.error("Erreur live pièce :", err));
  }

  function openForecastModal(title, subtitle, bodyHtml) {
    const modal = document.getElementById("forecast-modal");
    document.getElementById("forecast-modal-title").textContent = title;
    document.getElementById("forecast-modal-subtitle").textContent = subtitle;
    document.getElementById("forecast-modal-body").innerHTML = bodyHtml;
    modal.classList.remove("hidden");
    modal.setAttribute("aria-hidden", "false");
  }

  function closeForecastModal() {
    const modal = document.getElementById("forecast-modal");
    modal.classList.add("hidden");
    modal.setAttribute("aria-hidden", "true");
  }

  function formatForecastTarget(sensorType) {
    if (sensorType === "temperature") return "Température";
    if (sensorType === "humidity") return "Humidité";
    if (sensorType === "co2") return "CO₂";
    return sensorType;
  }

  function buildForecastSuccessHtml(result) {
    return `
      <div class="forecast-result-card forecast-success">
        <div class="forecast-result-label">
          ${formatForecastTarget(result.target)} prévue dans la prochaine heure
        </div>
        <div class="forecast-result-value">
          ${Number(result.predicted_value).toFixed(2)} ${result.predicted_unit || ""}
        </div>
        <div class="forecast-result-meta">Capteur : <strong>${result.sensor_code}</strong></div>
        <div class="forecast-result-meta">Horizon : <strong>+1 heure</strong></div>
        <div class="forecast-result-meta">
          Date prévue : <strong>${new Date(result.prediction_for).toLocaleString("fr-FR")}</strong>
        </div>
        <div class="forecast-advice">
          Aide à la décision — croiser avec le live et les alertes de la pièce.
        </div>
      </div>`;
  }

  function buildForecastErrorHtml(message) {
    return `
      <div class="forecast-result-card forecast-error">
        <div class="forecast-result-label">Prévision non disponible</div>
        <p>${message}</p>
        <div class="forecast-advice">
          Vérifiez que le modèle est entraîné et que l'historique est suffisant.
        </div>
      </div>`;
  }

  function runForecastForSensor(button) {
    const forecastUrl = button.dataset.forecastUrl;
    const sensorCode = button.dataset.sensorCode;
    const sensorType = button.dataset.sensorType;
    const miniResult = document.getElementById(`forecast-mini-result-${sensorCode}`);

    button.disabled = true;
    button.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> …';
    if (miniResult) {
      miniResult.hidden = false;
      miniResult.textContent = "Calcul en cours…";
    }

    openForecastModal(
      `Prévision ${formatForecastTarget(sensorType)}`,
      `Capteur ${sensorCode}`,
      '<div class="forecast-loading">Calcul de la prédiction +1 h…</div>'
    );

    fetch(forecastUrl, {
      method: "POST",
      headers: {
        "X-CSRFToken": meta.csrfToken || getCookie("csrftoken"),
        "Content-Type": "application/json",
      },
    })
      .then((r) => r.json())
      .then((data) => {
        button.disabled = false;
        button.innerHTML = FORECAST_BTN_LABEL;

        if (data.status !== "success") {
          const msg = data.message || "Erreur inconnue.";
          if (miniResult) miniResult.textContent = "Prévision non disponible.";
          openForecastModal(
            `Prévision ${formatForecastTarget(sensorType)}`,
            `Capteur ${sensorCode}`,
            buildForecastErrorHtml(msg)
          );
          return;
        }

        if (!data.result || !data.result.created) {
          const reason = data.result ? data.result.reason : "Aucun résultat.";
          if (miniResult) miniResult.textContent = `Non disponible : ${reason}`;
          openForecastModal(
            `Prévision ${formatForecastTarget(sensorType)}`,
            `Capteur ${sensorCode}`,
            buildForecastErrorHtml(reason)
          );
          return;
        }

        if (miniResult) {
          miniResult.innerHTML = `Prévision +1 h : <strong>${Number(
            data.result.predicted_value
          ).toFixed(2)} ${data.result.predicted_unit || ""}</strong>`;
        }
        openForecastModal(
          `Prévision ${formatForecastTarget(sensorType)}`,
          `Capteur ${sensorCode}`,
          buildForecastSuccessHtml(data.result)
        );
      })
      .catch((err) => {
        button.disabled = false;
        button.innerHTML = FORECAST_BTN_LABEL;
        if (miniResult) miniResult.textContent = "Erreur pendant la prédiction.";
        openForecastModal(
          `Prévision ${formatForecastTarget(sensorType)}`,
          `Capteur ${sensorCode}`,
          buildForecastErrorHtml(String(err))
        );
      });
  }

  document.querySelectorAll(".forecast-btn").forEach((btn) => {
    btn.addEventListener("click", () => runForecastForSensor(btn));
  });
  document.getElementById("forecast-modal-close")?.addEventListener("click", closeForecastModal);
  document.getElementById("forecast-modal")?.addEventListener("click", (e) => {
    if (e.target.id === "forecast-modal") closeForecastModal();
  });

  fetchRoomData();
  setInterval(fetchRoomData, 3000);
})();
