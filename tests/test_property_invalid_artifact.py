"""
Property-based test P3: Invalid artifact marks FAILED without blocking.

Generates a wave of N programs where K have invalid IR files (missing required
schema fields) and N-K have valid IR files.  Calls ``ManifestLoader.load_ir_files()``
and verifies:

1. Exactly K programs are excluded from the returned dict (marked FAILED).
2. The remaining N-K valid programs are all present in the results.
3. Invalid programs are logged as FAILED at ERROR level.

**Validates: Requirements 2.5**
"""

import json
import logging
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest
from hypothesis import given, settings, assume, HealthCheck
from hypothesis import strategies as st

# Ensure the conversion engine root is on sys.path for imports
CE_ROOT = str(
    Path(__file__).resolve().parent.parent
    / "code-converter-cobol-java"
    / "backend_conversion_engine"
)
if CE_ROOT not in sys.path:
    sys.path.insert(0, CE_ROOT)


# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

# A valid IR artifact has all four required fields per ir.schema.json
def _valid_ir(program_name: str) -> dict:
    return {
        "program_id": program_name,
        "program_name": program_name,
        "data_division": {"working_storage": []},
        "procedure_division": {"paragraphs": []},
    }


# An invalid IR artifact is missing at least one required field
REQUIRED_FIELDS = ["program_id", "program_name", "data_division", "procedure_division"]


@st.composite
def invalid_ir_st(draw, program_name: str):
    """Generate an IR dict that is guaranteed to fail schema validation.

    Strategy: remove 1-4 of the required fields from a valid IR.
    """
    ir = _valid_ir(program_name)
    num_to_remove = draw(st.integers(min_value=1, max_value=len(REQUIRED_FIELDS)))
    fields_to_remove = draw(
        st.lists(
            st.sampled_from(REQUIRED_FIELDS),
            min_size=num_to_remove,
            max_size=num_to_remove,
            unique=True,
        )
    )
    for field in fields_to_remove:
        del ir[field]
    return ir


@st.composite
def wave_with_invalid_programs_st(draw):
    """Generate N programs (2-10) where K (1 ≤ K ≤ N) have invalid IR.

    Returns (N, K, valid_names, invalid_names, artifacts_dir_path).
    The artifacts directory is fully populated on disk so that
    ``ManifestLoader.load_ir_files()`` can read real files.
    """
    n = draw(st.integers(min_value=2, max_value=10))
    k = draw(st.integers(min_value=1, max_value=n))

    all_names = [f"PROG_{i:03d}" for i in range(n)]
    # Pick which K programs will be invalid
    invalid_indices = draw(
        st.lists(
            st.sampled_from(list(range(n))),
            min_size=k,
            max_size=k,
            unique=True,
        )
    )
    invalid_set = set(invalid_indices)

    valid_names = [all_names[i] for i in range(n) if i not in invalid_set]
    invalid_names = [all_names[i] for i in range(n) if i in invalid_set]

    # Build the artifacts directory on disk
    tmp_dir = tempfile.mkdtemp()
    analysis_dir = Path(tmp_dir) / "analysis"

    for i, name in enumerate(all_names):
        batch_dir = analysis_dir / f"batch_{name}"
        ir_dir = batch_dir / "ir"
        ir_dir.mkdir(parents=True)

        if i in invalid_set:
            ir_data = draw(invalid_ir_st(name))
        else:
            ir_data = _valid_ir(name)

        (ir_dir / "IR.json").write_text(json.dumps(ir_data))

    return n, k, valid_names, invalid_names, tmp_dir


# ---------------------------------------------------------------------------
# Property tests
# ---------------------------------------------------------------------------


class TestInvalidArtifactMarkedFailed:
    """P3: Invalid artifact marks FAILED without blocking."""

    @given(data=wave_with_invalid_programs_st())
    @settings(
        max_examples=100,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow],
    )
    def test_exactly_k_excluded_from_results(self, data):
        """
        **Validates: Requirements 2.5**

        Property 1: For K invalid IR files out of N total, exactly K programs
        are excluded from the dict returned by ``load_ir_files()``.
        """
        n, k, valid_names, invalid_names, artifacts_dir = data

        with (
            patch("core.manifest_loader.PlatformConfig") as mock_pc,
            patch("core.manifest_loader.IRDeduplicationService") as mock_dedup,
        ):
            mock_cfg = MagicMock()
            mock_cfg.get.return_value = str(
                Path(__file__).resolve().parent.parent / "shared" / "schemas"
            )
            mock_pc.load.return_value = mock_cfg
            mock_dedup.return_value.deduplicate_ir_data.side_effect = lambda d, **kw: d

            from core.manifest_loader import ManifestLoader

            loader = ManifestLoader(artifacts_dir)
            result = loader.load_ir_files()

        assert len(result) == n - k, (
            f"Expected {n - k} programs in result but got {len(result)}. "
            f"N={n}, K={k}, valid={valid_names}, invalid={invalid_names}, "
            f"result_keys={list(result.keys())}"
        )

    @given(data=wave_with_invalid_programs_st())
    @settings(
        max_examples=100,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow],
    )
    def test_valid_programs_all_present(self, data):
        """
        **Validates: Requirements 2.5**

        Property 2: The remaining N-K valid programs are all present in the
        returned dict with their correct program_name.
        """
        n, k, valid_names, invalid_names, artifacts_dir = data

        with (
            patch("core.manifest_loader.PlatformConfig") as mock_pc,
            patch("core.manifest_loader.IRDeduplicationService") as mock_dedup,
        ):
            mock_cfg = MagicMock()
            mock_cfg.get.return_value = str(
                Path(__file__).resolve().parent.parent / "shared" / "schemas"
            )
            mock_pc.load.return_value = mock_cfg
            mock_dedup.return_value.deduplicate_ir_data.side_effect = lambda d, **kw: d

            from core.manifest_loader import ManifestLoader

            loader = ManifestLoader(artifacts_dir)
            result = loader.load_ir_files()

        for name in valid_names:
            assert name in result, (
                f"Valid program {name} missing from results. "
                f"result_keys={list(result.keys())}"
            )
            assert result[name]["program_name"] == name

    @given(data=wave_with_invalid_programs_st())
    @settings(
        max_examples=100,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow],
    )
    def test_invalid_programs_logged_as_failed(self, data):
        """
        **Validates: Requirements 2.5**

        Property 3: Every invalid program is logged at ERROR level with
        the word "FAILED" in the message.
        """
        n, k, valid_names, invalid_names, artifacts_dir = data

        with (
            patch("core.manifest_loader.PlatformConfig") as mock_pc,
            patch("core.manifest_loader.IRDeduplicationService") as mock_dedup,
        ):
            mock_cfg = MagicMock()
            mock_cfg.get.return_value = str(
                Path(__file__).resolve().parent.parent / "shared" / "schemas"
            )
            mock_pc.load.return_value = mock_cfg
            mock_dedup.return_value.deduplicate_ir_data.side_effect = lambda d, **kw: d

            from core.manifest_loader import ManifestLoader

            loader = ManifestLoader(artifacts_dir)

            with patch.object(loader.logger, "error") as mock_log_error:
                loader.load_ir_files()

                # Each invalid program should have triggered an error log
                logged_messages = [
                    str(call.args[0]) for call in mock_log_error.call_args_list
                ]

                for name in invalid_names:
                    found = any(
                        name in msg and "FAILED" in msg for msg in logged_messages
                    )
                    assert found, (
                        f"Invalid program {name} was not logged as FAILED. "
                        f"Logged messages: {logged_messages}"
                    )
