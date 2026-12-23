"""Tests for reading test check names from a repo's tests workflow."""

from __future__ import annotations

import adopt


def test_shared_caller_reports_test_test() -> None:
    text = adopt.TESTS_CALLER.format(branch="main", requirements="requirements.txt")
    assert adopt.test_checks(text) == ["test / test"]


def test_own_workflow_job_id_is_the_check_name() -> None:
    text = """\
name: Tests

on:
  push:
    branches: [main]
  pull_request:

jobs:
  pytest:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: pytest
"""
    assert adopt.test_checks(text) == ["pytest"]


def test_job_name_wins_over_id_in_file_order() -> None:
    text = """\
name: Tests

on: [push]

jobs:
  unit:
    name: Unit tests
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
  integration:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
"""
    assert adopt.test_checks(text) == ["Unit tests", "integration"]
