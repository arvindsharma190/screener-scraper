"""Tests for anti_blocking.py."""

import pytest
from unittest.mock import patch, MagicMock

from anti_blocking import (
    get_headers,
    get_proxy_dict,
    create_session_with_retries,
    AdaptiveRateLimiter,
    USER_AGENTS,
)


class TestGetHeaders:

    def test_returns_dict(self):
        headers = get_headers()
        assert isinstance(headers, dict)

    def test_contains_user_agent(self):
        headers = get_headers()
        assert "User-Agent" in headers

    def test_custom_user_agent(self):
        headers = get_headers(user_agent="CustomBot/1.0")
        assert headers["User-Agent"] == "CustomBot/1.0"

    def test_random_user_agent_from_pool(self):
        headers = get_headers()
        assert headers["User-Agent"] in USER_AGENTS

    def test_contains_required_headers(self):
        headers = get_headers()
        required = ["Accept", "Accept-Language", "Accept-Encoding", "DNT", "Connection"]
        for key in required:
            assert key in headers, f"Missing header: {key}"


class TestGetProxyDict:

    def test_none_returns_none(self):
        assert get_proxy_dict(None) is None

    def test_empty_string_returns_none(self):
        assert get_proxy_dict("") is None

    def test_valid_proxy(self):
        result = get_proxy_dict("http://proxy.example.com:8080")
        assert result == {
            "http": "http://proxy.example.com:8080",
            "https": "http://proxy.example.com:8080",
        }


class TestCreateSessionWithRetries:

    def test_returns_session(self):
        session = create_session_with_retries()
        import requests
        assert isinstance(session, requests.Session)

    def test_proxies_are_empty(self):
        session = create_session_with_retries()
        assert session.proxies == {}

    def test_trust_env_disabled(self):
        session = create_session_with_retries()
        assert session.trust_env is False


class TestAdaptiveRateLimiter:

    def test_initial_state(self):
        # We need to mock load_state to avoid picking up the actual scraper_state.json
        with patch('anti_blocking.load_state', return_value={}):
            limiter = AdaptiveRateLimiter(base_min=2.0, base_max=5.0)
            assert limiter.current_min == 2.0
            assert limiter.current_max == 5.0
            assert limiter.backoff_count == 0

    @patch('anti_blocking.time.sleep')
    def test_wait_calls_sleep(self, mock_sleep):
        limiter = AdaptiveRateLimiter(base_min=1.0, base_max=1.0)
        limiter.wait()
        mock_sleep.assert_called_once()
        # Should sleep at least 0.5s (1.0 + jitter[-0.5, 0.5], min 1.0)
        call_val = mock_sleep.call_args[0][0]
        assert call_val >= 0.5

    @patch('anti_blocking.time.sleep')
    @patch('anti_blocking.load_state', return_value={})
    @patch('anti_blocking.save_state')
    def test_handle_throttle_increases_delay(self, mock_save, mock_load, mock_sleep):
        limiter = AdaptiveRateLimiter(base_min=2.0, base_max=5.0, backoff_multiplier=1.5)
        limiter.handle_throttle()
        assert limiter.backoff_count == 1
        assert limiter.current_min == 2.0 * 1.5
        assert limiter.current_max == 5.0 * 1.5

    def test_handle_success_decreases_backoff(self):
        limiter = AdaptiveRateLimiter(base_min=2.0, base_max=5.0, backoff_multiplier=1.5)
        limiter.backoff_count = 2
        limiter.current_min = 2.0 * 1.5 ** 2
        limiter.current_max = 5.0 * 1.5 ** 2
        limiter.handle_success()
        assert limiter.backoff_count == 1
        assert limiter.current_min == pytest.approx(2.0 * 1.5)

    def test_handle_success_no_negative_backoff(self):
        limiter = AdaptiveRateLimiter(base_min=2.0, base_max=5.0)
        limiter.handle_success()  # backoff_count is 0, should stay 0
        assert limiter.backoff_count == 0

    @patch('anti_blocking.time.sleep')
    @patch('anti_blocking.load_state', return_value={})
    @patch('anti_blocking.save_state')
    def test_throttle_caps_at_5(self, mock_save, mock_load, mock_sleep):
        limiter = AdaptiveRateLimiter(base_min=2.0, base_max=5.0, backoff_multiplier=1.5)
        for _ in range(10):
            limiter.handle_throttle()
        # Backoff count increases but cap is 4 for delay calculation in the new logic
        expected_min = 2.0 * (1.5 ** 4)
        assert limiter.current_min == pytest.approx(expected_min)
