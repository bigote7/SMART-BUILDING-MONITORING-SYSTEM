/* Menu mobile — navigation opérateur */
(function () {
  function initOpNav() {
    var nav = document.getElementById("op-navbar");
    var btn = document.getElementById("op-nav-toggle");
    var links = document.getElementById("op-nav-links");
    if (!nav || !btn || !links) return;

    btn.addEventListener("click", function () {
      var open = nav.classList.toggle("is-open");
      btn.setAttribute("aria-expanded", open ? "true" : "false");
      btn.setAttribute("aria-label", open ? "Fermer le menu" : "Ouvrir le menu");
      var icon = btn.querySelector("i");
      if (icon) {
        icon.className = open ? "fa-solid fa-xmark" : "fa-solid fa-bars";
      }
    });

    links.querySelectorAll("a").forEach(function (a) {
      a.addEventListener("click", function () {
        if (window.matchMedia("(max-width: 900px)").matches) {
          nav.classList.remove("is-open");
          btn.setAttribute("aria-expanded", "false");
          var icon = btn.querySelector("i");
          if (icon) icon.className = "fa-solid fa-bars";
        }
      });
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initOpNav);
  } else {
    initOpNav();
  }
})();
