"""Run the fixture suite and count its successful cases for the recording."""

from collections import Counter

import pytest


class FixtureSummary:
    def __init__(self) -> None:
        self.passed: Counter[str] = Counter()

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        if report.when == "call" and report.passed:
            name = report.nodeid.rsplit("::", 1)[-1].split("[", 1)[0]
            self.passed[name] += 1


summary = FixtureSummary()
status = pytest.main(["-q", "--color=yes", "tests/test_conformance.py"], plugins=[summary])
if status == pytest.ExitCode.OK:
    programs = summary.passed["test_program_checkpoint"]
    validation = summary.passed["test_validation_checkpoint"]
    interactions = summary.passed["test_interaction_checkpoint"]
    print(f"\nOpenUI Lang 1.0  ·  {programs + validation}/59 program and validation cases")
    print(f"                      {interactions}/12 interaction cases")
    if (programs, validation, interactions) != (58, 1, 12):
        status = pytest.ExitCode.TESTS_FAILED
raise SystemExit(status)
