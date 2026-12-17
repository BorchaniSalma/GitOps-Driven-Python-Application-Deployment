output "namespace" {
  description = "Namespace created for the application"
  value       = kubernetes_namespace.gitops.metadata[0].name
}
