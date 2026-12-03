"""Protected routes for the spatial assessment dashboards."""
import hmac
import json
import os
from pathlib import Path
from time import time
from urllib.parse import parse_qs, urlsplit

from flask import Blueprint, Response, current_app, g, jsonify, redirect, request, send_from_directory, session, url_for
from flask_cors import cross_origin

from .mct_results import MctSourceError, read_mct_results

ROOT = Path(__file__).resolve().parent
MCT_ACCESS_SESSION_KEY = "mct_access"
MCT_ACCESS_SECONDS = 8 * 60 * 60


@cross_origin(origins=[], automatic_options=False)
def without_cross_origin_access(response):
    return response


def optional_https(value):
    try:
        url = urlsplit(value)
        if url.scheme == "https" and url.hostname and not url.username and not url.password:
            return value
    except ValueError:
        pass
    return ""


def hosted_dashboard_destination():
    destination = optional_https(os.getenv("SPATIAL_BOARD_HOSTED_URL", "").strip())
    url = urlsplit(destination)
    if (
        url.hostname == "spatial-ability-test.app.workbuddy.host"
        and url.path.rstrip("/") == "/admin"
        and parse_qs(url.query).get("sharecode")
    ):
        return destination
    return ""


def mct_access_stamp(passcode):
    signing_key = current_app.secret_key
    if isinstance(signing_key, str):
        signing_key = signing_key.encode()
    payload = f"mct-board:{session['user_id']}:{passcode}".encode()
    return hmac.digest(signing_key, payload, "sha256").hex()


def register_spatial_assessment(app, require_admin, require_teacher):
    board = Blueprint("spatial_assessment", __name__, url_prefix="/spatial-assessment")

    @board.before_request
    def check_platform_session():
        access = require_admin if request.endpoint in (
            "spatial_assessment.question_bank",
            "spatial_assessment.question_image",
            "spatial_assessment.online_dashboard",
            "spatial_assessment.online_config",
        ) else require_teacher
        user, response, status = access()
        if response is not None:
            return response, status
        g.spatial_role = user["role"]

    @board.after_request
    def protect_response(response):
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["Content-Security-Policy"] = "frame-ancestors 'self'"
        # The parent application enables credentialed CORS globally.
        # Mark these responses as having made their own CORS decision.
        return without_cross_origin_access(response)

    @board.get("/online")
    def online_dashboard():
        destination = hosted_dashboard_destination()
        if destination:
            return redirect(destination)
        return Response("请配置带 sharecode 的 WorkBuddy 线上成绩看板地址。", status=503, mimetype="text/plain")

    @board.get("/online/config")
    def online_config():
        destination = hosted_dashboard_destination()
        if not destination:
            return jsonify(url=""), 503
        return jsonify(url=destination)

    @board.get("/")
    def dashboard():
        return send_from_directory(ROOT, "index.html")

    @board.get("/grades.js")
    def grades():
        return send_from_directory(ROOT, "grades.js")

    @board.get("/board-data.js")
    def board_data():
        return send_from_directory(ROOT, "board-data.js")

    @board.get("/mct-board.js")
    def mct_board():
        return send_from_directory(ROOT, "mct-board.js")

    @board.get('/<any("final-analysis.js","final-board.js","final-charts.js","final-import.js"):filename>')
    def final_analysis_module(filename):
        return send_from_directory(ROOT, filename)

    def cloud_settings():
        key = os.getenv("SPATIAL_BOARD_PUBLISHABLE_KEY", "").strip()
        return {
            "endpoint": optional_https(os.getenv("SPATIAL_BOARD_ENDPOINT", "").strip()),
            "oauthRelayBaseUrl": "https://www.workbuddy.cn/v2/as/genie-baas/oauth",
            "publishableKey": key if key.startswith("wbpk_") else "",
        }

    @board.post("/mct/unlock")
    def mct_unlock():
        passcode = os.getenv("MCT_BOARD_PASSCODE", "").strip()
        if not passcode:
            return jsonify(code="passcode_unconfigured"), 503
        if request.content_length is not None and request.content_length > 4096:
            return jsonify(code="invalid_request"), 400
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or not isinstance(data.get("passcode"), str):
            return jsonify(code="invalid_request"), 400
        if not hmac.compare_digest(data["passcode"].encode(), passcode.encode()):
            return jsonify(code="invalid_passcode"), 403
        session[MCT_ACCESS_SESSION_KEY] = {
            "stamp": mct_access_stamp(passcode),
            "expires": int(time()) + MCT_ACCESS_SECONDS,
        }
        return jsonify(success=True)

    @board.post("/mct/lock")
    def mct_lock():
        if not request.is_json:
            return jsonify(code="invalid_request"), 400
        session.pop(MCT_ACCESS_SESSION_KEY, None)
        return jsonify(success=True)

    @board.get("/mct/results")
    def mct_results():
        passcode = os.getenv("MCT_BOARD_PASSCODE", "").strip()
        if not passcode:
            return jsonify(code="passcode_unconfigured"), 503
        access = session.get(MCT_ACCESS_SESSION_KEY, {})
        if access.get("expires", 0) <= time() or not hmac.compare_digest(
            access.get("stamp", ""), mct_access_stamp(passcode)
        ):
            return jsonify(code="passcode_required"), 423
        settings = cloud_settings()
        if not settings["endpoint"] or not settings["publishableKey"]:
            return jsonify(code="source_unconfigured"), 503
        try:
            rows = read_mct_results(settings["endpoint"], settings["publishableKey"])
        except MctSourceError as exc:
            return jsonify(code=exc.code), 502
        return jsonify(rows=rows)

    @board.get("/config.js")
    def config():
        settings = {
            **cloud_settings(),
            "questionAssets": g.spatial_role == "admin",
            "hostedUrl": (
                url_for(".online_dashboard")
                if g.spatial_role == "admin" and hosted_dashboard_destination()
                else ""
            ),
        }
        return Response(
            "window.SPATIAL_ASSESSMENT_CONFIG = " + json.dumps(settings) + ";",
            mimetype="application/javascript",
        )

    @board.get("/data/question_bank.json")
    def question_bank():
        return send_from_directory(ROOT, "question_bank.json")

    @board.get("/media/<path:filename>")
    def question_image(filename):
        return send_from_directory(ROOT / "media", filename)

    app.register_blueprint(board)
