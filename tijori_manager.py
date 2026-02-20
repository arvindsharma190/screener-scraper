#!/usr/bin/env python3
import os
import time
import json
import sqlite3
import random
import re
import argparse
from datetime import datetime, timedelta
from difflib import get_close_matches

# Selenium imports
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager
from bs4 import BeautifulSoup

# --- CONFIGURATION ---
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "tijori_data.db")
TIJORI_DATA_JS = os.path.join(BASE_DIR, "tijori_data.js")
PRICE_HISTORY_JS = os.path.join(BASE_DIR, "price_history_data.js")
SYMBOLS_FILE = os.path.join(BASE_DIR, "symbols.json")
DOWNLOADS_DIR = os.path.join(BASE_DIR, "downloads")
TECH_JS_DIR = os.path.join(BASE_DIR, "technical_data_js")

# Use environment variables for credentials
USERNAME = os.environ.get("TIJORI_USERNAME", "anisha191992@gmail.com")
PASSWORD = os.environ.get("TIJORI_PASSWORD", "Qwerty$12")

URLS = {
    "promoter-buying": {"url": "https://www.tijorifinance.com/ideas-dashboard/promoter-buying/", "months_limit": 3},
    "demerger": {"url": "https://www.tijorifinance.com/ideas-dashboard/demerger/", "months_limit": 6},
    "buyback": {"url": "https://www.tijorifinance.com/ideas-dashboard/buyback/", "months_limit": -1}, # all
    "whales-buying": {"url": "https://www.tijorifinance.com/ideas-dashboard/whales-buying/", "months_limit": 6},
    "popular-with-smallcap-mutual-funds": {"url": "https://www.tijorifinance.com/ideas-dashboard/popular-with-smallcap-mutual-funds/", "months_limit": -1} # all
}

# --- UTILS ---
def normalize_name(name):
    """Normalize company name for matching - remove corporate noise."""
    if not name: return ""
    name = str(name).lower()
    name = re.sub(r'^the\s+', '', name)
    noise = [
        r'\blimited\b', r'\bltd\b', r'\bpublic\b', r'\bprivate\b', r'\bpvt\b',
        r'\binc\b', r'\bcorp\b', r'\bcorporation\b', r'\bcompany\b', r'\bco\b',
        r'\bindia\b', r'\bind\b', r'\binds\b', r'\bindustries\b', r'\bindustry\b',
        r'\bsolutions\b', r'\bsoln\b', r'\bsolns\b', r'\bholdings\b', r'\bholding\b',
        r'\bgroup\b', r'\bventures\b', r'\bservices\b', r'\bsvcs\b', r'\bmanagement\b',
        r'\bmgmt\b', r'\binfra\b', r'\binfrastructure\b', r'\bengineering\b', r'\bengg\b',
        r'\benterprises\b', r'\bents\b', r'\bpharma\b', r'\bpharmaceuticals\b',
        r'\bresort\b', r'\bresorts\b', r'\bhotel\b', r'\bhotels\b', r'\bcredits\b', 
        r'\brealestate\b', r'\brealty\b', r'\breal\b', r'\bestate\b'
    ]
    for pattern in noise:
        name = re.sub(pattern, '', name)
    name = re.sub(r'[^a-z0-9]', '', name)
    return name

