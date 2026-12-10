import hashlib
import os
from datetime import timedelta
from pathlib import Path

from flask import Flask
from werkzeug.middleware.proxy_fix import ProxyFix


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)

    app.config.update(
        SECRET_KEY=os.environ.get("WOORDVONDST_SECRET_KEY", "dev-alleen-lokaal"),
        PASSWORD_HASH=os.environ.get("WOORDVONDST_PASSWORD_HASH", ""),
        DATABASE=os.environ.get("WOORDVONDST_DB", str(Path(app.instance_path) / "woordvondst.sqlite")),
        PERMANENT_SESSION_LIFETIME=timedelta(days=90),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("WOORDVONDST_SECURE_COOKIE", "0") == "1",
        SEND_FILE_MAX_AGE_DEFAULT=timedelta(days=7),
    )
    if test_config:
        app.config.update(test_config)

    if app.config["SECRET_KEY"] == "dev-alleen-lokaal" and app.config["SESSION_COOKIE_SECURE"]:
        raise RuntimeError("Zet WOORDVONDST_SECRET_KEY in productie.")

    # Achter de Apache-proxy van Plesk: juiste schema en IP doorgeven.
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    # Versie van de statische bestanden (hash van de inhoud): komt als ?v=… in elke static-URL, zodat een
    # nieuwe deploy meteen doorkomt ondanks de lange cache, en de service worker weet wanneer hij moet verversen.
    digest = hashlib.sha1()
    for f in sorted(Path(app.static_folder).rglob("*")):
        if f.is_file():
            digest.update(f.relative_to(app.static_folder).as_posix().encode())
            digest.update(f.read_bytes())
    app.config["STATIC_VERSION"] = digest.hexdigest()[:10]

    @app.url_defaults
    def _static_version(endpoint, values):
        if endpoint == "static" and "v" not in values:
            values["v"] = app.config["STATIC_VERSION"]

    from . import auth, cli, db, pwa, views

    app.teardown_appcontext(db.close_db)
    app.register_blueprint(auth.bp)
    app.register_blueprint(views.bp)
    app.register_blueprint(pwa.bp)
    cli.register(app)
    app.before_request(auth.check_csrf)
    app.jinja_env.globals["csrf_token"] = auth.csrf_token

    with app.app_context():
        db.init_db()
        cli.ensure_demo_dictionary()
        from .level import ensure_path_setup
        ensure_path_setup()

    return app
