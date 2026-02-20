import requests
from bs4 import BeautifulSoup
import csv
import sys
import os
import time
import random
import re
from collections import defaultdict
import pandas as pd
from datetime import datetime, timedelta

# Import anti-blocking measures
from anti_blocking import (
    AdaptiveRateLimiter,
    get_headers,
    create_session_with_retries,
    make_request,
    get_proxy_dict,
    print_request_stats,
    save_session_cookies,
    BASE_MIN_DELAY,
    BASE_MAX_DELAY,
)

# Configuration
LOGIN_URL = "https://www.screener.in/login/"
RESULTS_URL = "https://www.screener.in/results/latest/?sme=nse"  # Filter for NSE-listed companies only
BASE_URL = "https://www.screener.in"

# CRITICAL FIX: Use absolute paths based on script location, not relative paths
# This ensures the scraper always saves to the same location regardless of current working directory
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))  # /Users/arvindsharma/Development/screener_scraper/
PROJECT_DIR = os.path.dirname(SCRIPT_DIR)  # /Users/arvindsharma/Development/
DOWNLOAD_DIR = os.path.join(PROJECT_DIR, "downloads")
# UNIFIED FILE PATH: Both scripts should look in the SAME place
MASTER_FILE = os.path.join(SCRIPT_DIR, "quarterly_results.xlsx") 
DASHBOARD_FILE = MASTER_FILE

# Credentials from environment variables (recommended: set env vars, don't use hardcoded values)
# To set: export SCREENER_USERNAME="your_email" && export SCREENER_PASSWORD="your_password"
USERNAME = os.environ.get("SCREENER_USERNAME", "arvindsharma190@gmail.com")
PASSWORD = os.environ.get("SCREENER_PASSWORD", "Qwerty$12")

# Optional proxy configuration (set SCREENER_PROXY env var if needed)
PROXY_URL = os.environ.get("SCREENER_PROXY", None)

# Rate limiting configuration - Using values from anti_blocking module
# These are now 10-25 seconds (much more conservative)
MIN_DELAY = BASE_MIN_DELAY
MAX_DELAY = BASE_MAX_DELAY

# Smart update configuration
TEST_MODE = False
MAX_TEST_COMPANIES = 10
MARKET_CAP_THRESHOLD = 500 # Only process companies >= 500 Cr
EXCEL_CACHE_DAYS = 60 # Cache Excel files for 60 days, re-download if older

def rate_limit(rate_limiter=None):
    """Add random delay between requests to avoid IP blocking."""
    if rate_limiter:
        rate_limiter.wait()
    else:
        delay = random.uniform(MIN_DELAY, MAX_DELAY)
        jitter = random.uniform(-0.1, 0.1)
        time.sleep(max(0.1, delay + jitter))

def is_file_stale(file_path, days_threshold=EXCEL_CACHE_DAYS):
    """
    Check if a file is older than the specified number of days.
    Returns True if file is stale, False if recent or doesn't exist.
    """
    if not os.path.exists(file_path):
        return True  # File doesn't exist, so it's "stale"

    file_mtime = os.path.getmtime(file_path)
    file_age_days = (time.time() - file_mtime) / (24 * 3600)

    return file_age_days > days_threshold

def has_next_page(soup, current_page):
    """
    Check if there's a next page by looking at pagination links.
    Only considers links that have 'p=' parameter (actual pagination links).
    """
    next_page = current_page + 1
    next_page_str = str(next_page)

    # Look for all links that contain the 'p=' parameter (actual pagination)
    pagination_links = soup.find_all('a', href=re.compile(r'[?&]p=\d+'))

    # Extract page numbers ONLY from pagination links
    page_numbers = []
    next_page_exists = False

    for link in pagination_links:
        href = link.get('href', '')

        # Extract page number from p= parameter
        match = re.search(r'[?&]p=(\d+)', href)
        if match:
            try:
                page_num = int(match.group(1))
                page_numbers.append(page_num)
                if page_num == next_page:
                    next_page_exists = True
            except ValueError:
                pass

    # Remove duplicates and sort
    page_numbers = sorted(list(set(page_numbers)))

    # Log pagination info for debugging
    if page_numbers:
        max_page = max(page_numbers)
        has_more = next_page <= max_page
        print(f"    [DEBUG] Pagination: Current={current_page}, Found pages={page_numbers}, Max={max_page}, Next exists={has_more}")
        return has_more
    elif next_page_exists:
        print(f"    [DEBUG] Found direct link to page {next_page}")
        return True
    else:
        print(f"    [DEBUG] No pagination info found, assuming end of results")
        return False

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