# --- SCRAPER CLASS ---
class TijoriScraper:
    def __init__(self):
        self.setup_db()
        self.driver = None

    def setup_db(self):
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS tijori_ideas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT,
                company TEXT,
                date TEXT,
                market_cap REAL,
                details TEXT,
                scraped_at TEXT,
                UNIQUE(category, company, date)
            )
        ''')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_category_company_date ON tijori_ideas (category, company, date)')
        conn.commit()
        conn.close()

    def setup_driver(self):
        chrome_options = Options()
        chrome_options.add_argument("--headless")
        chrome_options.add_argument("--no-sandbox")
        chrome_options.add_argument("--disable-dev-shm-usage")
        chrome_options.add_argument("--window-size=1920,1080")
        chrome_options.add_argument("user-agent=Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")
        service = Service(ChromeDriverManager().install())
        self.driver = webdriver.Chrome(service=service, options=chrome_options)

    def login(self):
        print("Logging in to Tijori Finance...")
        self.driver.get("https://www.tijorifinance.com/account/signin/")
        try:
            wait = WebDriverWait(self.driver, 20)
            if "signin" not in self.driver.current_url and "login" not in self.driver.current_url:
                if self.driver.find_elements(By.CSS_SELECTOR, "a[href*='logout']"):
                    return True
            email_field = wait.until(EC.presence_of_element_located((By.ID, "email")))
            password_field = self.driver.find_element(By.ID, "pwd-field")
            for char in USERNAME:
                email_field.send_keys(char)
                time.sleep(random.uniform(0.01, 0.05))
            for char in PASSWORD:
                password_field.send_keys(char)
                time.sleep(random.uniform(0.01, 0.05))
            self.driver.find_element(By.CSS_SELECTOR, "button.form-btn").click()
            wait.until(lambda d: "ideas-dashboard" in d.current_url or d.find_elements(By.CSS_SELECTOR, "a[href*='logout']"))
            return True
        except Exception as e:
            print(f"Login failed: {e}")
            return False

    def parse_date(self, date_str):
        if not date_str: return None
        formats = ["%b %d, %Y", "%d / %b / %Y", "%d/%b/%Y"]
        date_str = date_str.strip().replace(" / ", "/")
        for fmt in formats:
            try:
                if "/" in fmt:
                    return datetime.strptime(date_str, "%d/%b/%Y")
                else:
                    return datetime.strptime(date_str, fmt)
            except ValueError:
                continue
        return None

    def scrape_all(self):
        self.setup_driver()
        try:
            if not self.login(): return
            for category, config in URLS.items():
                print(f"\nScraping category: {category}")
                self.scrape_category(category, config['url'], config['months_limit'])
                time.sleep(2)
        finally:
            self.driver.quit()

    def scrape_category(self, category, url, months_limit):
        self.driver.get(url)
        wait = WebDriverWait(self.driver, 20)
        cutoff_date = None
        if months_limit != -1:
            cutoff_date = datetime.now() - timedelta(days=months_limit * 30)

        while True:
            try:
                wait.until(EC.presence_of_element_located((By.TAG_NAME, "tr")))
                soup = BeautifulSoup(self.driver.page_source, 'html.parser')
                load_more_btn = self.driver.find_elements(By.CSS_SELECTOR, ".load_more__btn")
                if not load_more_btn or not load_more_btn[0].is_displayed(): break
                
                # Check date cutoff to stop early
                if cutoff_date:
                    found_cutoff = False
                    for cell in soup.find_all(['td', 'th', 'h6']):
                        parsed = self.parse_date(cell.get_text(strip=True))
                        if parsed and parsed < cutoff_date:
                            found_cutoff = True
                            break
                    if found_cutoff: break

                self.driver.execute_script("arguments[0].click();", load_more_btn[0])
                time.sleep(2)
            except: break

        soup = BeautifulSoup(self.driver.page_source, 'html.parser')
        data_rows = []
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        groupers = soup.find_all('div', class_='grouper')
        
        if groupers:
            for grouper in groupers:
                h6 = grouper.find('h6')
                current_date_str = h6.get_text(strip=True) if h6 else None
                next_elem = grouper.find_next_sibling()
                while next_elem and next_elem.name == 'div' and 'grouper' not in next_elem.get('class', []):
                    table = next_elem.find('table')
                    if table: self._process_table(table, category, current_date_str, cutoff_date, cursor, data_rows)
                    next_elem = next_elem.find_next_sibling()
        else:
            for table in soup.find_all('table'):
                self._process_table(table, category, None, cutoff_date, cursor, data_rows)

        self.save_to_db(data_rows)
        conn.close()

    def _process_table(self, table, category, current_date_str, cutoff_date, cursor, data_rows):
        rows = table.find_all('tr')
        if not rows: return
        headers = []
        header_index = -1
        for i, row in enumerate(rows):
            cells = row.find_all(['th', 'td'])
            if any(c.get_text(strip=True).lower() in ['company', 'symbol', 'name'] for c in cells):
                headers = [c.get_text(strip=True).lower() for c in cells]
                header_index = i
                break
        if not headers: return

        for row in rows[header_index+1:]:
            cols = row.find_all(['td', 'th'])
            if not cols: continue
            row_dict = {}
            row_date_str = current_date_str
            for i, col in enumerate(cols):
                if i < len(headers):
                    key = headers[i].replace(" ", "_").replace(".", "").replace("(", "").replace(")", "").replace("-", "_")
                    val = col.get_text(separator=' ', strip=True)
                    if key == "company":
                        parts = list(col.stripped_strings)
                        row_dict[key] = parts[0] if parts else val
                        if len(parts) > 1: row_dict["sector_industry"] = " / ".join(parts[1:])
                    else: row_dict[key] = val
                    if key in ['date', 'announcement_date', 'deal_date']: row_date_str = val

            company = row_dict.get('company')
            if not company or company.lower() == 'company': continue
            date_obj = self.parse_date(row_date_str)
            if cutoff_date and date_obj and date_obj < cutoff_date: continue

            cursor.execute('SELECT 1 FROM tijori_ideas WHERE category = ? AND company = ? AND date = ?', (category, company, row_date_str))
            if cursor.fetchone(): continue

            mcap = None
            for mk in ['market_cap_cr', 'mcap_cr', 'market_cap']:
                if row_dict.get(mk):
                    try:
                        m = re.search(r'([\d,]+\.?\d*)', row_dict[mk])
                        if m: mcap = float(m.group(1).replace(',', ''))
                        break
                    except: pass

            data_rows.append((category, company, row_date_str, mcap, json.dumps(row_dict), datetime.now().isoformat()))

    def save_to_db(self, data_rows):
        if not data_rows: return
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.executemany('INSERT OR REPLACE INTO tijori_ideas (category, company, date, market_cap, details, scraped_at) VALUES (?, ?, ?, ?, ?, ?)', data_rows)
        conn.commit()
        conn.close()

# --- LINKER & CONSOLIDATOR ---
class TijoriLinker:
    def get_bhavcopy_symbols(self):
        symbols = set()
        if os.path.exists(DOWNLOADS_DIR):
            for f in os.listdir(DOWNLOADS_DIR):
                if f.endswith('.xlsx'): symbols.add(f.replace('.xlsx', '').upper())
        # Also check existing price history for symbols
        if os.path.exists(PRICE_HISTORY_JS):
            try:
                with open(PRICE_HISTORY_JS, 'r') as f:
                    content = f.read()
                    ph_symbols = re.findall(r'^\s*"([^"]+)(?:\.NS)?"\s*:', content, re.MULTILINE)
                    for s in ph_symbols: symbols.add(s.upper())
            except: pass
        return sorted(list(symbols))

    def load_mapping(self, bc_symbols):
        name_to_symbol = {}
        if os.path.exists(SYMBOLS_FILE):
            with open(SYMBOLS_FILE, 'r') as f:
                for item in json.load(f):
                    s, n = item.get('symbol', '').upper(), item.get('name', '')
                    if s and n:
                        norm_n = normalize_name(n)
                        if norm_n: name_to_symbol[norm_n] = s
        for s in bc_symbols:
            s_norm = normalize_name(s)
            if s_norm and s_norm not in name_to_symbol: name_to_symbol[s_norm] = s
        return name_to_symbol

    def export_and_consolidate(self):
        print("\nLinking symbols and consolidating prices...")
        bc_symbols = self.get_bhavcopy_symbols()
        name_to_symbol = self.load_mapping(bc_symbols)
        norm_bc_symbols = {normalize_name(s): s for s in bc_symbols}
        norm_names_list = list(name_to_symbol.keys())
        
        # Check available technical data files
        tech_files = {f.replace('.js', '').upper(): f for f in os.listdir(TECH_JS_DIR) if f.endswith('.js')}
        
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM tijori_ideas ORDER BY date DESC, scraped_at DESC")
        rows = cursor.fetchall()
        
        final_data = []
        matched_symbols = set()
        
        for row in rows:
            if row['market_cap'] and row['market_cap'] < 100: continue
            item = dict(row)
            try: item['details'] = json.loads(item['details'])
            except: pass
            
            comp_name = item.get('company', '')
            norm_name = normalize_name(comp_name)
            found_symbol = None

            # Multi-stage Matching
            if norm_name in name_to_symbol: found_symbol = name_to_symbol[norm_name]
            if not found_symbol and norm_name:
                matches = get_close_matches(norm_name, norm_names_list, n=1, cutoff=0.75)
                if matches: found_symbol = name_to_symbol[matches[0]]
            if not found_symbol:
                for ns, s in norm_bc_symbols.items():
                    if len(ns) >= 4 and (ns in norm_name or norm_name.startswith(ns)):
                        found_symbol = s; break
            if not found_symbol:
                for ns, s in norm_bc_symbols.items():
                    if len(norm_name) >= 4 and ns.startswith(norm_name):
                        found_symbol = s; break
            
            if found_symbol:
                clean_sym = found_symbol.replace('.NS', '').upper()
                if clean_sym in tech_files:
                    item['symbol'] = found_symbol
                    matched_symbols.add(found_symbol)
                    final_data.append(item)

        # Write Dash Data
        with open(TIJORI_DATA_JS, 'w') as f:
            f.write(f"const tijoriData = {json.dumps(final_data, indent=2)};")
        
        print(f"Exported {len(final_data)} records to dashboard (100% price coverage).")

        # --- CONSOLIDATE PRICES ---
        # Include all symbols from Tijori plus all from symbols.json
        all_target_symbols = set(matched_symbols)
        if os.path.exists(SYMBOLS_FILE):
             with open(SYMBOLS_FILE, 'r') as f:
                 for item in json.load(f):
                     if item.get('symbol'): all_target_symbols.add(item['symbol'].upper())

        master_history = {}
        processed = 0
        for sym in all_target_symbols:
            clean_sym = sym.replace('.NS', '').upper()
            if clean_sym in tech_files:
                history = self.parse_tech_js(os.path.join(TECH_JS_DIR, tech_files[clean_sym]))
                if history:
                    master_history[clean_sym] = history
                    master_history[f"{clean_sym}.NS"] = history
                    processed += 1
        
        with open(PRICE_HISTORY_JS, 'w') as f:
            f.write(f"const priceHistoryData = {json.dumps(master_history, indent=2)};")
        
        print(f"Updated {PRICE_HISTORY_JS} for {processed} symbols ({os.path.getsize(PRICE_HISTORY_JS)//1024} KB).")

    def parse_tech_js(self, path):
        try:
            with open(path, 'r') as f:
                content = f.read()
                match = re.search(r'window\._chartCallback\((.*)\);', content, re.DOTALL)
                if not match: return None
                data = json.loads(match.group(1))
                return [{
                    "time": d['t'], "open": d['o'], "high": d['h'], 
                    "low": d['l'], "close": d['c'], "volume": d['v']
                } for d in data[-10:]]
        except: return None

# --- MAIN ---
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Tijori Integrated Manager")
    parser.add_argument("--scrape", action="store_true", help="Run scraper")
    parser.add_argument("--link", action="store_true", help="Run symbol linking & consolidation")
    parser.add_argument("--all", action="store_true", default=True, help="Run full pipeline (default)")
    args = parser.parse_args()

    # If nothing is specified, run all
    run_scrape = args.scrape or (args.all and not args.link)
    run_link = args.link or (args.all and not args.scrape)

    if run_scrape:
        scraper = TijoriScraper()
        scraper.scrape_all()
    
    if run_link:
        linker = TijoriLinker()
        linker.export_and_consolidate()
        
    print("\nTijori pipeline completed successfully.")
