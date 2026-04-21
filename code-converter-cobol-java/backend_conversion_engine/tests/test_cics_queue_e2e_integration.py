"""End-to-end integration test: COBOL queue fixture → IR → Java code generation.

Feature: cics-ts-td-queue-support
Validates: Requirements 14.1, 14.2, 14.3

This test runs the full pipeline on the sample COBOL fixture containing all six
queue command types and verifies:
1. Detection identifies the program as CICS with queue commands
2. IR enrichment produces correct CicsCommand objects for all six types
3. Code generation produces Java source for the service class
4. Queue service template renders successfully
5. Exception classes are generated correctly
"""
import sys
import os
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

from core.dialect.cics_plugin import CicsDialectPlugin
from core.cics_code_generator import CicsCodeGenerator
from core.advanced_ir_models import (
    CicsCommandType, CicsResourceType, CicsIR, CicsCommand, CicsParameter,
)


FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "cics_queue_commands_sample.cbl"


@pytest.fixture
def cobol_source():
    """Load the sample COBOL fixture."""
    return FIXTURE_PATH.read_text(encoding="utf-8")


@pytest.fixture
def plugin():
    return CicsDialectPlugin()


@pytest.fixture
def generator():
    return CicsCodeGenerator()


class TestDetectionPhase:
    """Stage 1: Verify detection identifies queue commands."""

    def test_detect_identifies_cics_program(self, plugin, cobol_source):
        result = plugin.detect(cobol_source)
        assert result.detected is True
        assert result.dialect_name == "cics"

    def test_detect_counts_queue_commands(self, plugin, cobol_source):
        result = plugin.detect(cobol_source)
        # The fixture has 8 EXEC CICS queue blocks
        assert result.metadata["cics_queue_commands_count"] >= 6


class TestIREnrichmentPhase:
    """Stage 2: Verify IR enrichment produces correct CicsCommand objects."""

    def _enrich(self, plugin, cobol_source):
        ir = {"raw_source": cobol_source, "metadata": {}}
        plugin.enrich_ir(ir, {"cics_commands_count": 10}, "QUEUEPGM")
        return ir["metadata"]["dialects"]["cics"]["cics_ir"]

    def test_all_six_command_types_present(self, plugin, cobol_source):
        cics_ir = self._enrich(plugin, cobol_source)
        types = [cmd["command_type"] for cmd in cics_ir["commands"]]
        assert "WRITEQ_TS" in types
        assert "READQ_TS" in types
        assert "DELETEQ_TS" in types
        assert "WRITEQ_TD" in types
        assert "READQ_TD" in types
        assert "DELETEQ_TD" in types

    def test_literal_queue_names_extracted(self, plugin, cobol_source):
        cics_ir = self._enrich(plugin, cobol_source)
        # TESTQ and LOGTDQ are literal queue names in the fixture
        assert "TESTQ" in cics_ir["queues_accessed"]
        assert "LOGTDQ" in cics_ir["queues_accessed"]

    def test_field_reference_queue_names_extracted(self, plugin, cobol_source):
        cics_ir = self._enrich(plugin, cobol_source)
        # WS-QUEUE-NAME is a field reference queue name
        # It should appear in queues_accessed (the variable name is the resource_name)
        commands = cics_ir["commands"]
        field_ref_cmds = [
            cmd for cmd in commands
            if any(
                p["name"] == "QUEUE" and p["is_expression"] is True
                for p in cmd["parameters"]
            )
        ]
        assert len(field_ref_cmds) >= 1, "Should have at least one field-reference queue"

    def test_queues_accessed_deduplicated(self, plugin, cobol_source):
        cics_ir = self._enrich(plugin, cobol_source)
        queues = cics_ir["queues_accessed"]
        assert len(queues) == len(set(queues)), "queues_accessed should have no duplicates"

    def test_resp_fields_populated(self, plugin, cobol_source):
        cics_ir = self._enrich(plugin, cobol_source)
        # Most commands in the fixture have RESP
        commands_with_resp = [
            cmd for cmd in cics_ir["commands"] if cmd.get("resp_field")
        ]
        assert len(commands_with_resp) >= 6, "Most fixture commands have RESP"

    def test_writeq_ts_has_rewrite_flag(self, plugin, cobol_source):
        cics_ir = self._enrich(plugin, cobol_source)
        writeq_ts_cmds = [
            cmd for cmd in cics_ir["commands"]
            if cmd["command_type"] == "WRITEQ_TS"
        ]
        # First WRITEQ TS in fixture has REWRITE
        first_writeq = writeq_ts_cmds[0]
        params = {p["name"]: p for p in first_writeq["parameters"]}
        assert "REWRITE" in params
        assert params["REWRITE"]["value"] == "true"

    def test_readq_ts_has_next_flag(self, plugin, cobol_source):
        cics_ir = self._enrich(plugin, cobol_source)
        readq_ts_cmds = [
            cmd for cmd in cics_ir["commands"]
            if cmd["command_type"] == "READQ_TS"
        ]
        # Second READQ TS in fixture has NEXT
        next_cmds = [
            cmd for cmd in readq_ts_cmds
            if any(p["name"] == "NEXT" for p in cmd["parameters"])
        ]
        assert len(next_cmds) >= 1


