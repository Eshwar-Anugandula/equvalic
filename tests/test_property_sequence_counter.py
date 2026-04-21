"""
Property-based test P15: Sequence counter monotonically increasing.

Generates random status update sequences and verifies:
1. After N sequential status updates, each update's sequence value is strictly
   greater than the previous.
2. The sequence counter is globally monotonically increasing across all programs.

Creates a temp wave_plan.json with programs, calls _update_status() multiple
times, reads the file after each update, and verifies sequence values are
increasing.

Validates: Requirements 9.1
"""

import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st


# --- Constants ---

VALID_STATUSES = ["IN_PROGRESS", "CONVERTED", "FAILED", "BLOCKED", "SKIPPED"]


# --- Strategies ---

program_count_st = st.integers(min_value=1, max_value=5)
update_count_st = st.integers(min_value=2, max_value=10)
status_st = st.sampled_from(VALID_STATUSES)


@st.composite
def status_update_sequence_st(draw):
    """
    Generate a wave plan with N programs and a sequence of M status updates
    targeting random programs with random statuses.
    """
    num_programs = draw(st.integers(min_value=1, max_value=5))
    num_updates = draw(st.integers(min_value=2, max_value=10))

    program_names = [f"PROG_{i:03d}" for i in range(num_programs)]

    # Generate a sequence of (program_name, status) updates
    updates = draw(
        st.lists(
            st.tuples(
                st.sampled_from(program_names),
                status_st,
            ),
            min_size=num_updates,
            max_size=num_updates,
        )
    )

    # Build a wave plan with all programs in a single wave
    wave_plan = {
        "project_id": "test_project",
        "created_at": "2024-01-01T00:00:00Z",
        "waves": [
            {
                "wave_id": "wave_1",
                "programs": [
                    {
                        "program_name": name,
                        "status": "PENDING",
                        "updated_at": None,
                        "sequence": 0,
                        "error_message": None,
                    }
                    for name in program_names
                ],
            }
        ],
    }

    return wave_plan, program_names, updates


@st.composite
def multi_wave_update_sequence_st(draw):
    """
    Generate a wave plan with programs across multiple waves and a sequence
    of status updates targeting programs in different waves.
    """
    num_waves = draw(st.integers(min_value=2, max_value=3))
    programs_per_wave = draw(st.integers(min_value=1, max_value=3))
    num_updates = draw(st.integers(min_value=3, max_value=8))

    all_program_names = []
    waves = []
    for w in range(num_waves):
        wave_programs = []
        for p in range(programs_per_wave):
            name = f"PROG_W{w}_P{p}"
            all_program_names.append(name)
            wave_programs.append({
                "program_name": name,
                "status": "PENDING",
                "updated_at": None,
                "sequence": 0,
                "error_message": None,
            })
        waves.append({
            "wave_id": f"wave_{w + 1}",
            "programs": wave_programs,
        })

    updates = draw(
        st.lists(
            st.tuples(
                st.sampled_from(all_program_names),
                status_st,
            ),
            min_size=num_updates,
            max_size=num_updates,
        )
    )

    wave_plan = {
        "project_id": "test_project",
        "created_at": "2024-01-01T00:00:00Z",
        "waves": waves,
    }

    return wave_plan, all_program_names, updates


# --- Helpers ---

def _create_consumer_with_wave_plan(wave_plan_data):
    """Create a WavePlanConsumer with a temp wave_plan.json."""
    tmp_dir = tempfile.mkdtemp()
    wave_plan_path = Path(tmp_dir) / "wave_plan.json"
    wave_plan_path.write_text(json.dumps(wave_plan_data, indent=2))

    from core.wave_plan_consumer import WavePlanConsumer

    consumer = WavePlanConsumer(
        wave_plan_path=str(wave_plan_path),
        artifacts_base_dir=tmp_dir,
        output_base_dir=tmp_dir,
        config_path=None,
        project_id="test_project",
    )
    return consumer, wave_plan_path


def _read_all_sequences(wave_plan_path):
    """Read all program sequences from the wave plan on disk."""
    data = json.loads(Path(wave_plan_path).read_text())
    sequences = {}
    for wave in data.get("waves", []):
        for prog in wave.get("programs", []):
            sequences[prog["program_name"]] = prog.get("sequence", 0)
    return sequences


def _get_max_sequence(wave_plan_path):
    """Get the maximum sequence value across all programs."""
    sequences = _read_all_sequences(wave_plan_path)
    return max(sequences.values()) if sequences else 0


# --- Property Tests ---

class TestSequenceCounterProperties:
    """P15: Sequence counter monotonically increasing property tests."""

    @given(data=status_update_sequence_st())
    @settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    def test_sequence_strictly_increasing_per_update(self, data):
        """
        **Validates: Requirements 9.1**

        Property 1: After N sequential status updates, each update's sequence
        value is strictly greater than the previous update's sequence value.
        """
        wave_plan_data, program_names, updates = data

        consumer, wave_plan_path = _create_consumer_with_wave_plan(wave_plan_data)

        previous_max_seq = 0

        with patch("core.wave_plan_consumer.emit_event"):
            for program_name, status in updates:
                consumer._update_status(program_name, status)

                # Read the updated sequence for this program
                current_max_seq = _get_max_sequence(wave_plan_path)

                assert current_max_seq > previous_max_seq, (
                    f"Sequence did not increase after updating {program_name} "
                    f"to {status}: previous_max={previous_max_seq}, "
                    f"current_max={current_max_seq}"
                )

                previous_max_seq = current_max_seq

    @given(data=multi_wave_update_sequence_st())
    @settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    def test_sequence_globally_monotonic_across_waves(self, data):
        """
        **Validates: Requirements 9.1**

        Property 2: The sequence counter is globally monotonically increasing
        across all programs in all waves. Each new status update gets a
        sequence value higher than any existing sequence in the entire plan.
        """
        wave_plan_data, all_program_names, updates = data

        consumer, wave_plan_path = _create_consumer_with_wave_plan(wave_plan_data)

        observed_sequences = []

        with patch("core.wave_plan_consumer.emit_event"):
            for program_name, status in updates:
                consumer._update_status(program_name, status)

                # Read the sequence assigned to the just-updated program
                all_seqs = _read_all_sequences(wave_plan_path)
                new_seq = all_seqs[program_name]

                observed_sequences.append(new_seq)

        # Verify the observed sequence of assigned values is strictly increasing
        for i in range(1, len(observed_sequences)):
            assert observed_sequences[i] > observed_sequences[i - 1], (
                f"Global sequence not monotonically increasing at update {i}: "
                f"seq[{i-1}]={observed_sequences[i-1]}, "
                f"seq[{i}]={observed_sequences[i]}. "
                f"Full sequence: {observed_sequences}"
            )
