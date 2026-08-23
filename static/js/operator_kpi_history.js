/* KPI History Charts — shared across operator pages */
(function () {
  "use strict";

  const KPI_URL = "/building/operator/api/kpi-history/";

  function fetchHistory(hours) {
    return fetch(KPI_URL + "?hours=" + (hours || 24))
      .then(function (r) { return r.json(); });
  }

  function makeChart(canvasId, label, color, dataKey, data) {
    var ctx = document.getElementById(canvasId);
    if (!ctx || !data.labels || !data.labels.length) return null;
    return new Chart(ctx, {
      type: "line",
      data: {
        labels: data.labels,
        datasets: [{
          label: label,
          data: data[dataKey],
          borderColor: color,
          backgroundColor: color + "22",
          fill: true,
          tension: 0.35,
          pointRadius: 2,
          pointHoverRadius: 5,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: "index", intersect: false },
        plugins: {
          legend: { display: false },
          tooltip: { backgroundColor: "#1e293bdd", titleFont: { size: 12 }, bodyFont: { size: 12 } },
        },
        scales: {
          x: { ticks: { maxTicksLimit: 12, font: { size: 11 } }, grid: { display: false } },
          y: { beginAtZero: true, ticks: { font: { size: 11 } }, grid: { color: "#e2e8f022" } },
        },
      },
    });
  }

  function initCharts(configs, hours) {
    fetchHistory(hours).then(function (data) {
      var container = document.getElementById("kpi-history-section");
      if (!data.labels || data.labels.length < 2) {
        if (container) container.querySelector(".kpi-history-empty").hidden = false;
        return;
      }
      if (container) container.querySelector(".kpi-history-empty").hidden = true;
      configs.forEach(function (c) {
        makeChart(c.id, c.label, c.color, c.key, data);
      });
    }).catch(function () {
      var container = document.getElementById("kpi-history-section");
      if (container) container.querySelector(".kpi-history-empty").hidden = false;
    });
  }

  window.KPIHistory = { init: initCharts };
})();
