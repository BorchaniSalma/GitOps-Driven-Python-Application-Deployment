import time

from flask import Flask, render_template
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Summary,
    generate_latest,
)

app = Flask(__name__)

# DORA metrics
deployment_frequency = Counter(
    "deployment_frequency", "Number of successful deployments"
)
lead_time_for_changes = Summary(
    "lead_time_for_changes", "Lead time for changes (in seconds)"
)
mean_time_to_recovery = Gauge(
    "mean_time_to_recovery", "Time taken by the last recovery (in seconds)"
)
change_failure_rate = Counter(
    "change_failure_rate", "Number of failed changes"
)
successful_changes = Counter(
    "successful_changes", "Number of successful changes"
)

# Health of specific endpoints: 1 = healthy, 0 = unhealthy.
# The ApplicationEndpointDown alert fires when endpoint_status{endpoint="/"} == 0.
endpoint_status = Gauge(
    "endpoint_status", "Health of specific endpoints", ["endpoint"]
)

# Simulation state
last_deploy_time = None  # Time of the previous deployment, for lead time
failure_time = None  # Time of the current failure, for MTTR
is_healthy = True  # Whether the "/" endpoint is currently healthy

endpoint_status.labels(endpoint="/").set(1)


@app.route("/")
def index():
    """Serve the frontend, or a 503 while a simulated failure is active."""
    if not is_healthy:
        endpoint_status.labels(endpoint="/").set(0)
        return "Service unavailable: a failed change is active. Call /recover.", 503
    endpoint_status.labels(endpoint="/").set(1)
    return render_template("index.html")


@app.route("/healthz")
def healthz():
    """Liveness/readiness probe: the process is up and serving requests."""
    return "ok", 200


@app.route("/deploy")
def deploy():
    """Simulate a successful deployment and record the lead time."""
    global last_deploy_time
    now = time.time()
    if last_deploy_time is not None:
        lead_time_for_changes.observe(now - last_deploy_time)
    last_deploy_time = now
    deployment_frequency.inc()
    successful_changes.inc()
    return "Deployment successful!", 200


@app.route("/failure")
def failure():
    """Simulate a failed change: "/" becomes unhealthy until /recover is called."""
    global failure_time, is_healthy
    change_failure_rate.inc()
    if is_healthy:
        failure_time = time.time()
    is_healthy = False
    endpoint_status.labels(endpoint="/").set(0)
    return "Change failed!", 500


@app.route("/recover")
def recover():
    """Simulate a recovery and record the time to recover."""
    global failure_time, is_healthy
    if is_healthy:
        return "Nothing to recover: the service is healthy.", 200
    mean_time_to_recovery.set(time.time() - failure_time)
    failure_time = None
    is_healthy = True
    endpoint_status.labels(endpoint="/").set(1)
    return "System recovered!", 200


@app.route("/metrics")
def metrics():
    """Expose metrics in Prometheus format."""
    return generate_latest(), 200, {"Content-Type": CONTENT_TYPE_LATEST}


if __name__ == "__main__":
    # Local development only. The container runs the app with gunicorn.
    app.run(host="0.0.0.0", port=5000)
