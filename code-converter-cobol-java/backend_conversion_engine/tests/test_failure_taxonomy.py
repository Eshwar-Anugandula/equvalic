"""Failure classification for batch retries and reporting."""

import json

from core.failure_taxonomy import FailureKind, classify_exception, should_retry_transient


def test_transient_connection():
    assert classify_exception(ConnectionError("x")) == FailureKind.TRANSIENT


def test_data_value_error():
    assert classify_exception(ValueError("bad")) == FailureKind.DATA


def test_json_decode():
    assert classify_exception(json.JSONDecodeError("x", "", 0)) == FailureKind.DATA


def test_retry_only_transient():
    assert should_retry_transient(FailureKind.TRANSIENT) is True
    assert should_retry_transient(FailureKind.DATA) is False


def test_policy_runtime_error():
    assert classify_exception(RuntimeError("policy denied")) == FailureKind.POLICY
