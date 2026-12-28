"""Deterministic, server-side automated assessment services.

The services in this module deliberately use the teaching interpreter; they do
not inspect a reference program or execute student source as Python.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from interpreter import Engine, parse
from interpreter.errors import AlgoError


def normalize_output(value: Any, whitespace: bool) -> str:
    text = str(value)
    return " ".join(text.split()) if whitespace else text


def outputs_match(actual: list[Any], expected: list[Any], mode: str, tolerance: float, normalize_whitespace: bool) -> bool:
    if len(actual) != len(expected):
        return False
    for got, wanted in zip(actual, expected):
        if mode == "numeric":
            try:
                if not math.isclose(float(got), float(wanted), rel_tol=0, abs_tol=tolerance):
                    return False
            except (TypeError, ValueError):
                return False
        elif mode == "boolean":
            values = {"true": True, "vrai": True, "false": False, "faux": False}
            if values.get(str(got).casefold()) is None or values.get(str(wanted).casefold()) is None:
                return False
            if values[str(got).casefold()] != values[str(wanted).casefold()]: return False
        elif normalize_output(got, normalize_whitespace) != normalize_output(wanted, normalize_whitespace):
            return False
    return True


class FunctionalAssessmentService:
    """Runs each enabled case in a fresh Engine instance."""
    def assess(self, source: str, cases: list[dict[str, Any]]) -> dict[str, Any]:
        try:
            program = parse(source)
        except AlgoError as error:
            return {"syntax_valid": False, "diagnostics": [diagnostic(error)], "tests": [not_executed(case) for case in cases if case["enabled"]]}
        results = []
        for case in cases:
            if not case["enabled"]:
                continue
            try:
                engine = Engine(program)
                engine.s.max_steps = 10_000
                event = engine.execute(case["inputs"])
                if event["status"] == "waiting_input":
                    results.append(result(case, "runtime_error", event["output"], 0, "Entrées insuffisantes."))
                    continue
                passed = outputs_match(event["output"], case["expected_outputs"], case["comparison_mode"], case["numeric_tolerance"], case["normalize_whitespace"])
                results.append(result(case, "passed" if passed else "failed", event["output"], case["weight"] if passed else 0))
            except AlgoError as error:
                status = "timeout" if "Limite d'exécution" in error.message or "Limite dâ€™exécution" in error.message else "runtime_error"
                results.append(result(case, status, [], 0, error.message))
        return {"syntax_valid": True, "diagnostics": [], "tests": results}


def diagnostic(error: AlgoError) -> dict[str, Any]:
    kind = "syntax_error" if error.category == "syntaxique" else "static_semantic_error"
    return {"kind": kind, "category": error.category, "message": error.message, "line": error.line}


def not_executed(case: dict[str, Any]) -> dict[str, Any]:
    return result(case, "not_executed", [], 0, "Le programme ne peut pas être exécuté car sa syntaxe est invalide.")


def result(case: dict[str, Any], status: str, actual: list[Any], earned: float, message: str = "") -> dict[str, Any]:
    return {"test_id": case["id"], "exercise_id": case["exercise_id"], "test_name": case["name"], "visibility": case["visibility"], "status": status, "expected_outputs": case["expected_outputs"], "actual_outputs": actual, "earned_points": earned, "maximum_points": case["weight"], "message": message}


class AutomatedAssessmentService:
    def __init__(self):
        self.functional = FunctionalAssessmentService()

    def assess(self, work: list[str], evaluation: dict[str, Any]) -> dict[str, Any]:
        cases = evaluation.get("functional_tests", [])
        # Exercises are currently positional strings.  The explicit exercise_id
        # remains stable for future exercise entities; "0" selects the first.
        by_exercise: dict[str, list[dict[str, Any]]] = {}
        for case in cases:
            by_exercise.setdefault(case["exercise_id"], []).append(case)
        all_tests, diagnostics = [], []
        for exercise_id, exercise_cases in by_exercise.items():
            try:
                index = int(exercise_id)
                source = work[index]
            except (ValueError, IndexError):
                all_tests.extend(not_executed(case) for case in exercise_cases if case["enabled"])
                continue
            item = self.functional.assess(source, exercise_cases)
            diagnostics.extend(item["diagnostics"])
            all_tests.extend(item["tests"])
        earned = sum(test["earned_points"] for test in all_tests)
        maximum = sum(test["maximum_points"] for test in all_tests)
        criteria = []
        for criterion in evaluation.get("rubric_snapshot") or evaluation.get("criteria", []):
            dimension = criterion.get("assessment_dimension", "manual")
            if dimension == "functional":
                cap = float(criterion.get("max_points", 0))
                score = min(cap, cap * earned / maximum) if maximum else 0
                criteria.append({"criterion_id": criterion.get("id", criterion.get("title", "")), "dimension": dimension, "status": "assessed", "earned_points": score, "maximum_points": cap})
            elif dimension == "syntax":
                cap = float(criterion.get("max_points", 0)); valid = not diagnostics
                criteria.append({"criterion_id": criterion.get("id", criterion.get("title", "")), "dimension": dimension, "status": "assessed", "earned_points": cap if valid else 0, "maximum_points": cap})
        return {"version": 1, "syntax_diagnostics": diagnostics, "functional_tests": all_tests, "criteria": criteria, "functional_earned_points": earned, "functional_maximum_points": maximum, "automatic_earned_points": sum(item["earned_points"] for item in criteria), "automatic_maximum_points": sum(item["maximum_points"] for item in criteria)}
