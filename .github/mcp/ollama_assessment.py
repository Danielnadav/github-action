#!/usr/bin/env python3
import json
import os
import sys
import urllib.request
import urllib.error

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://ollama.github-actions:11434")
MODEL = os.environ.get("OLLAMA_MODEL", "qwen2.5:1.5b")
EVIDENCE_FILE = os.environ.get("POD_EVIDENCE_FILE", "/evidence/pod-evidence.txt")
DEPLOYMENT_STATUS = os.environ.get("DEPLOYMENT_STATUS", "unknown")


def main():
    evidence = "Pod evidence was unavailable."
    try:
        evidence = open(EVIDENCE_FILE, "r", encoding="utf-8").read().strip()
    except OSError:
        pass

    prompt = f"""You are an expert Kubernetes and DevOps incident responder.


Analyze the deployment status and pod evidence below. Output ONLY a concise, structured incident report in English using EXACTLY this Markdown format. Do NOT include conversational filler, meta-commentary, or token generation stats.

### Severity
CRITICAL, WARNING, or INFO

### Verdict
SAFE, NOT SAFE, or UNKNOWN

### Root Cause Analysis
- Clear, jargon-free explanation of why the failure or misconfiguration occurred.

### Step-by-Step Remediation
- Provide explicit, numbered steps and exact YAML or configuration code snippets showing how to fix the issue.

### Pod Findings & Event Summary
- Concise bullet points of relevant pod states, exit codes, and event messages.

Deployment status:
{DEPLOYMENT_STATUS}

Pod evidence:
{evidence[:18000]}
"""

    payload = json.dumps({
        "model": MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "stream": False,
    }).encode("utf-8")

    request = urllib.request.Request(
        f"{OLLAMA_URL}/api/chat",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Ollama request failed: HTTP {error.code}: {detail}") from error

    answer = result.get("message", {}).get("content", "").strip()
    if not answer:
        raise RuntimeError("Ollama returned an empty assessment")

    print(answer)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1)
