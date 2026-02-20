import pytest
from bs4 import BeautifulSoup
import sys
import os

# Add script dir to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from industry_scraper import parse_number

def test_parse_number():
    assert parse_number("₹ 10,000.50 Cr.") == 10000.5
    assert parse_number("12.5%") == 12.5
    assert parse_number("None") is None
    assert parse_number("") is None
    assert parse_number("500") == 500

def test_industry_list_parsing():
    html = """
    <table class="data-table">
        <thead><tr><th>Industry</th><th>No. Co.</th><th>Mkt Cap</th></tr></thead>
        <tbody>
            <tr>
                <td><a href="/market/IN01/">Agriculture</a></td>
                <td>10</td>
                <td>₹ 5,000 Cr.</td>
            </tr>
        </tbody>
    </table>
    """
    soup = BeautifulSoup(html, 'html.parser')
    table = soup.find('table', class_='data-table')
    rows = table.find_all('tr')[1:]
    
    ind_row = rows[0]
    cols = ind_row.find_all('td')
    link = cols[0].find('a')
    
    assert link.get_text(strip=True) == "Agriculture"
    assert "/market/IN01/" in link['href']
    assert parse_number(cols[1].get_text(strip=True)) == 10
    assert parse_number(cols[2].get_text(strip=True)) == 5000