def parse_growth(val):
    """Parse growth indicator (arrows) to +/- numeric value."""
    if not val:
        return None
    val = str(val).strip()
    is_negative = '⇣' in val
    match = re.search(r'(\d+\.?\d*)', val)
    if match:
        try:
            num = float(match.group(1))
            return -num if is_negative else num
        except ValueError:
            pass
    return None

def fetch_company_details(session, company_url, rate_limiter=None):
    """Fetch metrics from company detail page with anti-blocking measures."""
    details = {"ratios": {}, "market_cap": None}
    try:
        # Use anti-blocking request function
        response = make_request(session, company_url, method="GET", max_retries=3, rate_limiter=rate_limiter, is_detail_page=True)
        if response is None:
            return details
        response.raise_for_status()
    except requests.RequestException:
        return details

    soup = BeautifulSoup(response.text, 'html.parser')

    # 1. Parse #top-ratios section (primary metrics)
    ratios_list = soup.find('ul', id='top-ratios')
    if ratios_list:
        for li in ratios_list.find_all('li'):
            name_elem = li.find('span', class_='name')
            value_elem = li.find('span', class_='number') or li.find('span', class_='value')
            if name_elem and value_elem:
                name = name_elem.get_text(strip=True).replace(' ', '_').replace('/', '_')
                raw_value = value_elem.get_text(strip=True)

                # Special handling for High / Low (contains two values like "339 / 199")
                # This is 52-WEEK high/low from the web page
                if 'high' in name.lower() and 'low' in name.lower():
                    if '/' in raw_value:
                        parts = raw_value.split('/')
                        if len(parts) == 2:
                            details["ratios"]["High_52W"] = parse_number(parts[0].strip())
                            details["ratios"]["Low_52W"] = parse_number(parts[1].strip())
                    details["ratios"][name] = parse_number(raw_value)  # Keep original too
                else:
                    value = parse_number(raw_value)
                    details["ratios"][name] = value

                    # Capture Market Cap if found
                    if 'market' in name.lower() and 'cap' in name.lower():
                        details["market_cap"] = value

    # 2. Parse additionally company ratios from the page (extended metrics)
    # These may be in different sections or tables on the page

    # Look for ratio rows in various formats
    ratio_mappings = {
        'price to book': 'Price_to_Book',
        'price to book value': 'Price_to_Book',
        'p/b': 'Price_to_Book',
        'pb ratio': 'Price_to_Book',
        'pledged': 'Pledged_Percentage',
        'pledged percentage': 'Pledged_Percentage',
        'promoter pledged': 'Pledged_Percentage',
        'return on assets': 'Return_on_Assets',
        'roa': 'Return_on_Assets',
        'target': 'Target_Upside',
        'target price': 'Target_Upside',
        'upside': 'Target_Upside',
        'face value': 'Face_Value',
        'high price': 'High_Price',
        'debt to equity': 'Debt_to_Equity',
        'stock p/e': 'Stock_P_E',
        'dividend yield': 'Dividend_Yield',
        'roce': 'ROCE',
        'roe': 'ROE'
    }

    # Search in all list items and table cells for these metrics
    all_elements = soup.find_all(['li', 'tr', 'div'])
    for elem in all_elements:
        text = elem.get_text(strip=True).lower()
        for search_term, field_name in ratio_mappings.items():
            if search_term in text and field_name not in details["ratios"]:
                # Try to find a number in this element
                number_elem = elem.find('span', class_='number') or elem.find('span', class_='value')
                if number_elem:
                    val = parse_number(number_elem.get_text(strip=True))
                    if val is not None:
                        details["ratios"][field_name] = val
                        break
                else:
                    # Try to extract number from the text itself
                    match = re.search(r'(\d+\.?\d*)\s*%?', text)
                    if match:
                        val = parse_number(match.group(1))
                        if val is not None:
                            details["ratios"][field_name] = val
                            break

    # 2. Parse Sector and Industry - DISABLED (Way 1 Remove)
    # User requested to remove this extraction method in favor of industry_scraper.py (Way 2)
    # sector_found = False
    # industry_found = False

    # # NEW: First check in the 'Peer comparison' section (section#peers) - most specific
    # peers_section = soup.find('section', id='peers')
    # if peers_section:
    #     # Sector
    #     sector_link = peers_section.find('a', title='Sector')
    #     if sector_link:
    #         details["ratios"]["Sector"] = sector_link.get_text(strip=True)
    #         sector_found = True
        
    #     # Industry
    #     industry_link = peers_section.find('a', title='Industry')
    #     if industry_link:
    #         details["ratios"]["Industry"] = industry_link.get_text(strip=True)
    #         industry_found = True

    # # METHOD 1: Look for links with title attribute anywhere (fallback)
    # if not sector_found:
    #     sector_link = soup.find('a', title='Sector')
    #     if sector_link:
    #         details["ratios"]["Sector"] = sector_link.get_text(strip=True)
    #         sector_found = True
    
    # if not industry_found:
    #     industry_link = soup.find('a', title='Industry')
    #     if industry_link:
    #         details["ratios"]["Industry"] = industry_link.get_text(strip=True)
    #         industry_found = True

    # # METHOD 2: Search all links for sector/industry URLs
    # if not (sector_found and industry_found):
    #     all_links = soup.find_all('a', href=True)
    #     for link in all_links:
    #         link_text = link.get_text(strip=True).strip()
    #         link_href = link.get('href', '').lower()

    #         # Skip empty or too-long text (likely not sector/industry names)
    #         if not link_text or len(link_text) > 150:
    #             continue

    #         # Check for sector links
    #         if not sector_found and '/sector/' in link_href:
    #             # Make sure it's not industry
    #             if '/industry/' not in link_href:
    #                 details["ratios"]["Sector"] = link_text
    #                 sector_found = True

    #         # Check for industry links
    #         if not industry_found and '/industry/' in link_href:
    #             details["ratios"]["Industry"] = link_text
    #             industry_found = True

    #         if sector_found and industry_found:
    #             break

    # # METHOD 3: Search for breadcrumb/nav elements
    # if not (sector_found and industry_found):
    #     nav = soup.find('nav') or soup.find('div', class_=lambda x: x and 'breadcrumb' in x.lower())
    #     if nav:
    #         nav_links = nav.find_all('a', href=True)
    #         for link in nav_links:
    #             link_text = link.get_text(strip=True)
    #             link_href = link.get('href', '').lower()

    #             if not sector_found and '/sector/' in link_href and '/industry/' not in link_href:
    #                 details["ratios"]["Sector"] = link_text
    #                 sector_found = True

    #             if not industry_found and '/industry/' in link_href:
    #                 details["ratios"]["Industry"] = link_text
    #                 industry_found = True

    return details

