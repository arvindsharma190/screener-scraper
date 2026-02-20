"""
Syncs technical data (OHLCV CSVs + symbols.json) from Jugaad Data project
into the screener_scraper/technical_data/ directory, then generates JS wrapper
files for file:// protocol compatibility.

Usage:
    python sync_technical_data.py [--full] [--check-splits]
    python sync_technical_data.py --populate-splits
    python sync_technical_data.py --regenerate-js

Options:
    --full              Force full sync (copy all files, not just modified ones)
    --check-splits      Fetch stock splits from yfinance during sync
    --populate-splits   Populate splits cache for ALL symbols (standalone, resumable)
    --regenerate-js     Regenerate all JS files using current splits cache (no network)
"""

import os
import shutil
import json
import csv
import argparse
from datetime import datetime
import yfinance as yf
import time

# Paths
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
JUGAAD_DATA_DIR = os.path.join(os.path.dirname(SCRIPT_DIR), "jugad data")
JUGAAD_CSV_DIR = os.path.join(JUGAAD_DATA_DIR, "data")
JUGAAD_SYMBOLS = os.path.join(JUGAAD_DATA_DIR, "symbols.json")

TARGET_DATA_DIR = os.path.join(SCRIPT_DIR, "technical_data")
TARGET_JS_DIR = os.path.join(SCRIPT_DIR, "technical_data_js")
TARGET_SYMBOLS = os.path.join(SCRIPT_DIR, "symbols.json")
TARGET_SYMBOLS_JS = os.path.join(SCRIPT_DIR, "symbols_data.js")
TARGET_SYMBOLS_JS = os.path.join(SCRIPT_DIR, "symbols_data.js")
SYNC_STATE_FILE = os.path.join(SCRIPT_DIR, "sync_state.json")
SPLITS_CACHE_FILE = os.path.join(SCRIPT_DIR, "splits_cache.json")

JUGAAD_SPARKLINE = os.path.join(JUGAAD_DATA_DIR, "sparkline_data.json")
TARGET_SPARKLINE = os.path.join(SCRIPT_DIR, "sparkline_data.json")
TARGET_SPARKLINE_JS = os.path.join(SCRIPT_DIR, "sparkline_data.js")


def load_sync_state():
    """Load the last sync timestamp."""
    if os.path.exists(SYNC_STATE_FILE):
        try:
            with open(SYNC_STATE_FILE, 'r') as f:
                return json.load(f)
        except Exception:
            pass
    return {"last_sync": 0}


def save_sync_state():
    """Save the current sync timestamp."""
    with open(SYNC_STATE_FILE, 'w') as f:
        json.dump({"last_sync": datetime.now().timestamp()}, f)


def load_splits_cache():
    """Load the splits cache."""
    if os.path.exists(SPLITS_CACHE_FILE):
        try:
            with open(SPLITS_CACHE_FILE, 'r') as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def save_splits_cache(cache):
    """Save the splits cache."""
    try:
        with open(SPLITS_CACHE_FILE, 'w') as f:
            json.dump(cache, f, indent=2)
    except Exception:
        pass


