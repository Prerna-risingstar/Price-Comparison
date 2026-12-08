"""Flask REST API for the PricePulse multi-store price comparison and analytics platform."""

from __future__ import annotations

import csv
import io
import os
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from flask import Flask, Response, jsonify, request
from flask_cors import CORS

try:
    from backend.pipeline import PriceComparisonService
except ImportError:
    from pipeline import PriceComparisonService


def _load_dotenv_if_present() -> None:
    """Load key=value pairs from backend/.env if present without external dependency."""
    env_path = Path(__file__).resolve().parent / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))


def create_app(service: PriceComparisonService | None = None, async_history: bool = True) -> Flask:
    """Application factory for Flask REST API."""
    _load_dotenv_if_present()
    app = Flask(__name__)
    CORS(app)

    svc = service or PriceComparisonService()
    app.config["PRICE_SERVICE"] = svc

    @app.route("/api/search", methods=["GET"])
    def search() -> tuple[Response, int] | Response:
        query = request.args.get("q", "iPhone 15").strip()
        if not query:
            return jsonify({"error": "Please provide a search query"}), 400

        force_refresh = request.args.get("refresh", "false").lower() in ("1", "true", "yes")
        payload = svc.search_products(query, force_refresh=force_refresh)

        # Persist cleaned observations asynchronously locally, or synchronously on serverless
        results = payload.get("results", [])
        if results and not payload.get("cache_hit", False):
            if async_history and os.getenv("VERCEL") != "1":
                worker = threading.Thread(
                    target=svc.save_history,
                    args=(query, results),
                    daemon=True,
                )
                worker.start()
            else:
                svc.save_history(query, results)

        return jsonify(payload)

    @app.route("/api/analytics", methods=["GET"])
    def get_analytics() -> Response:
        query = request.args.get("q", "iPhone 15").strip() or "iPhone 15"
        return jsonify(svc.get_analytics(query))

    @app.route("/api/export", methods=["GET"])
    def export_results() -> Response:
        """Export cleaned, aggregated comparison data as JSON or CSV."""
        query = request.args.get("q", "iPhone 15").strip() or "iPhone 15"
        fmt = request.args.get("format", "json").lower()
        payload = svc.search_products(query)

        if fmt == "csv":
            output = io.StringIO()
            fieldnames = ["site", "category", "title", "price", "originalPrice", "discount", "rating", "isBestDeal", "link"]
            writer = csv.DictWriter(output, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            for item in payload.get("results", []):
                writer.writerow(item)
            return Response(
                output.getvalue(),
                mimetype="text/csv",
                headers={"Content-Disposition": f"attachment; filename=pricepulse_{query.replace(' ', '_')}.csv"},
            )

        return jsonify(payload)

    @app.route("/api/cache/stats", methods=["GET"])
    def cache_stats() -> Response:
        return jsonify({
            "cache": svc.cache.stats(),
            "rate_limit": svc.rate_limiter.status(),
            "timestamp": datetime.now().isoformat(),
        })

    @app.route("/api/cache/clear", methods=["POST"])
    def cache_clear() -> Response:
        cleared = svc.cache.clear()
        return jsonify({"cleared_entries": cleared, "timestamp": datetime.now().isoformat()})

    @app.route("/health", methods=["GET"])
    @app.route("/api/health", methods=["GET"])
    def health() -> Response:
        return jsonify({
            "status": "OK",
            "engine": "Python / Flask REST API",
            "version": "3.0",
            "external_api_configured": bool(svc.api_key),
            "records": svc.get_record_count(),
            "cache": svc.cache.stats(),
            "rate_limit": svc.rate_limiter.status(),
            "timestamp": datetime.now().isoformat(),
        })

    return app


def start_periodic_scheduler(service: PriceComparisonService, interval_seconds: int = 600) -> None:
    """Background scheduler to refresh popular product prices with rate-limit spacing."""
    popular_queries = ["iphone", "samsung galaxy", "macbook", "airpods", "laptop"]

    def _loop() -> None:
        while True:
            for query in popular_queries:
                try:
                    service.save_history(query)
                    time.sleep(2)
                except Exception as exc:
                    print(f"[Scheduler] Warning for '{query}': {exc}")
            time.sleep(interval_seconds)

    thread = threading.Thread(target=_loop, daemon=True)
    thread.start()


app = create_app()


if __name__ == "__main__":
    svc: PriceComparisonService = app.config["PRICE_SERVICE"]
    port = int(os.getenv("PORT", "5000"))
    debug_mode = os.getenv("FLASK_DEBUG", "false").lower() == "true"
    enable_scheduler = os.getenv("ENABLE_PERIODIC_SCRAPER", "false").lower() == "true"

    print("PricePulse Python/Flask Backend v3.0 starting...")
    print(f"   Health:    http://localhost:{port}/health")
    print(f"   Search:    http://localhost:{port}/api/search?q=iphone%2015")
    print(f"   Analytics: http://localhost:{port}/api/analytics?q=iphone%2015")
    print(f"   Export:    http://localhost:{port}/api/export?q=iphone%2015&format=csv")
    print(f"   API Mode:  {'Live SerpAPI + Fallback' if svc.api_key else 'Curated Multi-Vendor Fallback (set SERPAPI_KEY for live scraping)'}")

    if enable_scheduler and (not debug_mode or os.environ.get("WERKZEUG_RUN_MAIN") == "true"):
        start_periodic_scheduler(svc)

    app.run(debug=debug_mode, port=port, threaded=True, host="0.0.0.0")