def download_company_excel(session, company_url, symbol):
    """
    Download the official Excel file for a company.
    Expected symbol is something like RELIANCE or TCS.
    """
    try:
        # 1. Get company page to find CSRF and potentially the export URL with ID
        response = session.get(company_url)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, 'html.parser')
        
        # Find the export button which has the company specific export URL in formaction
        export_btn = soup.find('button', {'aria-label': 'Export to Excel'})
        if not export_btn or not export_btn.has_attr('formaction'):
            print(f"    Warning: Export button not found for {symbol}")
            return False
            
        export_url = BASE_URL + export_btn['formaction']
        
        # Get CSRF token for the POST request
        csrf_token = soup.find('input', {'name': 'csrfmiddlewaretoken'})['value']
        
        # 2. Perform the POST request to trigger download
        # Referring to the company page is often required
        headers = {'Referer': company_url}
        data = {'csrfmiddlewaretoken': csrf_token}
        
        excel_response = session.post(export_url, data=data, headers=headers)
        excel_response.raise_for_status()
        
        # 3. Save the file
        file_path = os.path.join(DOWNLOAD_DIR, f"{symbol}.xlsx")
        with open(file_path, 'wb') as f:
            f.write(excel_response.content)
            
        print(f"    Downloaded Excel: {file_path}")
        return True
        
    except Exception as e:
        print(f"    Error downloading Excel for {symbol}: {e}")
        return False