def get_splits(symbol, cache, allow_refresh=False):
    """
    Get splits for a symbol from cache or yfinance.
    Returns list of dicts: [{'date': 'YYYY-MM-DD', 'ratio': float}]
    allow_refresh: If True, allows fetching new data if cache is expired.
                   If False, uses cache indefinitely (unless missing).
    """
    # Check cache first
    # Cache structure: { symbol: { "last_fetch": timestamp, "splits": [...] } }
    
    now = datetime.now().timestamp()
    cached_data = cache.get(symbol)
    
    # 1. If we have cache and we are NOT allowed to refresh, use cache (ignore expiry)
    if cached_data and not allow_refresh:
        return cached_data.get("splits", [])
    
    # 2. If we have cache, are allowed to refresh, but it's fresh enough (< 7 days), use cache
    if cached_data and (now - cached_data.get("last_fetch", 0) < 7 * 24 * 3600):
        return cached_data.get("splits", [])

    # 3. Otherwise (No cache OR (Allowed to refresh AND Expired)), fetch
    # Note: New symbols will always fetch once to populate cache
    # 3. If allow_refresh is False and we missed the cache check above (meaning no cache),
    # we MUST return empty list to avoid network calls.
    if not allow_refresh:
        return []

    print(f"  Fetching splits for {symbol}...")
    time.sleep(0.5)  # Rate limit yfinance API calls

    try:
        # NSE symbols need .NS suffix
        ticker_symbol = f"{symbol}.NS"
        ticker = yf.Ticker(ticker_symbol)
        splits = ticker.splits
        
        splits_list = []
        if not splits.empty:
            for date_idx, ratio in splits.items():
                if ratio != 1.0:
                    splits_list.append({
                        "date": date_idx.strftime('%Y-%m-%d'),
                        "ratio": float(ratio)
                    })
        
        # Sort by date
        splits_list.sort(key=lambda x: x['date'])
        
        # Update cache
        cache[symbol] = {
            "last_fetch": now,
            "splits": splits_list
        }
        
        # Save cache periodically (or handled by caller)
        return splits_list
            
    except Exception as e:
        print(f"  Error fetching splits for {symbol}: {e}")
        return []


def adjust_data(rows, splits):
    """
    Adjust OHLCV data for splits.
    Rows is list of {t, o, h, l, c, v, d}.
    Splits is list of {date, ratio}.
    """
    if not splits:
        return rows

    adjusted_rows = []
    
    # Sort splits descending to apply correctly (recursion-like) or just standard
    # Standard approach: iterate validation.
    # Actually simplest: Calculate 'cumulative ratio' for each period.
    
    # Process:
    # 1. Reverse splits to calculate cumulative multiplier from present to past
    #    Latest split affects all previous data. 
    #    Split 2 (older) affects data before it.
    
    # We need a multiplier for each row.
    # Default multiplier = 1.0
    # If row date < split date, multiplier *= split_ratio.
    
    for row in rows:
        multiplier = 1.0
        row_date = row['t'] # YYYY-MM-DD
        
        for split in splits:
            split_date = split['date']
            ratio = split['ratio']
            
            # If data is before the split, it needs adjustment
            # Stock Split 2:1 (Ratio 2.0). Old price 100 becomes 50.
            # We want to adjust old PRICE to be comparable to new price (lower).
            # So Adj Close = Old Close / Ratio.
            # Volume = Old Volume * Ratio.
            
            if row_date < split_date:
                multiplier *= ratio
        
        new_row = row.copy()
        if multiplier != 1.0:
            new_row['o'] = round(row['o'] / multiplier, 2)
            new_row['h'] = round(row['h'] / multiplier, 2)
            new_row['l'] = round(row['l'] / multiplier, 2)
            new_row['c'] = round(row['c'] / multiplier, 2)
            new_row['v'] = round(row['v'] * multiplier, 0) # Volume is int usually
            if 'd' in row:
                new_row['d'] = round(row['d'] * multiplier, 0)
                
        adjusted_rows.append(new_row)
        
    return adjusted_rows


def csv_to_js(csv_path, js_path, symbol, splits_cache, allow_refresh=False):
    """Convert a single CSV file to a JSONP-style JS file with split adjustment."""
    rows = []
    splits = get_splits(symbol, splits_cache, allow_refresh=allow_refresh)
    
    with open(csv_path, 'r') as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                rows.append({
                    't': row['DATE'], # YYYY-MM-DD
                    'o': float(row['OPEN']),
                    'h': float(row['HIGH']),
                    'l': float(row['LOW']),
                    'c': float(row['CLOSE']),
                    'v': float(row.get('VOLUME', 0)),
                    'd': float(row.get('DELIVERY', 0)) if row.get('DELIVERY') else 0
                })
            except (ValueError, KeyError):
                continue

    # Sort and deduplicate by time
    rows.sort(key=lambda x: x['t'])
    unique = []
    seen = set()
    for r in rows:
        if r['t'] not in seen:
            seen.add(r['t'])
            unique.append(r)
    
    # Apply split adjustment
    if splits:
        unique = adjust_data(unique, splits)

    with open(js_path, 'w') as f:
        f.write('window._chartCallback(')
        json.dump(unique, f, separators=(',', ':'))
        f.write(');\n')


