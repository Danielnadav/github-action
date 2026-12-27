#!/usr/bin/env python3
import json
import os
import sys
import urllib.request
import urllib.error

ENDPOINT = os.environ.get("MCP_ENDPOINT", "http://github-mcp-server.github-actions:8082/")
TOKEN = os.environ["MCP_GITHUB_TOKEN"]
OWNER = os.environ.get("MCP_OWNER", "Danielnadav")
REPO = os.environ.get("MCP_REPO", "github-action")
RUN_ID = os.environ["GITHUB_RUN_ID"]
SHA = os.environ["GITHUB_SHA"]
DEPLOYMENT_STATUS = os.environ.get("DEPLOYMENT_STATUS", "unknown")
POD_EVIDENCE_FILE = os.environ.get("POD_EVIDENCE_FILE", "/evidence/pod-evidence.txt")


def rpc(method, params=None, request_id=None):
    message = {"jsonrpc": "2.0", "method": method}
    if params is not None:
        message["params"] = params
    if request_id is not None:
        message["id"] = request_id

    request = urllib.request.Request(
        ENDPOINT,
        data=json.dumps(message).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        },
    )

    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            body = response.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"MCP request failed: HTTP {error.code}: {detail}") from error

    for line in reversed(body.splitlines()):
        if line.startswith("data:"):
            data = line[5:].strip()
            if data:
                parsed = json.loads(data)
                if "error" in parsed:
                    raise RuntimeError(parsed["error"])
                return parsed

    if body:
        parsed = json.loads(body)
        if "error" in parsed:
            raise RuntimeError(parsed["error"])
        return parsed
    return None


def get_text(result):
    payload = result.get("result", {}) if result else {}
    if payload.get("isError"):
        content = payload.get("content", [])
        raise RuntimeError("; ".join(item.get("text", "") for item in content if item.get("text")) or "MCP tool returned an error")
    content = payload.get("content", [])
    return "\n".join(item.get("text", "") for item in content if item.get("text"))


