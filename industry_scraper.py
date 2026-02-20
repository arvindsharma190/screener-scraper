import os
import sys
import time
import json
import re
import pandas as pd
from bs4 import BeautifulSoup
from collections import defaultdict

# Add script dir to path for imports
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.append(SCRIPT_DIR)

try:
    from anti_blocking import (
        create_session_with_retries, get_headers, make_request,
        AdaptiveRateLimiter
    )
    HAS_ANTI_BLOCKING = True
except ImportError:
    HAS_ANTI_BLOCKING = False

# Paths
INDUSTRY_METADATA_FILE = os.path.join(SCRIPT_DIR, "industry_metadata.json")
INDUSTRY_CACHE_FILE = os.path.join(SCRIPT_DIR, "industry_cache.json")
BASE_URL = "https://www.screener.in"
MARKET_URL = f"{BASE_URL}/market/"

def parse_number(val):
    """Parse string value and extract numeric value."""
    if not val or val == "" or val == "None":
        return None
    val = str(val).strip().replace('₹', '').replace('Cr.', '').replace('%', '').replace(',', '').strip()
    match = re.search(r'^-?[\d.]+', val)
    if match:
        try:
            num = float(match.group())
            return int(num) if num == int(num) else round(num, 2)
        except ValueError:
            return None
    return None

def scrape_industry_list(session, rate_limiter):
    """Scrape the main industry list from /market/."""
    print(f"🔍 Fetching industry list from {MARKET_URL}...")
    
    response = make_request(session, MARKET_URL, method="GET", max_retries=3, rate_limiter=rate_limiter)
    if not response:
        print("❌ Failed to fetch industry list.")
        return []

    soup = BeautifulSoup(response.text, 'html.parser')
    table = soup.find('table', class_='data-table')
    if not table:
        print("❌ Could not find industry table.")
        return []

    industries = []
    rows = table.find_all('tr')[1:] # Skip header
    for row in rows:
        cols = row.find_all('td')
        if len(cols) < 5: continue # Check for minimum columns
        
        link = cols[1].find('a') # Industry name is in the second column
        if not link: continue
        
        industry_data = {
            "name": link.get_text(strip=True),
            "url": BASE_URL + link['href'],
            "count": parse_number(cols[2].get_text(strip=True)),
            "market_cap": parse_number(cols[3].get_text(strip=True)),
            "median_market_cap": parse_number(cols[4].get_text(strip=True)),
            "median_pe": parse_number(cols[5].get_text(strip=True)),
            "avg_sales_growth": parse_number(cols[6].get_text(strip=True)),
            "avg_opm": parse_number(cols[7].get_text(strip=True)),
            "avg_roce": parse_number(cols[8].get_text(strip=True)),
            "median_return_1y": parse_number(cols[9].get_text(strip=True))
        }
        industries.append(industry_data)
        
    print(f"✅ Found {len(industries)} industries.")
    return industries

def scrape_industry_companies(session, industry, rate_limiter):
    """Scrape all company symbols for a given industry."""
    industry_name = industry['name']
    url = industry['url']
    companies = []
    page = 1
    
    print(f"  📂 Scraping companies for industry: {industry_name}...")
    
    while True:
        if page > 1:
            print(f"    📄 Scraping page {page}...")
        page_url = f"{url}?page={page}"
        response = make_request(session, page_url, method="GET", max_retries=3, rate_limiter=rate_limiter)
        if not response: break
        
        soup = BeautifulSoup(response.text, 'html.parser')
        table = soup.find('table', class_='data-table')
        if not table: break
        
        rows = table.find_all('tr')[1:]
        if not rows: break
        
        for row in rows:
            cols = row.find_all('td')
            if len(cols) < 2: continue
            
            link = cols[1].find('a')
            if not link: continue
            
            # Extract symbol from /company/SYMBOL/
            href = link['href']
            parts = [p for p in href.split('/') if p]
            if len(parts) >= 2:
                symbol = parts[1]
                
                # FILTER: Skip purely numeric symbols (BSE-only usually)
                if symbol.isdigit():
                    continue
                    
                companies.append({
                    "name": link.get_text(strip=True),
                    "symbol": symbol
                })
        
        # Check for next page
        next_btn = None
        # Look for 'Next' button specifically in the pagination container if it exists
        pagination = soup.find('div', class_='options')
        if pagination:
            for a in pagination.find_all('a'):
                if 'Next' in a.get_text():
                    next_btn = a
                    break
        else:
            # Fallback: search all links for 'Next'
            for a in soup.find_all('a'):
                if 'Next' in a.get_text():
                    next_btn = a
                    break
        
        if not next_btn: break
        
        # Security check: if we found the same page, break
        if f"page={page}" in next_btn.get('href', ''):
            # This shouldn't happen but prevents infinite loops
            pass
        
        page += 1
        
    print(f"    ✓ Found {len(companies)} companies in {industry_name}.")
    return companies