def populate_splits_cache(batch_size=50, delay_between_batches=30, delay_between_requests=1.0):
    """
    Populate splits cache for ALL symbols, with rate limiting and resume support.
    Designed to be run independently of file sync. Resumable: skips already-cached symbols.
    """
    if not os.path.exists(JUGAAD_CSV_DIR):
        print(f"Error: Jugaad Data directory not found at {JUGAAD_CSV_DIR}")
        return False

    splits_cache = load_splits_cache()

    # Sorted for deterministic resume behavior
    all_symbols = sorted([f[:-4] for f in os.listdir(JUGAAD_CSV_DIR) if f.endswith('.csv')])

    # Find uncached or stale (>30 days) symbols
    now = datetime.now().timestamp()
    thirty_days = 30 * 24 * 3600

    uncached = []
    for sym in all_symbols:
        cached = splits_cache.get(sym)
        if not cached or (now - cached.get("last_fetch", 0)) > thirty_days:
            uncached.append(sym)

    print(f"Total symbols: {len(all_symbols)}")
    print(f"Already cached (fresh): {len(all_symbols) - len(uncached)}")
    print(f"Need fetching: {len(uncached)}")

    if not uncached:
        print("All symbols are cached. Nothing to do.")
        return True

    fetched = 0
    errors = 0

    for i, symbol in enumerate(uncached):
        try:
            get_splits(symbol, splits_cache, allow_refresh=True)
            fetched += 1
        except Exception as e:
            print(f"  Error for {symbol}: {e}")
            errors += 1

        # Save cache and pause after each batch
        if (i + 1) % batch_size == 0:
            save_splits_cache(splits_cache)
            print(f"  Progress: {i + 1}/{len(uncached)} | Fetched: {fetched} | Errors: {errors}")
            print(f"  Cache saved. Pausing {delay_between_batches}s...")
            time.sleep(delay_between_batches)
        else:
            time.sleep(delay_between_requests)

    # Final save
    save_splits_cache(splits_cache)
    print(f"\nDone. Fetched: {fetched}, Errors: {errors}, Total cached: {len(splits_cache)}")
    return True


def regenerate_all_js():
    """
    Regenerate ALL JS files from CSVs using the current splits cache.
    No yfinance calls -- uses only cached data. Fast local-only operation.
    """
    if not os.path.exists(TARGET_DATA_DIR):
        print(f"Error: technical_data directory not found at {TARGET_DATA_DIR}")
        return False

    os.makedirs(TARGET_JS_DIR, exist_ok=True)
    splits_cache = load_splits_cache()

    csv_files = sorted([f for f in os.listdir(TARGET_DATA_DIR) if f.endswith('.csv')])
    print(f"Regenerating JS for {len(csv_files)} CSV files using {len(splits_cache)} cached splits...")

    regenerated = 0
    for filename in csv_files:
        symbol = filename[:-4]
        csv_path = os.path.join(TARGET_DATA_DIR, filename)
        js_path = os.path.join(TARGET_JS_DIR, symbol + '.js')
        csv_to_js(csv_path, js_path, symbol, splits_cache, allow_refresh=False)
        regenerated += 1

    print(f"Regenerated {regenerated} JS files.")
    return True


