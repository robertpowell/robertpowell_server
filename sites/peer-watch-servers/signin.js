/* peer-watch /servers sign-in slider (ROP-393 v.7). External file: the CSP allows no inline script.
   Drag the thumb to the end (a click on the track cannot jump it there), or press Enter/Space. */
(function () {
  'use strict';
  function wire(form) {
    var r = form.querySelector('input.slide');
    if (!r) { return; }
    var last = 0, sent = false;
    function submit() {
      if (sent) { return; }
      sent = true;
      r.value = 100;
      r.disabled = true;
      form.classList.add('done');
      form.submit();
    }
    function back() {
      if (sent) { return; }
      r.value = 0;
      last = 0;
    }
    r.addEventListener('input', function () {
      var v = Number(r.value);
      if (v - last > 35) { r.value = last; return; }   /* a jump, not a drag */
      last = v;
      if (v >= 100) { submit(); }
    });
    r.addEventListener('change', function () { if (Number(r.value) < 100) { back(); } });
    r.addEventListener('pointerup', function () { if (Number(r.value) < 100) { back(); } });
    r.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); submit(); }
    });
  }
  document.addEventListener('DOMContentLoaded', function () {
    var forms = document.querySelectorAll('form.slide-form');
    for (var i = 0; i < forms.length; i++) { wire(forms[i]); }
    var c = document.querySelector('[data-close]');
    if (c) { c.addEventListener('click', function () { window.close(); }); }
  });
}());
