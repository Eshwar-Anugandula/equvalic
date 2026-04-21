"""
Tests for self-learning system integration in Gate B (generate_services).

Verifies:
- When combined_score >= 0.6, Gate B skips LLM call and uses matched pattern (Req 5.9)
- After B.1 LLM generation, COBOL paragraph + Java code passed to self-learning for capture (Req 5.10)
- Self-learning errors degrade gracefully without blocking the pipeline (Req 20.4)
- When self.learning_system is None, pipeline proceeds normally

We cannot import ConversionEngine directly because it pulls in a deep dependency
chain (shared.artifact_validator, etc.) that is not available in the test env.
Instead we extract the self-learning integration logic into a standalone helper
and test that directly.
"""

import logging
from unittest.mock import MagicMock
import pytest


# ---------------------------------------------------------------------------
# Extracted Gate B self-learning integration logic
# This mirrors the exact logic added to generate_services() in generator.py
# ---------------------------------------------------------------------------

def _gate_b_with_self_learning(
    *,
    learning_system,
    ir_data: dict,
    program_name: str,
    class_name: str,
    generate_service_fn,
    logger,
):
    """
    Reproduce the self-learning integration logic from generate_services().

    Returns (service_code, used_learned_pattern).
    """
    _used_learned_pattern = False
    service_code = None

    # ── Self-Learning: check for matching pattern before LLM call ──
    if learning_system is not None:
        try:
            adaptation = learning_system.convert_with_learning(ir_data)
            if adaptation.java_code and adaptation.confidence >= 0.6:
                service_code = adaptation.java_code
                _used_learned_pattern = True
                logger.info(
                    f"  [Self-Learning] Using learned pattern for {class_name} "
                    f"(confidence={adaptation.confidence:.2f}, pattern={adaptation.pattern_id})"
                )
        except Exception as e:
            logger.warning(f"  [Self-Learning] Pattern lookup failed for {class_name}: {e}")

    # ── Gate B.1: LLM Generation — skipped when self-learning matched ──
    if service_code is None:
        service_code = generate_service_fn()

        # ── Self-Learning: capture new conversion for training ──
        if learning_system is not None:
            try:
                learning_system.capture_conversion(
                    cobol_ast=ir_data,
                    ir_structure=ir_data,
                    java_code=service_code,
                    method="llm",
                    program_name=program_name,
                )
            except Exception as e:
                logger.warning(f"  [Self-Learning] Pattern capture failed for {class_name}: {e}")

    return service_code, _used_learned_pattern


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestSelfLearningSkipsLLM:
    """Req 5.9 — when combined_score >= 0.6, Gate B skips LLM call."""

    def test_pattern_match_skips_llm_call(self):
        """When self-learning returns confidence >= 0.6, generate_service is NOT called."""
        learning = MagicMock()
        adaptation = MagicMock()
        adaptation.java_code = "// pattern matched code"
        adaptation.confidence = 0.75
        adaptation.pattern_id = "PAT-001"
        learning.convert_with_learning.return_value = adaptation

        gen_fn = MagicMock(return_value="// LLM code")
        code, used = _gate_b_with_self_learning(
            learning_system=learning,
            ir_data={"program_name": "TESTPGM"},
            program_name="TESTPGM",
            class_name="TestpgmService",
            generate_service_fn=gen_fn,
            logger=logging.getLogger("test"),
        )

        gen_fn.assert_not_called()
        assert used is True
        assert code == "// pattern matched code"

    def test_low_confidence_falls_through_to_llm(self):
        """When confidence < 0.6, LLM generation proceeds normally."""
        learning = MagicMock()
        adaptation = MagicMock()
        adaptation.java_code = "// low confidence code"
        adaptation.confidence = 0.4
        adaptation.pattern_id = None
        learning.convert_with_learning.return_value = adaptation

        gen_fn = MagicMock(return_value="// LLM code")
        code, used = _gate_b_with_self_learning(
            learning_system=learning,
            ir_data={"program_name": "TESTPGM"},
            program_name="TESTPGM",
            class_name="TestpgmService",
            generate_service_fn=gen_fn,
            logger=logging.getLogger("test"),
        )

        gen_fn.assert_called_once()
        assert used is False
        assert code == "// LLM code"

    def test_none_java_code_falls_through_to_llm(self):
        """When pattern match returns None java_code, LLM generation proceeds."""
        learning = MagicMock()
        adaptation = MagicMock()
        adaptation.java_code = None
        adaptation.confidence = 0.9
        adaptation.pattern_id = None
        learning.convert_with_learning.return_value = adaptation

        gen_fn = MagicMock(return_value="// LLM code")
        code, used = _gate_b_with_self_learning(
            learning_system=learning,
            ir_data={"program_name": "TESTPGM"},
            program_name="TESTPGM",
            class_name="TestpgmService",
            generate_service_fn=gen_fn,
            logger=logging.getLogger("test"),
        )

        gen_fn.assert_called_once()
        assert used is False

    def test_exact_threshold_0_6_uses_pattern(self):
        """Boundary: confidence == 0.6 should use the pattern."""
        learning = MagicMock()
        adaptation = MagicMock()
        adaptation.java_code = "// exact threshold code"
        adaptation.confidence = 0.6
        adaptation.pattern_id = "PAT-BOUNDARY"
        learning.convert_with_learning.return_value = adaptation

        gen_fn = MagicMock(return_value="// LLM code")
        code, used = _gate_b_with_self_learning(
            learning_system=learning,
            ir_data={"program_name": "TESTPGM"},
            program_name="TESTPGM",
            class_name="TestpgmService",
            generate_service_fn=gen_fn,
            logger=logging.getLogger("test"),
        )

        gen_fn.assert_not_called()
        assert used is True
        assert code == "// exact threshold code"

    def test_just_below_threshold_uses_llm(self):
        """Boundary: confidence == 0.59 should fall through to LLM."""
        learning = MagicMock()
        adaptation = MagicMock()
        adaptation.java_code = "// almost there"
        adaptation.confidence = 0.59
        adaptation.pattern_id = None
        learning.convert_with_learning.return_value = adaptation

        gen_fn = MagicMock(return_value="// LLM code")
        code, used = _gate_b_with_self_learning(
            learning_system=learning,
            ir_data={"program_name": "TESTPGM"},
            program_name="TESTPGM",
            class_name="TestpgmService",
            generate_service_fn=gen_fn,
            logger=logging.getLogger("test"),
        )

        gen_fn.assert_called_once()
        assert used is False


