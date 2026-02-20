"""Regression tests for previously discovered and fixed bugs."""

import os
import pytest


class TestAbsolutePathRegression:
    """
    Regression test for the absolute vs relative path bug.

    Bug: The scraper was using relative paths (e.g., "quarterly_results.xlsx") which
    caused data fragmentation when run from different working directories. Each cwd
    would create its own file instead of updating the canonical one.

    Fix: All paths now use os.path.abspath relative to SCRIPT_DIR/PROJECT_DIR.
    See: ROOT_CAUSE_AND_FIX.md
    """

    def test_script_dir_is_absolute(self):
        from scraper import SCRIPT_DIR
        assert os.path.isabs(SCRIPT_DIR), f"SCRIPT_DIR should be absolute, got: {SCRIPT_DIR}"

    def test_project_dir_is_absolute(self):
        from scraper import PROJECT_DIR
        assert os.path.isabs(PROJECT_DIR), f"PROJECT_DIR should be absolute, got: {PROJECT_DIR}"

    def test_dashboard_file_is_absolute(self):
        from scraper import DASHBOARD_FILE
        assert os.path.isabs(DASHBOARD_FILE), f"DASHBOARD_FILE should be absolute, got: {DASHBOARD_FILE}"

    def test_master_file_is_absolute(self):
        from scraper import MASTER_FILE
        assert os.path.isabs(MASTER_FILE), f"MASTER_FILE should be absolute, got: {MASTER_FILE}"

    def test_download_dir_is_absolute(self):
        from scraper import DOWNLOAD_DIR
        assert os.path.isabs(DOWNLOAD_DIR), f"DOWNLOAD_DIR should be absolute, got: {DOWNLOAD_DIR}"

    def test_dashboard_and_master_same_file(self):
        """Dashboard and master should point to the same location to prevent data loss."""
        from scraper import DASHBOARD_FILE, MASTER_FILE
        assert DASHBOARD_FILE == MASTER_FILE


class TestDataMergeRegression:
    """
    Regression test for the missing data merge bug.

    Bug: Phase 3 merge was missing, causing companies from previous runs to be
    dropped when a new run found fewer companies. Only the newly scraped companies
    would appear in the output, losing historical data.

    Fix: Added Phase 3 merge step that preserves old companies not found in current run.
    See: SCRAPER_FIXES.md
    """

    def test_scraper_has_merge_phase(self):
        """Verify the merge logic exists in scraper.py source code."""
        import inspect
        from scraper import scrape_screener
        source = inspect.getsource(scrape_screener)
        # The Phase 3 merge should iterate existing_data and add missing companies
        assert "existing_data" in source, "scrape_screener should reference existing_data for merge"
        assert "company_name not in companies_data" in source, (
            "scrape_screener should check if old companies are missing from current run"
        )



class TestMarketCapFilterRegression:
    """
    Regression: Market cap filter must be applied to skip penny stocks.
    Threshold is 100 Cr.
    """

    def test_market_cap_threshold_exists(self):
        from scraper import MARKET_CAP_THRESHOLD
        assert MARKET_CAP_THRESHOLD == 500
