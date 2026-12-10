"""Installeerbare app (PWA): manifest, service worker en offline-pagina. Openbaar (zonder login), want de
browser haalt manifest en service worker op zonder sessie. Er staan geen persoonlijke gegevens in."""
from flask import Blueprint, current_app, jsonify, make_response, render_template, url_for

bp = Blueprint("pwa", __name__)

THEME = "#FFFBF4"


@bp.route("/manifest.webmanifest")
def manifest():
    icon = lambda name, size, purpose: {"src": url_for("static", filename=f"icons/{name}"), "sizes": size,
                                        "type": "image/png", "purpose": purpose}
    data = {
        "id": "/",
        "name": "Woordvondst",
        "short_name": "Woordvondst",
        "description": "Woorden die je onderweg vindt, en houdt.",
        "lang": "nl",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "orientation": "portrait",
        "background_color": THEME,
        "theme_color": THEME,
        "icons": [
            icon("icon-192.png", "192x192", "any"),
            icon("icon-512.png", "512x512", "any"),
            icon("icon-maskable-512.png", "512x512", "maskable"),
        ],
        "shortcuts": [
            {"name": "Level van vandaag", "short_name": "Vandaag", "url": "/vandaag"},
            {"name": "Mijn woorden", "short_name": "Woorden", "url": "/woorden"},
        ],
        # Android: tekst delen vanuit een e-reader of browser opent direct Woordvondst
        "share_target": {"action": "/deel", "method": "GET",
                         "params": {"title": "title", "text": "text", "url": "url"}},
    }
    resp = jsonify(data)
    resp.mimetype = "application/manifest+json"
    resp.cache_control.no_cache = True
    return resp


@bp.route("/sw.js")
def service_worker():
    files = ["css/app.css", "js/app.js", "js/level.js", "icon.svg", "icons/icon-192.png"]
    precache = [url_for("static", filename=f) for f in files]
    precache += [url_for("static", filename=f"fonts/{f}", v=None) for f in
                 ("poppins-400.woff2", "poppins-500.woff2", "poppins-600.woff2", "literata-500.woff2",
                  "literata-600.woff2")]
    resp = make_response(render_template("sw.js", version=current_app.config["STATIC_VERSION"],
                                         precache=precache, offline=url_for("pwa.offline")))
    resp.mimetype = "text/javascript"
    resp.cache_control.no_cache = True
    return resp


@bp.route("/offline")
def offline():
    return render_template("offline.html")
