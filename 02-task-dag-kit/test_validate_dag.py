#!/usr/bin/env python3
"""Unit tests for validate_dag.py covering example DAGs and negative controls."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List

KIT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(KIT_DIR))

import validate_dag  # noqa: E402


def make_task(
    tid: str,
    *,
    stage: str = "PENDING",
    priority: str = "P1",
    depends_on: List[str] | None = None,
    ownership: List[str] | None = None,
    verify_cmd: str = "pytest -q",
    max_turns: int = 15,
) -> Dict[str, Any]:
    return {
        "id": tid,
        "title": f"Task {tid}",
        "stage": stage,
        "priority": priority,
        "depends_on": depends_on if depends_on is not None else [],
        "ownership": ownership if ownership is not None else [f"src/{tid.lower()}.py"],
        "verify_cmd": verify_cmd,
        "max_turns": max_turns,
    }


def make_dag(tasks: List[Dict[str, Any]], max_wip: int = 3) -> Dict[str, Any]:
    return {
        "dag_id": "unit-test-dag",
        "description": "Synthetic DAG for unit tests",
        "max_wip": max_wip,
        "tasks": tasks,
    }


class TestExampleDags(unittest.TestCase):
    def test_refactor_dag_valid(self) -> None:
        res = validate_dag.validate_dag_file(KIT_DIR / "refactor_dag.json")
        self.assertTrue(res["ok"], res["errors"])
        self.assertEqual(res["task_count"], 5)
        self.assertEqual(res["active_wip"], 2)
        self.assertEqual(len(res["waves"]), 3)
        self.assertEqual(res["waves"][0]["tasks"], ["T1-EXTRACT-TYPES"])
        self.assertEqual(res["waves"][2]["tasks"], ["T5-WIRE-LIB-ROOT"])
        self.assertEqual(res["runnable_now"], ["T4-HTTP-ADAPTER"])

    def test_test_fix_dag_valid(self) -> None:
        res = validate_dag.validate_dag_file(KIT_DIR / "test_fix_dag.json")
        self.assertTrue(res["ok"], res["errors"])
        self.assertEqual(res["task_count"], 4)
        self.assertEqual(res["active_wip"], 1)
        self.assertEqual(len(res["waves"]), 2)
        self.assertEqual(res["waves"][1]["tasks"], ["VERIFY-CI-SUITE"])

    def test_doc_sync_dag_valid(self) -> None:
        res = validate_dag.validate_dag_file(KIT_DIR / "doc_sync_dag.json")
        self.assertTrue(res["ok"], res["errors"])
        self.assertEqual(res["task_count"], 4)
        self.assertEqual(res["active_wip"], 0)
        self.assertEqual(len(res["waves"]), 2)
        self.assertEqual(res["waves"][1]["tasks"], ["DOC-CHANGELOG-INDEX"])


class TestNegativeControls(unittest.TestCase):
    def test_cycle_detection_reports_exact_nodes(self) -> None:
        dag = make_dag(
            [
                make_task("A", depends_on=["C"], ownership=["src/a.rs"]),
                make_task("B", depends_on=["A"], ownership=["src/b.rs"]),
                make_task("C", depends_on=["B"], ownership=["src/c.rs"]),
                make_task("D", depends_on=["C"], ownership=["src/d.rs"]),
            ]
        )
        res = validate_dag.validate_dag_data(dag)
        self.assertFalse(res["ok"])
        codes = [e["code"] for e in res["errors"]]
        self.assertIn("CYCLE_DETECTED", codes)
        cycle_err = next(e for e in res["errors"] if e["code"] == "CYCLE_DETECTED")
        self.assertEqual(cycle_err["tasks"], ["A", "B", "C"])
        self.assertEqual(cycle_err["details"]["blocked_by_cycle"], ["D"])

    def test_self_dependency_cycle(self) -> None:
        dag = make_dag([make_task("SELF", depends_on=["SELF"], ownership=["src/self.rs"])])
        res = validate_dag.validate_dag_data(dag)
        self.assertFalse(res["ok"])
        cycle_err = next(e for e in res["errors"] if e["code"] == "CYCLE_DETECTED")
        self.assertEqual(cycle_err["tasks"], ["SELF"])

    def test_missing_dependency(self) -> None:
        dag = make_dag([make_task("A", depends_on=["NON_EXISTENT"], ownership=["src/a.rs"])])
        res = validate_dag.validate_dag_data(dag)
        self.assertFalse(res["ok"])
        codes = [e["code"] for e in res["errors"]]
        self.assertIn("MISSING_DEPENDENCY", codes)

    def test_duplicate_task_id(self) -> None:
        dag = make_dag(
            [
                make_task("DUP", ownership=["src/a.rs"]),
                make_task("DUP", ownership=["src/b.rs"]),
            ]
        )
        res = validate_dag.validate_dag_data(dag)
        self.assertFalse(res["ok"])
        codes = [e["code"] for e in res["errors"]]
        self.assertIn("DUPLICATE_TASK_ID", codes)

    def test_overlapping_parallel_exact_file(self) -> None:
        dag = make_dag(
            [
                make_task("T1", stage="PENDING", ownership=["src/auth/jwt.rs"]),
                make_task("T2", stage="IN_PROGRESS", ownership=["src/auth/jwt.rs"]),
            ]
        )
        res = validate_dag.validate_dag_data(dag)
        self.assertFalse(res["ok"])
        codes = [e["code"] for e in res["errors"]]
        self.assertIn("OWNERSHIP_OVERLAP", codes)

    def test_overlapping_parallel_directory_prefix(self) -> None:
        dag = make_dag(
            [
                make_task("T1", stage="PENDING", ownership=["src/auth/"]),
                make_task("T2", stage="PENDING", ownership=["src/auth/jwt.rs"]),
            ]
        )
        res = validate_dag.validate_dag_data(dag)
        self.assertFalse(res["ok"])
        err = next(e for e in res["errors"] if e["code"] == "OWNERSHIP_OVERLAP")
        self.assertEqual(err["tasks"], ["T1", "T2"])

    def test_similar_prefix_directory_name_does_not_false_positive(self) -> None:
        dag = make_dag(
            [
                make_task("T1", stage="PENDING", ownership=["src/auth"]),
                make_task("T2", stage="PENDING", ownership=["src/auth_v2/jwt.rs"]),
            ]
        )
        res = validate_dag.validate_dag_data(dag)
        self.assertTrue(res["ok"], res["errors"])

    def test_sequential_dependency_may_touch_same_file(self) -> None:
        dag = make_dag(
            [
                make_task("T1", stage="IN_PROGRESS", ownership=["src/lib.rs"]),
                make_task("T2", stage="PENDING", depends_on=["T1"], ownership=["src/lib.rs"]),
            ]
        )
        res = validate_dag.validate_dag_data(dag)
        self.assertTrue(res["ok"], res["errors"])

    def test_wip_cap_exceeded_default_and_override(self) -> None:
        dag = make_dag(
            [
                make_task("W1", stage="IN_PROGRESS", ownership=["src/w1.rs"]),
                make_task("W2", stage="IN_PROGRESS", ownership=["src/w2.rs"]),
                make_task("W3", stage="IN_PROGRESS", ownership=["src/w3.rs"]),
                make_task("W4", stage="IN_PROGRESS", ownership=["src/w4.rs"]),
            ]
        )
        res = validate_dag.validate_dag_data(dag)
        self.assertFalse(res["ok"])
        codes = [e["code"] for e in res["errors"]]
        self.assertIn("WIP_CAP_EXCEEDED", codes)

        res_relaxed = validate_dag.validate_dag_data(dag, max_wip_override=4)
        self.assertTrue(res_relaxed["ok"], res_relaxed["errors"])

    def test_invalid_stage_and_priority_and_missing_field(self) -> None:
        bad_task = make_task("BAD", stage="RUNNING", priority="HIGH", ownership=["src/bad.rs"])
        del bad_task["verify_cmd"]
        dag = make_dag([bad_task])
        res = validate_dag.validate_dag_data(dag)
        self.assertFalse(res["ok"])
        codes = {e["code"] for e in res["errors"]}
        self.assertIn("INVALID_STAGE", codes)
        self.assertIn("INVALID_PRIORITY", codes)
        self.assertIn("MISSING_FIELD", codes)


class TestCliContract(unittest.TestCase):
    def test_cli_json_valid_and_invalid_exit_codes(self) -> None:
        proc_ok = subprocess.run(
            [sys.executable, str(KIT_DIR / "validate_dag.py"), str(KIT_DIR / "refactor_dag.json"), "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc_ok.returncode, 0, proc_ok.stderr)
        data = json.loads(proc_ok.stdout)
        self.assertTrue(data["ok"])
        self.assertEqual(data["dag_id"], "refactor-ledger-modules")

        with tempfile.TemporaryDirectory() as td:
            bad_file = Path(td) / "bad.json"
            bad_file.write_text(
                json.dumps(
                    make_dag(
                        [
                            make_task("A", ownership=["src/shared/"]),
                            make_task("B", ownership=["src/shared/mod.rs"]),
                        ]
                    )
                ),
                encoding="utf-8",
            )
            proc_fail = subprocess.run(
                [sys.executable, str(KIT_DIR / "validate_dag.py"), str(bad_file), "--json"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_fail.returncode, 1)
            fail_data = json.loads(proc_fail.stdout)
            self.assertFalse(fail_data["ok"])
            self.assertEqual(fail_data["errors"][0]["code"], "OWNERSHIP_OVERLAP")


if __name__ == "__main__":
    unittest.main()
