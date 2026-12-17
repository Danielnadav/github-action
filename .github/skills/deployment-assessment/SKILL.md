---
name: deployment-assessment
description: "Use when: assessing a k3d or Kubernetes deployment, reviewing GitHub Actions run status, inspecting failed logs, determining whether deployed resources are safe and correct, or exporting an AI/MCP assessment to GitHub Pages."
---

# Deployment Assessment

Use this skill for post-deployment checks in this repository.

## Objective

Determine whether the deployment is safe and correct using evidence from Kubernetes and GitHub Actions.

## Workflow

1. Collect the ready replica count for deployments in `github-actions`:

```bash
kubectl get deployments -n github-actions
```

2. Wait for required workloads:

```bash
kubectl rollout status deployment/github-mcp-server -n github-actions --timeout=600s
kubectl rollout status deployment/github-runner -n github-actions --timeout=600s
```

3. Inspect pod status, descriptions, and recent logs:

```bash
kubectl get pods -n github-actions -o wide
kubectl describe pod <pod-name> -n github-actions
kubectl logs <pod-name> -n github-actions --tail=50 --all-containers=true
```

Record `ImagePullBackOff`, `CrashLoopBackOff`, `Error`, readiness failures, restart counts, and recent events. Include bounded pod evidence in reports rather than dumping unrestricted logs.

4. Inspect the workflow run through GitHub MCP when available:

- Get the workflow run status.
- Query failed jobs.
- Retrieve failed job logs with bounded line counts.

4. Classify the result:

- `SAFE`: every required deployment is ready and the workflow run succeeded.
- `NOT SAFE`: any required deployment is not ready, a workflow run failed or was cancelled, or failed logs contain a deployment-blocking error.
- `UNKNOWN`: required status or logs could not be collected.

Treat `UNKNOWN` conservatively and do not approve or merge changes.

## Reporting

Write the assessment report with:

- Workflow run ID and commit SHA
- Deployment replica status
- Workflow conclusion
- Failed log summary
- Explicit `SAFE`, `NOT SAFE`, or `UNKNOWN` verdict
- Recommended next action

Export the report to GitHub Pages using `.github/mcp/write_summary.py` and the `gh-pages` workflow step.

## Pull Request Policy

Do not open a PR solely because the workflow ran. Open an optional draft PR only when:

- The assessment is `NOT SAFE` or `UNKNOWN`.
- A valid head and base branch differ.
- The PR body links the run and includes the evidence summary.

Use `.github/mcp/assess_deployment.py` for MCP-based assessment and report generation.
