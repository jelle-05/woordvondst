"""Persoonlijke login: één wachtwoord (gehasht in de omgeving), sessiecookie, CSRF en een rem op raden."""
import secrets
import time
from collections import defaultdict, deque
from functools import wraps

from flask import (Blueprint, abort, current_app, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash

bp = Blueprint("auth", __name__)

MAX_FAILS = 5
WINDOW = 15 * 60
_fails: dict[str, deque] = defaultdict(deque)


def _blocked(ip: str) -> bool:
    q = _fails[ip]
    while q and q[0] < time.time() - WINDOW:
        q.popleft()
    return len(q) >= MAX_FAILS


def csrf_token() -> str:
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(24)
    return session["csrf"]


def check_csrf():
    if request.method == "POST":
        sent = request.form.get("csrf") or request.headers.get("X-CSRF", "")
        if not sent or not secrets.compare_digest(sent, session.get("csrf", "")):
            abort(400, "Formulier verlopen, probeer het opnieuw.")


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("ingelogd"):
            return redirect(url_for("auth.login", next=request.full_path))
        return view(*args, **kwargs)
    return wrapped


@bp.route("/login", methods=["GET", "POST"])
def login():
    error = None
    pw_hash = current_app.config.get("PASSWORD_HASH")
    if request.method == "POST":
        ip = request.remote_addr or "?"
        if _blocked(ip):
            error = "Te veel pogingen. Probeer het over een kwartier opnieuw."
        elif pw_hash and check_password_hash(pw_hash, request.form.get("password", "")):
            _fails.pop(ip, None)
            session.clear()
            session.permanent = True
            session["ingelogd"] = True
            nxt = request.args.get("next", "")
            return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else url_for("main.lookup"))
        else:
            _fails[ip].append(time.time())
            error = "Dat wachtwoord klopt niet."
    return render_template("login.html", error=error, configured=bool(pw_hash))


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("auth.login"))
