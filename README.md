# GitOps-Driven Python Application Deployment

**A Flask service delivered to Kubernetes through a GitOps workflow, with built-in DORA metrics.** Git is the single source of truth: CI builds and publishes a SHA-tagged image and updates the manifest, Argo CD syncs the cluster, Terraform provisions the namespace, and Prometheus, Alertmanager and Grafana watch the result.

[![CI/CD Pipeline](https://github.com/BorchaniSalma/GitOps-Driven-Python-Application-Deployment/actions/workflows/main.yml/badge.svg)](https://github.com/BorchaniSalma/GitOps-Driven-Python-Application-Deployment/actions/workflows/main.yml)
[![Secret scan](https://github.com/BorchaniSalma/GitOps-Driven-Python-Application-Deployment/actions/workflows/gitleaks.yml/badge.svg)](https://github.com/BorchaniSalma/GitOps-Driven-Python-Application-Deployment/actions/workflows/gitleaks.yml)
[![codecov](https://codecov.io/gh/BorchaniSalma/GitOps-Driven-Python-Application-Deployment/branch/main/graph/badge.svg)](https://codecov.io/gh/BorchaniSalma/GitOps-Driven-Python-Application-Deployment)
[![uv](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json)](https://github.com/astral-sh/uv)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)

## Contents

1. [Architecture](#architecture)
2. [Features](#features)
3. [Tech stack](#tech-stack)
4. [DORA metrics and dashboard](#dora-metrics-and-dashboard)
5. [How to run](#how-to-run)
6. [Project structure](#project-structure)
7. [Reference](#reference)
8. [What I'd do next](#what-id-do-next)

## Architecture

```mermaid
flowchart LR
    dev([Developer]) -->|git push main| ci

    subgraph GitHub
        ci["GitHub Actions<br/>1. ruff + pytest (coverage)<br/>2. build image, tag = commit SHA<br/>3. bump tag in k8s/deployment.yaml"]
        repo[("Git repository<br/>k8s/ manifests")]
    end

    ci -->|docker push| hub[("Docker Hub<br/>salmaborchani/flask-app:sha")]
    ci -->|commit manifest| repo

    subgraph Cluster["Kubernetes"]
        argo["Argo CD<br/>auto-sync, prune, self-heal"]
        app["flask-app<br/>Deployment (2 replicas) + Service"]
        prom["Prometheus"]
        am["Alertmanager"]
        graf["Grafana<br/>DORA dashboard"]
    end

    tf["Terraform"] -->|creates namespace| Cluster
    argo -->|watches| repo
    argo -->|applies| app
    hub -->|image pull| app
    prom -->|scrapes /metrics| app
    prom --> am
    prom --> graf
```

**Ownership is split on purpose.** Terraform owns the cluster setup (the namespace) and Argo CD owns the application workloads, so no object is managed by both tools. CI never touches the cluster: it only changes Git.

## Features

- **GitOps delivery.** Every push to `main` is tested, built into an immutable image tagged with the commit SHA, and recorded in Git as a manifest change. Argo CD applies it.
- **Self-healing and drift control.** Argo CD runs with automated sync, `prune` and `selfHeal`. Manual changes in the cluster are reverted to the Git state.
- **Rollback by `git revert`.** The deployed version is always a commit, so going back is a revert.
- **DORA metrics.** The app exports deployment frequency, lead time for changes, change failure rate and time to restore service, and a provisioned Grafana dashboard shows them.
- **Alerting.** Prometheus rules fire when the app reports itself unhealthy or can no longer be scraped. Alertmanager routes the alerts.
- **Hardened by default.**
  - No credentials in the repository.
  - Docker Hub login through `docker/login-action`, and pushes with the short-lived `GITHUB_TOKEN`.
  - A non-root container, readiness and liveness probes, and resource limits.

## Tech stack

| Area | Tools |
|---|---|
| Application | Python 3.12, Flask, gunicorn, `prometheus_client` |
| CI | GitHub Actions, uv, ruff, pytest + coverage (Codecov), Docker Buildx |
| Supply chain | gitleaks secret scanning, Dependabot (uv, Actions, Docker, Compose, Terraform), pre-commit hooks |
| Registry | Docker Hub |
| CD | Argo CD (GitOps) |
| Platform | Kubernetes, Terraform (`hashicorp/kubernetes` provider) |
| Observability | Prometheus, Alertmanager, Grafana |
| Local stack | Docker Compose |

## DORA metrics and dashboard

The four [DORA metrics](https://dora.dev/) measure software delivery performance. In this project, the Flask app simulates delivery events through dedicated endpoints and exports each metric to Prometheus:

| DORA metric | Triggered by | Prometheus series | Dashboard panel |
|---|---|---|---|
| Deployment frequency | `/deploy` | `deployment_frequency_total` | Deployments in the selected range |
| Lead time for changes | `/deploy` | `lead_time_for_changes` (summary) | Average time between deployments |
| Change failure rate | `/failure` and `/deploy` | `change_failure_rate_total`, `successful_changes_total` | Failed changes ÷ all changes |
| Time to restore service | `/failure` → `/recover` | `mean_time_to_recovery` | Duration of the last recovery |

`/failure` also makes `/` return **503** and sets `endpoint_status{endpoint="/"}` to 0, which fires the `ApplicationEndpointDown` alert after one minute. `/recover` restores it.

The **"DORA metrics: flask-app"** dashboard ([`grafana/dashboards/dora-metrics.json`](grafana/dashboards/dora-metrics.json)) is provisioned automatically in the local stack. It shows the four metrics, deployments and failures over time, and endpoint health.

<!-- TODO(Salma): add a Grafana screenshot, e.g. docs/grafana-dora-dashboard.png, after generating some traffic (see "Generate some data" below), and embed it here:
![DORA metrics dashboard in Grafana](docs/grafana-dora-dashboard.png) -->

## How to run

### Prerequisites

- Docker with Docker Compose
- [uv](https://docs.astral.sh/uv/) (installs Python 3.12 if needed), for the tests
- For the Kubernetes part: `kubectl` with access to a cluster (for example Minikube or kind), Terraform ≥ 1.7, Helm 3, and optionally the `argocd` CLI

### 1. Run the tests

```bash
uv sync                          # creates .venv from uv.lock
uv run pre-commit install        # ruff, uv-lock and gitleaks before each commit
uv run pytest -q --cov
```

You can also open the folder in VS Code and choose **Reopen in Container**: the dev container has Python, uv, Docker, kubectl/Helm/Minikube and Terraform. `requirements.txt` (used by the Dockerfile) is exported from `uv.lock` by a pre-commit hook.

### 2. Run the local stack (Docker Compose)

```bash
cp .env.example .env          # then set a strong GF_SECURITY_ADMIN_PASSWORD
docker compose up --build
```

Compose refuses to start if `GF_SECURITY_ADMIN_PASSWORD` is not set.

| Service | URL |
|---|---|
| Flask app | http://localhost:5000 |
| Prometheus | http://localhost:9090 (alerts at `/alerts`) |
| Alertmanager | http://localhost:9093 |
| Grafana | http://localhost:3000 (credentials from `.env`). Dashboards → GitOps → DORA metrics |

**Generate some data** for the dashboard and the alerts:

```bash
for i in 1 2 3 4 5; do curl -s localhost:5000/deploy; sleep 20; done
curl localhost:5000/failure   # "/" returns 503; ApplicationEndpointDown fires after 1 min
sleep 70
curl localhost:5000/recover   # back to healthy; time to restore is recorded
```

### 3. Deploy to Kubernetes with GitOps

1. **Configure GitHub** (once):

   | Setting | Purpose |
   |---|---|
   | Secret `DOCKER_USERNAME` | Docker Hub user |
   | Secret `DOCKER_PASSWORD` | Docker Hub access token (not the account password) |
   | Settings → Actions → Workflow permissions: **Read and write** | Lets `GITHUB_TOKEN` push the manifest update |

2. **Create the namespace** with Terraform:

   ```bash
   cd terraform
   terraform init
   terraform apply              # optionally: -var kube_context=minikube
   cd ..
   ```

3. **Install Argo CD** and register the application:

   ```bash
   kubectl create namespace argocd
   kubectl apply -n argocd -f https://raw.githubusercontent.com/argoproj/argo-cd/stable/manifests/install.yaml
   kubectl wait -n argocd --for=condition=available deployment/argocd-server --timeout=300s
   kubectl apply -f Application.yaml
   ```

4. **Watch the sync** and open the app:

   ```bash
   kubectl get applications -n argocd
   kubectl get pods -n gitops-namespace
   kubectl port-forward -n gitops-namespace svc/flask-app 5000:5000
   ```

   To open the Argo CD UI:

   ```bash
   kubectl port-forward -n argocd svc/argocd-server 8080:443
   kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath="{.data.password}" | base64 -d
   ```

5. **Add monitoring** with Helm:

   ```bash
   helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
   helm repo add grafana https://grafana.github.io/helm-charts
   helm repo update
   helm install prometheus prometheus-community/prometheus
   helm install grafana grafana/grafana
   ```

   The pods carry `prometheus.io/scrape`, `prometheus.io/port` and `prometheus.io/path` annotations, so the chart scrapes them without extra configuration.

   To load the alert rules, pass them through the chart's `serverFiles."alerting_rules.yml"` value. In the chart, the pods are scraped under `job="kubernetes-pods"`, so change the `job` selector in `FlaskAppUnreachable` to match. To use the dashboard, import `grafana/dashboards/dora-metrics.json` into Grafana.

### 4. Ship a change and roll it back

1. Change the app and push to `main`. CI tests it, pushes `salmaborchani/flask-app:<sha>` and commits the new tag to `k8s/deployment.yaml`. Argo CD then rolls it out:

   ```bash
   argocd app get flask-app
   ```

2. **Roll back the GitOps way:** revert the deployment commit, and Argo CD syncs the previous image.

   ```bash
   git revert <deployment-commit-sha>
   git push
   ```

3. **Or roll back with Argo CD.** Argo CD refuses a rollback while automated sync is on, so disable it first:

   ```bash
   argocd app set flask-app --sync-policy none
   argocd app history flask-app
   argocd app rollback flask-app <revision>
   ```

## Project structure

```
.
├── app/                     Flask application (main.py, templates, static files)
├── tests/                   pytest suite for the endpoints and metrics
├── k8s/                     Kubernetes manifests synced by Argo CD (deployment, service)
├── Application.yaml         Argo CD Application (tracks k8s/ on main)
├── terraform/               Terraform: the application namespace
├── .github/workflows/       CI/CD pipeline: test, build, push, update manifest
├── prometheus.yml           Prometheus scrape configuration
├── alert_rules.yml          Alert rules
├── alertmanager.yml         Alertmanager routing
├── grafana/
│   ├── provisioning/        Data source and dashboard providers
│   └── dashboards/          DORA metrics dashboard (JSON)
├── docker-compose.yml       Local stack: app, Prometheus, Alertmanager, Grafana
├── Dockerfile               Application image (Python 3.12 slim, gunicorn, non-root)
├── pyproject.toml, uv.lock  Dependencies (uv), pytest, coverage and ruff settings
├── .devcontainer/           One-click development environment
└── .env.example             Template for local credentials
```

## Reference

### Application endpoints

| Endpoint | Effect |
|---|---|
| `/` | Web UI. Returns 503 while a simulated failure is active. |
| `/deploy` | Simulates a successful deployment |
| `/failure` | Simulates a failed change: `/` turns unhealthy |
| `/recover` | Ends the failure and records the time to restore |
| `/healthz` | Liveness and readiness probe |
| `/metrics` | Prometheus scrape endpoint |

The app runs under gunicorn with a single worker process. The simulation state and the metrics live in process memory, and each Kubernetes pod reports its own values.

### Alert rules

| Alert | Condition | Meaning |
|---|---|---|
| `ApplicationEndpointDown` | `endpoint_status{endpoint="/"} == 0` for 1 min | The app is up but reports `/` as unhealthy |
| `FlaskAppUnreachable` | `up{job="flask-app"} == 0` for 1 min | Prometheus cannot scrape the app at all |

Alertmanager groups the alerts ([`alertmanager.yml`](alertmanager.yml)). Add a receiver (Slack, email or webhook) there to get notifications.

### Terraform

[`terraform/`](terraform/) uses the `hashicorp/kubernetes` provider (`~> 2.34`, locked in `.terraform.lock.hcl`) and your kubeconfig. It creates the `gitops-namespace` namespace that Argo CD deploys into.

Earlier versions also created the `flask-app` Deployment. A `removed` block in `main.tf` drops it from the Terraform state without deleting it from the cluster, which needs Terraform ≥ 1.7.

State files and the `.terraform/` provider cache are git-ignored. For team use, configure a remote backend with state locking.

### Security notes

- **Credentials:** none are stored in the repository. Local credentials live in `.env` (git-ignored), and CI credentials in GitHub Actions secrets.
- **CI permissions:** CI pushes with the built-in `GITHUB_TOKEN`, limited to `contents: write`. No personal access token is used.
- **Container:** it runs as a non-root user, with privilege escalation disabled in Kubernetes.
- **Images:** they are tagged with immutable commit SHAs, never `latest`.

## What I'd do next

- **Progressive delivery:** Argo Rollouts canary releases, with automatic rollback driven by Prometheus metrics.
- **Environments:** Kustomize overlays or a Helm chart for `dev` and `prod`.
- **Secrets management:** External Secrets or Sealed Secrets in the cluster, instead of plain `.env` values.
- **Supply-chain security:** an SBOM generated with Syft, images signed with cosign, and a Kyverno policy that only admits signed images.
- **DORA metrics from real events:** derive the metrics from Argo CD sync events and Git history instead of simulated endpoints.

## License

[MIT](LICENSE) © Salma Borchani
