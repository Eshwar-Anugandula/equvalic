"""
Shared Copybook Detector — Phase 0 Enhancement

Detects copybooks referenced by 2+ programs in the current wave using
provenance maps from the CopybookAwarePreprocessor. Annotates IR fields
with `source_copybook` and `is_shared_copybook` for downstream Phase 3
shared DTO generation.

CRITICAL: CopybookAwarePreprocessor MUST run before ProLeap COPY statement
inlining. ProLeap dissolves copybook boundaries, making all provenance maps
empty if the order is reversed.

Requirements: 14.1, 14.2, 14.3, 14.5, 14.6
"""

import copy
import logging
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, List

logger = logging.getLogger(__name__)


@dataclass
class SharedCopybookResult:
    """Result of shared copybook detection across programs in a wave.

    Attributes:
        shared_copybooks: Mapping of copybook_name -> list of program names
                          that reference it (only copybooks with 2+ programs).
        annotated_irs:    Mapping of program_name -> IR dict with
                          `source_copybook` and `is_shared_copybook`
                          annotations stamped on each shared field.
    """
    shared_copybooks: Dict[str, List[str]] = field(default_factory=dict)
    annotated_irs: Dict[str, dict] = field(default_factory=dict)


class SharedCopybookDetector:
    """Detects copybooks shared across multiple programs in a wave.

    Uses provenance maps (program -> {field -> copybook}) produced by the
    CopybookAwarePreprocessor to identify copybooks referenced by 2+
    programs, then annotates IR fields accordingly.
    """

    def detect(
        self,
        provenance_maps: Dict[str, Dict[str, str]],
        ir_programs: Dict[str, dict],
    ) -> SharedCopybookResult:
        """Run shared copybook detection and IR annotation.

        Args:
            provenance_maps: program_name -> {field_name -> copybook_name}
            ir_programs:     program_name -> IR dict (with data_model.classes[].fields[])

        Returns:
            SharedCopybookResult with shared copybooks and annotated IRs.
        """
        if not provenance_maps:
            logger.warning(
                "Provenance maps absent — skipping shared copybook detection. "
                "Ensure CopybookAwarePreprocessor runs before ProLeap COPY inlining."
            )
            return SharedCopybookResult(
                shared_copybooks={},
                annotated_irs=dict(ir_programs),
            )

        # Step 1: Build copybook -> programs index
        copybook_to_programs: Dict[str, List[str]] = defaultdict(list)
        for program_name, field_map in provenance_maps.items():
            copybooks_in_program = set(field_map.values())
            for copybook_name in copybooks_in_program:
                if program_name not in copybook_to_programs[copybook_name]:
                    copybook_to_programs[copybook_name].append(program_name)

        # Step 2: Identify shared copybooks (referenced by 2+ programs)
        shared_copybooks: Dict[str, List[str]] = {
            cb: programs
            for cb, programs in copybook_to_programs.items()
            if len(programs) >= 2
        }

        if shared_copybooks:
            logger.info(
                "Detected %d shared copybook(s): %s",
                len(shared_copybooks),
                ", ".join(sorted(shared_copybooks.keys())),
            )
        else:
            logger.info("No shared copybooks detected in this wave.")

        # Step 3: Annotate IR fields with source_copybook and is_shared_copybook
        annotated_irs = self._annotate_irs(
            provenance_maps, ir_programs, shared_copybooks
        )

        return SharedCopybookResult(
            shared_copybooks=shared_copybooks,
            annotated_irs=annotated_irs,
        )

    def _annotate_irs(
        self,
        provenance_maps: Dict[str, Dict[str, str]],
        ir_programs: Dict[str, dict],
        shared_copybooks: Dict[str, List[str]],
    ) -> Dict[str, dict]:
        """Stamp source_copybook and is_shared_copybook on IR fields."""
        annotated: Dict[str, dict] = {}

        for program_name, ir_data in ir_programs.items():
            # Deep copy to avoid mutating the original IR
            ir_copy = copy.deepcopy(ir_data)
            field_map = provenance_maps.get(program_name, {})

            # Walk data_model.classes[].fields[] and annotate
            data_model = ir_copy.get("data_model", {})
            classes = data_model.get("classes", [])
            for cls in classes:
                for ir_field in cls.get("fields", []):
                    field_name = ir_field.get("name", "")
                    copybook_name = field_map.get(field_name)
                    if copybook_name:
                        ir_field["source_copybook"] = copybook_name
                        ir_field["is_shared_copybook"] = (
                            copybook_name in shared_copybooks
                        )

            annotated[program_name] = ir_copy

        return annotated
