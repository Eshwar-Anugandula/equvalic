"""
Property-based tests for exception mapping classes.

Feature: exception-handling, Property 4: SqlcodeMapper deterministic mapping
Validates: Requirements 5.1
"""

from __future__ import annotations

import os
import tempfile
from unittest.mock import patch

import hypothesis.strategies as st
from hypothesis import given, settings

from backend_conversion_engine.core.exception_mapping import SqlcodeMapper


# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

# Explicitly mapped SQLCODE values (built-in defaults)
_MAPPED_SQLCODES = [100, -803, -911, -913, -530, -531, -532, -900, -901, -902]

# Strategy biased toward mapped values: ~50% mapped, ~50% random
st_sqlcode = st.one_of(
    st.sampled_from(_MAPPED_SQLCODES),
    st.integers(min_value=-9999, max_value=9999),
)

# Expected mapping for each explicitly mapped SQLCODE
_EXPECTED_MAPPING = {
    100: "CobolSqlNotFoundException",
    -803: "CobolDuplicateKeyException",
    -911: "CobolDeadlockException",
    -913: "CobolDeadlockException",
    -530: "CobolSqlIntegrityException",
    -531: "CobolSqlIntegrityException",
    -532: "CobolSqlIntegrityException",
    -900: "CobolSqlConnectionException",
    -901: "CobolSqlConnectionException",
    -902: "CobolSqlConnectionException",
}


# ---------------------------------------------------------------------------
# Property 4: SqlcodeMapper deterministic mapping
# Validates: Requirements 5.1
# ---------------------------------------------------------------------------


class TestProperty4SqlcodeDeterministicMapping:
    """SqlcodeMapper.to_exception() returns deterministic, correct results
    for any integer SQLCODE value."""

    @given(sql_code=st_sqlcode)
    @settings(max_examples=200)
    def test_sqlcode_zero_returns_none(self, sql_code: int) -> None:
        """**Validates: Requirements 5.1**

        SQLCODE 0 always maps to None (no exception).
        """
        result = SqlcodeMapper.to_exception(0)
        assert result is None

    @given(sql_code=st.sampled_from(_MAPPED_SQLCODES))
    @settings(max_examples=200)
    def test_mapped_codes_return_specific_leaf(self, sql_code: int) -> None:
        """**Validates: Requirements 5.1**

        Each explicitly mapped SQLCODE returns its designated leaf class.
        """
        result = SqlcodeMapper.to_exception(sql_code)
        assert result == _EXPECTED_MAPPING[sql_code], (
            f"SQLCODE {sql_code}: expected {_EXPECTED_MAPPING[sql_code]}, got {result}"
        )

    @given(sql_code=st.integers(min_value=-9999, max_value=-1))
    @settings(max_examples=200)
    def test_unmapped_negatives_return_generic(self, sql_code: int) -> None:
        """**Validates: Requirements 5.1**

        Negative SQLCODEs not in the explicit mapping fall back to
        CobolSqlGenericException.
        """
        if sql_code in _EXPECTED_MAPPING:
            # Skip explicitly mapped codes — covered by test above
            return
        result = SqlcodeMapper.to_exception(sql_code)
        assert result == "CobolSqlGenericException", (
            f"SQLCODE {sql_code}: expected CobolSqlGenericException, got {result}"
        )

    @given(sql_code=st.integers(min_value=1, max_value=9999))
    @settings(max_examples=200)
    def test_positive_non_100_returns_none(self, sql_code: int) -> None:
        """**Validates: Requirements 5.1**

        Positive SQLCODEs other than 0 and +100 are warnings, not errors,
        and map to None.
        """
        if sql_code == 100:
            return  # +100 is explicitly mapped
        result = SqlcodeMapper.to_exception(sql_code)
        assert result is None, (
            f"SQLCODE {sql_code}: expected None for positive warning code, got {result}"
        )

    @given(sql_code=st_sqlcode)
    @settings(max_examples=200)
    def test_deterministic_same_input_same_output(self, sql_code: int) -> None:
        """**Validates: Requirements 5.1**

        Calling to_exception twice with the same SQLCODE always returns
        the same result (pure function / deterministic).
        """
        first = SqlcodeMapper.to_exception(sql_code)
        second = SqlcodeMapper.to_exception(sql_code)
        assert first == second

    @given(sql_code=st_sqlcode)
    @settings(max_examples=200)
    def test_return_type_is_str_or_none(self, sql_code: int) -> None:
        """**Validates: Requirements 5.1**

        The return value is always either a string (class name) or None.
        """
        result = SqlcodeMapper.to_exception(sql_code)
        assert result is None or isinstance(result, str)


class TestSqlcodeMapperYamlOverride:
    """Verify that a YAML override supersedes a built-in entry (AC 5.3)."""

    def test_yaml_override_supersedes_builtin(self, tmp_path) -> None:
        """**Validates: Requirements 5.1, AC 5.3**

        When a YAML override file maps SQLCODE -803 to a different class,
        the override takes precedence over the built-in default.
        """
        # Write a YAML override that remaps -803
        yaml_content = "-803: CobolSqlGenericException\n"
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        yaml_file = config_dir / "sqlcode_groups.yaml"
        yaml_file.write_text(yaml_content)

        # Patch the config dir and reload overrides
        with patch(
            "backend_conversion_engine.core.exception_mapping._CONFIG_DIR",
            config_dir,
        ):
            from backend_conversion_engine.core.exception_mapping import (
                _load_sqlcode_overrides,
            )

            overrides = _load_sqlcode_overrides()

        assert overrides.get(-803) == "CobolSqlGenericException", (
            "YAML override for SQLCODE -803 should supersede built-in mapping"
        )

        # Verify the merge logic: built-in is CobolDuplicateKeyException,
        # override changes it to CobolSqlGenericException
        merged = {**SqlcodeMapper._BUILTIN_SQLCODE_GROUPS, **overrides}
        assert merged[-803] == "CobolSqlGenericException"


