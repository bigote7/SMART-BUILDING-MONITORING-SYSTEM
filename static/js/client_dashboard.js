/* Client dashboard — charts, navigation & scroll spy */
(function () {
  "use strict";

  const chartsEl = document.getElementById("client-charts-data");
  const chartData = chartsEl ? JSON.parse(chartsEl.textContent) : null;

  const sidebar = document.getElementById("cd-sidebar");
  const overlay = document.getElementById("cd-overlay");
  const menuBtn = document.getElementById("cd-menu-btn");
  const refreshBtn = document.getElementById("cd-refresh-btn");

  function toggleSidebar(open) {
    if (!sidebar) return;
    sidebar.classList.toggle("is-open", open);
    overlay?.classList.toggle("is-visible", open);
  }

  menuBtn?.addEventListener("click", () => {
    toggleSidebar(!sidebar?.classList.contains("is-open"));
  });

  overlay?.addEventListener("click", () => toggleSidebar(false));

  document.querySelectorAll(".cd-nav__link").forEach((link) => {
    link.addEventListener("click", () => {
      if (window.innerWidth <= 768) toggleSidebar(false);
    });
  });

  refreshBtn?.addEventListener("click", () => window.location.reload());

  /* Scroll spy */
  const navLinks = document.querySelectorAll('.cd-nav__link[href^="#"]');
  const sections = Array.from(navLinks)
    .map((link) => document.querySelector(link.getAttribute("href")))
    .filter(Boolean);

  if (sections.length && "IntersectionObserver" in window) {
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (!entry.isIntersecting) return;
          const id = entry.target.id;
          navLinks.forEach((link) => {
            const active = link.getAttribute("href") === `#${id}`;
            link.classList.toggle("is-active", active);
          });
        });
      },
      { rootMargin: "-20% 0px -60% 0px", threshold: 0 }
    );
    sections.forEach((section) => observer.observe(section));
  }

  /* Health ring */
  const ring = document.getElementById("cd-health-ring");
  if (ring) {
    const score = Number(ring.dataset.score || 0);
    const circle = ring.querySelector(".cd-ring-progress");
    if (circle) {
      const r = 58;
      const c = 2 * Math.PI * r;
      circle.style.strokeDasharray = `${c}`;
      circle.style.strokeDashoffset = `${c * (1 - score / 100)}`;
    }
  }

  if (!chartData || typeof Chart === "undefined") return;

  const chartInstances = [];

  function destroyCharts() {
    chartInstances.forEach((ch) => ch.destroy());
    chartInstances.length = 0;
  }

  function buildLineChart(canvasId, series, options) {
    const canvas = document.getElementById(canvasId);
    if (!canvas || !series?.values?.length) return null;

    const chart = new Chart(canvas, {
      type: "line",
      data: {
        labels: series.labels || [],
        datasets: [
          {
            label: options.label,
            data: series.values || [],
            borderColor: options.color || "#2563eb",
            backgroundColor: options.fill || "rgba(37, 99, 235, 0.08)",
            borderWidth: 2,
            fill: true,
            tension: 0.35,
            pointRadius: (series.values || []).length > 48 ? 0 : 3,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: {
          x: {
            grid: { display: false },
            ticks: { maxTicksLimit: 8, font: { size: 11 } },
          },
          y: {
            grid: { color: "#e8edf3" },
            ticks: { font: { size: 11 } },
            suggestedMin: options.suggestedMin,
            suggestedMax: options.suggestedMax,
          },
        },
      },
      plugins: options.plugins || [],
    });
    chartInstances.push(chart);
    return chart;
  }

  function comfortBandPlugin(yMin, yMax, color) {
    return {
      id: `band-${yMin}-${yMax}`,
      beforeDraw(chart) {
        const { ctx, chartArea, scales } = chart;
        if (!chartArea || !scales.y || yMin == null || yMax == null) return;
        const yTop = scales.y.getPixelForValue(yMax);
        const yBottom = scales.y.getPixelForValue(yMin);
        ctx.save();
        ctx.fillStyle = color || "rgba(16, 185, 129, 0.06)";
        ctx.fillRect(chartArea.left, yTop, chartArea.right - chartArea.left, yBottom - yTop);
        ctx.restore();
      },
    };
  }

  if (chartData.temperature) {
    const s = chartData.temperature;
    buildLineChart("cd-chart-temperature", s, {
      label: "Température (°C)",
      color: "#2563eb",
      fill: "rgba(37, 99, 235, 0.08)",
      suggestedMin: s.comfort_min ? s.comfort_min - 2 : undefined,
      suggestedMax: s.threshold_high ? s.threshold_high + 2 : undefined,
      plugins: [comfortBandPlugin(s.comfort_min, s.comfort_max)],
    });
  }

  if (chartData.humidity) {
    const s = chartData.humidity;
    buildLineChart("cd-chart-humidity", s, {
      label: "Humidité (%)",
      color: "#059669",
      fill: "rgba(5, 150, 105, 0.08)",
      suggestedMin: s.comfort_min ? s.comfort_min - 5 : undefined,
      suggestedMax: s.comfort_max ? s.comfort_max + 5 : undefined,
      plugins: [comfortBandPlugin(s.comfort_min, s.comfort_max, "rgba(5, 150, 105, 0.06)")],
    });
  }

  if (chartData.co2) {
    const s = chartData.co2;
    buildLineChart("cd-chart-co2", s, {
      label: "CO₂ (ppm)",
      color: "#7c3aed",
      fill: "rgba(124, 58, 237, 0.08)",
      suggestedMax: s.threshold_max ? s.threshold_max + 200 : undefined,
    });
  }

  const occCanvas = document.getElementById("cd-chart-occupancy");
  if (occCanvas && chartData.occupancy) {
    const occ = chartData.occupancy;
    const occupied = occ.occupied_pct;
    const empty = occ.empty_pct;

    if (occupied != null && empty != null) {
      const occChart = new Chart(occCanvas, {
        type: "doughnut",
        data: {
          labels: ["Occupées", "Vides"],
          datasets: [
            {
              data: [occupied, empty],
              backgroundColor: ["#2563eb", "#e2e8f0"],
              borderWidth: 0,
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          cutout: "68%",
          plugins: {
            legend: {
              position: "bottom",
              labels: { boxWidth: 12, font: { size: 11 } },
            },
          },
        },
      });
      chartInstances.push(occChart);
    }
  }

  document.querySelectorAll("[data-period]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const days = btn.dataset.period;
      const url = new URL(window.location.href);
      url.searchParams.set("days", days);
      window.location.href = url.toString();
    });
  });

  window.addEventListener("beforeunload", destroyCharts);
})();