def sync_data(full_sync=False, check_splits=False):
    """
    Sync CSV files from Jugaad Data to screener_scraper/technical_data/,
    then generate JS wrappers in technical_data_js/ for file:// compatibility.
    """
    if not os.path.exists(JUGAAD_CSV_DIR):
        print(f"Error: Jugaad Data directory not found at {JUGAAD_CSV_DIR}")
        print("Please ensure the 'jugad data' project is in the parent directory.")
        return False

    os.makedirs(TARGET_DATA_DIR, exist_ok=True)
    os.makedirs(TARGET_JS_DIR, exist_ok=True)

    state = load_sync_state()
    splits_cache = load_splits_cache()
    last_sync = 0 if full_sync else state.get("last_sync", 0)

    # Count files
    # Count files
    csv_files = [f for f in os.listdir(JUGAAD_CSV_DIR) if f.endswith('.csv')]
    # csv_files = ['TATASTEEL.csv', 'NESTLEIND.csv'] # TEMPORARY TESTING
    print(f"Found {len(csv_files)} CSV files in Jugaad Data.")

    copied = 0
    skipped = 0

    for filename in csv_files:
        src = os.path.join(JUGAAD_CSV_DIR, filename)
        dst = os.path.join(TARGET_DATA_DIR, filename)

        src_mtime = os.path.getmtime(src)

        # Skip if source hasn't been modified since last sync
        if not full_sync and os.path.exists(dst):
            if src_mtime <= last_sync:
                skipped += 1
                continue

        shutil.copy2(src, dst)

        # Also generate JS wrapper
        symbol = filename[:-4]  # remove .csv
        js_path = os.path.join(TARGET_JS_DIR, symbol + '.js')
        csv_to_js(dst, js_path, symbol, splits_cache, allow_refresh=check_splits)

        copied += 1

        # Incremental cache save every 50 files when checking splits
        if check_splits and copied % 50 == 0:
            save_splits_cache(splits_cache)
            print(f"  Progress: {copied} files processed, cache saved.")

    print(f"Synced {copied} files, skipped {skipped} unchanged files.")

    # Sync symbols.json and generate symbols_data.js
    if os.path.exists(JUGAAD_SYMBOLS):
        shutil.copy2(JUGAAD_SYMBOLS, TARGET_SYMBOLS)
        # Generate JS wrapper for file:// protocol
        with open(JUGAAD_SYMBOLS, 'r') as f:
            data = f.read()
        with open(TARGET_SYMBOLS_JS, 'w') as f:
            f.write('// Auto-generated from symbols.json\n')
            f.write('var SYMBOLS_DATA = ')
            f.write(data)
            f.write(';\n')
        print("Synced symbols.json + generated symbols_data.js")
    else:
        print("Warning: symbols.json not found in Jugaad Data directory.")

    # Sync sparkline_data.json and generate sparkline_data.js
    if os.path.exists(JUGAAD_SPARKLINE):
        shutil.copy2(JUGAAD_SPARKLINE, TARGET_SPARKLINE)
        # Generate JS wrapper for file:// protocol
        with open(JUGAAD_SPARKLINE, 'r') as f:
            data = f.read()
        with open(TARGET_SPARKLINE_JS, 'w') as f:
            f.write('// Auto-generated from sparkline_data.json\n')
            f.write('var SPARKLINE_DATA = ')
            f.write(data)
            f.write(';\n')
        print("Synced sparkline_data.json + generated sparkline_data.js")
    else:
        print("Warning: sparkline_data.json not found in Jugaad Data directory.")

    save_sync_state()
    save_splits_cache(splits_cache)
    print("Sync complete!")
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Sync technical data from Jugaad Data.")
    parser.add_argument("--full", action="store_true", help="Force full sync")
    parser.add_argument("--check-splits", action="store_true", help="Force check for stock splits")
    parser.add_argument("--populate-splits", action="store_true",
                        help="Populate splits cache for all symbols (standalone, resumable)")
    parser.add_argument("--regenerate-js", action="store_true",
                        help="Regenerate all JS files using current splits cache (no network)")
    args = parser.parse_args()

    if args.populate_splits:
        populate_splits_cache()
    elif args.regenerate_js:
        regenerate_all_js()
    else:
        sync_data(full_sync=args.full, check_splits=args.check_splits)
