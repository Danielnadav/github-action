#!/usr/bin/env python3
import json
import os
import sys
import urllib.request
import urllib.error

ENDPOINT = os.environ.get("MCP_ENDPOINT", "http://127.0.0.1:8082/")
TOKEN = os.environ["MCP_GITHUB_TOKEN"]
OWNER = os.environ.get("MCP_OWNER", "Danielnadav")
REPO = os.environ.get("MCP_REPO", "github-action")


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

    if not body:
        return None

    for line in reversed(body.splitlines()):
        if line.startswith("data:"):
            data = line[5:].strip()
            if data:
                parsed = json.loads(data)
                if "error" in parsed:
                    raise RuntimeError(parsed["error"])
                return parsed

    parsed = json.loads(body)
    if "error" in parsed:
        raise RuntimeError(parsed["error"])
    return parsed


def main():
    rpc(
        "initialize",
        {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "github-actions-mcp-client", "version": "1.0.0"},
        },
        1,
    )
    rpc("notifications/initialized", {})

    result = rpc(
        "tools/call",
        {
            "name": "create_pull_request",
            "arguments": {
                "owner": OWNER,
                "repo": REPO,
                "head": os.environ["PR_HEAD"],
                "base": os.environ["PR_BASE"],
                "title": os.environ["PR_TITLE"],
                "body": os.environ["PR_BODY"],
                "draft": False,
            },
        },
        2,
    )

    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    try:
        main()
    except KeyError as error:
        print(f"Missing required environment variable: {error.args[0]}", file=sys.stderr)
        raise SystemExit(1)
    except Exception as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1)
