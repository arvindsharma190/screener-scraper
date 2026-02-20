"""Tests for parse_number and parse_growth from scraper.py."""

import pytest
from scraper import parse_number, parse_growth


class TestParseNumber:
    """Tests for the parse_number utility function."""

    def test_simple_integer(self):
        assert parse_number("100") == 100

    def test_simple_float(self):
        assert parse_number("12.34") == 12.34

    def test_negative_number(self):
        assert parse_number("-5.5") == -5.5

    def test_currency_symbol(self):
        assert parse_number("₹1,234") == 1234

    def test_crore_suffix(self):
        assert parse_number("₹18,50,000 Cr.") == 1850000

    def test_percentage_suffix(self):
        assert parse_number("12.5 %") == 12.5

    def test_commas_in_number(self):
        assert parse_number("1,23,456.78") == 123456.78

    def test_empty_string(self):
        assert parse_number("") is None

    def test_none_value(self):
        assert parse_number(None) is None

    def test_none_string(self):
        assert parse_number("None") is None

    def test_non_numeric_string(self):
        assert parse_number("abc") is None

    def test_whitespace_only(self):
        assert parse_number("   ") is None

    def test_leading_whitespace(self):
        assert parse_number("  42  ") == 42

    def test_integer_returned_for_whole_numbers(self):
        """parse_number should return int when float value equals int."""
        result = parse_number("100.0")
        assert result == 100
        assert isinstance(result, int)

    def test_float_rounded_to_2_decimals(self):
        result = parse_number("3.14159")
        assert result == 3.14

    def test_zero(self):
        assert parse_number("0") == 0

    def test_negative_integer(self):
        assert parse_number("-100") == -100


class TestParseGrowth:
    """Tests for the parse_growth utility function."""

    def test_positive_growth_arrow(self):
        result = parse_growth("⇡12.5%")
        assert result == 12.5

    def test_negative_growth_arrow(self):
        result = parse_growth("⇣8.3%")
        assert result == -8.3

    def test_none_input(self):
        assert parse_growth(None) is None

    def test_empty_string(self):
        assert parse_growth("") is None

    def test_no_number(self):
        assert parse_growth("⇡") is None

    def test_integer_growth(self):
        result = parse_growth("⇡25%")
        assert result == 25.0

    def test_negative_integer_growth(self):
        result = parse_growth("⇣100%")
        assert result == -100.0
