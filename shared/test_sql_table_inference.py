"""Tests for sql_table_inference helpers."""

from shared.sql_table_inference import is_plausible_db2_table_name


def test_rejects_of():
    assert is_plausible_db2_table_name("OF") is False


def test_accepts_customer():
    assert is_plausible_db2_table_name("CUSTOMER") is True
    assert is_plausible_db2_table_name("ORDER_STATUS") is True


def test_accepts_single_letter_table_used_in_tests():
    assert is_plausible_db2_table_name("T") is True
