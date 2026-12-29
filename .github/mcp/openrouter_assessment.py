#!/usr/bin/env python3
import json
import os
import sys
import subprocess
import urllib.request
import urllib.error

OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "")
MODEL = os.environ.get("OPENROUTER_MODEL", "openrouter/free")
EVIDENCE_FILE = os.environ.get("POD_EVIDENCE_FILE", "/evidence/pod-evidence.txt")
DEPLOYMENT_STATUS = os.environ.get("DEPLOYMENT_STATUS", "unknown")


def execute_tool(name, arguments):
    try:
        if name == "kubectl_describe_pod":
            pod_name = arguments.get("pod_name")
            res = subprocess.run(
                ["kubectl", "describe", "pod", pod_name, "-n", "github-actions"],
                capture_output=True, text=True, timeout=30
            )
            return res.stdout or res.stderr
        elif name == "kubectl_get_logs":
            pod_name = arguments.get("pod_name")
            tail = int(arguments.get("tail_lines", 50))
            res = subprocess.run(
                ["kubectl", "logs", pod_name, "-n", "github-actions", f"--tail={tail}", "--all-containers=true"],
                capture_output=True, text=True, timeout=30
            )
            return res.stdout or res.stderr
        elif name == "read_repo_file":
            file_path = arguments.get("file_path")
            if ".." in file_path or file_path.startswith("/"):
                return "Error: Invalid file path."
            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    return f.read()
            except FileNotFoundError:
                return f"Error: File '{file_path}' not found in repository workspace."
            except Exception as fe:
                return f"Error reading file '{file_path}': {str(fe)}"
        else:
            return f"Error: Unknown tool {name}"
    except Exception as e:
        return f"Error executing tool {name}: {str(e)}"


def main():
    if not OPENROUTER_API_KEY:
        raise RuntimeError("OPENROUTER_API_KEY environment variable is not set")

    evidence = "Pod evidence was unavailable."
    try:
        evidence = open(EVIDENCE_FILE, "r", encoding="utf-8").read().strip()
    except OSError:
        pass

    tools = [
        {
            "type": "function",
            "function": {
                "name": "kubectl_describe_pod",
                "description": "Describe a specific Kubernetes pod in namespace github-actions to inspect details, events, and container states.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "pod_name": {
                            "type": "string",
                            "description": "The exact name of the pod to describe"
                        }
                    },
                    "required": ["pod_name"]
                }
            }
        },
        {
            "type": "function",
            "function": {
                "name": "kubectl_get_logs",
                "description": "Fetch container logs for a specific pod in namespace github-actions.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "pod_name": {
                            "type": "string",
                            "description": "The exact name of the pod"
                        },
                        "tail_lines": {
                            "type": "integer",
                            "description": "Number of tail lines to fetch (default 50)"
                        }
                    },
                    "required": ["pod_name"]
                }
            }
        },
        {
            "type": "function",
            "function": {
                "name": "read_repo_file",
                "description": "Read a file from the repository workspace (e.g. manifest YAML, workflow config, python scripts).",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "file_path": {
                            "type": "string",
                            "description": "Relative path to the file in the repository"
                        }
                    },
                    "required": ["file_path"]
                }
            }
        }
    ]

    messages = [
        {
            "role": "user",
            "content": f"""You are an expert Kubernetes and DevOps incident responder with access to dynamic diagnostic tools (kubectl describe, kubectl logs, reading repository files).

Note: The main CD workflow file is located at `.github/workflows/cd.yaml` (there is no main.yml).

Analyze the deployment status and initial pod evidence below. Pay extremely close attention to container states, reason fields (such as ImagePullBackOff, CrashLoopBackOff, OOMKilled), and Kubernetes events. Do NOT hallucinate node toleration or node selector issues unless there is explicit event evidence stating a scheduling failure (FailedScheduling).

Deployment status:
{DEPLOYMENT_STATUS}

Initial pod evidence:
{evidence[:12000]}

Provide your final assessment in exactly this Markdown format once you have gathered sufficient evidence:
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
"""
        }
    ]

    for _ in range(4):
        payload = json.dumps({
            "model": MODEL,
            "messages": messages,
            "tools": tools,
            "stream": False,
        }).encode("utf-8")

        request = urllib.request.Request(
            "https://openrouter.ai/api/v1/chat/completions",
            data=payload,
            headers={
                "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://github.com/Danielnadav/github-action",
                "X-Title": "GitHub Actions OpenRouter Assessment",
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                result = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"OpenRouter request failed: HTTP {error.code}: {detail}") from error

        choices = result.get("choices", [])
        if not choices:
            raise RuntimeError("OpenRouter returned no choices")

        choice = choices[0]
        message = choice.get("message", {})
        messages.append(message)

        tool_calls = message.get("tool_calls")
        if not tool_calls:
            break

        for tool_call in tool_calls:
            func = tool_call.get("function", {})
            func_name = func.get("name")
            func_args = func.get("arguments", {})
            tool_call_id = tool_call.get("id")
            if isinstance(func_args, str):
                try:
                    func_args = json.loads(func_args)
                except Exception:
                    func_args = {}

            print(f"[AI Agent Tool Call] {func_name}({func_args})", file=sys.stderr)
            tool_output = execute_tool(func_name, func_args)

            tool_msg = {
                "role": "tool",
                "content": str(tool_output)
            }
            if tool_call_id:
                tool_msg["tool_call_id"] = tool_call_id
            messages.append(tool_msg)

    answer = ""
    for msg in reversed(messages):
        if msg.get("role") == "assistant" and msg.get("content"):
            answer = msg.get("content").strip()
            break

    if not answer:
        answer = messages[-1].get("content", "").strip()

    if not answer:
        raise RuntimeError("OpenRouter returned an empty assessment")

    print(answer)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1)
