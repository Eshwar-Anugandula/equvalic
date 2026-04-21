"""Unit tests for PromptBuilder._render_performance_note (Task 8.3, R4.12)."""

import sys
from pathlib import Path

# Ensure the backend_conversion_engine package is importable
sys.path.insert(
    0, str(Path(__file__).resolve().parent.parent)
)

from utils.prompt_builder import PromptBuilder


class TestRenderPerformanceNote:
    """_render_performance_note returns note only for bulk UPDATEs."""

    def setup_method(self):
        self.pb = PromptBuilder()

    def test_bulk_returns_performance_note(self):
        result = self.pb._render_performance_note('bulk')
        assert result.startswith("**Performance note**:")
        assert "O(N)" in result
        assert "v1.4" in result

    def test_targeted_returns_empty_string(self):
        result = self.pb._render_performance_note('targeted')
        assert result == ""

    def test_empty_string_classification_returns_empty(self):
        result = self.pb._render_performance_note('')
        assert result == ""

    def test_arbitrary_string_returns_empty(self):
        result = self.pb._render_performance_note('unknown')
        assert result == ""

    def test_bulk_note_mentions_fetch_mutate_save(self):
        result = self.pb._render_performance_note('bulk')
        assert "fetch-mutate-save" in result

    def test_bulk_note_mentions_where_not_pk(self):
        result = self.pb._render_performance_note('bulk')
        assert "WHERE does not reference primary key" in result
