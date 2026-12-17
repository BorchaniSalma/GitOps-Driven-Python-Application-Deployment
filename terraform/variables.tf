variable "namespace" {
  description = "Namespace the Argo CD application deploys into (must match k8s/*.yaml)"
  type        = string
  default     = "gitops-namespace"
}

variable "kubeconfig_path" {
  description = "Path to the kubeconfig file used by the Kubernetes provider"
  type        = string
  default     = "~/.kube/config"
}

variable "kube_context" {
  description = "kubeconfig context to use (null = current context)"
  type        = string
  default     = null
}