# ---------------------------------------------------------------------------
# Property 5: CicsRespMapper deterministic mapping
# Feature: exception-handling, Property 5: CicsRespMapper deterministic mapping
# Validates: Requirements 6.1
# ---------------------------------------------------------------------------

from backend_conversion_engine.core.exception_mapping import CicsRespMapper

# Explicitly mapped RESP values (built-in defaults)
_MAPPED_RESPS = [13, 16, 2, 3, 28, 22]

# Strategy biased toward mapped values: ~50% mapped, ~50% random
st_resp = st.one_of(
    st.sampled_from(_MAPPED_RESPS + [0]),
    st.integers(min_value=0, max_value=9999),
)

# Expected mapping for each explicitly mapped RESP
_EXPECTED_RESP_MAPPING = {
    13: "CobolCicsNotFoundException",
    16: "CobolCicsInvalidRequestException",
    2: "CobolCicsQueueException",
    3: "CobolCicsQueueException",
    28: "CobolCicsQueueException",
    22: "CobolCicsLengthException",
}


class TestProperty5CicsRespDeterministicMapping:
    """CicsRespMapper.to_exception() returns deterministic, correct results
    for any pair of integers (resp, resp2)."""

    @given(resp2=st.integers(min_value=0, max_value=9999))
    @settings(max_examples=200)
    def test_resp_zero_returns_none(self, resp2: int) -> None:
        """**Validates: Requirements 6.1**

        RESP=0 always maps to None (no exception), regardless of resp2.
        """
        result = CicsRespMapper.to_exception(0, resp2)
        assert result is None

    @given(
        resp=st.sampled_from(_MAPPED_RESPS),
        resp2=st.integers(min_value=0, max_value=9999),
    )
    @settings(max_examples=200)
    def test_mapped_resp_returns_specific_leaf(self, resp: int, resp2: int) -> None:
        """**Validates: Requirements 6.1**

        Each explicitly mapped RESP returns its designated leaf class,
        regardless of the resp2 value.
        """
        result = CicsRespMapper.to_exception(resp, resp2)
        assert result == _EXPECTED_RESP_MAPPING[resp], (
            f"RESP={resp}, RESP2={resp2}: expected {_EXPECTED_RESP_MAPPING[resp]}, got {result}"
        )

    @given(
        resp=st.integers(min_value=1, max_value=9999),
        resp2=st.integers(min_value=0, max_value=9999),
    )
    @settings(max_examples=200)
    def test_unmapped_nonzero_resp_returns_generic(self, resp: int, resp2: int) -> None:
        """**Validates: Requirements 6.1**

        Non-zero RESP values not in the explicit mapping fall back to
        CobolCicsGenericException.
        """
        if resp in _EXPECTED_RESP_MAPPING:
            return  # Skip explicitly mapped codes — covered by test above
        result = CicsRespMapper.to_exception(resp, resp2)
        assert result == "CobolCicsGenericException", (
            f"RESP={resp}, RESP2={resp2}: expected CobolCicsGenericException, got {result}"
        )

    @given(
        resp=st_resp,
        resp2=st.integers(min_value=0, max_value=9999),
    )
    @settings(max_examples=200)
    def test_deterministic_same_input_same_output(self, resp: int, resp2: int) -> None:
        """**Validates: Requirements 6.1**

        Calling to_exception twice with the same (resp, resp2) always returns
        the same result (pure function / deterministic).
        """
        first = CicsRespMapper.to_exception(resp, resp2)
        second = CicsRespMapper.to_exception(resp, resp2)
        assert first == second

    @given(
        resp=st_resp,
        resp2=st.integers(min_value=0, max_value=9999),
    )
    @settings(max_examples=200)
    def test_return_type_is_str_or_none(self, resp: int, resp2: int) -> None:
        """**Validates: Requirements 6.1**

        The return value is always either a string (class name) or None.
        """
        result = CicsRespMapper.to_exception(resp, resp2)
        assert result is None or isinstance(result, str)


class TestCicsRespMapperYamlOverride:
    """Verify that a YAML override supersedes a built-in entry (AC 6.3)."""

    def test_yaml_override_supersedes_builtin(self, tmp_path) -> None:
        """**Validates: Requirements 6.1, AC 6.3**

        When a YAML override file maps RESP=13 to a different class,
        the override takes precedence over the built-in default.
        """
        # Write a YAML override that remaps RESP 13
        yaml_content = "13: CobolCicsGenericException\n"
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        yaml_file = config_dir / "cics_resp_groups.yaml"
        yaml_file.write_text(yaml_content)

        # Patch the config dir and reload overrides
        with patch(
            "backend_conversion_engine.core.exception_mapping._CONFIG_DIR",
            config_dir,
        ):
            from backend_conversion_engine.core.exception_mapping import (
                _load_cics_resp_overrides,
            )

            overrides = _load_cics_resp_overrides()

        assert overrides.get(13) == "CobolCicsGenericException", (
            "YAML override for RESP=13 should supersede built-in mapping"
        )

        # Verify the merge logic: built-in is CobolCicsNotFoundException,
        # override changes it to CobolCicsGenericException
        merged = {**CicsRespMapper._BUILTIN_RESP_GROUPS, **overrides}
        assert merged[13] == "CobolCicsGenericException"