def main():
    rpc("initialize", {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "github-actions-ai-review", "version": "1.0.0"}}, 1)
    rpc("notifications/initialized", {})

    pod_evidence = "No pod evidence was collected."
    try:
        pod_evidence = open(POD_EVIDENCE_FILE, "r", encoding="utf-8").read().strip()
    except OSError:
        pass

    run_result = rpc("tools/call", {"name": "actions_get", "arguments": {"method": "get_workflow_run", "owner": OWNER, "repo": REPO, "resource_id": RUN_ID}}, 2)
    run_text = get_text(run_result)

    failed_logs = ""
    if "failure" in run_text.lower() or "cancelled" in run_text.lower():
        logs_result = rpc("tools/call", {"name": "get_job_logs", "arguments": {"owner": OWNER, "repo": REPO, "run_id": int(RUN_ID), "failed_only": True, "return_content": True, "tail_lines": 200}}, 3)
        failed_logs = get_text(logs_result)

    unsafe = "Not Ready" in DEPLOYMENT_STATUS or "failure" in run_text.lower() or "cancelled" in run_text.lower()
    if "ImagePullBackOff" in pod_evidence or "CrashLoopBackOff" in pod_evidence or "Error" in pod_evidence:
        unsafe = True
    for deployment in DEPLOYMENT_STATUS.split(";"):
        if "=" not in deployment:
            continue
        _, replicas = deployment.rsplit("=", 1)
        if "/" not in replicas:
            continue
        ready, desired = replicas.split("/", 1)
        if desired and ready != desired:
            unsafe = True
    safe = not unsafe

    remediation = ""
    if "ghcr.io/example/does-not-exist:invalid" in pod_evidence or "ImagePullBackOff" in pod_evidence or "ErrImagePull" in pod_evidence:
        remediation = "\n".join([
            "## Recommended CD fix",
            "The deployment failed due to an image pull error. Update the image in your manifest or chart to a valid image:",
            "",
            "```yaml",
            "image: busybox:1.36",
            "command: [\"sh\", \"-c\", \"while true; do sleep 3600; done\"]",
            "```",
            "",
            "Keep `simulate_failure=false` by default unless testing the intentional failure path.",
            "",
        ])
    elif "CrashLoopBackOff" in pod_evidence or "Error" in pod_evidence:
        remediation = "\n".join([
            "## Recommended CD fix",
            "The container is crashing on startup. Check application logs or adjust command/args.",
            "",
            "```yaml",
            "command: [\"sh\", \"-c\", \"while true; do sleep 3600; done\"]",
            "```",
            "",
        ])
    elif not safe:
        remediation = "\n".join([
            "## Recommended Remediation",
            "1. Inspect the failed workflow run logs using `get_job_logs`.",
            "2. Check pod events and describe output using kubectl evidence.",
            "3. Submit a patch via pull request fixing the misconfiguration.",
            "",
        ])

    report = "\n".join([
        "# Deployment assessment",
        "",
        f"- Run: {RUN_ID}",
        f"- Commit: {SHA}",
        f"- Assessment: {'SAFE' if safe else 'NOT SAFE'}",
        f"- Deployment state: {DEPLOYMENT_STATUS}",
        "",
        "## MCP workflow result",
        run_text,
        "",
        "## Failed job logs",
        failed_logs or "No failed logs reported.",
        "",
        "## Pod evidence",
        pod_evidence,
        "",
        remediation,
        "",
        "## Result",
        "The deployed resources are ready and the workflow result is successful." if safe else "The deployment or workflow result is not safe to approve without fixes.",
    ])

    print(report)

    if unsafe:
        head = f"ai-remediate/{RUN_ID}"
        base = "devops"
        try:
            rpc("tools/call", {"name": "create_branch", "arguments": {"owner": OWNER, "repo": REPO, "branch": head, "from_branch": "devops"}}, 4)
        except Exception:
            pass

        # Always update .github/mcp/failing-deployment.yaml with the actual fix (changing non-existent-image:invalid -> busybox:1.36)
        fix_yaml = f"""apiVersion: apps/v1
kind: Deployment
metadata:
  name: intentional-failure
  namespace: github-actions
spec:
  replicas: 1
  selector:
    matchLabels:
      app: intentional-failure
  template:
    metadata:
      labels:
        app: intentional-failure
    spec:
      containers:
        - name: intentional-failure
          image: busybox:1.36
          command: ["sh", "-c", "while true; do sleep 3600; done"]
          imagePullPolicy: IfNotPresent
          # Remediated by Autonomous MCP Agent for Run ID: {RUN_ID}
"""
        try:
            rpc("tools/call", {"name": "create_or_update_file", "arguments": {"owner": OWNER, "repo": REPO, "branch": head, "path": ".github/mcp/failing-deployment.yaml", "message": f"Fix image pull error in failing-deployment.yaml for run {RUN_ID}", "content": fix_yaml}}, 5)
        except Exception as e:
            print(f"Failed to update failing-deployment.yaml: {e}", file=sys.stderr)

        # Also write the assessment report to .github/reports/deployment-{RUN_ID}.md so there are commits on the remediation branch!
        try:
            rpc("tools/call", {"name": "create_or_update_file", "arguments": {"owner": OWNER, "repo": REPO, "branch": head, "path": f".github/reports/deployment-{RUN_ID}.md", "message": f"Add autonomous AI remediation report for run {RUN_ID}", "content": report}}, 6)
        except Exception as e:
            print(f"Failed to create report file: {e}", file=sys.stderr)

        try:
            rpc("tools/call", {"name": "create_or_update_file", "arguments": {"owner": OWNER, "repo": REPO, "branch": head, "path": ".github/mcp/failing-deployment.yaml", "message": f"Fix image pull error in failing-deployment.yaml for run {RUN_ID}", "content": fix_yaml}}, 5)
        except Exception as e:
            print(f"Failed to update failing-deployment.yaml: {e}", file=sys.stderr)
        
        pr_result = rpc("tools/call", {"name": "create_pull_request", "arguments": {"owner": OWNER, "repo": REPO, "head": head, "base": base, "title": f"Autonomous MCP Fix: Resolve deployment failure in run {RUN_ID}", "body": f"Automated MCP remediation agent detected a failure and applied a code fix + report.\n\n{report}", "draft": False}}, 7)
        get_text(pr_result)


if __name__ == "__main__":
    try:
        main()
    except KeyError as error:
        print(f"Missing required environment variable: {error.args[0]}", file=sys.stderr)
        raise SystemExit(1)
    except Exception as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1)
