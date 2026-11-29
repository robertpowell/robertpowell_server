(function () {
    'use strict';
    var q = function (s, c) { return (c || document).querySelector(s); };
    var qa = function (s, c) { return Array.prototype.slice.call((c || document).querySelectorAll(s)); };
    var on = function (el, ev, fn) { if (el) { el.addEventListener(ev, fn); } };

    var page = document.body.getAttribute('data-page');
    var current = page && document.getElementById(page);
    if (current && current.classList.contains('nav-item')) { current.classList.add('active'); }

    var toggler = q('.navbar-toggler'), nav = q('#navbarNav');
    on(toggler, 'click', function () {
        nav.classList.toggle('show');
        toggler.setAttribute('aria-expanded', nav.classList.contains('show') ? 'true' : 'false');
    });

    var modal = q('#myModal');
    function openModal(e) { if (e) { e.preventDefault(); } if (modal && !modal.open) { modal.showModal(); } }
    function closeModal() { if (modal && modal.open) { modal.close(); } }
    on(q('#covid19'), 'click', openModal);
    qa('[data-dismiss="modal"]').forEach(function (b) { on(b, 'click', closeModal); });
    on(modal, 'click', function (e) { if (e.target === modal) { closeModal(); } });

    on(q('#colortoggle'), 'click', function (e) {
        e.preventDefault();
        [document.body, q('#header')].forEach(function (el) {
            if (el) { el.classList.toggle('bg-dark'); el.classList.toggle('text-white'); }
        });
        var mb = q('#modalbody');
        if (mb) { mb.classList.toggle('text-light'); mb.classList.toggle('bg-dark'); }
    });

    function resize(delta) {
        var main = q('#main'), mb = q('#modalbody');
        if (!main) { return; }
        var size = parseInt(window.getComputedStyle(main).fontSize, 10) + delta;
        if (delta > 0 ? size <= 30 : size >= 10) { main.style.fontSize = size + 'px'; }
        if (mb) { mb.style.fontSize = size + 'px'; }
    }
    on(q('#bigger'), 'click', function (e) { e.preventDefault(); resize(2); });
    on(q('#smaller'), 'click', function (e) { e.preventDefault(); resize(-2); });
    on(q('#reload'), 'click', function (e) { e.preventDefault(); location.reload(); });

    function hover(sel, cls) {
        qa(sel).forEach(function (el) {
            on(el, 'mouseenter', function () { el.classList.add(cls); });
            on(el, 'mouseleave', function () { el.classList.remove(cls); });
        });
    }
    hover('#gear, #globe', 'fa-spin-pulse');
    hover('#location, #contact, #contact-icon, #contact-col-icon, #phone', 'fa-bounce');
}());
