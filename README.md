# GitOps-Driven Python Application Deployment

A Flask application delivered to Kubernetes with a full GitOps workflow. **GitHub Actions** tests the code, then builds and publishes the container image. **Git** is the single source of truth for the cluster state, and **Argo CD** reconciles the cluster against it. **Terraform** provisions the cluster-level resources, and **Prometheus, Alertmanager and Grafana** provide metrics, alerting and dashboards.

## Architecture

```
 Developer
    │ git push (main)
    ▼
┌──────────────────────────┐   docker push    ┌──────────────────────────────┐
│ GitHub Actions (CI)      │ ───────────────▶ │ Docker Hub                   │
│ 1. pytest                │                  │ salmaborchani/flask-app:<sha>│
│ 2. build image, tag SHA  │                  └──────────────┬───────────────┘
│ 3. bump image tag in     │                                 │ image pull
│    k8s/deployment.yaml   │                                 │
│    and commit it to Git  │                                 │
└────────────┬─────────────┘                                 │
             │ manifest change                               │
             ▼                                               │
┌──────────────────────────┐      sync       ┌───────────────▼──────────────┐
│ Git repository (main)    │ ◀────────────── │ Argo CD                      │
│ k8s/deployment.yaml      │     watches     │ automated sync, prune,       │
│ k8s/service.yaml         │                 │ self-heal                    │
└──────────────────────────┘                 └───────────────┬──────────────┘
                                                             │ apply
┌──────────────────────────┐                 ┌───────────────▼──────────────┐
│ Terraform                │ ──── creates ─▶ │ Kubernetes                   │
│ namespace                │                 │ namespace: gitops-namespace  │
└──────────────────────────┘                 │ Deployment (2 replicas)      │
                                             │ Service flask-app:5000       │
                                             └───────────────┬──────────────┘
                                                             │ /metrics
                                                             ▼
                                             ┌──────────────────────────────┐
                                             │ Prometheus ─▶ Alertmanager   │
                                             │      └──────▶ Grafana        │
                                             └──────────────────────────────┘
```

**Ownership is split on purpose.** Terraform owns the cluster setup (the namespace), and Argo CD owns the application workloads. No object is managed by both tools.

## Delivery flow: CI → Docker Hub → Argo CD → Kubernetes

1. **Push to `main`** triggers [`.github/workflows/main.yml`](.github/workflows/main.yml).
2. **Test.** The `test` job runs the pytest suite. A failing test stops the pipeline before anything is published.
3. **Build and publish.** The image is built and tagged with the commit SHA (`salmaborchani/flask-app:<sha>`), so every image is immutable and traceable to a commit. It is then pushed to Docker Hub.
4. **Update the desired state.** The workflow rewrites the `image:` line in [`k8s/deployment.yaml`](k8s/deployment.yaml) and commits it back as `github-actions[bot]`. CI never touches the cluster directly. The manifest commit is ignored by the workflow's trigger, so the pipeline does not loop.
5. **Reconcile.** The Argo CD `Application` ([`Application.yaml`](Application.yaml)) tracks the `k8s/` folder on `main` with `automated` sync, plus:
   - `prune: true`: resources removed from Git are removed from the cluster.
   - `selfHeal: true`: manual changes in the cluster (drift) are reverted to the Git state.
6. **Run.** Kubernetes rolls out the new pods (2 replicas). They only receive traffic once their readiness probe passes.
7. **Roll back.** Revert the deployment commit in Git and Argo CD syncs the previous image. See also `argocd app rollback` below.

### GitHub configuration

| Setting | Purpose |
|---|---|
| Secret `DOCKER_USERNAME` | Docker Hub user |
| Secret `DOCKER_PASSWORD` | Docker Hub access token (not the account password) |
| Settings → Actions → Workflow permissions: **Read and write** | Lets the built-in `GITHUB_TOKEN` push the manifest update |

## Repository layout

| Path | Description |
|---|---|
| `app/` | Flask application (`main.py`, templates, static files) |
| `tests/` | pytest suite for the endpoints and metrics |
| `Dockerfile` | Application image (Python 3.12 slim, gunicorn, non-root user) |
| `.github/workflows/main.yml` | CI: test, build, push, update manifest |
| `k8s/` | Kubernetes manifests synced by Argo CD |
| `Application.yaml` | Argo CD Application definition |
| `terraform/` | Terraform config (Kubernetes provider): the namespace |
| `prometheus.yml`, `alert_rules.yml`, `alertmanager.yml` | Prometheus scrape config, alert rules, Alertmanager routing |
| `grafana/provisioning/` | Grafana data source, provisioned automatically |
| `docker-compose.yml` | Local stack: app, Prometheus, Alertmanager and Grafana |
| `.env.example` | Template for local credentials |

## Application and metrics

The Flask app exposes a small web UI and endpoints that simulate delivery events. Each endpoint updates **DORA-style metrics** in Prometheus format:

| Endpoint | Effect | Metrics |
|---|---|---|
| `/` | Web UI. Returns **503** while a simulated failure is active. | `endpoint_status{endpoint="/"}` |
| `/deploy` | Simulates a successful deployment | `deployment_frequency`, `successful_changes`, `lead_time_for_changes` |
| `/failure` | Simulates a failed change: `/` turns unhealthy | `change_failure_rate`, `endpoint_status` → 0 |
| `/recover` | Ends the failure and records the time to recover | `mean_time_to_recovery`, `endpoint_status` → 1 |
| `/healthz` | Liveness and readiness probe | none |
| `/metrics` | Prometheus scrape endpoint | none |

