"""Tests for stock split adjustment logic in sync_technical_data.py."""

import os
import sys
import json
import pytest
from unittest.mock import patch, MagicMock
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sync_technical_data import adjust_data, get_splits


class TestAdjustData:
    """Tests for the split adjustment function."""

    def test_no_splits_returns_unchanged(self):
        rows = [{'t': '2024-01-01', 'o': 100, 'h': 110, 'l': 90, 'c': 105, 'v': 1000, 'd': 500}]
        result = adjust_data(rows, [])
        assert result == rows

    def test_none_splits_returns_unchanged(self):
        rows = [{'t': '2024-01-01', 'o': 100, 'h': 110, 'l': 90, 'c': 105, 'v': 1000}]
        result = adjust_data(rows, None)
        assert result == rows

    def test_2_for_1_split_adjusts_pre_split_data(self):
        rows = [
            {'t': '2024-01-01', 'o': 200, 'h': 220, 'l': 180, 'c': 210, 'v': 500, 'd': 100},
            {'t': '2024-06-01', 'o': 100, 'h': 110, 'l': 90, 'c': 105, 'v': 1000, 'd': 200},
        ]
        splits = [{'date': '2024-03-01', 'ratio': 2.0}]
        result = adjust_data(rows, splits)
        # Pre-split: price / 2, volume * 2, delivery * 2
        assert result[0]['o'] == 100.0
        assert result[0]['c'] == 105.0
        assert result[0]['v'] == 1000
        assert result[0]['d'] == 200
        # Post-split: unchanged
        assert result[1]['o'] == 100
        assert result[1]['c'] == 105
        assert result[1]['v'] == 1000
        assert result[1]['d'] == 200

    def test_10_for_1_split(self):
        rows = [{'t': '2023-01-01', 'o': 1000, 'h': 1100, 'l': 900, 'c': 1050, 'v': 100}]
        splits = [{'date': '2024-01-01', 'ratio': 10.0}]
        result = adjust_data(rows, splits)
        assert result[0]['c'] == 105.0
        assert result[0]['v'] == 1000

    def test_multiple_splits_compound(self):
        rows = [
            {'t': '2020-01-01', 'o': 400, 'h': 440, 'l': 360, 'c': 420, 'v': 100},
            {'t': '2022-01-01', 'o': 200, 'h': 220, 'l': 180, 'c': 210, 'v': 200},
            {'t': '2024-01-01', 'o': 100, 'h': 110, 'l': 90, 'c': 105, 'v': 400},
        ]
        splits = [
            {'date': '2021-01-01', 'ratio': 2.0},
            {'date': '2023-01-01', 'ratio': 2.0},
        ]
        result = adjust_data(rows, splits)
        # Before both splits: divide by 2*2=4
        assert result[0]['c'] == 105.0
        assert result[0]['v'] == 400
        # Between splits: divide by 2 (only the second split)
        assert result[1]['c'] == 105.0
        assert result[1]['v'] == 400
        # After both splits: unchanged
        assert result[2]['c'] == 105
        assert result[2]['v'] == 400

    def test_split_on_exact_date_not_adjusted(self):
        """Row on the split date itself should NOT be adjusted (row_date < split_date is false)."""
        rows = [{'t': '2024-03-01', 'o': 100, 'h': 110, 'l': 90, 'c': 105, 'v': 1000}]
        splits = [{'date': '2024-03-01', 'ratio': 2.0}]
        result = adjust_data(rows, splits)
        assert result[0]['c'] == 105  # Not divided

    def test_empty_rows(self):
        result = adjust_data([], [{'date': '2024-01-01', 'ratio': 2.0}])
        assert result == []

    def test_row_without_delivery(self):
        """Rows without 'd' key should still be adjusted correctly."""
        rows = [{'t': '2023-01-01', 'o': 200, 'h': 220, 'l': 180, 'c': 210, 'v': 500}]
        splits = [{'date': '2024-01-01', 'ratio': 2.0}]
        result = adjust_data(rows, splits)
        assert result[0]['c'] == 105.0
        assert result[0]['v'] == 1000
        assert 'd' not in result[0]


class TestGetSplitsCache:
    """Tests for cache behavior of get_splits."""

    def test_cached_data_returned_without_refresh(self):
        cache = {'TEST': {'last_fetch': datetime.now().timestamp(), 'splits': [{'date': '2024-01-01', 'ratio': 2.0}]}}
        result = get_splits('TEST', cache, allow_refresh=False)
        assert len(result) == 1
        assert result[0]['ratio'] == 2.0

    def test_missing_symbol_returns_empty_without_refresh(self):
        cache = {}
        result = get_splits('MISSING', cache, allow_refresh=False)
        assert result == []

    def test_fresh_cache_not_refetched(self):
        """Fresh cache (<7 days) should not trigger yfinance call even with allow_refresh=True."""
        cache = {'TEST': {'last_fetch': datetime.now().timestamp(), 'splits': [{'date': '2024-01-01', 'ratio': 5.0}]}}
        with patch('sync_technical_data.yf') as mock_yf:
            result = get_splits('TEST', cache, allow_refresh=True)
            mock_yf.Ticker.assert_not_called()
        assert result[0]['ratio'] == 5.0

    def test_expired_cache_refetched_when_allowed(self):
        """Expired cache (>7 days) should trigger yfinance call when allow_refresh=True."""
        old_timestamp = datetime.now().timestamp() - (8 * 24 * 3600)  # 8 days ago
        cache = {'TEST': {'last_fetch': old_timestamp, 'splits': []}}

        mock_splits = MagicMock()
        mock_splits.empty = True

        mock_ticker = MagicMock()
        mock_ticker.splits = mock_splits

        with patch('sync_technical_data.yf') as mock_yf:
            with patch('sync_technical_data.time'):  # Skip sleep
                mock_yf.Ticker.return_value = mock_ticker
                result = get_splits('TEST', cache, allow_refresh=True)
                mock_yf.Ticker.assert_called_once_with('TEST.NS')

    def test_expired_cache_not_refetched_when_not_allowed(self):
        """Expired cache should still be returned when allow_refresh=False."""
        old_timestamp = datetime.now().timestamp() - (30 * 24 * 3600)  # 30 days ago
        cache = {'TEST': {'last_fetch': old_timestamp, 'splits': [{'date': '2020-01-01', 'ratio': 3.0}]}}
        result = get_splits('TEST', cache, allow_refresh=False)
        assert len(result) == 1
        assert result[0]['ratio'] == 3.0
