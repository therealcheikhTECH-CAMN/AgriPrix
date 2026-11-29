/**
 * AGRIPRIX - Interactions d'interface globales
 * (menu mobile, en-tête au défilement, apparitions discrètes)
 */
(function () {
    "use strict";

    document.addEventListener("DOMContentLoaded", function () {
        // Menu mobile
        var toggle = document.getElementById("mobile-toggle");
        var nav = document.getElementById("main-nav");
        if (toggle && nav) {
            toggle.addEventListener("click", function () {
                var open = nav.classList.toggle("open");
                toggle.classList.toggle("active", open);
                toggle.setAttribute("aria-expanded", open ? "true" : "false");
                document.body.classList.toggle("nav-open", open);
            });
        }

        // Ombre de l'en-tête au défilement
        var header = document.getElementById("site-header");
        if (header) {
            var onScroll = function () {
                header.classList.toggle("is-scrolled", window.scrollY > 8);
            };
            onScroll();
            window.addEventListener("scroll", onScroll, { passive: true });
        }

        // Apparition progressive des éléments .reveal
        var items = document.querySelectorAll(".reveal");
        var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
        if (!("IntersectionObserver" in window) || reduce) {
            items.forEach(function (el) { el.classList.add("is-visible"); });
        } else {
            var io = new IntersectionObserver(function (entries) {
                entries.forEach(function (entry) {
                    if (entry.isIntersecting) {
                        entry.target.classList.add("is-visible");
                        io.unobserve(entry.target);
                    }
                });
            }, { threshold: 0.12, rootMargin: "0px 0px -40px 0px" });
            items.forEach(function (el, i) {
                el.style.transitionDelay = (Math.min(i % 4, 3) * 70) + "ms";
                io.observe(el);
            });
        }

        // Compteurs animés [data-count]
        var counters = document.querySelectorAll("[data-count]");
        var animate = function (el) {
            var target = parseInt(el.getAttribute("data-count"), 10) || 0;
            if (reduce || target === 0) { el.textContent = target.toLocaleString("fr-FR"); return; }
            var start = null, duration = 1100;
            var step = function (ts) {
                if (!start) start = ts;
                var p = Math.min((ts - start) / duration, 1);
                var eased = 1 - Math.pow(1 - p, 3);
                el.textContent = Math.round(target * eased).toLocaleString("fr-FR");
                if (p < 1) requestAnimationFrame(step);
            };
            requestAnimationFrame(step);
        };
        if ("IntersectionObserver" in window) {
            var co = new IntersectionObserver(function (entries) {
                entries.forEach(function (entry) {
                    if (entry.isIntersecting) { animate(entry.target); co.unobserve(entry.target); }
                });
            }, { threshold: 0.5 });
            counters.forEach(function (el) { co.observe(el); });
        } else {
            counters.forEach(animate);
        }

        // Fermeture du menu mobile avec la touche Échap
        document.addEventListener("keydown", function (e) {
            if (e.key === "Escape" && nav && nav.classList.contains("open")) {
                nav.classList.remove("open");
                if (toggle) {
                    toggle.classList.remove("active");
                    toggle.setAttribute("aria-expanded", "false");
                }
                document.body.classList.remove("nav-open");
            }
        });

        // Indicateur discret d'envoi sur les formulaires POST classiques (évite les doubles clics)
        document.querySelectorAll("form[method='POST'], form[method='post']").forEach(function (form) {
            if (form.id === "prediction-form") return;
            form.addEventListener("submit", function () {
                var btn = form.querySelector("button[type='submit']:not([name])");
                if (btn && !btn.disabled) {
                    btn.setAttribute("aria-busy", "true");
                }
            });
        });
    });
})();