class TestCodeGenerationPhase:
    """Stage 3: Verify code generation produces valid Java."""

    def _build_cics_ir(self, plugin, cobol_source):
        """Build a CicsIR from the fixture via enrichment."""
        ir = {"raw_source": cobol_source, "metadata": {}}
        plugin.enrich_ir(ir, {}, "QUEUEPGM")
        cics_ir_dict = ir["metadata"]["dialects"]["cics"]["cics_ir"]
        return CicsIR.from_dict(cics_ir_dict)

    def test_service_class_generated(self, plugin, generator, cobol_source):
        cics_ir = self._build_cics_ir(plugin, cobol_source)
        service_code = generator.generate_cics_service_class(cics_ir, "QueuepgmService")
        assert service_code is not None
        assert "class QueuepgmService" in service_code
        assert "@Service" in service_code

    def test_service_class_has_queue_dependency(self, plugin, generator, cobol_source):
        cics_ir = self._build_cics_ir(plugin, cobol_source)
        service_code = generator.generate_cics_service_class(cics_ir, "QueuepgmService")
        assert "CicsQueueService" in service_code
        assert "@Autowired" in service_code

    def test_queue_service_rendered(self, plugin, generator, cobol_source):
        cics_ir = self._build_cics_ir(plugin, cobol_source)
        config = {
            "cics_generation": {
                "generate_queue_service": True,
                "queue_max_bytes_per_queue": 0,
            }
        }
        queue_service = generator.generate_queue_service(cics_ir, config)
        assert queue_service is not None
        assert "@Service" in queue_service
        assert "CicsQueueService" in queue_service
        assert "writeTsQueue" in queue_service
        assert "readTsQueue" in queue_service
        assert "deleteTsQueue" in queue_service
        assert "writeTdQueue" in queue_service
        assert "readTdQueue" in queue_service
        assert "deleteTdQueue" in queue_service

    def test_queue_service_has_queue_name_constants(self, plugin, generator, cobol_source):
        cics_ir = self._build_cics_ir(plugin, cobol_source)
        config = {
            "cics_generation": {
                "generate_queue_service": True,
                "queue_max_bytes_per_queue": 0,
            }
        }
        queue_service = generator.generate_queue_service(cics_ir, config)
        assert "QUEUE_TESTQ" in queue_service
        assert "QUEUE_LOGTDQ" in queue_service

    def test_exception_classes_generated(self, generator):
        exceptions = generator.generate_cics_exception_classes()
        assert "CicsQueueException.java" in exceptions
        assert "QueueDataSerializer.java" in exceptions
        assert "CicsResponseCodes.java" in exceptions

        # Verify CicsQueueException content
        queue_exc = exceptions["CicsQueueException.java"]
        assert "extends CicsOperationException" in queue_exc
        assert "responseCode" in queue_exc
        assert "getResponseCode" in queue_exc

        # Verify QueueDataSerializer content
        serializer = exceptions["QueueDataSerializer.java"]
        assert "toBytes" in serializer
        assert "fromBytes" in serializer
        assert "StandardCharsets.UTF_8" in serializer

        # Verify CicsResponseCodes has queue error codes
        resp_codes = exceptions["CicsResponseCodes.java"]
        assert "QIDERR" in resp_codes
        assert "ITEMERR" in resp_codes
        assert "NOSPACE" in resp_codes
        assert "CicsQueueException" in resp_codes

    def test_queue_service_it_generated(self, plugin, generator, cobol_source):
        cics_ir = self._build_cics_ir(plugin, cobol_source)
        config = {
            "cics_generation": {
                "generate_queue_service": True,
                "queue_max_bytes_per_queue": 0,
            }
        }
        it_source = generator.generate_queue_service_it(cics_ir, config)
        assert it_source is not None
        assert "CicsQueueServiceIT" in it_source
        assert "Property 6" in it_source
        assert "Property 20" in it_source

    def test_queue_service_disabled_returns_none(self, plugin, generator, cobol_source):
        cics_ir = self._build_cics_ir(plugin, cobol_source)
        config = {
            "cics_generation": {
                "generate_queue_service": False,
                "queue_max_bytes_per_queue": 0,
            }
        }
        assert generator.generate_queue_service(cics_ir, config) is None
        assert generator.generate_queue_service_it(cics_ir, config) is None


class TestGeneratedJavaSyntax:
    """Verify generated Java has correct syntax markers (lightweight compile check)."""

    def _build_cics_ir(self, plugin, cobol_source):
        ir = {"raw_source": cobol_source, "metadata": {}}
        plugin.enrich_ir(ir, {}, "QUEUEPGM")
        cics_ir_dict = ir["metadata"]["dialects"]["cics"]["cics_ir"]
        return CicsIR.from_dict(cics_ir_dict)

    def test_queue_service_has_balanced_braces(self, plugin, generator, cobol_source):
        cics_ir = self._build_cics_ir(plugin, cobol_source)
        config = {"cics_generation": {"generate_queue_service": True, "queue_max_bytes_per_queue": 0}}
        source = generator.generate_queue_service(cics_ir, config)
        assert source.count("{") == source.count("}"), "Braces should be balanced"

    def test_queue_service_has_package_declaration(self, plugin, generator, cobol_source):
        cics_ir = self._build_cics_ir(plugin, cobol_source)
        config = {"cics_generation": {"generate_queue_service": True, "queue_max_bytes_per_queue": 0}}
        source = generator.generate_queue_service(cics_ir, config)
        assert source.startswith("package "), "Should start with package declaration"

    def test_exception_classes_have_balanced_braces(self, generator):
        exceptions = generator.generate_cics_exception_classes()
        for name, source in exceptions.items():
            assert source.count("{") == source.count("}"), (
                f"{name}: braces should be balanced"
            )
