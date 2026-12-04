/* Pre-paint: apply the visitor's saved dark/light choice (set on the blog) before the contact/privacy page renders.
   Was an inline <script> in theme.inc.php, which script-src 'self' always blocked (4 Dec 2026). */
(function(){try{var t=localStorage.getItem('ropo_theme');if(t==='dark'||t==='light')document.documentElement.setAttribute('data-theme',t);}catch(e){}})();