The app runs under gunicorn with a single worker process. The simulation state and the metrics live in process memory, so several processes would each report different values. Each Kubernetes pod reports its own metrics.

## Infrastructure as Code: Terraform

[`terraform/`](terraform/) uses the `hashicorp/kubernetes` provider (`~> 2.34`, locked in `.terraform.lock.hcl`) and your kubeconfig. It creates the `gitops-namespace` namespace that Argo CD deploys into.

```bash
cd terraform
terraform init
terraform plan                                   # optionally: -var kube_context=minikube
terraform apply
```

Earlier versions also created the `flask-app` Deployment, which Argo CD manages as well. A `removed` block in `main.tf` drops it from the Terraform state without deleting it from the cluster. This needs Terraform ≥ 1.7.

Terraform state (`*.tfstate`) and the `.terraform/` provider cache are local artifacts and are git-ignored. For team use, configure a remote backend with state locking (for example S3 or GCS).

## Observability: Prometheus, Alertmanager and Grafana

- **Prometheus** scrapes `/metrics` every 10 s ([`prometheus.yml`](prometheus.yml)).
- **Alert rules** ([`alert_rules.yml`](alert_rules.yml)):
  - `ApplicationEndpointDown` (critical): `endpoint_status{endpoint="/"} == 0` for 1 minute. The app is up but unhealthy. Trigger it with `/failure`.
  - `FlaskAppUnreachable` (critical): `up{job="flask-app"} == 0` for 1 minute. Prometheus cannot reach the app at all.
- **Alertmanager** receives and groups the alerts ([`alertmanager.yml`](alertmanager.yml)). Add a receiver (Slack, email or webhook) to get notifications.
- **Grafana** comes with Prometheus already provisioned as its default data source.
- **In Kubernetes**, the pods carry `prometheus.io/scrape`, `prometheus.io/port` and `prometheus.io/path` annotations. The `prometheus-community/prometheus` Helm chart discovers and scrapes them without extra configuration.

## How to run

### Prerequisites

Docker with Docker Compose, Python 3.12 (for the tests), `kubectl` with access to a cluster (for example Minikube or kind), Terraform ≥ 1.7, Helm 3, and optionally the `argocd` CLI.

### 1. Tests

```bash
pip install -r requirements-dev.txt
pytest -q
```

### 2. Local stack (Docker Compose)

```bash
cp .env.example .env          # then set a strong GF_SECURITY_ADMIN_PASSWORD
docker compose up --build
```

| Service | URL |
|---|---|
| Flask app | http://localhost:5000 |
| Prometheus | http://localhost:9090 (alerts at `/alerts`) |
| Alertmanager | http://localhost:9093 |
| Grafana | http://localhost:3000 (credentials from `.env`) |

Compose refuses to start if `GF_SECURITY_ADMIN_PASSWORD` is not set.

To try the alerting:

```bash
curl localhost:5000/failure   # "/" now returns 503; ApplicationEndpointDown fires after 1 min
curl localhost:5000/recover   # back to healthy, mean_time_to_recovery is recorded
```

### 3. Kubernetes with GitOps

```bash
# Create the namespace with Terraform
cd terraform && terraform init && terraform apply && cd ..

# Install Argo CD
kubectl create namespace argocd
kubectl apply -n argocd -f https://raw.githubusercontent.com/argoproj/argo-cd/stable/manifests/install.yaml
kubectl wait -n argocd --for=condition=available deployment/argocd-server --timeout=300s

# Register the application: Argo CD now syncs k8s/ from this repo
kubectl apply -f Application.yaml

# Watch the sync
kubectl get applications -n argocd
kubectl get pods -n gitops-namespace
```

To reach the app and the Argo CD UI:

```bash
kubectl port-forward -n gitops-namespace svc/flask-app 5000:5000
kubectl port-forward -n argocd svc/argocd-server 8080:443
kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath="{.data.password}" | base64 -d
```

### 4. Monitoring in the cluster (Helm)

```bash
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm repo add grafana https://grafana.github.io/helm-charts
helm repo update
helm install prometheus prometheus-community/prometheus
helm install grafana grafana/grafana
```

The chart scrapes the app pods through their annotations. To load the alert rules, pass them through the chart's `serverFiles."alerting_rules.yml"` value. In the chart, the pods are scraped under `job="kubernetes-pods"`, so change the `job` selector in `FlaskAppUnreachable` accordingly.

### 5. Test a deployment and a rollback

```bash
# Change the app and push to main. CI updates k8s/deployment.yaml and Argo CD syncs it.
argocd app get flask-app

# GitOps rollback: revert the deployment commit, and Argo CD syncs the previous image
git revert <deployment-commit-sha> && git push

# Or roll back with Argo CD. Automated sync must be disabled first,
# otherwise Argo CD refuses the rollback.
argocd app set flask-app --sync-policy none
argocd app history flask-app
argocd app rollback flask-app <revision>
```

## Security notes

- No credentials are stored in the repository. Local credentials live in `.env` (git-ignored), and CI credentials live in GitHub Actions secrets. Docker Hub login uses `docker/login-action`, so the secret never appears in a shell command.
- CI pushes with the short-lived built-in `GITHUB_TOKEN` and the least privilege it needs (`contents: write`). No personal access token is used.
- The container runs as a non-root user, with privilege escalation disabled in Kubernetes.
- Images are tagged with immutable commit SHAs, never `latest`.
