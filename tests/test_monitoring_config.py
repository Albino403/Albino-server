"""monitoring/ 설정이 서버 메트릭과 맞는지 (#79). Docker 없이 파일만 검사한다."""

import json
import re
from pathlib import Path

from app.services.metrics import Metrics

ROOT = Path(__file__).resolve().parent.parent
DASHBOARD = ROOT / "monitoring" / "grafana" / "dashboards" / "albino.json"


def exported_names() -> set[str]:
    names = set()
    for metric in Metrics().registry.collect():
        names.add(metric.name)
        if metric.type == "counter":
            names.add(metric.name + "_total")
        if metric.type == "histogram":
            names.update(metric.name + s for s in ("_bucket", "_count", "_sum"))
    return names


def dashboard_exprs() -> list[str]:
    data = json.loads(DASHBOARD.read_text(encoding="utf-8"))
    return [t["expr"] for p in data["panels"] for t in p.get("targets", [])]


def test_dashboard_uses_existing_metrics():
    names = exported_names()
    used = {m for e in dashboard_exprs() for m in re.findall(r"albino_[a-z_]+", e)}
    assert used, "대시보드에 albino_ 메트릭이 없다"
    assert used <= names, f"서버에 없는 메트릭: {sorted(used - names)}"


def test_dashboard_panels_use_provisioned_datasource():
    data = json.loads(DASHBOARD.read_text(encoding="utf-8"))
    assert data["uid"] == "albino-server"
    for panel in data["panels"]:
        if panel["type"] != "row":
            assert panel["datasource"]["uid"] == "prometheus", panel["title"]
    datasource = (ROOT / "monitoring/grafana/provisioning/datasources/prometheus.yml").read_text()
    assert "uid: prometheus" in datasource


def test_prometheus_scrapes_server_metrics_path():
    config = (ROOT / "monitoring/prometheus/prometheus.yml").read_text(encoding="utf-8")
    assert "metrics_path: /metrics" in config
    assert "host.docker.internal:8000" in config


def test_ports_bound_to_localhost_only():
    compose = (ROOT / "monitoring/docker-compose.yml").read_text(encoding="utf-8")
    ports = re.findall(r'- "([^"]+:\d+:\d+)"', compose)
    assert ports and all(p.startswith("127.0.0.1:") for p in ports)
