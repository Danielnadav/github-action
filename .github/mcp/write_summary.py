#!/usr/bin/env python3
import html
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

repository = os.environ["GITHUB_REPOSITORY"]
run_id = os.environ["GITHUB_RUN_ID"]
sha = os.environ["GITHUB_SHA"]
ref = os.environ["GITHUB_REF_NAME"]


def get_ready_replicas():
    result = subprocess.run(
        ["kubectl", "get", "deployments", "-n", "github-actions", "-o", "jsonpath={range .items[*]}{.metadata.name}={.status.readyReplicas}/{.spec.replicas}{\"\\n\"}{end}"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return [("Deployment check unavailable", "", "Unknown")]

    rows = []
    for line in result.stdout.strip().splitlines():
        name, replicas = line.rsplit("=", 1)
        ready, desired = replicas.split("/", 1)
        status = "Healthy" if ready == desired and desired else "Not Ready"
        rows.append((name, replicas, status))
    return rows


def rollout_status(deployment):
    result = subprocess.run(
        ["kubectl", "rollout", "status", f"deployment/{deployment}", "-n", "github-actions", "--timeout=30s"],
        capture_output=True,
        text=True,
        check=False,
    )
    return "Running" if result.returncode == 0 else "Not Ready"


run_url = f"https://github.com/{repository}/actions/runs/{run_id}"
repo_url = f"https://github.com/{repository}"
pages_url = f"https://{repository.split('/')[0].lower()}.github.io/{repository.split('/')[1].lower()}/"
generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
rows = get_ready_replicas()
mcp_status = rollout_status("github-mcp-server")
runner_status = rollout_status("github-runner")

assessment_file = os.environ.get("AI_ASSESSMENT_REPORT_FILE")
assessment = "Assessment report was not available."
if assessment_file:
    try:
        assessment = Path(assessment_file).read_text(encoding="utf-8").strip()
    except OSError:
        pass

deployment_rows = "".join(
    f"<tr><td>{html.escape(name)}</td><td>{html.escape(replicas)}</td><td><span class='status {html.escape(status.lower().replace(' ', '-'))}'>{html.escape(status)}</span></td></tr>"
    for name, replicas, status in rows
)

page = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(repository)} Deployment Summary</title>
  <style>
    body {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; margin: 0; background: #f4f6f8; color: #17212b; }}
    main {{ max-width: 900px; margin: 40px auto; padding: 0 20px; }}
    h1 {{ margin-bottom: 6px; }}
    .meta {{ color: #5d6975; margin-bottom: 24px; }}
    .grid {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; margin: 20px 0; }}
    .card {{ background: white; border: 1px solid #dce2e8; border-radius: 8px; padding: 16px; }}
    table {{ width: 100%; border-collapse: collapse; background: white; }}
    th, td {{ text-align: left; padding: 12px; border-bottom: 1px solid #dce2e8; }}
    .status {{ padding: 4px 8px; border-radius: 999px; background: #dff3e5; color: #166534; }}
    .not-ready {{ background: #fee2e2; color: #991b1b; }}
    .unknown {{ background: #fef3c7; color: #854d0e; }}
    pre {{ white-space: pre-wrap; background: white; border: 1px solid #dce2e8; border-radius: 8px; padding: 16px; overflow-wrap: anywhere; }}
    a {{ color: #075985; }}
  </style>
</head>
<body>
  <main>
    <h1>{html.escape(repository)} Deployment Summary</h1>
    <div class="meta">Generated {html.escape(generated)} from ref <strong>{html.escape(ref)}</strong> at commit <code>{html.escape(sha[:12])}</code></div>
    <div class="grid">
      <div class="card"><strong>MCP Server</strong><br>{html.escape(mcp_status)}</div>
      <div class="card"><strong>GitHub Runner</strong><br>{html.escape(runner_status)}</div>
    </div>
    <table>
      <thead><tr><th>Deployment</th><th>Ready</th><th>Status</th></tr></thead>
      <tbody>{deployment_rows}</tbody>
    </table>
    <h2>AI/MCP Deployment Assessment</h2>
    <pre>{html.escape(assessment)}</pre>
    <p><a href="{html.escape(run_url)}">View GitHub Actions run</a></p>
    <p><a href="{html.escape(repo_url)}">View repository</a></p>
    <p><strong>GitHub Pages:</strong> <a href="{html.escape(pages_url)}">{html.escape(pages_url)}</a></p>
  </main>
</body>
</html>
"""

output = Path("public")
output.mkdir(exist_ok=True)
(output / "index.html").write_text(page, encoding="utf-8")
