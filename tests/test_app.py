import pytest
from prometheus_client import REGISTRY

import main


def _sample(name, labels):
    return REGISTRY.get_sample_value(name, labels)


@pytest.fixture
def client():
    main.is_healthy = True
    main.failure_time = None
    main.last_deploy_time = None
    main.endpoint_status.labels(endpoint="/").set(1)
    main.app.config["TESTING"] = True
    with main.app.test_client() as c:
        yield c


def test_index_and_health(client):
    assert client.get("/").status_code == 200
    assert client.get("/healthz").status_code == 200
    assert _sample("endpoint_status", {"endpoint": "/"}) == 1


def test_metrics_endpoint(client):
    resp = client.get("/metrics")
    assert resp.status_code == 200
    assert resp.content_type.startswith("text/plain")
    assert b"deployment_frequency_total" in resp.data


def test_deploy_records_frequency_and_lead_time(client):
    before = _sample("deployment_frequency_total", {})
    client.get("/deploy")
    client.get("/deploy")
    assert _sample("deployment_frequency_total", {}) == before + 2
    assert _sample("lead_time_for_changes_count", {}) >= 1


def test_failure_then_recover(client):
    assert client.get("/failure").status_code == 500
    assert _sample("endpoint_status", {"endpoint": "/"}) == 0
    assert client.get("/").status_code == 503

    assert client.get("/recover").status_code == 200
    assert _sample("endpoint_status", {"endpoint": "/"}) == 1
    assert _sample("mean_time_to_recovery", {}) >= 0
    assert client.get("/").status_code == 200


def test_recover_when_healthy_is_a_noop(client):
    resp = client.get("/recover")
    assert resp.status_code == 200
    assert b"Nothing to recover" in resp.data
