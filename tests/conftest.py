"""Shared fixtures for the screener_scraper test suite."""

import os
import sys
import pytest

# Add parent directory to path so we can import modules
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture
def tmp_dir(tmp_path):
    """Provide a temporary directory for file-based tests."""
    return tmp_path



@pytest.fixture
def sample_html_results_page():
    """Sample HTML from screener.in results page with pagination and company tables."""
    return """
    <html>
    <body>
    <div class="flex-row">
        <a class="font-weight-500" href="/company/RELIANCE/consolidated/">Reliance Industries</a>
        <span>M.Cap: ₹18,50,000 Cr.</span>
    </div>
    <div class="responsive-holder">
        <table class="data-table">
            <tr><th>Metric</th><th>Dec_2025</th><th>Sep_2025</th><th>YOY</th></tr>
            <tr><td>Sales</td><td>₹2,35,000 Cr.</td><td>₹2,20,000 Cr.</td><td>⇡12.5%</td></tr>
            <tr><td>Net_profit</td><td>₹18,000 Cr.</td><td>₹16,500 Cr.</td><td>⇡9.1%</td></tr>
        </table>
    </div>
    <a href="?p=2&sme=nse">2</a>
    <a href="?p=3&sme=nse">3</a>
    </body>
    </html>
    """


@pytest.fixture
def sample_company_detail_html():
    """Sample HTML from a screener.in company detail page."""
    return """
    <html>
    <body>
    <ul id="top-ratios">
        <li>
            <span class="name">Market Cap</span>
            <span class="number">₹18,50,000 Cr.</span>
        </li>
        <li>
            <span class="name">Stock P/E</span>
            <span class="number">28.5</span>
        </li>
        <li>
            <span class="name">ROE</span>
            <span class="number">12.5 %</span>
        </li>
        <li>
            <span class="name">High / Low</span>
            <span class="number">339 / 199</span>
        </li>
    </ul>
    <section id="peers">
        <a title="Sector">Oil &amp; Gas</a>
        <a title="Industry">Refineries</a>
    </section>
    </body>
    </html>
    """