def create_excel_dashboard(companies_data, output_file):
    """Create a formatted Excel file with a data sheet and a dashboard."""
    print(f"Creating Excel dashboard: {output_file}")
    
    # 1. Prepare Raw Data DataFrame
    all_rows = []
    all_metrics = set()
    for company, info in companies_data.items():
        sym = info.get("symbol")
        row = {"Company": company, "Symbol": sym, "Url": info.get("url")}
        row.update(info["data"])
        all_rows.append(row)
        all_metrics.update(info["data"].keys())
    
    if not all_rows:
        print("    Warning: No data to create dashboard.")
        return

    df = pd.DataFrame(all_rows)
    
    # Organize columns
    fundamental_cols = [
        'Symbol', 'Url',
        'Sector', 'Industry', 'Market_Cap', 'Current_Price',
        'Stock_P_E', 'Book_Value', 'Dividend_Yield', 'ROE', 'ROCE', 'Face_Value', 
        'Debt_to_Equity', 'Price_to_Book', 'Pledged_Percentage', 'High_Price', 
        'Low_Price', 'Target_Upside', 'Return_on_Assets', 'High_52W', 'Low_52W'
    ]
    actual_fundamentals = [c for c in fundamental_cols if c in df.columns]
    
    metric_order = ['Sales', 'EBIDT', 'Net_profit', 'EPS', 'Depreciation', 'Other_Income', 'PBT']
    date_order = ['Dec_2025', 'Sep_2025', 'Dec_2024', 'YOY']
    ordered_quarterly = []
    for m in metric_order:
        for d in date_order:
            col = f"{m}_{d}"
            if col in df.columns:
                ordered_quarterly.append(col)
                
    remaining = sorted(list(set(df.columns) - set(['Company']) - set(actual_fundamentals) - set(ordered_quarterly)))
    df = df[['Company'] + actual_fundamentals + ordered_quarterly + remaining]
    
    # 2. Write to Excel with XlsxWriter engine
    with pd.ExcelWriter(output_file, engine='xlsxwriter') as writer:
        # Sheet 1: Raw Data
        df.to_excel(writer, sheet_name='Raw Data', index=False)
        workbook = writer.book
        worksheet_data = writer.sheets['Raw Data']
        
        # Formats
        header_format = workbook.add_format({'bold': True, 'bg_color': '#D3D3D3', 'border': 1})
        num_format = workbook.add_format({'num_format': '#,##0.00'})
        pct_format = workbook.add_format({'num_format': '0.0', 'font_color': '#006100'})
        neg_pct_format = workbook.add_format({'num_format': '0.0', 'font_color': '#9C0006'})
        
        # Apply header format
        for col_num, value in enumerate(df.columns.values):
            worksheet_data.write(0, col_num, value, header_format)
            worksheet_data.set_column(col_num, col_num, 15)

        # Sheet 2: Dashboard
        worksheet_dash = workbook.add_worksheet('Dashboard')
        
        # Write Title
        title_format = workbook.add_format({'bold': True, 'size': 16, 'font_color': '#2E5090'})
        worksheet_dash.write('B2', 'Stock Analysis Dashboard', title_format)
        worksheet_dash.write('B3', f'Generated on: {time.strftime("%Y-%m-%d %H:%M")}')
        
        # Freeze panes
        worksheet_data.freeze_panes(1, 1)
            
    print(f"Excel dashboard saved successfully.")

