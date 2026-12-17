terraform {
  required_version = ">= 1.7"

  required_providers {
    kubernetes = {
      source  = "hashicorp/kubernetes"
      version = "~> 2.34"
    }
  }
}

provider "kubernetes" {
  config_path    = var.kubeconfig_path
  config_context = var.kube_context
}

# Terraform owns the cluster-level setup. The application workloads
# (k8s/deployment.yaml, k8s/service.yaml) are owned by Argo CD, so the
# two tools never fight over the same object.
resource "kubernetes_namespace" "gitops" {
  metadata {
    name = var.namespace
    labels = {
      "app.kubernetes.io/managed-by" = "terraform"
    }
  }
}

# The flask-app Deployment used to be created here as well, which made
# Terraform and Argo CD both manage it. This block makes Terraform forget it
# (drop it from state) without deleting it from the cluster.
removed {
  from = kubernetes_deployment.flask_app

  lifecycle {
    destroy = false
  }
}
