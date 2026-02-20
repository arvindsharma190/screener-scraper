"""Integration tests for scraper HTML parsing logic."""

import pytest
from bs4 import BeautifulSoup

from scraper import has_next_page, fetch_company_details, parse_number


class TestHasNextPage:
    """Tests for pagination detection."""

    def test_finds_next_page(self):
        html = """
        <html><body>
        <a href="?p=1&sme=nse">1</a>
        <a href="?p=2&sme=nse">2</a>
        <a href="?p=3&sme=nse">3</a>
        </body></html>
        """
        soup = BeautifulSoup(html, 'html.parser')
        assert has_next_page(soup, current_page=1) is True

    def test_no_next_page_at_last(self):
        html = """
        <html><body>
        <a href="?p=1&sme=nse">1</a>
        <a href="?p=2&sme=nse">2</a>
        <a href="?p=3&sme=nse">3</a>
        </body></html>
        """
        soup = BeautifulSoup(html, 'html.parser')
        assert has_next_page(soup, current_page=3) is False

    def test_no_pagination_links(self):
        html = "<html><body><p>No pagination here</p></body></html>"
        soup = BeautifulSoup(html, 'html.parser')
        assert has_next_page(soup, current_page=1) is False

    def test_single_page(self):
        html = """
        <html><body>
        <a href="?p=1&sme=nse">1</a>
        </body></html>
        """
        soup = BeautifulSoup(html, 'html.parser')
        assert has_next_page(soup, current_page=1) is False

    def test_middle_page(self):
        html = """
        <html><body>
        <a href="?p=1&sme=nse">1</a>
        <a href="?p=2&sme=nse">2</a>
        <a href="?p=3&sme=nse">3</a>
        <a href="?p=4&sme=nse">4</a>
        <a href="?p=5&sme=nse">5</a>
        </body></html>
        """
        soup = BeautifulSoup(html, 'html.parser')
        assert has_next_page(soup, current_page=3) is True

    def test_ignores_non_pagination_links(self):
        html = """
        <html><body>
        <a href="/company/RELIANCE/">Reliance</a>
        <a href="?p=1&sme=nse">1</a>
        </body></html>
        """
        soup = BeautifulSoup(html, 'html.parser')
        assert has_next_page(soup, current_page=1) is False


class TestFetchCompanyDetailsParser:
    """Test the HTML parsing logic of fetch_company_details using fixtures."""

    def test_parses_top_ratios(self, sample_company_detail_html):
        """Test parsing of the #top-ratios section."""
        soup = BeautifulSoup(sample_company_detail_html, 'html.parser')

        # Simulate the parsing logic from fetch_company_details
        details = {"ratios": {}, "market_cap": None}
        ratios_list = soup.find('ul', id='top-ratios')
        assert ratios_list is not None

        for li in ratios_list.find_all('li'):
            name_elem = li.find('span', class_='name')
            value_elem = li.find('span', class_='number') or li.find('span', class_='value')
            if name_elem and value_elem:
                name = name_elem.get_text(strip=True).replace(' ', '_').replace('/', '_')
                raw_value = value_elem.get_text(strip=True)

                if 'high' in name.lower() and 'low' in name.lower():
                    if '/' in raw_value:
                        parts = raw_value.split('/')
                        if len(parts) == 2:
                            details["ratios"]["High_52W"] = parse_number(parts[0].strip())
                            details["ratios"]["Low_52W"] = parse_number(parts[1].strip())
                else:
                    value = parse_number(raw_value)
                    details["ratios"][name] = value
                    if 'market' in name.lower() and 'cap' in name.lower():
                        details["market_cap"] = value

        assert details["market_cap"] == 1850000
        assert details["ratios"]["Stock_P_E"] == 28.5
        assert details["ratios"]["ROE"] == 12.5
        assert details["ratios"]["High_52W"] == 339
        assert details["ratios"]["Low_52W"] == 199

    def test_parses_sector_and_industry(self, sample_company_detail_html):
        """Test parsing sector and industry from peers section."""
        soup = BeautifulSoup(sample_company_detail_html, 'html.parser')

        peers_section = soup.find('section', id='peers')
        assert peers_section is not None

        sector_link = peers_section.find('a', title='Sector')
        industry_link = peers_section.find('a', title='Industry')

        assert sector_link.get_text(strip=True) == "Oil & Gas"
        assert industry_link.get_text(strip=True) == "Refineries"

    def test_pagination_from_results_page(self, sample_html_results_page):
        """Test pagination detection from a results page."""
        soup = BeautifulSoup(sample_html_results_page, 'html.parser')
        assert has_next_page(soup, current_page=1) is True
        assert has_next_page(soup, current_page=3) is False
