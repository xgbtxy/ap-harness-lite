#!/usr/bin/env python3
"""Zero-dependency validator and wave scheduler for disjoint multi-agent Task DAGs.

Usage:
    python validate_dag.py <dag.json> [--max-wip 3] [--json]

Checks enforced:
  1. Required fields, types, and valid stage / priority enums.
  2. Duplicate task IDs and missing depends_on references.
  3. Cycle detection via Kahn's topological sort (reports exact cycle nodes).
  4. Disjoint file/directory ownership across concurrently runnable tasks
     (catches exact duplicates and directory prefix overlaps like `src/auth/`
     vs `src/auth/jwt.rs`).
  5. Active WIP cap (`IN_PROGRESS <= max_wip`, default 3).

Exit codes:
  0 = Valid DAG (prints runnable wave schedule)
  1 = One or more validation violations (prints structured errors)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

VALID_STAGES = ("PENDING", "IN_PROGRESS", "DONE", "BLOCKED", "CANCELLED")
VALID_PRIORITIES = ("P0", "P1", "P2", "P3")
PRIORITY_ORDER = {p: idx for idx, p in enumerate(VALID_PRIORITIES)}
ACTIVE_STAGES = {"PENDING", "IN_PROGRESS"}
REQUIRED_TASK_FIELDS = (
    "id",
    "title",
    "stage",
    "priority",
    "depends_on",
    "ownership",
    "verify_cmd",
    "max_turns",
)


def normalize_ownership_path(raw: str) -> str:
    """Normalize a file/directory/glob ownership path to a canonical POSIX prefix."""
    p = raw.strip().replace("\\", "/")
    while "//" in p:
        p = p.replace("//", "/")
    while p.startswith("./"):
        p = p[2:]
    # Strip trailing glob wildcards so `src/auth/*` and `src/auth/**` map to `src/auth`.
    while p.endswith("/**") or p.endswith("/*"):
        p = p[: p.rfind("/*")]
    p = p.rstrip("/")
    if p in ("", ".", "*", "**"):
        return ""
    return p


def paths_overlap(raw_a: str, raw_b: str) -> bool:
    """Return True if two ownership paths refer to the same file or nested prefix."""
    a = normalize_ownership_path(raw_a)
    b = normalize_ownership_path(raw_b)
    if a == "" or b == "":
        return True
    if a == b:
        return True
    return a.startswith(b + "/") or b.startswith(a + "/")


def _add_error(
    errors: List[Dict[str, Any]],
    code: str,
    message: str,
    tasks: Optional[Sequence[str]] = None,
    details: Optional[Dict[str, Any]] = None,
) -> None:
    entry: Dict[str, Any] = {
        "code": code,
        "message": message,
        "tasks": list(tasks) if tasks else [],
    }
    if details:
        entry["details"] = details
    errors.append(entry)


def _extract_cycle_nodes(
    remaining_ids: Set[str],
    deps_map: Dict[str, List[str]],
) -> List[str]:
    """Identify the exact nodes that participate in at least one directed cycle."""
    # In the dependency graph, edge is dep -> task (task depends on dep).
    # A node in `remaining_ids` is part of a cycle iff it lies on a closed walk
    # within `remaining_ids`. Repeatedly prune nodes with out-degree 0 in the
    # induced subgraph (nodes that nothing inside `remaining_ids` depends on).
    sub_nodes = set(remaining_ids)
    changed = True
    while changed:
        changed = False
        has_outgoing: Set[str] = set()
        for tid in sub_nodes:
            for dep in deps_map.get(tid, []):
                if dep in sub_nodes:
                    has_outgoing.add(dep)
        to_remove = sub_nodes - has_outgoing
        if to_remove:
            sub_nodes -= to_remove
            changed = True
    return sorted(sub_nodes)


def _compute_ancestors(
    task_ids: Sequence[str],
    deps_map: Dict[str, List[str]],
) -> Dict[str, Set[str]]:
    """Compute transitive dependency ancestors for every task ID."""
    ancestors: Dict[str, Set[str]] = {}
    valid_set = set(task_ids)
    for tid in task_ids:
        seen: Set[str] = set()
        stack = [d for d in deps_map.get(tid, []) if d in valid_set]
        while stack:
            cur = stack.pop()
            if cur in seen:
                continue
            seen.add(cur)
            for nxt in deps_map.get(cur, []):
                if nxt in valid_set and nxt not in seen:
                    stack.append(nxt)
        ancestors[tid] = seen
    return ancestors


def validate_dag_data(data: Any, max_wip_override: Optional[int] = None) -> Dict[str, Any]:
    """Validate an in-memory DAG dictionary and return a structured result."""
    errors: List[Dict[str, Any]] = []

    if not isinstance(data, dict):
        _add_error(errors, "INVALID_ROOT", "Top-level DAG document must be a JSON object.")
        return {
            "ok": False,
            "dag_id": None,
            "max_wip": max_wip_override if max_wip_override is not None else 3,
            "active_wip": 0,
            "task_count": 0,
            "runnable_now": [],
            "waves": [],
            "errors": errors,
        }

    dag_id = data.get("dag_id")
    if not isinstance(dag_id, str) or not dag_id.strip():
        _add_error(errors, "MISSING_FIELD", "Top-level 'dag_id' must be a non-empty string.")
        dag_id = None

    description = data.get("description")
    if not isinstance(description, str) or not description.strip():
        _add_error(errors, "MISSING_FIELD", "Top-level 'description' must be a non-empty string.")

    raw_max_wip = data.get("max_wip", 3)
    if max_wip_override is not None:
        effective_max_wip = max_wip_override
    else:
        effective_max_wip = raw_max_wip

    if isinstance(effective_max_wip, bool) or not isinstance(effective_max_wip, int) or effective_max_wip < 1:
        _add_error(errors, "INVALID_MAX_WIP", "'max_wip' must be an integer >= 1.")
        effective_max_wip = 3

    tasks = data.get("tasks")
    if not isinstance(tasks, list) or len(tasks) == 0:
        _add_error(errors, "INVALID_TASKS", "'tasks' must be a non-empty JSON array.")
        return {
            "ok": False,
            "dag_id": dag_id,
            "max_wip": effective_max_wip,
            "active_wip": 0,
            "task_count": 0,
            "runnable_now": [],
            "waves": [],
            "errors": errors,
        }

    task_by_id: Dict[str, Dict[str, Any]] = {}
    ordered_ids: List[str] = []
    deps_map: Dict[str, List[str]] = {}
    in_progress_ids: List[str] = []

    # 1. Per-task schema & duplicate ID checks
    for idx, task in enumerate(tasks):
        if not isinstance(task, dict):
            _add_error(errors, "INVALID_TASK", f"Task at index {idx} must be a JSON object.")
            continue

        raw_id = task.get("id")
        tid = raw_id if isinstance(raw_id, str) and raw_id.strip() else f"<index:{idx}>"

        for field in REQUIRED_TASK_FIELDS:
            if field not in task:
                _add_error(
                    errors,
                    "MISSING_FIELD",
                    f"Task '{tid}' is missing required field '{field}'.",
                    tasks=[tid],
                )

        if not isinstance(raw_id, str) or not raw_id.strip():
            _add_error(
                errors,
                "INVALID_FIELD",
                f"Task at index {idx} must have a non-empty string 'id'.",
                tasks=[tid],
            )
            continue

        if raw_id in task_by_id:
            _add_error(
                errors,
                "DUPLICATE_TASK_ID",
                f"Duplicate task id '{raw_id}' found.",
                tasks=[raw_id],
            )
            continue

        title = task.get("title")
        if "title" in task and (not isinstance(title, str) or not title.strip()):
            _add_error(errors, "INVALID_FIELD", f"Task '{raw_id}' 'title' must be a non-empty string.", tasks=[raw_id])

        stage = task.get("stage")
        if "stage" in task and stage not in VALID_STAGES:
            _add_error(
                errors,
                "INVALID_STAGE",
                f"Task '{raw_id}' has invalid stage '{stage}'; expected one of {list(VALID_STAGES)}.",
                tasks=[raw_id],
            )

        priority = task.get("priority")
        if "priority" in task and priority not in VALID_PRIORITIES:
            _add_error(
                errors,
                "INVALID_PRIORITY",
                f"Task '{raw_id}' has invalid priority '{priority}'; expected one of {list(VALID_PRIORITIES)}.",
                tasks=[raw_id],
            )

        depends_on = task.get("depends_on")
        if "depends_on" in task:
            if not isinstance(depends_on, list) or not all(isinstance(d, str) and d.strip() for d in depends_on):
                _add_error(
                    errors,
                    "INVALID_FIELD",
                    f"Task '{raw_id}' 'depends_on' must be a list of non-empty task ID strings.",
                    tasks=[raw_id],
                )
                depends_on = []
        else:
            depends_on = []

        ownership = task.get("ownership")
        if "ownership" in task:
            if (
                not isinstance(ownership, list)
                or len(ownership) == 0
                or not all(isinstance(p, str) and p.strip() for p in ownership)
            ):
                _add_error(
                    errors,
                    "INVALID_OWNERSHIP",
                    f"Task '{raw_id}' 'ownership' must be a non-empty list of path strings.",
                    tasks=[raw_id],
                )

        verify_cmd = task.get("verify_cmd")
        if "verify_cmd" in task and (not isinstance(verify_cmd, str) or not verify_cmd.strip()):
            _add_error(
                errors,
                "INVALID_FIELD",
                f"Task '{raw_id}' 'verify_cmd' must be a non-empty command string.",
                tasks=[raw_id],
            )

        max_turns = task.get("max_turns")
        if "max_turns" in task and (isinstance(max_turns, bool) or not isinstance(max_turns, int) or max_turns < 1):
            _add_error(
                errors,
                "INVALID_FIELD",
                f"Task '{raw_id}' 'max_turns' must be an integer >= 1.",
                tasks=[raw_id],
            )

        task_by_id[raw_id] = task
        ordered_ids.append(raw_id)
        deps_map[raw_id] = list(depends_on)
        if stage == "IN_PROGRESS":
            in_progress_ids.append(raw_id)

    # 2. Missing depends_on references
    for tid in ordered_ids:
        for dep in deps_map[tid]:
            if dep not in task_by_id:
                _add_error(
                    errors,
                    "MISSING_DEPENDENCY",
                    f"Task '{tid}' depends on unknown task '{dep}'.",
                    tasks=[tid],
                    details={"missing_dependency": dep},
                )

    # 3. Kahn's topological sort + cycle detection
    in_degree: Dict[str, int] = {tid: 0 for tid in ordered_ids}
    dependents: Dict[str, List[str]] = {tid: [] for tid in ordered_ids}
    for tid in ordered_ids:
        seen_deps: Set[str] = set()
        for dep in deps_map[tid]:
            if dep in task_by_id and dep not in seen_deps:
                seen_deps.add(dep)
                dependents[dep].append(tid)
                in_degree[tid] += 1

    def sort_key(tid: str) -> Tuple[int, str]:
        pr = task_by_id[tid].get("priority", "P3")
        return (PRIORITY_ORDER.get(pr, 99), tid)

    waves: List[Dict[str, Any]] = []
    current_wave = sorted([tid for tid, deg in in_degree.items() if deg == 0], key=sort_key)
    visited: Set[str] = set()
    wave_idx = 0

    while current_wave:
        waves.append({"wave": wave_idx, "tasks": list(current_wave)})
        next_ready: List[str] = []
        for tid in current_wave:
            visited.add(tid)
            for child in dependents[tid]:
                in_degree[child] -= 1
                if in_degree[child] == 0:
                    next_ready.append(child)
        current_wave = sorted(next_ready, key=sort_key)
        wave_idx += 1

    if len(visited) < len(ordered_ids):
        remaining = set(ordered_ids) - visited
        cycle_nodes = _extract_cycle_nodes(remaining, deps_map)
        _add_error(
            errors,
            "CYCLE_DETECTED",
            f"Dependency cycle detected involving tasks: {', '.join(cycle_nodes)}.",
            tasks=cycle_nodes,
            details={"cycle_nodes": cycle_nodes, "blocked_by_cycle": sorted(remaining - set(cycle_nodes))},
        )

    # 4. Disjoint ownership check across concurrently runnable (PENDING/IN_PROGRESS) tasks
    ancestors = _compute_ancestors(ordered_ids, deps_map)
    active_ids = [
        tid
        for tid in ordered_ids
        if task_by_id[tid].get("stage") in ACTIVE_STAGES
        and isinstance(task_by_id[tid].get("ownership"), list)
    ]

    for i in range(len(active_ids)):
        for j in range(i + 1, len(active_ids)):
            t1 = active_ids[i]
            t2 = active_ids[j]
            s1 = task_by_id[t1].get("stage")
            s2 = task_by_id[t2].get("stage")
            ordered_pair = (t1 in ancestors[t2]) or (t2 in ancestors[t1])
            concurrent = (s1 == "IN_PROGRESS" and s2 == "IN_PROGRESS") or (not ordered_pair)
            if not concurrent:
                continue

            overlaps: List[List[str]] = []
            for p1 in task_by_id[t1]["ownership"]:
                if not isinstance(p1, str):
                    continue
                for p2 in task_by_id[t2]["ownership"]:
                    if not isinstance(p2, str):
                        continue
                    if paths_overlap(p1, p2):
                        overlaps.append([p1, p2])
            if overlaps:
                pair_desc = ", ".join(f"'{a}' <-> '{b}'" for a, b in overlaps)
                _add_error(
                    errors,
                    "OWNERSHIP_OVERLAP",
                    f"Concurrent active tasks '{t1}' ({s1}) and '{t2}' ({s2}) have overlapping ownership: {pair_desc}.",
                    tasks=[t1, t2],
                    details={"overlaps": overlaps},
                )

    # 5. Active WIP cap check
    if len(in_progress_ids) > effective_max_wip:
        _add_error(
            errors,
            "WIP_CAP_EXCEEDED",
            f"Active WIP is {len(in_progress_ids)} (exceeds max_wip={effective_max_wip}): {', '.join(sorted(in_progress_ids))}.",
            tasks=sorted(in_progress_ids),
            details={"active_wip": len(in_progress_ids), "max_wip": effective_max_wip},
        )

    # Identify tasks runnable right now (PENDING with all dependencies DONE)
    runnable_now: List[str] = []
    for tid in sorted(ordered_ids, key=sort_key):
        if task_by_id[tid].get("stage") != "PENDING":
            continue
        deps = deps_map[tid]
        if all(dep in task_by_id and task_by_id[dep].get("stage") == "DONE" for dep in deps):
            runnable_now.append(tid)

    return {
        "ok": len(errors) == 0,
        "dag_id": dag_id,
        "max_wip": effective_max_wip,
        "active_wip": len(in_progress_ids),
        "task_count": len(ordered_ids),
        "runnable_now": runnable_now,
        "waves": waves if len(errors) == 0 else [],
        "errors": errors,
    }


def validate_dag_file(path: Path, max_wip_override: Optional[int] = None) -> Dict[str, Any]:
    """Load a DAG JSON file from disk and validate it."""
    try:
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except OSError as exc:
        return {
            "ok": False,
            "dag_id": None,
            "max_wip": max_wip_override if max_wip_override is not None else 3,
            "active_wip": 0,
            "task_count": 0,
            "runnable_now": [],
            "waves": [],
            "errors": [{"code": "IO_ERROR", "message": f"Failed to read '{path}': {exc}", "tasks": []}],
        }
    except json.JSONDecodeError as exc:
        return {
            "ok": False,
            "dag_id": None,
            "max_wip": max_wip_override if max_wip_override is not None else 3,
            "active_wip": 0,
            "task_count": 0,
            "runnable_now": [],
            "waves": [],
            "errors": [{"code": "JSON_PARSE_ERROR", "message": f"Invalid JSON in '{path}': {exc}", "tasks": []}],
        }
    return validate_dag_data(data, max_wip_override=max_wip_override)


def format_human_report(result: Dict[str, Any], raw_tasks: Optional[Dict[str, Dict[str, Any]]] = None) -> str:
    """Format validation result as deterministic human-readable text."""
    lines: List[str] = []
    if result["ok"]:
        lines.append(
            f"[OK] DAG '{result['dag_id']}' valid | tasks={result['task_count']} | "
            f"active_wip={result['active_wip']}/{result['max_wip']}"
        )
        runnable = ", ".join(result["runnable_now"]) if result["runnable_now"] else "(none)"
        lines.append(f"Runnable now (PENDING with all deps DONE): {runnable}")
        lines.append("Wave Schedule:")
        for wave in result["waves"]:
            w_num = wave["wave"]
            lines.append(f"  Wave {w_num}:")
            for tid in wave["tasks"]:
                if raw_tasks and tid in raw_tasks:
                    t = raw_tasks[tid]
                    owners = ", ".join(t.get("ownership", []))
                    lines.append(
                        f"    - {tid} [{t.get('priority')}/{t.get('stage')}] "
                        f"(max_turns={t.get('max_turns')}) -> {owners}"
                    )
                else:
                    lines.append(f"    - {tid}")
    else:
        lines.append(
            f"[FAIL] DAG '{result['dag_id'] or '<unknown>'}' has {len(result['errors'])} violation(s):"
        )
        for err in result["errors"]:
            lines.append(f"  - [{err['code']}] {err['message']}")
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate a disjoint multi-agent Task DAG and print its runnable wave schedule."
    )
    parser.add_argument("dag_path", type=Path, help="Path to task DAG JSON file")
    parser.add_argument(
        "--max-wip",
        type=int,
        default=None,
        help="Override maximum simultaneous IN_PROGRESS tasks (default: DAG max_wip or 3)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit deterministic JSON output",
    )
    args = parser.parse_args(argv)

    result = validate_dag_file(args.dag_path, max_wip_override=args.max_wip)

    if args.as_json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        raw_tasks: Optional[Dict[str, Dict[str, Any]]] = None
        if result["ok"]:
            try:
                loaded = json.loads(args.dag_path.read_text(encoding="utf-8"))
                raw_tasks = {t["id"]: t for t in loaded.get("tasks", []) if isinstance(t, dict) and "id" in t}
            except Exception:
                raw_tasks = None
        print(format_human_report(result, raw_tasks=raw_tasks))

    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
