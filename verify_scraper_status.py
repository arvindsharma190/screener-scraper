import requests
from bs4 import BeautifulSoup
import pandas as pd
import os
import sys

# Add current directory to path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from scraper import create_session_with_retries, get_headers, LOGIN_URL, USERNAME, PASSWORD, parse_number, RESULTS_URL

def scan_first_page():
    print("Scanning Page 1 of Screener Results...")
    
    # 1. Load DB
    existing_companies = set()
    if os.path.exists("quarterly_results.xlsx"):
        df = pd.read_excel("quarterly_results.xlsx", sheet_name="Raw Data")
        if 'Symbol' in df.columns:
            existing_companies = set(df['Symbol'].dropna().astype(str).str.strip().str.upper())
        else:
            print("Error: Symbol column not found in quarterly_results.xlsx")
            return

    # 2. Login & Fetch Page 1
    session = create_session_with_retries()
    session.headers.update(get_headers())
    
    # Login
    r = session.get(LOGIN_URL)
    soup = BeautifulSoup(r.text, 'html.parser')
    csrf = soup.find('input', {'name': 'csrfmiddlewaretoken'})['value']
    session.post(LOGIN_URL, data={"username": USERNAME, "password": PASSWORD, "csrfmiddlewaretoken": csrf, "next": ""}, headers={"Referer": LOGIN_URL})
    
    # Fetch Page 1
    url = f"{RESULTS_URL}&p=1"
    r = session.get(url)
    if r.status_code != 200:
        print(f"Error fetching page 1: {r.status_code}")
        return

    soup = BeautifulSoup(r.text, 'html.parser')
    tables = soup.find_all('table', class_='data-table')
    if not tables:
        print("No tables found on page 1.")
        return

    # 3. Compare
    found_count = 0
    missing_on_page = []
    
    print(f"Found {len(tables)} data tables on Page 1.")
    
    for i, table in enumerate(tables):
        try:
            # Logic from scraper.py
            # Each table corresponds to ONE company in this view
            header_div = table.find_parent('div', class_='responsive-holder')
            if not header_div:
                print(f"Table {i}: No responsive-holder parent.")
                continue
                
            prev_sib = header_div.find_previous_sibling('div', class_='flex-row')
            if not prev_sib:
                print(f"Table {i}: No flex-row sibling.")
                continue
                
            link = prev_sib.find('a', class_='font-weight-500')
            if not link:
                print(f"Table {i}: No link in header.")
                continue
                
            name = link.get_text(strip=True)
            href = link['href']
            parts = [p for p in href.split('/') if p]
            symbol = parts[1].upper() if len(parts) > 1 else name.upper()
            
            # Extract Market Cap
            import re
            mcap_val = 0
            text = prev_sib.get_text()
            # Debug: print text for first few to see format
            if i < 3:
                print(f"Header Text [{i}]: {text.strip()}")
                
            match = re.search(r'M[\.]*\s*Cap[:\.]?\s*₹?\s*([\d,.]+)', text, re.IGNORECASE)
            if match:
                try:
                    mcap_val = float(match.group(1).replace(',', ''))
                except:
                    pass
            
            print(f"Table {i}: Found {symbol} ({name}) - M.Cap: {mcap_val}")
            
            if symbol not in existing_companies:
                if mcap_val < 500:
                    print(f"  -> MISSING from DB (Correct: M.Cap {mcap_val} < 500)")
                else:
                    print(f"  -> MISSING from DB (WARNING: M.Cap {mcap_val} >= 500)")
                    missing_on_page.append({'symbol': symbol, 'mcap': mcap_val})
            else:
                print(f"  -> MATCHED in DB")
                found_count += 1
                
        except Exception as e:
            print(f"Error parsing table {i}: {e}")
            continue
            
    print(f"Matched: {found_count}")
    print(f"Missing (present on web but not in DB): {len(missing_on_page)}")
    
    if missing_on_page:
        print("Missing symbols on Page 1:")
        for s in missing_on_page:
            print(f"- {s}")
    else:
        print("All Page 1 companies are present in DB.")

if __name__ == "__main__":
    scan_first_page()
