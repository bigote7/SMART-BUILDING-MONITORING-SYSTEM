/* Santé du bâtiment — anneau de score */
(function () {
  "use strict";

  const ring = document.getElementById("health-score-ring");
  if (!ring) return;

  const score = Math.max(0, Math.min(100, Number(ring.dataset.score || 0)));
  const progress = ring.querySelector(".health-hero__ring-progress");
  if (!progress) return;

  const r = 62;
  const circumference = 2 * Math.PI * r;
  progress.style.strokeDasharray = `${circumference}`;
  progress.style.strokeDashoffset = `${circumference * (1 - score / 100)}`;

  const hero = ring.closest(".health-hero");
  const level = hero?.classList.contains("health-hero--danger")
    ? "danger"
    : hero?.classList.contains("health-hero--watch")
      ? "watch"
      : "ok";

  const colors = {
    ok: "#10b981",
    watch: "#f59e0b",
    danger: "#ef4444",
  };
  progress.style.stroke = colors[level] || colors.ok;
})();