def scrape_screener():
    # Print file locations for transparency and debugging
    print("\n" + "=" * 80)
    print("SCRAPER CONFIGURATION - FILE LOCATIONS:")
    print("=" * 80)
    print(f"Script location: {os.path.abspath(__file__)}")
    print(f"Project directory: {PROJECT_DIR}")
    print(f"Downloads directory: {DOWNLOAD_DIR}")
    print(f"Dashboard output file: {DASHBOARD_FILE}")
    print(f"Existing master file: {MASTER_FILE}")
    print("=" * 80 + "\n")
    
    # Ensure download directory exists
    if not os.path.exists(DOWNLOAD_DIR):
        os.makedirs(DOWNLOAD_DIR)

    # Try to load existing results for incremental support
    existing_data = {}
    # Use absolute path to dashboard file
    if os.path.exists(MASTER_FILE):
        try:
            print(f"Loading existing data from {MASTER_FILE} for incremental processing...")
            df_existing = pd.read_excel(MASTER_FILE, sheet_name='Raw Data')
            # Use Company name as key
            for _, row in df_existing.iterrows():
                comp_name = str(row.get('Company', '')).strip()
                if comp_name:
                    existing_data[comp_name] = row.to_dict()
            print(f"Found {len(existing_data)} existing companies.")
        except Exception as e:
            print(f"Warning: Could not load existing data: {e}")

    # Create session with anti-blocking measures
    session = create_session_with_retries(timeout=10, max_retries=3)
    session.headers.update(get_headers())
    session.headers.update({"Referer": BASE_URL})

    # Initialize adaptive rate limiter
    rate_limiter = AdaptiveRateLimiter(base_min=MIN_DELAY, base_max=MAX_DELAY, backoff_multiplier=1.5)

    # Set proxy if configured
    if PROXY_URL:
        session.proxies.update(get_proxy_dict(PROXY_URL))
        print(f"✓ Using proxy: {PROXY_URL}")

    # 1. Login
    print("🔐 Logging in...")
    try:
        rate_limit(rate_limiter)
        r = make_request(session, LOGIN_URL, method="GET", max_retries=3, rate_limiter=rate_limiter)
        if r is None:
            print("❌ Login failed - could not fetch login page")
            return

        soup = BeautifulSoup(r.text, 'html.parser')
        csrf = soup.find('input', {'name': 'csrfmiddlewaretoken'})['value']

        rate_limit(rate_limiter)
        r = make_request(
            session, LOGIN_URL, method="POST",
            data={"username": USERNAME, "password": PASSWORD, "csrfmiddlewaretoken": csrf, "next": ""},
            headers={"Referer": LOGIN_URL},
            max_retries=3,
            rate_limiter=rate_limiter
        )
        if r is None:
            print("❌ Login failed - authentication failed")
            return

        print("✓ Logged in successfully")
    except Exception as e:
        print(f"❌ Login error: {e}")
        return

    # 2. Phase 1: Collect Quarterly data - Scan ALL NSE companies with published results
    print("=" * 80)
    print("PHASE 1: Scanning ALL NSE companies with published quarterly results")
    print("=" * 80)
    companies_data = defaultdict(lambda: {"url": None, "symbol": None, "data": {}})
    company_count = 0
    skipped_count = 0
    duplicate_names = {}  # Track duplicate company names across pages
    page = 1

    while True:
        print(f"\n>>> Fetching Page {page} from Screener.in/results/latest/?p={page}&sme=nse")
        try:
            rate_limit(rate_limiter)
            r = make_request(session, f"{RESULTS_URL}&p={page}", method="GET", max_retries=3, rate_limiter=rate_limiter)
            if r is None:
                print(f"    ⚠️  Could not fetch page {page} - possibly IP blocked or rate limited")
                break

            soup = BeautifulSoup(r.text, 'html.parser')
            tables = soup.find_all('table', class_='data-table')
            if not tables:
                print(f"    No more results found. Reached end of pages.")
                break

            page_companies = 0
            for table in tables:
                header_div = table.find_parent('div', class_='responsive-holder').find_previous_sibling('div', class_='flex-row')
                link = header_div.find('a', class_='font-weight-500')
                name = link.get_text(strip=True)
                href = link['href']

                # Extract symbol from URL: /company/SYMBOL/ or /company/SYMBOL/consolidated/
                parts = [p for p in href.split('/') if p]
                symbol = parts[1] # company is parts[0], SYMBOL is parts[1]

                # All companies from NSE filter are guaranteed to be NSE-listed
                # (Note: RESULTS_URL already filters by sme=nse parameter)

                # MARKET CAP FILTER: Get M.Cap from header and skip < threshold
                mcap_val = None
                header_text = header_div.get_text()

                # Try to extract ratios from header (Format: Name | Price: 100 | P/E: 20 | M.Cap: 500)
                # Map Screener names to our keys
                header_regex_map = {
                    "Market_Cap": r'M[\.]*\s*Cap[:\.]?\s*₹?\s*([\d,.]+)',
                    "Current_Price": r'Price[:\.]?\s*₹?\s*([\d,.]+)',
                    "Stock_P_E": r'P/E[:\.]?\s*([\d,.]+)',
                    "Dividend_Yield": r'Yield[:\.]?\s*([\d,.]+)',
                    "ROE": r'ROE[:\.]?\s*([\d,.]+)',
                    "ROCE": r'ROCE[:\.]?\s*([\d,.]+)',
                    "Book_Value": r'Book\s*Value[:\.]?\s*₹?\s*([\d,.]+)',
                    "Face_Value": r'Face\s*Value[:\.]?\s*([\d,.]+)'
                }
                
                header_ratios = {}
                for key, pattern in header_regex_map.items():
                    match = re.search(pattern, header_text, re.IGNORECASE)
                    if match:
                        try:
                            val = float(match.group(1).replace(',', ''))
                            header_ratios[key] = val
                            if key == "Market_Cap": mcap_val = val
                        except:
                            pass


                # If header extraction failed, fetch from company details page
                if mcap_val is None:
                    try:
                        company_url = BASE_URL + href
                        details = fetch_company_details(session, company_url, rate_limiter)
                        mcap_val = details.get("market_cap")
                    except:
                        pass

                # Check if we got market cap value
                if mcap_val is None:
                    print(f"    Skipping {name}: Could not extract Market Cap from header or company page")
                    continue

                # Check threshold - skip penny stocks (Market Cap < 100 Cr)
                if mcap_val < MARKET_CAP_THRESHOLD:
                    print(f"    Skipping {name}: M.Cap {mcap_val} Cr < {MARKET_CAP_THRESHOLD} Cr threshold")
                    continue

                # Both filters passed - NOW add to dataset
                # Check if this company already exists (duplicate)
                if name in companies_data:
                    if companies_data[name]["symbol"] == symbol:
                        # Same company on different page - skip
                        print(f"    [DUPLICATE] {name} ({symbol}) already found. Skipping duplicate.")
                        if name not in duplicate_names:
                            duplicate_names[name] = []
                        duplicate_names[name].append((page, symbol))
                        skipped_count += 1
                        page_companies += 1
                        continue
                    else:
                        # Different symbol, same name - likely different company with same name
                        print(f"    [DIFFERENT_SYMBOL] {name} has symbol {symbol}, but previously {companies_data[name]['symbol']}")

                companies_data[name]["url"] = BASE_URL + href
                companies_data[name]["symbol"] = symbol
                
                # Add all ratios found in header
                for k, v in header_ratios.items():
                    companies_data[name]["data"][k] = v

                headers = [th.get_text(strip=True) for th in table.find_all('th')]
                for row in table.find_all('tr'):
                    cols = row.find_all(['td', 'th'])
                    row_data = [c.get_text(strip=True) for c in cols]
                    if not row_data or row_data == headers: continue
                    metric = row_data[0].replace(' ', '_')
                    for i, val in enumerate(row_data[1:]):
                        col = f"{metric}_{headers[i+1].replace(' ', '_')}"
                        companies_data[name]["data"][col] = parse_growth(val) if 'YOY' in col else parse_number(val)

                company_count += 1
                page_companies += 1
                if TEST_MODE and company_count >= MAX_TEST_COMPANIES: break

            # Debug: Show cumulative count
            unique_count = len(companies_data)
            print(f"    [Cumulative] Page {page}: {page_companies} processed, {unique_count} unique companies so far (company_count metric: {company_count})")

            # Print page summary
            print(f"    ✓ Page {page}: {page_companies} companies meet criteria (NSE + Market Cap >= {MARKET_CAP_THRESHOLD} Cr)")

            if (TEST_MODE and company_count >= MAX_TEST_COMPANIES):
                print(f"TEST_MODE: Stopping after {company_count} companies")
                break

            # Optimization: Early Exit Strategy
            # If the last company on this page already exists in our database, 
            # and since the results are sorted by "Latest", we can assume subsequent pages are also done.
            if page_companies > 0:
                # Get the last added company from this page
                # We need to find the company that was just processed
                # iterate backwards through companies_data to find one from this batch
                last_company_name = None
                for name, info in reversed(list(companies_data.items())):
                    if info.get("symbol"): # Valid entry
                        last_company_name = name
                        break
                
                if last_company_name and last_company_name in existing_data:
                     # Verify it's not just a coincidence (maybe check one more?)
                     # For now, simplest logic: if we hit known data, we stop.
                     print(f"\n✓ Stopping early: Reached '{last_company_name}' which is already in database.")
                     print("  Assuming all subsequent pages contain older data.")
                     break

            # Check if there's a next page
            if not has_next_page(soup, page):
                print(f"\n✓ SCAN COMPLETE: All pages processed. No more results.")
                break

            page += 1
            rate_limit()
        except Exception as e:
            print(f"✗ Error on page {page}: {e}")
            break

    print(f"\n{'=' * 80}")
    print(f"PHASE 1 SUMMARY:")
    print(f"  ✓ Metrics found: {company_count}")
    print(f"  ✓ Unique companies: {len(companies_data)}")
    print(f"  ⟳ Duplicate entries (same company on multiple pages): {skipped_count}")

    if duplicate_names:
        print(f"\n  Found {len(duplicate_names)} duplicate company names:")
        for name, instances in list(duplicate_names.items())[:5]:
            print(f"    - {name}: appeared on pages {[p for p, s in instances]}")
        if len(duplicate_names) > 5:
            print(f"    ... and {len(duplicate_names) - 5} more duplicates")

    # Validate all have symbols
    companies_without_symbol = [name for name, info in companies_data.items() if not info.get("symbol")]
    if companies_without_symbol:
        print(f"\n  WARNING: {len(companies_without_symbol)} companies missing symbols!")
        for name in companies_without_symbol[:5]:
            print(f"    - {name}")
    else:
        print(f"\n  ✓ All {len(companies_data)} companies have valid symbols")

    print(f"{'=' * 80}")

    # 3. Phase 2: Detailed Data & Excel Downloads
    # All companies from NSE scan are processed (no market cap filter)
    print(f"\n{'=' * 80}")
    print(f"PHASE 2: Processing {len(companies_data)} companies - Smart Update Mode (Re-download after {EXCEL_CACHE_DAYS} days)")
    print(f"{'=' * 80}\n")

    skipped_recent = 0
    redownloaded = 0
    new_downloads = 0

    for i, (name, info) in enumerate(companies_data.items(), 1):
        # INCREMENTAL CHECK
        symbol = info.get("symbol")
        if not symbol:
            print(f"[{i}/{len(companies_data)}] Skipping {name} (No symbol)")
            continue

        excel_path = os.path.join(DOWNLOAD_DIR, f"{symbol}.xlsx")
        excel_exists = os.path.exists(excel_path)
        has_master_data = name in existing_data and existing_data[name].get('Sector') is not None

        # Check if Excel file is stale
        excel_is_stale = is_file_stale(excel_path, EXCEL_CACHE_DAYS)

        if excel_exists and has_master_data and not excel_is_stale:
            # File is recent, skip re-download but preserve newly collected quarterly data
            print(f"[{i}/{len(companies_data)}] {symbol:12} {name:40} (Recent - skipping, cached)")
            
            # IMPORTANT: Only fill in MISSING fields from existing data, don't overwrite quarterly metrics
            # This preserves any new quarterly data just collected in Phase 1
            # NEW: Also preserve old data if new data is None or NaN
            for key, value in existing_data[name].items():
                if key not in ['Company', 'Symbol', 'Url']:
                    new_val = info["data"].get(key)
                    # If new value is missing or null, pull from existing master data
                    if new_val is None or (isinstance(new_val, float) and pd.isna(new_val)):
                        info["data"][key] = value
                    elif key not in info["data"]:
                        # Fallback for keys that aren't even in the keys list
                        info["data"][key] = value

            # Industry/Sector enrichment for cached companies is handled by
            # industry_manager.py — no need to fetch detail pages here.

            skipped_recent += 1
            continue

        # For all other cases (new files or stale files), try to download
        print(f"[{i}/{len(companies_data)}] {symbol:12} {name:40} (Downloading...)")

        # Fetch detailed metrics (including Industry/Sector)
        try:
            details = fetch_company_details(session, info["url"], rate_limiter)
            info["data"].update(details["ratios"])
        except Exception as e:
            print(f"    Warning: Could not fetch company details: {e}")

        # Download official Excel
        try:
            download_company_excel(session, info["url"], symbol)
            if excel_exists and excel_is_stale:
                redownloaded += 1
            elif not excel_exists:
                new_downloads += 1
        except Exception as e:
            print(f"    Warning: Could not download Excel: {e}")

        rate_limit()

        # INCREMENTAL SAVE: Every 100 companies (reduced from 20 for speed)
        if i % 100 == 0:
            print(f"\n💾 Incremental Save: Progress at {i}/{len(companies_data)} companies...")
            # We need to merge with existing data before saving to avoid losing old entries
            tmp_data = companies_data.copy()
            for company_name, company_info in existing_data.items():
                if company_name not in tmp_data:
                    tmp_data[company_name] = {
                        "url": company_info.get("Url"),
                        "symbol": company_info.get("Symbol"),
                        "data": {k: v for k, v in company_info.items() if k not in ['Company', 'Symbol', 'Url']}
                    }
            create_excel_dashboard(tmp_data, DASHBOARD_FILE)

    print(f"\n{'=' * 80}")
    print(f"PHASE 2 SUMMARY:")
    print(f"  ✓ Skipped (Recent cache): {skipped_recent}")
    print(f"  ⟳ Re-downloaded (Stale): {redownloaded}")
    print(f"  + New downloads: {new_downloads}")
    print(f"{'=' * 80}")

    # 3.5. CRITICAL: Merge with existing data to preserve old companies AND add new ones
    print(f"\n{'=' * 80}")
    print(f"PHASE 3: Merging with existing data for complete dashboard")
    print(f"{'=' * 80}\n")
    
    companies_before_merge = len(companies_data)
    new_companies_added = 0
    
    # Add back any old companies not found in current run
    for company_name, company_info in existing_data.items():
        if company_name not in companies_data:
            # Preserve old company data
            companies_data[company_name] = {
                "url": company_info.get("Url"),
                "symbol": company_info.get("Symbol"),
                "data": {k: v for k, v in company_info.items() if k not in ['Company', 'Symbol', 'Url']}
            }
            new_companies_added += 1
            print(f"  ✓ Preserved old company: {company_name}")
    
    print(f"\nMerge Summary:")
    print(f"  ✓ New companies from this run: {companies_before_merge}")
    print(f"  + Old companies preserved: {new_companies_added}")
    print(f"  = Total companies in dashboard: {len(companies_data)}")
    print(f"{'=' * 80}")

    # 4. Save to Dashboard using absolute path
    print(f"\nSaving dashboard to: {DASHBOARD_FILE}")
    
    create_excel_dashboard(companies_data, DASHBOARD_FILE)
    
    # Save session for next run
    save_session_cookies(session)
    
    # Print request statistics
    print_request_stats()

if __name__ == "__main__":
    scrape_screener()