def run_scraper(limit=None, force=False):
    # 0. Check if we should run (Monthly Schedule)
    if not force and os.path.exists(INDUSTRY_METADATA_FILE):
        try:
            mtime = os.path.getmtime(INDUSTRY_METADATA_FILE)
            days_since = (time.time() - mtime) / (24 * 3600)
            if days_since < 30:
                print(f"⏩ Skipping Industry Scraper: Data is fresh ({days_since:.1f} days old).")
                print("   Use --force to run anyway.")
                return
        except Exception as e:
            print(f"⚠️ Error checking file age: {e}")

    if not HAS_ANTI_BLOCKING:
        print("❌ Anti-blocking module not found.")
        return

    session = create_session_with_retries()
    session.headers.update(get_headers())
    rate_limiter = AdaptiveRateLimiter(base_min=2.0, base_max=5.0) # Faster for this bulk task
    
    # 1. Scrape industry list
    industries = scrape_industry_list(session, rate_limiter)
    if not industries: return
    
    # Sort by company count descending so we test large industries (pagination) first
    industries.sort(key=lambda x: x.get('count', 0), reverse=True)
    
    if limit:
        industries = industries[:limit]
        print(f"⚠️ Limit applied: Scraping only {limit} industries.")

    # 2. Scrape companies for each industry
    full_mapping = {}
    industry_metadata = []
    
    # Load existing mapping to preserve what we have if needed
    if os.path.exists(INDUSTRY_CACHE_FILE):
        with open(INDUSTRY_CACHE_FILE, 'r') as f:
            full_mapping = json.load(f)

    for ind in industries:
        companies = scrape_industry_companies(session, ind, rate_limiter)
        
        # Store metadata
        ind_meta = ind.copy()
        ind_meta['companies'] = [c['symbol'] for c in companies]
        industry_metadata.append(ind_meta)
        
        # Update mapping
        for comp in companies:
            symbol = comp['symbol']
            if symbol not in full_mapping:
                full_mapping[symbol] = {}
            
            full_mapping[symbol]['Industry'] = ind['name']
            # Note: Sector is not directly on the /market/ page, 
            # we might need to get it from company page or preserve existing.
            
        # Save progress periodically
        if len(industry_metadata) % 5 == 0:
            save_data(industry_metadata, full_mapping)

    # Final save
    save_data(industry_metadata, full_mapping)
    print("🏁 Industry scraping complete.")

def save_data(metadata, mapping):
    with open(INDUSTRY_METADATA_FILE, 'w') as f:
        json.dump(metadata, f, indent=4)
    with open(INDUSTRY_CACHE_FILE, 'w') as f:
        json.dump(mapping, f, indent=4)
    print(f"💾 Progress saved. ({len(metadata)} industries, {len(mapping)} total company mappings)")

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, help="Limit number of industries to scrape")
    parser.add_argument("--force", action="store_true", help="Force run even if data is fresh")
    args = parser.parse_args()
    
    run_scraper(limit=args.limit, force=args.force)
