"""Writes dashboards/platform.json. Edit this file, not the JSON: python3 build_dashboard.py"""

import json
from pathlib import Path

PROM = {"type": "prometheus", "uid": "prometheus"}
LOKI = {"type": "loki", "uid": "loki"}
SERIES = "#338ced"  # validated for the dark theme (dataviz palette, slot 1)
GOOD, CRITICAL = "#0aac23", "#dc3c3d"  # reserved status colors, always shown with a number
# File streams last as long as the download: they are not slow answers.
APP = 'route!~"/metrics|/api/v1/health/.*|/api/v1/files/.*"'
P95 = f"histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket{{{APP}}}[5m])))"
RPS = f"sum(rate(http_request_duration_seconds_count{{{APP}}}[5m]))"
ERRORS = '(sum(rate(http_request_duration_seconds_count{status="5xx"}[5m])) * 60) or vector(0)'
LOGS = '{project="learning-recommender"}'

panels: list[dict] = []


def place(panel: dict, x: int, y: int, w: int, h: int) -> None:
    panel["id"] = len(panels) + 1
    panel["gridPos"] = {"x": x, "y": y, "w": w, "h": h}
    panels.append(panel)


def stat(title: str, expr: str, unit: str, description: str, steps: list | None = None) -> dict:
    return {
        "type": "stat",
        "title": title,
        "description": description,
        "datasource": PROM,
        "targets": [{"refId": "A", "expr": expr, "instant": True}],
        "options": {"colorMode": "value" if steps else "none", "graphMode": "none",
                    "reduceOptions": {"calcs": ["lastNotNull"]}, "textMode": "value"},
        "fieldConfig": {"defaults": {
            "unit": unit, "decimals": 2 if unit == "s" else None, "noValue": "No data",
            "color": {"mode": "thresholds"},
            "thresholds": {"mode": "absolute",
                           "steps": steps or [{"color": "text", "value": None}]}},
            "overrides": []},
    }


def series(title: str, expr: str, unit: str, description: str, threshold: float | None = None) -> dict:
    defaults: dict = {
        "unit": unit, "min": 0, "color": {"mode": "fixed", "fixedColor": SERIES},
        "custom": {"lineWidth": 2, "fillOpacity": 0, "showPoints": "never", "spanNulls": False,
                   "axisSoftMin": 0},
    }
    if threshold is not None:
        defaults["thresholds"] = {"mode": "absolute", "steps": [
            {"color": "transparent", "value": None}, {"color": CRITICAL, "value": threshold}]}
        defaults["custom"]["thresholdsStyle"] = {"mode": "dashed"}
    return {
        "type": "timeseries",
        "title": title,
        "description": description,
        "datasource": PROM,
        "targets": [{"refId": "A", "expr": expr, "legendFormat": title}],
        # One series: no legend; the hover shows the exact value.
        "options": {"legend": {"showLegend": False}, "tooltip": {"mode": "single"}},
        "fieldConfig": {"defaults": defaults, "overrides": []},
    }


def table(title: str, expr: str, label: str, unit: str, description: str) -> dict:
    return {
        "type": "table",
        "title": title,
        "description": description,
        "datasource": PROM,
        "targets": [{"refId": "A", "expr": expr, "instant": True, "format": "table"}],
        "transformations": [{"id": "organize", "options": {
            "excludeByName": {"Time": True},
            "renameByName": {label: label.capitalize(), "Value": "95th percentile"}}}],
        "options": {"showHeader": True, "sortBy": [{"displayName": "95th percentile", "desc": True}]},
        "fieldConfig": {"defaults": {"unit": unit, "decimals": 3, "noValue": "Nothing yet"},
                        "overrides": []},
    }


def logs(title: str, expr: str, description: str) -> dict:
    return {
        "type": "logs",
        "title": title,
        "description": description,
        "datasource": LOKI,
        "targets": [{"refId": "A", "expr": expr}],
        "options": {"showTime": True, "wrapLogMessage": True, "sortOrder": "Descending",
                    "enableLogDetails": True},
    }


workers_steps = [{"color": CRITICAL, "value": None}, {"color": GOOD, "value": 2}]
place(stat("p95 response", P95, "s", "95th percentile response time over the last 5 minutes. Target: under 300 ms.",
           [{"color": "text", "value": None}, {"color": CRITICAL, "value": 0.3}]), 0, 0, 4, 4)
place(stat("Requests / s", RPS, "reqps", "Pages and API calls, without health checks."), 4, 0, 4, 4)
place(stat("Errors / min", ERRORS, "none", "Server errors: answers with a 5xx status, per minute.",
           [{"color": "text", "value": None}, {"color": CRITICAL, "value": 0.01}]), 8, 0, 4, 4)
place(stat("Workers running", "max(rq_workers) or vector(0)", "none",
           "Two are expected: emails and trainings. With fewer, some queued jobs wait.", workers_steps), 12, 0, 4, 4)
place(stat("Jobs waiting", 'max(rq_jobs{state="queued"})', "none", "Jobs not started yet."), 16, 0, 4, 4)
place(stat("Failed jobs", 'max(rq_jobs{state="failed"})', "none",
           "Kept for one day after their last attempt.",
           [{"color": "text", "value": None}, {"color": CRITICAL, "value": 1}]), 20, 0, 4, 4)

place(series("95th percentile response time (s)", P95, "s",
             "The dashed line is the 300 ms target.", threshold=0.3), 0, 4, 12, 8)
place(series("Requests per second", RPS, "reqps", "Pages and API calls, without health checks."),
      12, 4, 12, 8)

place(table("Slowest routes, last 15 minutes",
            f"histogram_quantile(0.95, sum by (le, route) (rate(http_request_duration_seconds_bucket{{{APP}, route!~\"unmatched|/health/.*\"}}[15m]))) > 0",
            "route", "s", "95th percentile response time by route, for routes used in the period."), 0, 12, 12, 8)
place(table("Slowest jobs, last hour",
            "histogram_quantile(0.95, sum by (le, function) (rate(rq_job_duration_seconds_bucket[1h]))) > 0",
            "function", "s", "95th percentile run time by job."), 12, 12, 12, 8)

place(logs("Warnings and errors", LOGS + ' |~ "WARNING|ERROR|CRITICAL|FATAL|PANIC"',
           "All application containers."), 0, 20, 24, 9)
place(logs("Request trail",
           LOGS + ' | request_id="$request_id" | request_id!=""',
           "Paste a request id (X-Request-Id header, or request_id in any log line) above."), 0, 29, 24, 9)

dashboard = {
    "uid": "learning-platform",
    "title": "Learning platform",
    "tags": ["learning-platform"],
    "timezone": "browser",
    "editable": False,
    "refresh": "30s",
    "time": {"from": "now-1h", "to": "now"},
    "schemaVersion": 41,
    "templating": {"list": [{
        "type": "textbox", "name": "request_id", "label": "Request id", "query": "",
        "current": {"text": "", "value": ""}, "hide": 0}]},
    "panels": panels,
}

out = Path(__file__).parent / "dashboards" / "platform.json"
out.write_text(json.dumps(dashboard, indent=2) + "\n")
print(f"wrote {out}")
