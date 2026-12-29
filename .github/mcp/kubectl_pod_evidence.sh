#!/usr/bin/env bash
set -euo pipefail

NAMESPACE="github-actions"
REPORT_FILE="${1:-/tmp/pod-evidence.txt}"

kubectl get pods -n "$NAMESPACE" -o wide > "$REPORT_FILE"

printf '\n## Live Kubernetes Resource Utilization (Metrics)\n' >> "$REPORT_FILE"
kubectl top pods -n "$NAMESPACE" >> "$REPORT_FILE" 2>&1 || echo "Metrics API not available" >> "$REPORT_FILE"

printf '\n## Recent Cluster Events\n' >> "$REPORT_FILE"
kubectl get events -n "$NAMESPACE" --sort-by='.metadata.creationTimestamp' | tail -n 25 >> "$REPORT_FILE" || true

printf '\n## Pod descriptions and recent logs\n' >> "$REPORT_FILE"

while IFS= read -r pod; do
  [[ -n "$pod" ]] || continue
  printf '\n### Pod: %s\n' "$pod" >> "$REPORT_FILE"
  kubectl describe pod "$pod" -n "$NAMESPACE" | tail -n 35 >> "$REPORT_FILE" || true
  printf '\n--- recent logs ---\n' >> "$REPORT_FILE"
  if [[ "$pod" == ollama* ]]; then
    echo "[Ollama engine logs omitted from evidence to keep prompt clean]" >> "$REPORT_FILE"
  else
    kubectl logs "$pod" -n "$NAMESPACE" --tail=50 --all-containers=true >> "$REPORT_FILE" 2>&1 || true
  fi
done < <(kubectl get pods -n "$NAMESPACE" -o jsonpath='{range .items[*]}{.metadata.name}{"\n"}{end}')