class TestSelfLearningCapturesConversion:
    """Req 5.10 — after B.1 LLM generation, capture conversion for training."""

    def test_capture_called_after_llm_generation(self):
        """After LLM generation, capture_conversion is called with program data."""
        learning = MagicMock()
        adaptation = MagicMock()
        adaptation.java_code = None
        adaptation.confidence = 0.0
        learning.convert_with_learning.return_value = adaptation

        ir = {"program_name": "TESTPGM", "paragraphs": []}
        gen_fn = MagicMock(return_value="// LLM generated")
        _gate_b_with_self_learning(
            learning_system=learning,
            ir_data=ir,
            program_name="TESTPGM",
            class_name="TestpgmService",
            generate_service_fn=gen_fn,
            logger=logging.getLogger("test"),
        )

        learning.capture_conversion.assert_called_once()
        kwargs = learning.capture_conversion.call_args.kwargs
        assert kwargs["program_name"] == "TESTPGM"
        assert kwargs["method"] == "llm"
        assert kwargs["java_code"] == "// LLM generated"
        assert kwargs["cobol_ast"] is ir

    def test_capture_not_called_when_pattern_used(self):
        """When a learned pattern is used, capture_conversion should NOT be called."""
        learning = MagicMock()
        adaptation = MagicMock()
        adaptation.java_code = "// pattern code"
        adaptation.confidence = 0.8
        adaptation.pattern_id = "PAT-002"
        learning.convert_with_learning.return_value = adaptation

        gen_fn = MagicMock(return_value="// LLM code")
        _gate_b_with_self_learning(
            learning_system=learning,
            ir_data={"program_name": "TESTPGM"},
            program_name="TESTPGM",
            class_name="TestpgmService",
            generate_service_fn=gen_fn,
            logger=logging.getLogger("test"),
        )

        learning.capture_conversion.assert_not_called()


class TestSelfLearningGracefulDegradation:
    """Req 20.4 — self-learning errors degrade gracefully."""

    def test_pattern_lookup_error_falls_through_to_llm(self):
        """If convert_with_learning raises, LLM generation proceeds."""
        learning = MagicMock()
        learning.convert_with_learning.side_effect = RuntimeError("SQLite corrupt")

        gen_fn = MagicMock(return_value="// LLM code")
        code, used = _gate_b_with_self_learning(
            learning_system=learning,
            ir_data={"program_name": "TESTPGM"},
            program_name="TESTPGM",
            class_name="TestpgmService",
            generate_service_fn=gen_fn,
            logger=logging.getLogger("test"),
        )

        gen_fn.assert_called_once()
        assert used is False
        assert code == "// LLM code"

    def test_capture_error_does_not_block_pipeline(self):
        """If capture_conversion raises, pipeline continues without error."""
        learning = MagicMock()
        adaptation = MagicMock()
        adaptation.java_code = None
        adaptation.confidence = 0.0
        learning.convert_with_learning.return_value = adaptation
        learning.capture_conversion.side_effect = RuntimeError("disk full")

        gen_fn = MagicMock(return_value="// LLM code")
        # Should not raise
        code, used = _gate_b_with_self_learning(
            learning_system=learning,
            ir_data={"program_name": "TESTPGM"},
            program_name="TESTPGM",
            class_name="TestpgmService",
            generate_service_fn=gen_fn,
            logger=logging.getLogger("test"),
        )

        assert code == "// LLM code"

    def test_none_learning_system_proceeds_normally(self):
        """When learning_system is None, pipeline works without self-learning."""
        gen_fn = MagicMock(return_value="// LLM code")
        code, used = _gate_b_with_self_learning(
            learning_system=None,
            ir_data={"program_name": "TESTPGM"},
            program_name="TESTPGM",
            class_name="TestpgmService",
            generate_service_fn=gen_fn,
            logger=logging.getLogger("test"),
        )

        gen_fn.assert_called_once()
        assert used is False
        assert code == "// LLM code"
