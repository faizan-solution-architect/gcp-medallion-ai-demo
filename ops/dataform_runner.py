"""Talks to the Dataform service in GCP.

* ensure_repository(): creates the Dataform repository + workspace if missing.
* sync_workspace():    uploads the local ./dataform folder into the workspace,
                       so what you see in the Dataform UI is exactly this repo.
* run(tags):           compiles the workspace and runs the actions with those tags,
                       then waits and prints which actions passed or failed.

No GitHub connection is needed. (You can still connect GitHub in the console
later; this code keeps working because it compiles from the workspace.)
"""
from __future__ import annotations

import time
from pathlib import Path

from google.api_core.exceptions import AlreadyExists, NotFound
from google.cloud import dataform_v1 as df

from common.config import ROOT, settings

LOCAL_DIR = ROOT / "dataform"
SKIP = {".df-credentials.json", "node_modules", ".git"}


def _client() -> df.DataformClient:
    return df.DataformClient()


def ensure_repository() -> None:
    s = settings()
    client = _client()
    parent = f"projects/{s.project_id}/locations/{s.region}"
    try:
        client.get_repository(name=s.dataform_repo_path)
    except NotFound:
        client.create_repository(
            parent=parent,
            repository_id=s.dataform_repo,
            repository=df.Repository(
                display_name="Fernhill medallion pipeline",
                service_account=s.dataform_sa,
            ),
        )
        print(f"Created Dataform repository {s.dataform_repo}")
    try:
        client.create_workspace(
            parent=s.dataform_repo_path,
            workspace=df.Workspace(),
            workspace_id=s.dataform_workspace,
        )
        print(f"Created workspace {s.dataform_workspace}")
    except AlreadyExists:
        pass


def _workspace() -> str:
    s = settings()
    return f"{s.dataform_repo_path}/workspaces/{s.dataform_workspace}"


def _remote_files(client: df.DataformClient, ws: str, path: str = "") -> set[str]:
    files: set[str] = set()
    for entry in client.query_directory_contents(request={"workspace": ws, "path": path}):
        if entry.file:
            files.add(entry.file)
        elif entry.directory:
            files |= _remote_files(client, ws, entry.directory)
    return files


def sync_workspace() -> None:
    """Make the Dataform workspace an exact copy of ./dataform."""
    client = _client()
    ws = _workspace()
    local: dict[str, bytes] = {}
    for p in LOCAL_DIR.rglob("*"):
        rel = p.relative_to(LOCAL_DIR)
        if p.is_file() and not any(part in SKIP for part in rel.parts):
            local[rel.as_posix()] = p.read_bytes()
    for path, content in sorted(local.items()):
        client.write_file(request={"workspace": ws, "path": path, "contents": content})
    stale = _remote_files(client, ws) - set(local)
    for path in sorted(stale):
        if path.startswith(("definitions/", "includes/")):
            client.remove_file(request={"workspace": ws, "path": path})
    print(f"Synced {len(local)} files to Dataform workspace '{settings().dataform_workspace}'"
          + (f", removed {len(stale)} stale" if stale else ""))


def compile_workspace() -> str:
    s = settings()
    client = _client()
    result = client.create_compilation_result(
        parent=s.dataform_repo_path,
        compilation_result=df.CompilationResult(
            workspace=_workspace(),
            code_compilation_config=df.CodeCompilationConfig(
                default_database=s.project_id,
                default_location=s.bq_location,
                vars=s.dataform_vars(),
            ),
        ),
    )
    if result.compilation_errors:
        for err in result.compilation_errors:
            print(f"  COMPILE ERROR {err.path}: {err.message}")
        raise SystemExit("Dataform compilation failed. Fix the files above and run again.")
    return result.name


def run(tags: list[str], full_refresh: bool = False, sync: bool = True) -> None:
    s = settings()
    client = _client()
    if sync:
        sync_workspace()
    compilation = compile_workspace()
    invocation = client.create_workflow_invocation(
        parent=s.dataform_repo_path,
        workflow_invocation=df.WorkflowInvocation(
            compilation_result=compilation,
            invocation_config=df.InvocationConfig(
                included_tags=tags,
                fully_refresh_incremental_tables_enabled=full_refresh,
                service_account=s.dataform_sa,
            ),
        ),
    )
    print(f"Dataform run started for tags {tags} ...")
    State = df.WorkflowInvocation.State
    while True:
        inv = client.get_workflow_invocation(name=invocation.name)
        if inv.state not in (State.RUNNING, State.CANCELING, State.STATE_UNSPECIFIED):
            break
        time.sleep(5)

    failed = 0
    for action in client.query_workflow_invocation_actions(request={"name": invocation.name}):
        name = f"{action.target.schema}.{action.target.name}"
        st = df.WorkflowInvocationAction.State(action.state).name
        mark = {"SUCCEEDED": "ok  ", "FAILED": "FAIL", "SKIPPED": "skip"}.get(st, st[:4])
        print(f"  {mark} {name}")
        if st == "FAILED":
            failed += 1
            print(f"       {action.failure_reason[:500]}")
    url = (f"https://console.cloud.google.com/bigquery/dataform/locations/{s.region}"
           f"/repositories/{s.dataform_repo}/details/workflows?project={s.project_id}")
    print(f"Run {State(inv.state).name}. Details: {url}")
    if inv.state != State.SUCCEEDED:
        raise SystemExit(f"{failed} action(s) failed.")
