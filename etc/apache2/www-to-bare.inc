# www.<site> -> <site>: one canonical host per site (RoPo, 4 Dec 2026).
# Included in each 443 vhost right after its "ServerAlias www.<site>" line, so it runs before any
# of that vhost's own rewrite rules. Port 80 is left alone on purpose: HSTS preload requires
# http://www.<site> to go to https://www.<site> first, which then lands here.
#   GET/HEAD -> 301 (what search engines and browsers expect for a permanent move)
#   anything else -> 308 (permanent too, but keeps the method and body, so a POST stays a POST)
# Path and query string are kept. ACME challenges are never redirected.
RewriteEngine On
RewriteCond %{REQUEST_URI} !^/\.well-known/acme-challenge/
RewriteCond %{REQUEST_METHOD} =GET [OR]
RewriteCond %{REQUEST_METHOD} =HEAD
RewriteCond %{HTTP_HOST} ^www\.(.+?)\.?(?::\d+)?$ [NC]
RewriteRule ^ https://%1%{REQUEST_URI} [R=301,L,NE]
RewriteCond %{REQUEST_URI} !^/\.well-known/acme-challenge/
RewriteCond %{HTTP_HOST} ^www\.(.+?)\.?(?::\d+)?$ [NC]
RewriteRule ^ https://%1%{REQUEST_URI} [R=308,L,NE]

# HSTS on the redirect itself. Some sites set HSTS in their docroot .htaccess, which a vhost-level
# redirect never reaches, so their www host lost the header when it started redirecting. setifempty
# leaves any HSTS the vhost already sets (e.g. with preload) untouched; www hosts only.
Header always setifempty Strict-Transport-Security "max-age=63072000; includeSubDomains; preload" "expr=%{HTTP_HOST} =~ /^www\./i"
