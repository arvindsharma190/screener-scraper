import pandas as pd
import json
import os
import numpy as np
import re
import math
import requests
import random
import time
import sqlite3
from bs4 import BeautifulSoup
from datetime import datetime, timedelta
from calendar import month_abbr
import argparse
import sys
import subprocess

# Import anti-blocking measures
try:
    from anti_blocking import (
        get_headers, 
        create_session_with_retries, 
        make_request,
        AdaptiveRateLimiter,
        can_make_request,
        print_request_stats,
        BASE_MIN_DELAY,
        BASE_MAX_DELAY,
    )
    HAS_ANTI_BLOCKING = True
except ImportError:
    HAS_ANTI_BLOCKING = False

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(SCRIPT_DIR)
# Try both locations: SCRIPT_DIR/downloads (new) and PROJECT_DIR/downloads (legacy)
DOWNLOAD_DIR = os.path.join(SCRIPT_DIR, "downloads")
if not os.path.exists(DOWNLOAD_DIR):
    DOWNLOAD_DIR = os.path.join(PROJECT_DIR, "downloads")
INDUSTRY_CACHE_FILE = os.path.join(SCRIPT_DIR, "industry_cache.json")
FORCE_OFFLINE = "--offline" in sys.argv  # Set default from command line
MARKET_CAP_THRESHOLD = 500  # Only show companies >= 500 Cr


# =============================================================================
# SALES CONSISTENCY SCORING (W.X.Y.Z Framework)
# =============================================================================

class ScreenerRows:
    """Row indices for Screener.in Excel files (0-based)"""
    COMPANY_NAME = 0
    ANNUAL_REPORT_DATE = 15
    ANNUAL_SALES = 16
    # Annual expense rows: 17-23 (Raw Material Cost through Other Expenses)
    ANNUAL_OTHER_INCOME = 24
    QUARTERLY_REPORT_DATE = 40
    QUARTERLY_SALES = 41

def sc_calculate_yoy_growth_rates(values):
    """Calculate Year-over-Year growth rates for sales consistency."""
    growth_rates = []
    for i in range(1, len(values)):
        if values[i-1] > 0:
            growth = ((values[i] - values[i-1]) / values[i-1]) * 100
            growth = max(min(growth, 200), -100)
            growth_rates.append(growth)
        elif values[i] > 0:
            growth_rates.append(100.0)
        else:
            growth_rates.append(0.0)
    return growth_rates

def sc_calculate_cagr(start_value, end_value, num_years):
    """Calculate Compound Annual Growth Rate."""
    if start_value <= 0 or end_value <= 0 or num_years <= 0:
        return 0.0
    return round(((end_value / start_value) ** (1 / num_years) - 1) * 100, 2)

def sc_calculate_growth_rate(old_value, new_value):
    """Calculate simple growth rate between two values."""
    if old_value <= 0:
        return 0.0 if new_value <= 0 else 100.0
    return round(((new_value - old_value) / old_value) * 100, 2)

def sc_w_consistency(annual_sales):
    """W parameter - Consistency Score (1-5, 1=best)"""
    if len(annual_sales) < 3:
        return 5
    
    # Count down years (years where sales decreased compared to previous year)
    down_years = 0
    for i in range(1, len(annual_sales)):
        if annual_sales[i] < annual_sales[i-1]:
            down_years += 1
            
    if down_years == 0: return 1
    elif down_years == 1: return 2
    elif down_years == 2: return 3
    elif down_years == 3: return 4
    return 5

def sc_x_growth(annual_sales):
    """X parameter - Growth Rate Score (1-5, 1=best)"""
    if len(annual_sales) < 3:
        return 5
    cagr = sc_calculate_cagr(annual_sales[0], annual_sales[-1], len(annual_sales) - 1)
    if cagr >= 20: return 1
    elif cagr >= 15: return 2
    elif cagr >= 10: return 3
    elif cagr >= 5: return 4
    return 5 # Includes CAGR < 0% and 0-5% range

def sc_y_trend(annual_sales):
    """Y parameter - Annual Trend Score (1-5, 1=best)"""
    if len(annual_sales) < 4:
        return 5
    historical_cagr = sc_calculate_cagr(annual_sales[0], annual_sales[-1], len(annual_sales) - 1)
    recent_years = min(3, len(annual_sales) - 1)
    recent_start_idx = -(recent_years + 1)
    recent_cagr = sc_calculate_cagr(annual_sales[recent_start_idx], annual_sales[-1], recent_years)
    
    trend_diff = recent_cagr - historical_cagr
    
    if trend_diff >= 10: return 1
    elif 5 <= trend_diff < 10: return 2
    elif 0 < trend_diff < 5: return 3
    elif -2 <= trend_diff <= 0: return 4 # "Similar" to historical
    return 5 # Slowing down significantly or negative

def sc_detect_seasonality(quarterly_sales):
    """Detect if the business has seasonal patterns."""
    if len(quarterly_sales) < 8:
        return False
    qoq_changes = []
    for i in range(1, len(quarterly_sales)):
        if quarterly_sales[i-1] > 0:
            qoq_changes.append(((quarterly_sales[i] - quarterly_sales[i-1]) / quarterly_sales[i-1]) * 100)
    yoy_changes = []
    for i in range(4, len(quarterly_sales)):
        if quarterly_sales[i-4] > 0:
            yoy_changes.append(((quarterly_sales[i] - quarterly_sales[i-4]) / quarterly_sales[i-4]) * 100)
    if not qoq_changes or not yoy_changes:
        return False
    qoq_cv = np.std(qoq_changes) / (abs(np.mean(qoq_changes)) + 0.01)
    yoy_cv = np.std(yoy_changes) / (abs(np.mean(yoy_changes)) + 0.01)
    return yoy_cv < qoq_cv and np.std(qoq_changes) > 15

def sc_z_quarterly(quarterly_sales):
    """Z parameter - Quarterly Momentum Score (1-5, 1=best)"""
    if len(quarterly_sales) < 4:
        return 5
    
    is_seasonal = sc_detect_seasonality(quarterly_sales)
    # Target growth is YoY if seasonal, otherwise QoQ
    if is_seasonal and len(quarterly_sales) >= 5:
        latest_growth = sc_calculate_growth_rate(quarterly_sales[-5], quarterly_sales[-1])
        prev_growth = sc_calculate_growth_rate(quarterly_sales[-6], quarterly_sales[-2]) if len(quarterly_sales) >= 6 else 0
    else:
        latest_growth = sc_calculate_growth_rate(quarterly_sales[-2], quarterly_sales[-1])
        prev_growth = sc_calculate_growth_rate(quarterly_sales[-3], quarterly_sales[-2]) if len(quarterly_sales) >= 3 else 0
    
    if latest_growth > 10 and prev_growth > 0: return 1
    elif latest_growth > 5 and prev_growth > 0: return 2
    elif 0 < latest_growth <= 5 and prev_growth > 0: return 3
    elif abs(latest_growth - prev_growth) < 2 and latest_growth > 0: return 4
    return 5

def read_company_datasheet(file_path):
    """Read the 'Data Sheet' from a company Excel file. Returns DataFrame or None."""
    try:
        return pd.read_excel(file_path, sheet_name='Data Sheet', header=None)
    except Exception:
        return None


def calculate_sales_consistency_score(file_path, df=None):
    """
    Calculate the Sales Consistency W.X.Y.Z score for a company.
    Returns score string like "2.3.4.1" or None if calculation fails.
    Pass pre-loaded df to avoid redundant file reads.
    """
    try:
        if df is None:
            df = pd.read_excel(file_path, sheet_name='Data Sheet', header=None)
        
        # Extract annual sales
        annual_sales = []
        try:
            sales_raw = df.iloc[ScreenerRows.ANNUAL_SALES, 1:].tolist()
            annual_sales = [float(s) for s in sales_raw if pd.notna(s) and s != '']
        except:
            pass
        
        # Extract quarterly sales
        quarterly_sales = []
        try:
            sales_raw = df.iloc[ScreenerRows.QUARTERLY_SALES, 1:].tolist()
            quarterly_sales = [float(s) for s in sales_raw if pd.notna(s) and s != '']
        except:
            pass
        
        # Calculate scores
        w = sc_w_consistency(annual_sales)
        x = sc_x_growth(annual_sales)
        y = sc_y_trend(annual_sales)
        z = sc_z_quarterly(quarterly_sales)
        
        return f"{w}.{x}.{y}.{z}"
    except Exception as e:
        return None

# =============================================================================
# END SALES CONSISTENCY SCORING
# =============================================================================

# Month abbreviation mapping
MONTH_ABBR = {i: month_abbr[i] for i in range(1, 13)}  # {1: 'Jan', 2: 'Feb', ...}


def parse_date_to_key(dt):
    """
    Convert a datetime object to 'Mon_YYYY' format (e.g., Dec_2025).
    Handles datetime objects, strings, and pandas Timestamps.
    """
    try:
        if pd.isna(dt):
            return None
        if isinstance(dt, str):
            # Try to parse common date formats
            for fmt in ['%Y-%m-%d', '%d-%m-%Y', '%b %Y', '%B %Y']:
                try:
                    dt = datetime.strptime(dt.strip(), fmt)
                    break
                except ValueError:
                    continue
            else:
                return None
        if hasattr(dt, 'month') and hasattr(dt, 'year'):
            return f"{MONTH_ABBR[dt.month]}_{dt.year}"
        return None
    except:
        return None


def find_quarterly_section(df):
    """
    Find the quarterly data section in the Excel sheet.
    Returns tuple: (report_date_row_index, date_keys_list)
    The quarterly section is identified by a row containing 'Quarters' label.
    """
    quarterly_start = None

    # Find the "Quarters" section marker
    for i, row in df.iterrows():
        label = str(row[0]).strip().lower()
        if label == 'quarters':
            quarterly_start = i
            break

    if quarterly_start is None:
        return None, []

    # Find "Report Date" row after the Quarters marker
    for i in range(quarterly_start, min(quarterly_start + 10, len(df))):
        label = str(df.iloc[i, 0]).strip().lower()
        if 'report date' in label:
            # Parse the dates from this row
            raw_dates = df.iloc[i, 1:].tolist()
            date_keys = [parse_date_to_key(d) for d in raw_dates]
            # Filter out None values but keep their positions
            return i, date_keys

    return None, []


def get_latest_quarters(date_keys, n=3):
    """
    Get the N most recent quarters from date_keys list.
    Returns list of (index, date_key) tuples sorted by date (most recent first).
    """
    # Parse dates and sort
    dated_indices = []
    for idx, key in enumerate(date_keys):
        if key is None:
            continue
        try:
            # Parse 'Mon_YYYY' format
            parts = key.split('_')
            if len(parts) == 2:
                month_str, year_str = parts
                month_num = list(MONTH_ABBR.values()).index(month_str) + 1
                year_num = int(year_str)
                dated_indices.append((idx, key, datetime(year_num, month_num, 1)))
        except:
            continue

    # Sort by date descending (most recent first)
    dated_indices.sort(key=lambda x: x[2], reverse=True)

    # Return top N as (index, key) pairs
    return [(idx, key) for idx, key, _ in dated_indices[:n]]

def clean_nan_values(obj):
    """Convert NaN and Inf values to None recursively."""
    if isinstance(obj, dict):
        return {k: clean_nan_values(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [clean_nan_values(item) for item in obj]
    elif isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            return None
        return obj
    return obj

def get_scrape_date_for_company(symbol, match_path):
    """
    Get the scrape date for a company by checking the Excel file modification date.
    Falls back to quarterly_results.xlsx date, then None.
    """
    try:
        # First try to find by symbol in DOWNLOAD_DIR
        if symbol:
            symbol_path = os.path.join(DOWNLOAD_DIR, f"{symbol}.xlsx")
            if os.path.exists(symbol_path):
                mtime = os.path.getmtime(symbol_path)
                scrape_date = datetime.fromtimestamp(mtime).strftime('%Y-%m-%d')
                return scrape_date

        # Fallback to match_path if provided
        if match_path and os.path.exists(match_path):
            mtime = os.path.getmtime(match_path)
            scrape_date = datetime.fromtimestamp(mtime).strftime('%Y-%m-%d')
            return scrape_date

        # Ultimate fallback: use quarterly_results.xlsx modification date
        # This represents when the dashboard data was last aggregated
        quarterly_file = os.path.join(os.path.dirname(__file__), 'quarterly_results.xlsx')
        if os.path.exists(quarterly_file):
            mtime = os.path.getmtime(quarterly_file)
            scrape_date = datetime.fromtimestamp(mtime).strftime('%Y-%m-%d')
            return scrape_date
    except Exception as e:
        pass
    return None

def get_days_ago(date_str):
    """Calculate days ago from a date string (YYYY-MM-DD format)."""
    try:
        if not date_str:
            return None
        scrape_date = datetime.strptime(date_str, '%Y-%m-%d').date()
        today = datetime.now().date()
        days_diff = (today - scrape_date).days
        return days_diff if days_diff >= 0 else None
    except:
        return None

def normalize_company_name(name):
    if not name: return ""
    name = str(name).lower()
    name = re.sub(r'\b(ltd|limited|corp|corporation|inc|india|pvt)\b', '', name)
    name = re.sub(r'[^a-z0-9]', ' ', name)
    return " ".join(name.split())

def safe_float(val):
    try:
        if pd.isna(val): return None
        return float(str(val).replace(',', '').strip())
    except:
        return None

def apply_split_adjustments(company, splits_cache):
    """
    Adjusts per-share metrics (prices, book value, etc.) if a stock split 
    occurred after the data was scraped/downloaded.
    """
    symbol = company.get('Symbol')
    scrape_date = company.get('Scrape_Date')
    
    if not symbol or not scrape_date or symbol not in splits_cache:
        return
        
    splits = splits_cache[symbol].get('splits', [])
    if not splits:
        return
        
    multiplier = 1.0
    for split in splits:
        split_date = split['date']
        ratio = split['ratio']
        if scrape_date < split_date:
            multiplier *= ratio
            
    if multiplier != 1.0:
        # Adjust per-share metrics downwards
        divide_fields = [
            'Current_Price', 'Current_Price_Excel', 
            'High_52W', 'Low_52W', 'High_Price', 'Low_Price',
            'All_Time_High', 'Book_Value', 'Face_Value',
            'Target_Upside_Price', 'Target_Price'
        ]
        for field in divide_fields:
            if company.get(field) is not None:
                company[field] = round(company[field] / multiplier, 2)
                
        # Adjust shares upwards (since each old share becomes `multiplier` new shares)
        if company.get('Adj_Shares_Cr') is not None:
            company['Adj_Shares_Cr'] = round(company['Adj_Shares_Cr'] * multiplier, 2)


# =============================================================================
# INDUSTRY & SECTOR SCRAPING FALLBACK
# =============================================================================

def load_industry_cache():
    if os.path.exists(INDUSTRY_CACHE_FILE):
        try:
            with open(INDUSTRY_CACHE_FILE, 'r') as f:
                return json.load(f)
        except:
            return {}
    return {}

def save_industry_cache(cache):
    try:
        with open(INDUSTRY_CACHE_FILE, 'w') as f:
            json.dump(cache, f, indent=4)
    except:
        pass

# Networking removed - moved to industry_manager.py
# scrape_company_details removed - moved to industry_manager.py

def calculate_reserve_health(file_path, df=None):
    """
    Calculates reserve health based on the trend in reserves over all available years.
    Returns: (score, label, years_analyzed, growth_rates)
        score: 1-5 (1=Weak, 2=Declining, 3=Stable, 4=Growing, 5=Strong)
        label: String label for display
        years_analyzed: Number of years of data used
        growth_rates: List of YoY growth rates
    Pass pre-loaded df to avoid redundant file reads.
    """
    try:
        if df is None:
            df = pd.read_excel(file_path, sheet_name='Data Sheet', header=None)
        
        # Find reserves row
        reserves_vals = []
        for i, row in df.iterrows():
            label = str(row[0]).strip().lower()
            if label == 'reserves':
                # Get all numeric values from the row (skip first column which is label)
                for val in row.iloc[1:]:
                    num = safe_float(val)
                    if num is not None and num != 0:
                        reserves_vals.append(num)
                break
        
        if len(reserves_vals) < 2:
            return None, None, 0, []
        
        # Calculate YoY growth rates (oldest to newest, so we reverse for chronological order)
        # Data in Excel is typically newest first, so we need to check
        # If first value > last value, data is newest-first (reverse it)
        if len(reserves_vals) >= 2 and reserves_vals[0] > reserves_vals[-1] * 0.5:
            # Likely newest-first, use as-is for growth calculation (compare consecutive)
            pass
        
        growth_rates = []
        for i in range(1, len(reserves_vals)):
            prev = reserves_vals[i-1]
            curr = reserves_vals[i]
            if prev != 0:
                growth = ((curr - prev) / abs(prev)) * 100
                growth_rates.append(round(growth, 1))
        
        if not growth_rates:
            return None, None, 0, []
        
        years_analyzed = len(reserves_vals)
        
        # Analyze trend
        positive_count = sum(1 for g in growth_rates if g > 0)
        negative_count = sum(1 for g in growth_rates if g < 0)
        stable_count = sum(1 for g in growth_rates if -5 <= g <= 5)
        total = len(growth_rates)
        
        avg_growth = sum(growth_rates) / total
        
        # Scoring logic
        if positive_count == total and avg_growth > 5:
            score, label = 5, "Strong"
        elif positive_count >= total * 0.7 and avg_growth > 0:
            score, label = 4, "Growing"
        elif stable_count >= total * 0.5 or abs(avg_growth) <= 5:
            score, label = 3, "Stable"
        elif negative_count >= total * 0.7:
            score, label = 2, "Declining"
        elif negative_count == total or avg_growth < -10:
            score, label = 1, "Weak"
        else:
            # Mixed trend - use average to decide
            if avg_growth > 5:
                score, label = 4, "Growing"
            elif avg_growth > 0:
                score, label = 3, "Stable"
            elif avg_growth > -5:
                score, label = 3, "Stable"
            else:
                score, label = 2, "Declining"
        
        return score, label, years_analyzed, growth_rates
        
    except Exception as e:
        return None, None, 0, []

def extract_advanced_metrics(file_path, df_data=None):
    """
    Extracts PE ratio and other metrics from the Excel workbook.
    Uses the new Excel structure where dates are in 'Report Date' rows within sections.
    Pass pre-loaded df_data to avoid redundant file reads.
    """
    metrics = {
        'PE_Ratio_Excel': None
    }

    try:
        # Get all metrics from 'Data Sheet' (primary source)
        if df_data is None:
            df_data = pd.read_excel(file_path, sheet_name='Data Sheet', header=None)

        # Detect Standalone vs Consolidated from the sheet
        metrics['Data_Type'] = 'Standalone'
        for i in range(min(5, len(df_data))):
            header_val = str(df_data.iloc[i, 1]).upper() if pd.notna(df_data.iloc[i, 1]) else ''
            if 'CONSOLIDATED' in header_val:
                metrics['Data_Type'] = 'Consolidated'
                break

        # 1. Find the QUARTERLY section and get date keys
        quarterly_date_row, quarterly_date_keys = find_quarterly_section(df_data)

        # Get the 3 most recent quarters for mapping
        latest_quarters = get_latest_quarters(quarterly_date_keys, n=15)  # Get all available quarters

        # Store quarter names for dashboard reference (Q1 = most recent, Q2 = previous, etc.)
        if len(latest_quarters) >= 3:
            metrics['_Q1'] = latest_quarters[0][1]  # Most recent (e.g., Dec_2025)
            metrics['_Q2'] = latest_quarters[1][1]  # Previous (e.g., Sep_2025)
            metrics['_Q3'] = latest_quarters[2][1]  # Year ago quarter (e.g., Jun_2025)
            if len(latest_quarters) >= 4:
                metrics['_Q4'] = latest_quarters[3][1]  # For YoY comparison

        # 2. Map all relevant rows from Data Sheet
        row_map = {}
        row_indices = {}
        for i, row in df_data.iterrows():
            label = str(row[0]).strip().lower()
            vals = row.iloc[1:].tolist()
            # Extract both financial statement items AND ratio metrics
            # Expanded for full Excel data extraction
            if label in ['profit before tax', 'depreciation', 'other income', 'reserves', 'borrowings',
                         'equity share capital', 'return on average capital employed', 'debt to equity',
                         'return on capital employed', 'return on equity', 'debt equity ratio',
                         'sales', 'net profit', 'operating profit', 'expenses', 'interest', 'tax',
                         'other liabilities', 'total liabilities', 'fixed assets', 'cwip', 'investments',
                         'other assets', 'total assets', 'dividend amount',
                         'price to book value', 'price to book', 'pb ratio',
                         'pledged percentage', 'promoter pledged', 'pledged',
                         'return on assets', 'roa',
                         'high price', 'low price', '52 week high', '52 week low',
                         'target', 'target price', 'target upside',
                         'face value', 'face_value',
                         'total', 'total assets',
                         'adjusted equity shares in cr']:
                row_map[label] = vals
                row_indices[label] = i


        # 4a. Extract Price to Book Value
        ptb_labels = ['price to book value', 'price to book', 'pb ratio']
        for ptb_label in ptb_labels:
            if ptb_label in row_map:
                vals = [safe_float(v) for v in row_map[ptb_label] if safe_float(v) is not None]
                if vals:
                    metrics['Price_to_Book'] = vals[-1]
                    break

        # 4b. Extract Pledged Percentage
        pledged_labels = ['pledged percentage', 'promoter pledged', 'pledged']
        for pledged_label in pledged_labels:
            if pledged_label in row_map:
                vals = [safe_float(v) for v in row_map[pledged_label] if safe_float(v) is not None]
                if vals:
                    metrics['Pledged_Percentage'] = vals[-1]
                    break

        # 4c. Extract Return on Assets
        roa_labels = ['return on assets', 'roa']
        for roa_label in roa_labels:
            if roa_label in row_map:
                vals = [safe_float(v) for v in row_map[roa_label] if safe_float(v) is not None]
                if vals:
                    metrics['Return_on_Assets'] = vals[-1]
                    break

        # 4c-1. Extract Target Price / Upside
        target_labels = ['target', 'target price', 'target upside']
        for target_label in target_labels:
            if target_label in row_map:
                vals = [safe_float(v) for v in row_map[target_label] if safe_float(v) is not None]
                if vals:
                    metrics['Target_Upside'] = vals[-1]
                    break

        # 4c-1-1. Extract Adjusted Equity Shares in Cr (for Book Value / Dividend Yield calculation)
        if 'adjusted equity shares in cr' in row_map:
            vals = [safe_float(v) for v in row_map['adjusted equity shares in cr'] if safe_float(v) is not None]
            if vals:
                metrics['Adj_Shares_Cr'] = vals[-1]  # Most recent year

        # 4c-1-2. Extract High Price
        if 'high price' in row_map:
            vals = [safe_float(v) for v in row_map['high price'] if safe_float(v) is not None]
            if vals:
                metrics['High_Price'] = vals[-1]

        # 4c-2. Extract Debt to Equity Ratio
        dte_labels = ['debt to equity', 'debt equity ratio']
        for dte_label in dte_labels:
            if dte_label in row_map:
                vals = [safe_float(v) for v in row_map[dte_label] if safe_float(v) is not None]
                if vals:
                    metrics['Debt_to_Equity'] = vals[-1]
                    break
        
        # Fallback calculation: Debt / Equity
        # CRITICAL FIX: Ensure all values come from the SAME column (same time period)
        # 4d-2. Force Custom D/E Calculation (Overrides Excel value for consistency)
        # Try to find common column (same year) first
        borrowings_row = row_map.get('borrowings', [])
        esc_row = row_map.get('equity share capital', [])
        reserves_row = row_map.get('reserves', [])
        
        borrowings_vals = [(i, safe_float(v)) for i, v in enumerate(borrowings_row) if safe_float(v) is not None]
        esc_vals = [(i, safe_float(v)) for i, v in enumerate(esc_row) if safe_float(v) is not None]
        reserves_vals = [(i, safe_float(v)) for i, v in enumerate(reserves_row) if safe_float(v) is not None]
        
        # indices
        borrowings_indices = {idx for idx, val in borrowings_vals}
        esc_indices = {idx for idx, val in esc_vals}
        reserves_indices = {idx for idx, val in reserves_vals}
        
        # 1. Strict Mode: All three in same column
        common_indices = borrowings_indices & esc_indices & reserves_indices
        custom_de_calculated = False
        
        if common_indices:
            target_idx = max(common_indices)
            borrowings = next(val for idx, val in borrowings_vals if idx == target_idx)
            esc = next(val for idx, val in esc_vals if idx == target_idx)
            reserves = next(val for idx, val in reserves_vals if idx == target_idx)
            
            total_equity = esc + reserves
            if total_equity > 0:
                metrics['Custom_DE_Ratio'] = round(borrowings / total_equity, 2)
                metrics['Debt_to_Equity'] = metrics['Custom_DE_Ratio']
                custom_de_calculated = True
            elif total_equity < 0:
                metrics['Custom_DE_Ratio'] = 99.9
                metrics['Debt_to_Equity'] = 99.9
                custom_de_calculated = True

        # 2. Relaxed Mode: Use latest available for each (if strict failed)
        if not custom_de_calculated and esc_vals and reserves_vals:
            # Use latest available value for each
            # If borrowings are missing, assume 0 for debt calculation purposes if equity exists
            borrowings = borrowings_vals[-1][1] if borrowings_vals else 0.0
            esc = esc_vals[-1][1]
            reserves = reserves_vals[-1][1]
            
            total_equity = esc + reserves
            if total_equity > 0:
                metrics['Custom_DE_Ratio'] = round(borrowings / total_equity, 2)
                metrics['Debt_to_Equity'] = metrics['Custom_DE_Ratio']
            elif total_equity < 0:
                metrics['Custom_DE_Ratio'] = 99.9
                metrics['Debt_to_Equity'] = 99.9


        # 4d. Extract All-Time High from PRICE row (Row 89 typically)
        # Find the PRICE section and get max historical price
        for i, row in df_data.iterrows():
            label = str(row[0]).strip().upper()
            if label == 'PRICE:' or label == 'PRICE':
                price_values = [safe_float(v) for v in row.iloc[1:].tolist() if safe_float(v) is not None]
                if price_values:
                    metrics['All_Time_High'] = max(price_values)
                break

        # 4e. Get Current Price and other fundamental ratios for comparison/fallback
        # These are typically in the first column header or dedicated rows
        header_ratios = {
            'current price': 'Current_Price',
            'stock p/e': 'Stock_P_E',
            'book value': 'Book_Value',
            'dividend yield': 'Dividend_Yield',
            'roce': 'ROCE',
            'roe': 'ROE',
            'face value': 'Face_Value'
        }
        
        for i, row in df_data.iterrows():
            label = str(row[0]).strip().lower()
            if label in header_ratios:
                val = safe_float(row.iloc[1])
                if val:
                    metrics[header_ratios[label]] = val
                if label == 'current price':
                    metrics['Current_Price_Excel'] = val

        # 4f. Extract Total Assets and Total Liabilities for ROA calculation
        # In the v2.1 Excel balance sheet section there are TWO 'Total' rows:
        #   Row 61 (first  'Total') = Total Liabilities
        #   Row 66 (second 'Total') = Total Assets
        # Previous code took the FIRST 'total' which is LIABILITIES, not ASSETS.
        balance_sheet_found = False
        total_count_bs = 0
        for i, row in df_data.iterrows():
            label = str(row[0]).strip().lower()
            if 'balance sheet' in label:
                balance_sheet_found = True
                total_count_bs = 0
                continue
            if balance_sheet_found and label == 'total':
                total_count_bs += 1
                vals = [safe_float(v) for v in row.iloc[1:].tolist() if safe_float(v) is not None]
                if vals:
                    if total_count_bs == 1:
                        metrics['Total_Liabilities'] = vals[-1]  # First total = liabilities
                    elif total_count_bs == 2:
                        metrics['Total_Assets'] = vals[-1]       # Second total = assets
                        break  # Done — no need to keep scanning
            # Stop if we leave the balance sheet section
            if balance_sheet_found and total_count_bs == 0 and label in ['cash flow', 'ratios', 'shareholding', 'quarters', 'price:', 'derived:']:
                break

        # ROA and Net_Profit_Annual moved to section 7a (Annual P&L) for better accuracy

        # 5. Extract Quarterly Metrics (all P&L fields) using proper date keys
        # We need to find these metrics WITHIN the quarterly section (after the Quarters marker)
        target_metrics = {
            'sales': 'Sales',
            'net profit': 'Net_profit',
            'profit before tax': 'PBT',
            'depreciation': 'Depreciation',
            'other income': 'Other_Income',
            'expenses': 'Expenses',
            'interest': 'Interest',
            'tax': 'Tax',
            'operating profit': 'Operating_Profit'
        }

        # Find quarterly section metrics (rows after the quarterly Report Date row)
        if quarterly_date_row is not None:
            quarterly_row_map = {}
            for i in range(quarterly_date_row + 1, min(quarterly_date_row + 20, len(df_data))):
                label = str(df_data.iloc[i, 0]).strip().lower()
                if label in target_metrics:
                    quarterly_row_map[label] = df_data.iloc[i, 1:].tolist()
                # Stop if we hit another section
                if label in ['balance sheet', 'cash flow', 'ratios', 'shareholding']:
                    break

            # Map quarterly metrics using date keys
            for label, prefix in target_metrics.items():
                if label in quarterly_row_map:
                    values = quarterly_row_map[label]
                    for idx, date_key in enumerate(quarterly_date_keys):
                        if date_key and idx < len(values):
                            key = f"{prefix}_{date_key}"
                            metrics[key] = safe_float(values[idx])

        # 6. Extract Balance Sheet data (latest year)
        try:
            balance_sheet_row = None
            for i in range(len(df_data)):
                label = str(df_data.iloc[i, 0]).strip().lower()
                if 'balance sheet' in label:
                    balance_sheet_row = i
                    break
            
            if balance_sheet_row is not None:
                # Excel labels differ from expected: 'Net Block' = Fixed Assets, 'Capital Work in Progress' = CWIP
                bs_metrics = {
                    'equity share capital': 'Equity_Share_Capital',
                    'reserves': 'Reserves',
                    'borrowings': 'Borrowings',
                    'other liabilities': 'Other_Liabilities',
                    'net block': 'Fixed_Assets',  # Excel uses 'Net Block'
                    'capital work in progress': 'CWIP',  # Excel uses full name
                    'investments': 'Investments',
                    'other assets': 'Other_Assets'
                }
                
                total_count = 0  # Track 'Total' appearances (first=liabilities, second=assets)
                for i in range(balance_sheet_row + 1, min(balance_sheet_row + 25, len(df_data))):
                    label = str(df_data.iloc[i, 0]).strip().lower()
                    
                    # Handle 'Total' specially - first is Total Liabilities, second is Total Assets
                    if label == 'total':
                        total_count += 1
                        row_values = df_data.iloc[i, 1:].tolist()
                        for val in reversed(row_values):
                            if pd.notna(val) and str(val).strip():
                                if total_count == 1:
                                    metrics['Total_Liabilities'] = safe_float(val)
                                else:
                                    metrics['Total_Assets'] = safe_float(val)
                                break
                    elif label in bs_metrics:
                        # Get latest value (last non-null column)
                        row_values = df_data.iloc[i, 1:].tolist()
                        for val in reversed(row_values):
                            if pd.notna(val) and str(val).strip():
                                metrics[bs_metrics[label]] = safe_float(val)
                                break
                    # Stop if we hit another section
                    if label in ['cash flow', 'ratios', 'shareholding', 'quarters']:
                        break
        except Exception as e:
            pass

        # =====================================================
        # 7. COMPLETE HISTORICAL DATA EXTRACTION
        # Extract ALL years of Annual P&L and Balance Sheet data
        # =====================================================
        # 7a. Annual P&L - All Years (rows 15-30 typically)
        try:
            pl_section_row = None
            for i in range(len(df_data)):
                label = str(df_data.iloc[i, 0]).strip().lower()
                if 'profit & loss' in label or label == 'profit & loss':
                    pl_section_row = i
                    break
            
            # If not found, try PROFIT & LOSS header
            if pl_section_row is None:
                for i in range(len(df_data)):
                    label = str(df_data.iloc[i, 0]).strip().upper()
                    if label == 'PROFIT & LOSS':
                        pl_section_row = i
                        break
            
            if pl_section_row is not None:
                # Get annual date keys from Report Date row
                annual_date_row = None
                for i in range(pl_section_row, min(pl_section_row + 5, len(df_data))):
                    label = str(df_data.iloc[i, 0]).strip().lower()
                    if 'report date' in label:
                        annual_date_row = i
                        break
                
                if annual_date_row is not None:
                    annual_date_keys = [parse_date_to_key(d) for d in df_data.iloc[annual_date_row, 1:].tolist()]
                    
                    # P&L items to extract with all years - COMPLETE list
                    pl_items = {
                        'sales': 'Annual_Sales',
                        'raw material cost': 'Annual_RawMaterial',
                        'change in inventory': 'Annual_InventoryChange',
                        'power and fuel': 'Annual_PowerFuel',
                        'other mfr. exp': 'Annual_OtherMfr',
                        'employee cost': 'Annual_Employee',
                        'selling and admin': 'Annual_SellingAdmin',
                        'other expenses': 'Annual_OtherExp',
                        'other income': 'Annual_OtherIncome',
                        'depreciation': 'Annual_Depreciation',
                        'interest': 'Annual_Interest',
                        'profit before tax': 'Annual_PBT',
                        'tax': 'Annual_Tax',
                        'net profit': 'Annual_NetProfit',
                        'dividend amount': 'Annual_Dividend',
                        'operating profit': 'Annual_OperatingProfit',
                        'eps': 'Annual_EPS'
                    }
                    
                    # Extract each P&L item for all years
                    # Expense rows = all rows between Sales and Other Income
                    sales_row = None
                    other_income_row = None
                    expense_rows = []

                    for i in range(annual_date_row + 1, min(annual_date_row + 20, len(df_data))):
                        label = str(df_data.iloc[i, 0]).strip().lower()
                        if label == 'sales':
                            sales_row = i
                        elif label == 'other income':
                            other_income_row = i

                        # Collect expense rows: every row between Sales and Other Income
                        if sales_row is not None and other_income_row is None and i > sales_row:
                            expense_rows.append(i)

                        if label in pl_items:
                            prefix = pl_items[label]
                            row_values = df_data.iloc[i, 1:].tolist()
                            for idx, date_key in enumerate(annual_date_keys):
                                if date_key and idx < len(row_values):
                                    val = safe_float(row_values[idx])
                                    if val is not None:
                                        metrics[f"{prefix}_{date_key}"] = val

                        # Stop at Balance Sheet section
                        if 'balance sheet' in label.lower():
                            break

                    # Calculate Annual Operating Profit = Sales - Total Expenses
                    # (Annual section does not have an explicit Operating Profit row;
                    #  expenses are all rows between Sales and Other Income)
                    if sales_row is not None and expense_rows:
                        for idx, date_key in enumerate(annual_date_keys):
                            if not date_key: continue
                            sales_val = metrics.get(f"Annual_Sales_{date_key}")
                            if sales_val is not None:
                                total_expenses = 0
                                found_expenses = False
                                for r_idx in expense_rows:
                                    label = str(df_data.iloc[r_idx, 0]).strip().lower()
                                    exp_val = safe_float(df_data.iloc[r_idx, idx + 1])
                                    if exp_val is not None:
                                        if "change in inventory" in label:
                                            total_expenses -= exp_val
                                        else:
                                            total_expenses += exp_val
                                        found_expenses = True
                                if found_expenses:
                                    metrics[f"Annual_OperatingProfit_{date_key}"] = round(sales_val - total_expenses, 2)

                    # Extract the LATEST Annual Net Profit for general metrics/ROA
                    if annual_date_keys:
                        latest_date_key = annual_date_keys[-1]
                        latest_net_profit = metrics.get(f"Annual_NetProfit_{latest_date_key}")
                        if latest_net_profit is not None:
                            metrics['Net_Profit_Annual'] = latest_net_profit
                            
                            # Recalculate ROA using this correct annual profit
                            total_assets = metrics.get('Total_Assets')
                            if total_assets and total_assets > 0:
                                metrics['Return_on_Assets'] = round((latest_net_profit / total_assets) * 100, 2)

                            # Calculate ROE from balance sheet if not directly scraped from web
                            # ROE = Net Profit / Shareholder Equity * 100
                            # Shareholder Equity = Equity Share Capital + Reserves
                            if metrics.get('ROE') is None:
                                equity_capital = metrics.get('Equity_Share_Capital')
                                reserves = metrics.get('Reserves')
                                if equity_capital is not None and reserves is not None:
                                    shareholder_equity = equity_capital + reserves
                                    if shareholder_equity > 0:
                                        metrics['ROE'] = round((latest_net_profit / shareholder_equity) * 100, 2)

                            # Calculate ROCE from balance sheet if not directly scraped from web
                            # ROCE = EBIT / Capital Employed * 100
                            # EBIT = PBT + Interest, Capital Employed = Equity + Reserves + Borrowings
                            if metrics.get('ROCE') is None:
                                pbt = metrics.get(f'Annual_PBT_{latest_date_key}')
                                interest = metrics.get(f'Annual_Interest_{latest_date_key}')
                                equity_capital = metrics.get('Equity_Share_Capital')
                                reserves = metrics.get('Reserves')
                                borrowings = metrics.get('Borrowings')
                                if pbt is not None and interest is not None and equity_capital is not None and reserves is not None and borrowings is not None:
                                    ebit = pbt + interest  # EBIT = PBT + Interest
                                    capital_employed = equity_capital + reserves + borrowings
                                    if capital_employed > 0:
                                        metrics['ROCE'] = round((ebit / capital_employed) * 100, 2)

                            # Store latest depreciation key for P/E calculation later (needs Market_Cap from company dict)
                            metrics['_latest_annual_key'] = latest_date_key
        except Exception as e:
            pass

        # 7b. Annual Balance Sheet - All Years (rows 55-70 typically)
        try:
            bs_section_row = None
            for i in range(len(df_data)):
                label = str(df_data.iloc[i, 0]).strip().lower()
                if 'balance sheet' in label:
                    bs_section_row = i
                    break
            
            if bs_section_row is not None:
                # Get annual date keys from Balance Sheet Report Date row
                bs_date_row = None
                for i in range(bs_section_row, min(bs_section_row + 5, len(df_data))):
                    label = str(df_data.iloc[i, 0]).strip().lower()
                    if 'report date' in label:
                        bs_date_row = i
                        break
                
                if bs_date_row is not None:
                    bs_date_keys = [parse_date_to_key(d) for d in df_data.iloc[bs_date_row, 1:].tolist()]
                    
                    # Balance Sheet items to extract with all years
                    bs_items = {
                        'equity share capital': 'Annual_Equity',
                        'reserves': 'Annual_Reserves',
                        'borrowings': 'Annual_Borrowings',
                        'other liabilities': 'Annual_OtherLiab',
                        'net block': 'Annual_FixedAssets',
                        'capital work in progress': 'Annual_CWIP',
                        'investments': 'Annual_Investments',
                        'other assets': 'Annual_OtherAssets',
                        'receivables': 'Annual_Receivables',
                        'inventory': 'Annual_Inventory',
                        'cash & bank': 'Annual_Cash'
                    }
                    
                    total_count = 0
                    for i in range(bs_date_row + 1, min(bs_date_row + 20, len(df_data))):
                        label = str(df_data.iloc[i, 0]).strip().lower()
                        
                        # Handle Total rows (first = Total Liabilities, second = Total Assets)
                        if label == 'total':
                            total_count += 1
                            prefix = 'Annual_TotalLiab' if total_count == 1 else 'Annual_TotalAssets'
                            row_values = df_data.iloc[i, 1:].tolist()
                            for idx, date_key in enumerate(bs_date_keys):
                                if date_key and idx < len(row_values):
                                    val = safe_float(row_values[idx])
                                    if val is not None:
                                        metrics[f"{prefix}_{date_key}"] = val
                        elif label in bs_items:
                            prefix = bs_items[label]
                            row_values = df_data.iloc[i, 1:].tolist()
                            for idx, date_key in enumerate(bs_date_keys):
                                if date_key and idx < len(row_values):
                                    val = safe_float(row_values[idx])
                                    if val is not None:
                                        metrics[f"{prefix}_{date_key}"] = val
                        
                        # Stop at Cash Flow section
                        if 'cash flow' in label:
                            break
        except Exception as e:
            pass

        # 7b-post: Recalibrate _latest_annual_key to the latest year with complete Balance Sheet data.
        # For companies where P&L has an extra year vs Balance Sheet (e.g. Dec_2025 results just filed
        # but balance sheet data still only through Dec_2024), the Book Value calculation would fail.
        # Find the most recent year where BOTH Annual_Equity and Annual_Reserves are populated.
        try:
            lak = metrics.get('_latest_annual_key')
            if lak and metrics.get(f'Annual_Equity_{lak}') is None:
                # Sort candidate keys chronologically using (year, month_num) tuples
                month_to_num = {v: k for k, v in MONTH_ABBR.items()}
                def _key_to_sortable(s):
                    try:
                        mon, yr = s.split('_')
                        return (int(yr), month_to_num.get(mon, 0))
                    except Exception:
                        return (0, 0)
                all_equity_keys = sorted(
                    [k.replace('Annual_Equity_', '') for k in metrics if k.startswith('Annual_Equity_')],
                    key=_key_to_sortable,
                    reverse=True
                )
                for candidate in all_equity_keys:
                    if metrics.get(f'Annual_Equity_{candidate}') is not None and \
                       metrics.get(f'Annual_Reserves_{candidate}') is not None:
                        metrics['_latest_annual_key'] = candidate
                        break
        except Exception:
            pass

        # 7c. Annual Cash Flow - All Years
        try:
            cf_section_row = None
            for i in range(len(df_data)):
                label = str(df_data.iloc[i, 0]).strip().lower()
                if 'cash flow' in label or label == 'cash flow':
                    cf_section_row = i
                    break
            
            if cf_section_row is not None:
                # Use annual_date_keys (same as P&L/BS typically)
                # But let's find the report date row in this section just in case
                cf_date_row = None
                for i in range(cf_section_row, min(cf_section_row + 5, len(df_data))):
                    label = str(df_data.iloc[i, 0]).strip().lower()
                    if 'report date' in label:
                        cf_date_row = i
                        break
                
                if cf_date_row is not None:
                    cf_date_keys = [parse_date_to_key(d) for d in df_data.iloc[cf_date_row, 1:].tolist()]
                    
                    cf_items = {
                        'cash from operating activity': 'Annual_CF_Operating',
                        'cash from investing activity': 'Annual_CF_Investing',
                        'cash from financing activity': 'Annual_CF_Financing',
                        'net cash flow': 'Annual_CF_Net'
                    }
                    
                    for i in range(cf_date_row + 1, min(cf_date_row + 15, len(df_data))):
                        label = str(df_data.iloc[i, 0]).strip().lower()
                        if label in cf_items:
                            prefix = cf_items[label]
                            row_values = df_data.iloc[i, 1:].tolist()
                            for idx, date_key in enumerate(cf_date_keys):
                                if date_key and idx < len(row_values):
                                    val = safe_float(row_values[idx])
                                    if val is not None:
                                        metrics[f"{prefix}_{date_key}"] = val
                        if 'ratios' in label: break
        except Exception as e:
            pass

        # 7d. Annual Ratios - All Years
        try:
            ratio_section_row = None
            for i in range(len(df_data)):
                label = str(df_data.iloc[i, 0]).strip().lower()
                if 'ratio' in label:
                    ratio_section_row = i
                    break
            
            if ratio_section_row is not None:
                ratio_date_row = None
                # Look for header row: either 'report date' or a row with multiple dates
                for i in range(ratio_section_row, min(ratio_section_row + 5, len(df_data))):
                    row_content = [str(x).strip().lower() for x in df_data.iloc[i, 0:5].tolist()]
                    if 'report date' in row_content[0] or any('mar ' in str(x).lower() or 'dec ' in str(x).lower() for x in row_content[1:]):
                        ratio_date_row = i
                        break
                
                if ratio_date_row is not None:
                    ratio_date_keys = [parse_date_to_key(d) for d in df_data.iloc[ratio_date_row, 1:].tolist()]
                    
                    # Extract ALL rows in ratios section
                    for i in range(ratio_date_row + 1, min(ratio_date_row + 20, len(df_data))):
                        label = str(df_data.iloc[i, 0]).strip()
                        if not label or 'shareholding' in label.lower(): break
                        
                        prefix = f"Ratio_{label.replace(' ', '_').replace('%', 'Pct')}"
                        row_values = df_data.iloc[i, 1:].tolist()
                        for idx, date_key in enumerate(ratio_date_keys):
                            if date_key and idx < len(row_values):
                                val = safe_float(row_values[idx])
                                if val is not None:
                                    metrics[f"{prefix}_{date_key}"] = val
        except Exception as e:
            pass

        # 7e. Shareholding Pattern - All Quarters (at the end)
        try:
            sh_section_row = None
            for i in range(len(df_data)):
                label = str(df_data.iloc[i, 0]).strip().lower()
                if 'shareholding' in label:
                    sh_section_row = i
                    break
            
            if sh_section_row is not None:
                sh_date_row = None
                for i in range(sh_section_row, min(sh_section_row + 5, len(df_data))):
                    row_content = [str(x).strip().lower() for x in df_data.iloc[i, 0:5].tolist()]
                    if 'report date' in row_content[0] or any('mar ' in str(x).lower() or 'dec ' in str(x).lower() for x in row_content[1:]):
                        sh_date_row = i
                        break
                
                if sh_date_row is not None:
                    sh_date_keys = [parse_date_to_key(d) for d in df_data.iloc[sh_date_row, 1:].tolist()]
                    
                    for i in range(sh_date_row + 1, min(sh_date_row + 15, len(df_data))):
                        label = str(df_data.iloc[i, 0]).strip()
                        if not label: continue
                        if 'number of shareholders' in label.lower(): break
                        
                        prefix = f"SH_{label.replace(' ', '_').replace('%', 'Pct')}"
                        row_values = df_data.iloc[i, 1:].tolist()
                        for idx, date_key in enumerate(sh_date_keys):
                            if date_key and idx < len(row_values):
                                val = safe_float(row_values[idx])
                                if val is not None:
                                    metrics[f"{prefix}_{date_key}"] = val
        except Exception as e:
            pass

    except Exception as e:
        print(f"    Error extracting advanced metrics from {file_path}: {e}")

    return metrics

# =============================================================================
# EXCEL METRIC EXTRACTION
# =============================================================================

def extract_company_from_excel(file_path):
    """
    Extract basic company data directly from a downloaded Excel file.
    Used for companies that exist in downloads but not in master file.
    """
    try:
        df = pd.read_excel(file_path, sheet_name='Data Sheet', header=None)
        symbol = os.path.basename(file_path).replace('.xlsx', '')
        
        # Row indices in Screener Excel files
        company_name = str(df.iloc[0, 1]).strip() if pd.notna(df.iloc[0, 1]) else symbol
        
        # Extract key metrics from standard positions
        company_data = {
            'Company': company_name,
            'Symbol': symbol,
            'Url': f"https://www.screener.in/company/{symbol}/#quarters",
            'Data_Type': 'Standalone'  # Default
        }
        
        # Check for Consolidated keyword in header area
        for i in range(min(5, len(df))):
            header_val = str(df.iloc[i, 1]).upper() if pd.notna(df.iloc[i, 1]) else ''
            if 'CONSOLIDATED' in header_val:
                company_data['Data_Type'] = 'Consolidated'
                break
        
        # Find and extract ratios (typically in rows 1-14)
        ratio_map = {
            'market cap': 'Market_Cap',
            'current price': 'Current_Price',
            'stock p/e': 'Stock_P_E',
            'book value': 'Book_Value',
            'dividend yield': 'Dividend_Yield',
            'roce': 'ROCE',
            'roe': 'ROE',
            'face value': 'Face_Value',
            'industry': 'Industry',
            'sector': 'Sector',
            'debt to equity': 'Debt_to_Equity',
            'debt equity ratio': 'Debt_to_Equity'
        }
        
        for i in range(min(20, len(df))):
            label = str(df.iloc[i, 0]).strip().lower() if pd.notna(df.iloc[i, 0]) else ''
            for key, field in ratio_map.items():
                if key in label:
                    val = df.iloc[i, 1]
                    if pd.notna(val):
                        company_data[field] = safe_float(val) if field not in ['Industry', 'Sector'] else str(val)
                    break
        
        # Extract quarterly data (Sales, Profit, etc.) from quarterly section
        quarterly_date_row, quarterly_date_keys = find_quarterly_section(df)
        if quarterly_date_row and quarterly_date_keys:
            latest_quarters = get_latest_quarters(quarterly_date_keys, n=15)  # Get all available quarters
            
            # Store quarter names
            if len(latest_quarters) >= 1:
                company_data['_Q1'] = latest_quarters[0][1]
            if len(latest_quarters) >= 2:
                company_data['_Q2'] = latest_quarters[1][1]
            if len(latest_quarters) >= 3:
                company_data['_Q3'] = latest_quarters[2][1]
            if len(latest_quarters) >= 4:
                company_data['_Q4'] = latest_quarters[3][1]
            
            # Extract Sales, Net Profit, Operating Profit, and other metrics for each quarter
            metrics_to_extract = ['sales', 'net profit', 'operating profit', 'profit before tax', 'depreciation', 'other income', 'expenses', 'interest', 'tax']
            for i in range(quarterly_date_row + 1, min(quarterly_date_row + 15, len(df))):
                label = str(df.iloc[i, 0]).strip().lower() if pd.notna(df.iloc[i, 0]) else ''
                for metric in metrics_to_extract:
                    if label == metric:
                        values = df.iloc[i, 1:].tolist()
                        field_prefix = metric.replace(' ', '_').title().replace('_', '_')
                        if metric == 'sales':
                            field_prefix = 'Sales'
                        elif metric == 'net profit':
                            field_prefix = 'Net_profit'
                        elif metric == 'operating profit':
                            field_prefix = 'Operating_Profit'
                        elif metric == 'profit before tax':
                            field_prefix = 'PBT'
                        elif metric == 'depreciation':
                            field_prefix = 'Depreciation'
                        elif metric == 'other income':
                            field_prefix = 'Other_Income'
                        elif metric == 'expenses':
                            field_prefix = 'Expenses'
                        elif metric == 'interest':
                            field_prefix = 'Interest'
                        elif metric == 'tax':
                            field_prefix = 'Tax'
                        
                        for idx, date_key in enumerate(quarterly_date_keys):
                            if date_key and idx < len(values):
                                val = safe_float(values[idx])
                                if val is not None:
                                    company_data[f'{field_prefix}_{date_key}'] = val
                        break
        
        # If Industry/Sector missing, try cache or scraper
        if not company_data.get('Industry') or not company_data.get('Sector') or company_data.get('Debt_to_Equity') is None:
            cache = load_industry_cache()
            symbol = company_data.get('Symbol')
            
            if symbol in cache:
                company_data['Industry'] = company_data.get('Industry') or cache[symbol].get('Industry')
                company_data['Sector'] = company_data.get('Sector') or cache[symbol].get('Sector')
                if company_data.get('Debt_to_Equity') is None:
                    company_data['Debt_to_Equity'] = cache[symbol].get('Debt_to_Equity')
            
            # If still missing even after cache check, just skip (no network requests in this script)
            if not company_data.get('Industry') or not company_data.get('Sector') or company_data.get('Debt_to_Equity') is None:
                pass
        
        return company_data
    except Exception as e:
        print(f"    Error extracting from {file_path}: {e}")
        return None


def prepare_data():
    master_file = os.path.join(SCRIPT_DIR, "quarterly_results.xlsx")
    if not os.path.exists(master_file):
        # Fallback to parent directory
        parent_master = os.path.join(os.path.dirname(SCRIPT_DIR), "quarterly_results.xlsx")
        if os.path.exists(parent_master):
            master_file = parent_master
        else:
            return
    
    print(f"Data source: {master_file}")
    print(f"Downloads source: {DOWNLOAD_DIR}")

    print("Building Company Lookup Map...")
    # Create name and symbol to file mappings
    name_to_file = {}
    symbol_to_file = {}

    # Load cached name-to-file map to avoid re-reading every Excel on each run
    name_map_cache_file = os.path.join(SCRIPT_DIR, "company_map_cache.json")
    cached_name_map = {}
    cache_mtime = 0
    if os.path.exists(name_map_cache_file):
        try:
            cache_mtime = os.path.getmtime(name_map_cache_file)
            with open(name_map_cache_file, 'r') as f:
                cached_name_map = json.load(f)
        except: pass

    names_updated = 0
    for filename in os.listdir(DOWNLOAD_DIR):
        if filename.endswith(".xlsx"):
            path = os.path.join(DOWNLOAD_DIR, filename)
            # Map by symbol (derived from filename — no file read needed)
            symbol = filename.replace(".xlsx", "").upper()
            symbol_to_file[symbol] = path

            # Map by company name: use cache if file hasn't changed since cache was written
            file_mtime = os.path.getmtime(path)
            if path in cached_name_map and file_mtime < cache_mtime:
                name_to_file[cached_name_map[path]] = path
            else:
                # File is newer than cache or not cached — read it
                try:
                    df_peak = pd.read_excel(path, sheet_name='Data Sheet', nrows=1, usecols=[1], header=None)
                    if not df_peak.empty:
                        norm_name = normalize_company_name(str(df_peak.iloc[0, 0]))
                        name_to_file[norm_name] = path
                        cached_name_map[path] = norm_name
                        names_updated += 1
                except: continue

    # Save updated cache
    try:
        with open(name_map_cache_file, 'w') as f:
            json.dump(cached_name_map, f)
    except: pass
    if names_updated > 0:
        print(f"  Lookup map: {names_updated} files read, {len(name_to_file) - names_updated} from cache")

    print(f"Reading master file {master_file}...")
    # Try to read from 'Raw Data' sheet (old format) or 'Data' sheet (new format)
    try:
        df_raw = pd.read_excel(master_file, sheet_name='Raw Data')
    except ValueError:
        # New format uses 'Data' sheet name
        df_raw = pd.read_excel(master_file, sheet_name='Data')
    
    df_raw = df_raw.where(pd.notnull(df_raw), None)
    
    # Track original Excel sequence
    df_raw['Excel_Order'] = range(1, len(df_raw) + 1)
    
    # NSE FILTER: Keep only companies with alphabetic symbols (NSE-listed)
    # First remove companies with null/NaN symbols
    initial_count = len(df_raw)
    df_raw = df_raw[df_raw['Symbol'].notna()]
    print(f"Null Symbol Filter: Removed {initial_count - len(df_raw)} companies with null symbols.")

    pre_nse_count = len(df_raw)
    df_raw = df_raw[df_raw['Symbol'].apply(lambda x: not str(x).isdigit())]
    print(f"NSE Filter: Removed {pre_nse_count - len(df_raw)} non-NSE companies (numeric symbols).")
    
    # PENNY STOCK FILTER: Market Cap < MARKET_CAP_THRESHOLD Cr
    pre_penny_count = len(df_raw)
    df_raw['Market_Cap'] = pd.to_numeric(df_raw['Market_Cap'], errors='coerce')
    
    # Ensure other key metrics are numeric
    metrics_to_force = [
        'Current_Price', 'Stock_P_E', 'Book_Value', 'Dividend_Yield', 'ROCE', 'ROE',
        'Debt_to_Equity', 'Face_Value', 'High_Price', 'Target_Upside', 'Return_on_Assets',
        'Price_to_Book', 'Pledged_Percentage'
    ]
    for col in metrics_to_force:
        if col in df_raw.columns:
            df_raw[col] = pd.to_numeric(df_raw[col], errors='coerce')
            
    df_raw = df_raw[df_raw['Market_Cap'] >= MARKET_CAP_THRESHOLD]
    print(f"Market Cap Filter: Removed {pre_penny_count - len(df_raw)} stocks below {MARKET_CAP_THRESHOLD}Cr. {len(df_raw)} companies remaining.")
    
    companies = df_raw.to_dict(orient='records')
    
    # === ADD MISSING COMPANIES FROM DOWNLOADS FOLDER ===
    # Get symbols already in master file
    master_symbols = set(str(c.get('Symbol', '')).upper() for c in companies if c.get('Symbol'))

    # Scan downloads folder for missing companies
    missing_added = 0
    skipped_low_mcap = 0
    skipped_no_data = 0
    skipped_bse = 0
    print(f"\nScanning downloads folder for missing companies...")
    print(f"  Master file has {len(master_symbols)} unique symbols")

    for filename in os.listdir(DOWNLOAD_DIR):
        if not filename.endswith('.xlsx'):
            continue
        symbol = filename.replace('.xlsx', '').upper()

        # Skip if already in master
        if symbol in master_symbols:
            continue

        # Skip numeric symbols (BSE-only)
        if symbol.isdigit():
            skipped_bse += 1
            continue

        # Extract data from Excel file
        file_path = os.path.join(DOWNLOAD_DIR, filename)
        try:
            company_data = extract_company_from_excel(file_path)
        except Exception as e:
            print(f"  ! Error extracting {symbol}: {e}")
            company_data = None

        if company_data:
            # Apply market cap filter - but be more lenient for downloaded companies
            mcap = company_data.get('Market_Cap')
            if mcap is not None and mcap < MARKET_CAP_THRESHOLD:
                skipped_low_mcap += 1
                continue

            # If mcap is None, still include the company (user may want to see all downloads)
            if mcap is None:
                company_data['Market_Cap'] = 0  # Default to 0 so it can be sorted

            # Calculate Sales Consistency Score
            try:
                sc_score = calculate_sales_consistency_score(file_path)
                if sc_score:
                    company_data['SC_Score'] = sc_score
            except:
                pass

            # Assign a high order for companies not in master file
            company_data['Excel_Order'] = 10000 + missing_added
            companies.append(company_data)
            master_symbols.add(symbol)
            missing_added += 1
            print(f"  + Added from Excel: {company_data.get('Company', symbol)} ({symbol}) MCap: {mcap}")
        else:
            skipped_no_data += 1

    print(f"\n=== Downloads Processing Summary ===")
    print(f"  Added from downloads: {missing_added}")
    print(f"  Skipped (low market cap): {skipped_low_mcap}")
    print(f"  Skipped (BSE-only numeric): {skipped_bse}")
    print(f"  Skipped (extraction failed): {skipped_no_data}")
    print(f"  Total companies now: {len(companies)}")
    # === END ADD MISSING COMPANIES ===
    
    print(f"\nEnhancing {len(companies)} companies with advanced financial metrics...")
    
    for company in companies:
        master_name = company['Company']
        master_symbol = str(company.get('Symbol', '')).upper()
        norm_master = normalize_company_name(master_name)
        
        # Priority: Match by symbol first (most reliable), then by normalized name
        match_path = symbol_to_file.get(master_symbol) or name_to_file.get(norm_master)
        symbol = company.get('Symbol')

        # Add scrape date (based on Excel file modification date)
        scrape_date = get_scrape_date_for_company(symbol, match_path)
        company['Result_Date'] = scrape_date
        company['Days_Ago'] = get_days_ago(scrape_date)

        # FETCH MISSING INDUSTRY/SECTOR - Moved to industry_manager.py
        # This script is now strictly offline. Missing industry/sector data 
        # should be handled by running industry_manager.py before this script.
        pass

        if match_path:
            # Read the company Excel file ONCE and reuse for all metrics
            company_df = read_company_datasheet(match_path)

            if company_df is not None:
                # 2. Advanced Metrics from Excel (Reserves and Debt)
                try:
                    adv = extract_advanced_metrics(match_path, df_data=company_df)
                    for k, v in adv.items():
                        # Always prioritize advanced metrics for annual calculations, ratios, and scores
                        # NOTE: company[k] may be float('nan') from pandas to_dict() — pd.isna() catches both nan and None
                        existing = company.get(k)
                        existing_is_empty = existing is None or (isinstance(existing, float) and pd.isna(existing))
                        if k.startswith('Annual_') or k.startswith('Ratio_') or 'Score' in k or k == 'Debt_to_Equity' or k == 'Custom_DE_Ratio' or k not in company or existing_is_empty:
                            company[k] = v
                except Exception as e:
                    pass

                # 4. Sales Consistency Score (W.X.Y.Z)
                try:
                    sc_score = calculate_sales_consistency_score(match_path, df=company_df)
                    if sc_score:
                        company['SC_Score'] = sc_score
                except Exception as e:
                    pass

                # 5. Reserve Health Score (trend analysis over all available years)
                try:
                    rh_score, rh_label, rh_years, rh_growth = calculate_reserve_health(match_path, df=company_df)
                    if rh_score is not None:
                        company['Reserve_Health_Score'] = rh_score
                        company['Reserve_Health'] = rh_label
                        company['Reserve_Years'] = rh_years
                except Exception as e:
                    pass

    # Load industry cache once
    industry_cache = load_industry_cache()

    # Load splits cache once
    splits_cache = {}
    splits_cache_file = os.path.join(SCRIPT_DIR, "splits_cache.json")
    if os.path.exists(splits_cache_file):
        try:
            with open(splits_cache_file, 'r') as f:
                splits_cache = json.load(f)
        except Exception:
            pass

    for company in companies:
        # ... (existing loop code until line 1435) ...
        
        # FINAL CHECK: Ensure Industry/Sector/Debt_to_Equity are populated for all
        if not company.get('Industry') or not company.get('Sector') or company.get('Debt_to_Equity') is None:
            symbol = company.get('Symbol')
            if symbol in industry_cache:
                company['Industry'] = company.get('Industry') or industry_cache[symbol].get('Industry')
                company['Sector'] = company.get('Sector') or industry_cache[symbol].get('Sector')
                if company.get('Debt_to_Equity') is None:
                    company['Debt_to_Equity'] = industry_cache[symbol].get('Debt_to_Equity')
                    
        # APPLY SPLITS TO FUNDAMENTAL DATA BEFORE DERIVED METRICS
        apply_split_adjustments(company, splits_cache)

    # Calculate derived metrics (Price to Book, Target Upside, ROA, etc.)
    for company in companies:
        current_price = company.get('Current_Price')

        # Calculate Book Value per share if not scraped from Screener.in web page
        # Book_Value = (Equity_Share_Capital + Reserves) / Adjusted_Equity_Shares_Cr
        bv_val = company.get('Book_Value')
        bv_is_empty = bv_val is None or (isinstance(bv_val, float) and pd.isna(bv_val))
        if bv_is_empty:
            lk = company.get('_latest_annual_key')
            ann_eq  = company.get(f'Annual_Equity_{lk}')  if lk else None
            ann_res = company.get(f'Annual_Reserves_{lk}') if lk else None
            adj_shares = company.get('Adj_Shares_Cr')
            if ann_eq is not None and ann_res is not None and adj_shares and adj_shares > 0:
                company['Book_Value'] = round((ann_eq + ann_res) / adj_shares, 2)

        # Calculate Dividend Yield if not scraped from Screener.in web page
        # Dividend_Yield = (Annual_Dividend / Adj_Shares_Cr / Current_Price) * 100
        # Annual_Dividend is in Crores; Adj_Shares_Cr is in Crores → result is Rs per share
        div_val = company.get('Dividend_Yield')
        div_is_empty = div_val is None or (isinstance(div_val, float) and pd.isna(div_val))
        if div_is_empty:
            lk = company.get('_latest_annual_key')
            ann_div = company.get(f'Annual_Dividend_{lk}') if lk else None
            adj_shares = company.get('Adj_Shares_Cr')
            cp = company.get('Current_Price')
            if ann_div is not None and adj_shares and adj_shares > 0 and cp and cp > 0:
                div_per_share = ann_div / adj_shares   # Both in Crores → Rs per share
                company['Dividend_Yield'] = round((div_per_share / cp) * 100, 2)

        # Price to Book Value — always recompute from current price + book value when available.
        # The scraped P/B from Screener.in often has naming mismatches (e.g. gets Face Value instead).
        # Our own Book_Value (from Excel Adj_Shares calc) is reliable so prefer it.
        book_value = company.get('Book_Value')
        if current_price and book_value and book_value > 0:
            company['Price_to_Book'] = round(current_price / book_value, 2)
        else:
            # Fallback: keep scraped value only if we can't compute it ourselves
            pb_val = company.get('Price_to_Book')
            pb_is_empty = pb_val is None or (isinstance(pb_val, float) and pd.isna(pb_val))
            if not pb_is_empty and current_price and book_value:
                pass  # keep scraped

        # Rename High___Low from scraper to 52-Week High/Low (it contains "339 / 199" or just "339")
        high_low_scraped = company.get('High___Low')
        if high_low_scraped is not None:
            if isinstance(high_low_scraped, str) and '/' in high_low_scraped:
                try:
                    parts = [p.strip() for p in high_low_scraped.split('/')]
                    if len(parts) >= 2:
                        company['High_52W'] = safe_float(parts[0].replace('₹', '').replace(',', ''))
                        company['Low_52W'] = safe_float(parts[1].replace('₹', '').replace(',', ''))
                except: pass
            elif isinstance(high_low_scraped, (int, float)):
                # If only one value, it's usually the High
                company['High_52W'] = float(high_low_scraped)
        
        # Also keep separate High_Price and Low_Price from scraper as 52-week values if available
        if company.get('High_Price'):
            company['High_52W'] = company.get('High_Price')
        if company.get('Low_Price'):
            company['Low_52W'] = company.get('Low_Price')

        # All-Time High: Use from Excel (max historical price), or current price if higher
        all_time_high = company.get('All_Time_High')
        if all_time_high and current_price:
            # If current price exceeds historical max, current price IS the all-time high
            if current_price > all_time_high:
                company['All_Time_High'] = current_price
                company['At_All_Time_High'] = True
            else:
                company['At_All_Time_High'] = False

        # Target Upside % (upside to ALL-TIME HIGH, not 52-week high)
        all_time_high = company.get('All_Time_High')
        if current_price and all_time_high and current_price > 0:
            upside = ((all_time_high - current_price) / current_price) * 100
            company['Target_Upside'] = round(upside, 1)
        else:
            # Fallback to 52-week high if All-Time High not available
            high_52w = company.get('High_52W') or company.get('High___Low')
            if current_price and high_52w and current_price > 0:
                upside = ((high_52w - current_price) / current_price) * 100
                company['Target_Upside'] = round(upside, 1)

        # Stock P/E = Market Cap / TTM Net Profit (last 4 quarters) — matches Screener.in exactly
        # Falls back to Market_Cap / Net_Profit_Annual if fewer than 3 quarters available
        # Only fills in when not already scraped from Screener.in web page
        pe_val = company.get('Stock_P_E')
        pe_is_empty = pe_val is None or (isinstance(pe_val, float) and pd.isna(pe_val))
        if pe_is_empty:
            market_cap = company.get('Market_Cap')
            if market_cap and market_cap > 0:
                q1 = company.get('_Q1'); q2 = company.get('_Q2')
                q3 = company.get('_Q3'); q4 = company.get('_Q4')
                quarters_np = [
                    company.get(f'Net_profit_{q1}') if q1 else None,
                    company.get(f'Net_profit_{q2}') if q2 else None,
                    company.get(f'Net_profit_{q3}') if q3 else None,
                    company.get(f'Net_profit_{q4}') if q4 else None,
                ]
                valid_quarters = [v for v in quarters_np if v is not None]
                ttm = sum(valid_quarters)
                if len(valid_quarters) >= 3 and ttm > 0:
                    company['Stock_P_E'] = round(market_cap / ttm, 2)
                else:
                    # Fallback: annual net profit
                    net_profit = company.get('Net_Profit_Annual')
                    if net_profit and net_profit > 0:
                        company['Stock_P_E'] = round(market_cap / net_profit, 2)

    # Momentum Analysis: Dynamic Quarter Detection (Future-Proof)
    # Uses the _Q1, _Q2, _Q3 quarter names stored in advanced metrics
    for company in companies:
        try:
            # 1. Get Dynamic Quarter Names (set by extract_advanced_metrics)
            q1 = company.get('_Q1')  # Most recent quarter (e.g., Dec_2025)
            q2 = company.get('_Q2')  # Previous quarter (e.g., Sep_2025)
            q3 = company.get('_Q3')  # Two quarters ago (e.g., Jun_2025)
            q4 = company.get('_Q4')  # For YoY comparison if available

            # Find the YoY quarter (same quarter, previous year)
            # If Q1 is Dec_2025, YoY should be Dec_2024
            yoy_quarter = None
            if q1:
                try:
                    parts = q1.split('_')
                    if len(parts) == 2:
                        month_str, year_str = parts
                        yoy_quarter = f"{month_str}_{int(year_str) - 1}"
                except:
                    pass

            # 2. Get Sales, EBIDT, Net Profit using dynamic quarter names
            # Fallback to hardcoded names if dynamic not available (backward compatibility)
            if q1 and q2:
                s_curr = company.get(f'Sales_{q1}')
                s_prev = company.get(f'Sales_{q2}')
                s_year = company.get(f'Sales_{yoy_quarter}') if yoy_quarter else company.get(f'Sales_{q3}')

                p_curr = company.get(f'EBIDT_{q1}')
                p_prev = company.get(f'EBIDT_{q2}')
                p_year = company.get(f'EBIDT_{yoy_quarter}') if yoy_quarter else company.get(f'EBIDT_{q3}')

                int_curr = company.get(f'Interest_{q1}', 0) or 0
                int_prev = company.get(f'Interest_{q2}', 0) or 0
                int_year = company.get(f'Interest_{yoy_quarter}', 0) if yoy_quarter else company.get(f'Interest_{q3}', 0) or 0

                np_curr = company.get(f'Net_profit_{q1}')
                np_prev = company.get(f'Net_profit_{q2}')
                np_year = company.get(f'Net_profit_{yoy_quarter}') if yoy_quarter else company.get(f'Net_profit_{q3}')

                pbt_curr = company.get(f'PBT_{q1}')
                pbt_prev = company.get(f'PBT_{q2}')
                pbt_year = company.get(f'PBT_{yoy_quarter}') if yoy_quarter else company.get(f'PBT_{q3}')

                dep_curr = company.get(f'Depreciation_{q1}', 0) or 0
                dep_prev = company.get(f'Depreciation_{q2}', 0) or 0
                dep_year = company.get(f'Depreciation_{yoy_quarter}', 0) if yoy_quarter else company.get(f'Depreciation_{q3}', 0) or 0

                oi_curr = company.get(f'Other_Income_{q1}', 0) or 0
                oi_prev = company.get(f'Other_Income_{q2}', 0) or 0
                oi_year = company.get(f'Other_Income_{yoy_quarter}', 0) if yoy_quarter else company.get(f'Other_Income_{q3}', 0) or 0
            else:
                # Fallback: try to detect quarters from available keys
                # Filter to only valid quarter keys (Mon_YYYY format), excluding aggregates
                def _is_quarter_key(k, prefix):
                    suffix = k[len(prefix):]
                    parts = suffix.split('_')
                    return len(parts) == 2 and parts[1].isdigit() and len(parts[1]) == 4

                sales_keys = [k for k in company.keys() if k.startswith('Sales_') and _is_quarter_key(k, 'Sales_')]
                if len(sales_keys) >= 2:
                    # Sort by parsing dates
                    def parse_key_date(k):
                        try:
                            parts = k.replace('Sales_', '').split('_')
                            if len(parts) == 2:
                                month_str, year_str = parts
                                month_num = list(MONTH_ABBR.values()).index(month_str) + 1
                                return datetime(int(year_str), month_num, 1)
                        except:
                            pass
                        return datetime(1900, 1, 1)

                    sales_keys = sorted(sales_keys, key=parse_key_date, reverse=True)
                    q1 = sales_keys[0].replace('Sales_', '')
                    q2 = sales_keys[1].replace('Sales_', '') if len(sales_keys) > 1 else None
                    q3 = sales_keys[2].replace('Sales_', '') if len(sales_keys) > 2 else None

                    # Compute YoY quarter: same month, previous year
                    yoy_quarter = None
                    if q1:
                        try:
                            parts = q1.split('_')
                            yoy_quarter = f"{parts[0]}_{int(parts[1]) - 1}"
                        except:
                            pass

                    s_curr = company.get(f'Sales_{q1}')
                    s_prev = company.get(f'Sales_{q2}') if q2 else None
                    s_year = company.get(f'Sales_{yoy_quarter}') if yoy_quarter else company.get(f'Sales_{q3}') if q3 else None

                    # Use EBIDT (Operating Profit) columns from master Excel
                    p_curr = company.get(f'EBIDT_{q1}')
                    p_prev = company.get(f'EBIDT_{q2}') if q2 else None
                    p_year = company.get(f'EBIDT_{yoy_quarter}') if yoy_quarter else company.get(f'EBIDT_{q3}') if q3 else None

                    int_curr = company.get(f'Interest_{q1}', 0) or 0
                    int_prev = company.get(f'Interest_{q2}', 0) if q2 else 0
                    int_year = company.get(f'Interest_{yoy_quarter}', 0) if yoy_quarter else company.get(f'Interest_{q3}', 0) if q3 else 0

                    np_curr = company.get(f'Net_profit_{q1}')
                    np_prev = company.get(f'Net_profit_{q2}') if q2 else None
                    np_year = company.get(f'Net_profit_{yoy_quarter}') if yoy_quarter else company.get(f'Net_profit_{q3}') if q3 else None

                    pbt_curr = company.get(f'PBT_{q1}')
                    pbt_prev = company.get(f'PBT_{q2}') if q2 else None
                    pbt_year = company.get(f'PBT_{yoy_quarter}') if yoy_quarter else company.get(f'PBT_{q3}') if q3 else None

                    dep_curr = company.get(f'Depreciation_{q1}', 0) or 0
                    dep_prev = company.get(f'Depreciation_{q2}', 0) if q2 else 0
                    dep_year = company.get(f'Depreciation_{yoy_quarter}', 0) if yoy_quarter else company.get(f'Depreciation_{q3}', 0) if q3 else 0

                    oi_curr = company.get(f'Other_Income_{q1}', 0) or 0
                    oi_prev = company.get(f'Other_Income_{q2}', 0) if q2 else 0
                    oi_year = company.get(f'Other_Income_{yoy_quarter}', 0) if yoy_quarter else company.get(f'Other_Income_{q3}', 0) if q3 else 0
                else:
                    s_curr = s_prev = s_year = None
                    p_curr = p_prev = p_year = None
                    int_curr = int_prev = int_year = 0
                    np_curr = np_prev = np_year = None
                    pbt_curr = pbt_prev = pbt_year = None
                    dep_curr = dep_prev = dep_year = 0
                    oi_curr = oi_prev = oi_year = 0

            # Store quarter info for dashboard display
            if q1:
                company['Latest_Quarter'] = q1
            if yoy_quarter:
                company['YoY_Quarter'] = yoy_quarter
            
            # Calculate Sales YoY Growth for filtering
            # YoY growth = (Latest Quarter Sales - Same Quarter Last Year) / Same Quarter Last Year * 100
            sales_yoy_growth = None
            if s_curr is not None and s_year is not None and s_year > 0:
                sales_yoy_growth = ((s_curr - s_year) / s_year) * 100
                company['Sales_YoY_Growth'] = round(sales_yoy_growth, 1)
            
            # Quarterly Sales Increased = True if YoY growth is positive
            company['Quarterly_Sales_Increased'] = (sales_yoy_growth is not None and sales_yoy_growth > 0)
            
            # QoQ Sales Increased = True if current quarter > previous quarter
            company['Sales_QoQ_Increased'] = (s_curr is not None and s_prev is not None and s_curr > s_prev)
            
            # Use (Operating Profit - Interest) for growth calculations as requested
            # For financial institutions (Banks, NBFCs, Insurance), also include Other Income
            # Improve detection with name-based fallback
            sector = (company.get('Sector') or '').lower()
            industry = (company.get('Industry') or '').lower()
            name = (company.get('Company') or '').lower()
            financial_keywords = ['bank', 'nbfc', 'insurance', 'finance', 'investment', 'financial services', 'housing', 'mortgage', 'lending', 'mfsl', 'hdfc']
            
            is_financial = 'financial' in sector or \
                           any(kw in industry for kw in ['bank', 'nbfc', 'insurance', 'finance', 'investment']) or \
                           any(kw in name for kw in [' bank', ' banking', ' nbfc', ' finance', ' insurance', ' hdfc', ' icici', ' axis', ' sbi '])
            
            p_curr_raw = (p_curr or 0) - (int_curr or 0) if p_curr is not None else None
            p_prev_raw = (p_prev or 0) - (int_prev or 0) if p_prev is not None else None
            p_year_raw = (p_year or 0) - (int_year or 0) if p_year is not None else None

            if is_financial:
                p_curr_net = (p_curr_raw + (oi_curr or 0)) if p_curr_raw is not None else None
                p_prev_net = (p_prev_raw + (oi_prev or 0)) if p_prev_raw is not None else None
                p_year_net = (p_year_raw + (oi_year or 0)) if p_year_raw is not None else None
            else:
                p_curr_net = p_curr_raw
                p_prev_net = p_prev_raw
                p_year_net = p_year_raw

            # YoY Operating Profit Increased = True if current profit > same quarter last year profit
            company['Profit_YoY_Increased'] = (p_curr_net is not None and p_year_net is not None and p_curr_net > p_year_net)
            
            # QoQ Operating Profit Increased = True if current profit > previous quarter profit
            company['Profit_QoQ_Increased'] = (p_curr_net is not None and p_prev_net is not None and p_curr_net > p_prev_net)
            
            # Calculate Operating Profit YoY Growth %
            if p_curr_net is not None and p_year_net is not None and p_year_net != 0:
                profit_yoy_growth = ((p_curr_net - p_year_net) / abs(p_year_net)) * 100
                company['Profit_YoY_Growth'] = round(profit_yoy_growth, 1)
            
            # Calculate Operating Profit QoQ Growth %
            if p_curr_net is not None and p_prev_net is not None and p_prev_net != 0:
                profit_qoq_growth = ((p_curr_net - p_prev_net) / abs(p_prev_net)) * 100
                company['Profit_QoQ_Growth'] = round(profit_qoq_growth, 1)

            # 7h. Net OP Growth Positive (YoY or QoQ)
            company['Net_OP_Growth_Positive'] = company.get('Profit_YoY_Increased', False) or company.get('Profit_QoQ_Increased', False)

            # 7i. D/E Below Threshold (0.25)
            # EXEMPTION: Financial stocks are NOT filtered by this threshold (as request: "dont exclude them")
            de_ratio = company.get('Custom_DE_Ratio')
            if de_ratio is None:
                de_ratio = company.get('Debt_to_Equity')
            
            # If it's financial, it's always "Below Threshold" (i.e., not excluded)
            company['DE_Below_Threshold'] = is_financial or (de_ratio is not None and de_ratio < 0.25)

        except Exception as e:
            pass

    # Add Download Order based on file modification times (newest first)
    print("Adding download order based on file timestamps...")
    file_times = []
    for filename in os.listdir(DOWNLOAD_DIR):
        if filename.endswith('.xlsx'):
            file_path = os.path.join(DOWNLOAD_DIR, filename)
            mtime = os.path.getmtime(file_path)
            symbol = filename.replace('.xlsx', '').upper()
            file_times.append((symbol, mtime))
    
    # Sort by time descending (newest = 1)
    file_times.sort(key=lambda x: x[1], reverse=True)
    symbol_order = {symbol: idx + 1 for idx, (symbol, _) in enumerate(file_times)}
    
    # Add order to companies
    for company in companies:
        symbol = company.get('Symbol', '').upper()
        if symbol in symbol_order:
            company['Download_Order'] = symbol_order[symbol]
    
    # Merge day change percentage from symbols.json (NSE bhavcopy data)
    symbols_json_path = os.path.join(SCRIPT_DIR, "symbols.json")
    if os.path.exists(symbols_json_path):
        try:
            with open(symbols_json_path, 'r') as f:
                symbols_data = json.load(f)
            sym_lookup = {s['symbol']: s for s in symbols_data if not s.get('isIndex', False)}
            enriched_count = 0
            for company in companies:
                symbol = company.get('Symbol', '').upper()
                if symbol in sym_lookup:
                    sym_info = sym_lookup[symbol]
                    company['Day_Change_Pct'] = sym_info.get('changePct', 0)
                    company['Last_Price_NSE'] = sym_info.get('lastPrice', 0)
                    enriched_count += 1
            print(f"Enriched {enriched_count} companies with NSE day change data.")
        except Exception as e:
            print(f"Note: Could not load symbols.json for day change: {e}")
    
    # Clean NaN values before JSON serialization and database insertion
    clean_companies = clean_nan_values(companies)
    
    # Export to SQLite database
    db_path = os.path.join(SCRIPT_DIR, "dashboard.db")
    try:
        # SQLite has a 2000 column limit. The data has 2000+ dynamic keys (quarters/years).
        # We will extract core filtering metrics as distinct columns, and dump the rest
        # (or all of it) into a 'raw_data' JSON column for the API to serve.
        
        core_columns = [
            'Symbol', 'Company', 'Sector', 'Industry', 
            'Market_Cap', 'Current_Price', 'Stock_P_E', 'ROCE', 'ROE',
            'Dividend_Yield', 'Debt_to_Equity', 'Face_Value',
            'W_Consistency_Score', 'X_Growth_Score', 'Y_Trend_Score', 'Z_Quarterly_Score',
            'Day_Change_Pct', 'Last_Price_NSE', 'Data_Type'
        ]
        
        with sqlite3.connect(db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("DROP TABLE IF EXISTS companies")
            
            # Create schema: core columns + raw_data JSON
            cols_def = ", ".join([f'"{k}" TEXT' for k in core_columns])
            cursor.execute(f"CREATE TABLE companies ({cols_def}, raw_data TEXT)")
            
            rows = []
            for company in clean_companies:
                row = []
                for k in core_columns:
                    val = company.get(k)
                    row.append(str(val) if val is not None else None)
                
                # The entire company object is saved as raw JSON for the API to return
                row.append(json.dumps(company))
                rows.append(row)
            
            placeholders = ", ".join(["?"] * (len(core_columns) + 1))
            cursor.executemany(f"INSERT INTO companies VALUES ({placeholders})", rows)
            
            # Create indexes for common filtering columns
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_symbol ON companies(Symbol)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_sector ON companies(Sector)")
            
            conn.commit()
            print(f"✅ Successfully exported {len(clean_companies)} companies to SQLite: {db_path} (Core Columns + JSON Blob)")
            
    except Exception as e:
        print(f"❌ Error exporting to SQLite database: {e}")

    # Temporarily keep the JS export for backward compatibility during transition
    js_content = f"const stockData = {json.dumps(clean_companies, indent=2)};"
    dashboard_data_js = os.path.join(SCRIPT_DIR, "dashboard_data.js")
    with open(dashboard_data_js, "w") as f: f.write(js_content)
    print(f"Dashboard data fully enriched and saved to {dashboard_data_js}.")

    # Export Industry Metadata for Industry Dashboard
    INDUSTRY_METADATA_PATH = os.path.join(SCRIPT_DIR, "industry_metadata.json")
    if os.path.exists(INDUSTRY_METADATA_PATH):
        try:
            with open(INDUSTRY_METADATA_PATH, 'r') as f:
                ind_meta = json.load(f)
            ind_js = f"const industryData = {json.dumps(ind_meta, indent=2)};"
            industry_data_js = os.path.join(SCRIPT_DIR, "industry_data.js")
            with open(industry_data_js, "w") as f: f.write(ind_js)
            print(f"Industry analysis data exported to {industry_data_js}.")
        except Exception as e:
            print(f"Note: Could not export industry data: {e}")

    # Update cache-busting version in dashboard.html and industry_analysis.html
    try:
        cache_version = datetime.now().strftime('%Y%m%d%H%M%S')
        html_files = ["dashboard.html", "industry_analysis.html"]
        for html_name in html_files:
            html_path = os.path.join(SCRIPT_DIR, html_name)
            if os.path.exists(html_path):
                with open(html_path, 'r') as f:
                    html_content = f.read()
                # Update version parameter for all JS files
                html_content = re.sub(r'_data\.js\?v=\d+', f'_data.js?v={cache_version}', html_content)
                html_content = re.sub(r'_app\.js\?v=\d+', f'_app.js?v={cache_version}', html_content)
                with open(html_path, 'w') as f:
                    f.write(html_content)
                print(f"Cache version updated to {cache_version} in {html_path}")
    except Exception as e:
        print(f"Note: Could not update cache version: {e}")

    # Run NSE Technical Data Scraper + Sync (always runs, independent of --offline)\n    # The --offline flag only affects screener.in web requests, not local NSE data
    run_nse_scraper_and_sync()

def run_nse_scraper_and_sync():
    """
    Run the Jugaad Data NSE bhavcopy scraper and then sync technical data.
    This keeps chart data up-to-date with the latest trading data.
    """
    jugaad_dir = os.path.join(os.path.dirname(SCRIPT_DIR), "jugad data")
    scraper_path = os.path.join(jugaad_dir, "scrape_nse.py")
    sync_path = os.path.join(SCRIPT_DIR, "sync_technical_data.py")

    if not os.path.exists(scraper_path):
        print("\n⚠️  Jugaad Data scraper not found, skipping NSE data update.")
        return

    print("\n" + "=" * 60)
    print("📈 Running NSE Technical Data Scraper (Jugaad Data)")
    print("=" * 60)
    days_to_scrape = 30
    try:
        data_dir = os.path.join(jugaad_dir, "data")
        # Check a few liquid stocks to determine last update date
        check_symbols = ["RELIANCE", "TCS", "HDFCBANK", "INFY", "SBIN"]
        last_date = None
        
        if os.path.exists(data_dir):
            for sym in check_symbols:
                fpath = os.path.join(data_dir, f"{sym}.csv")
                if os.path.exists(fpath):
                    try:
                        with open(fpath, 'rb') as f:
                            try:
                                f.seek(-100, os.SEEK_END) 
                            except:
                                f.seek(0)
                            lines = f.readlines()
                            if lines:
                                last_line = lines[-1].decode('utf-8', errors='ignore').strip()
                                # Format: 2023-02-20,OPEN...
                                if ',' in last_line:
                                    date_str = last_line.split(',')[0]
                                    dt = datetime.strptime(date_str, '%Y-%m-%d')
                                    if last_date is None or dt > last_date:
                                        last_date = dt
                    except:
                        pass
        
        if last_date:
            diff = datetime.now() - last_date
            # No buffer requested
            days_to_scrape = diff.days
            if days_to_scrape < 1: days_to_scrape = 1
            if days_to_scrape > 60: days_to_scrape = 60 # Cap
            print(f"🔄 Smart Sync: Last data from {last_date.strftime('%Y-%m-%d')}. Scraping last {days_to_scrape} days.")
        else:
            print("⚠️  No existing data found. Performing full 30-day scrape.")
            
    except Exception as e:
        print(f"⚠️  Smart Sync error: {e}. Defaulting to 30 days.")

    try:
        result = subprocess.run(
            [sys.executable, scraper_path, "--days", str(days_to_scrape)],
            cwd=jugaad_dir,
            check=True,
            text=True,
        )
        print("✅ NSE data scraping completed.")
    except subprocess.CalledProcessError as e:
        print(f"⚠️  NSE scraping failed: {e}. Continuing with existing data...")
    except Exception as e:
        print(f"⚠️  NSE scraping error: {e}")

    # Always try to sync whatever data is available
    run_nse_sync_only()


def run_nse_sync_only():
    """
    Sync technical data from Jugaad Data to screener_scraper.
    Generates CSV + JS files needed by the chart page.
    On second Sundays, populates splits cache first, then does full sync.
    """
    sync_path = os.path.join(SCRIPT_DIR, "sync_technical_data.py")
    if not os.path.exists(sync_path):
        print("⚠️  sync_technical_data.py not found, skipping sync.")
        return

    # Check if Second Sunday of the month (0=Monday, 6=Sunday)
    today = datetime.now()
    is_sunday = today.weekday() == 6
    is_second_sunday = is_sunday and (8 <= today.day <= 14)

    # Phase 1: On second Sunday, populate splits cache for all symbols
    if is_second_sunday:
        print("\n📅 It's the Second Sunday! Populating splits cache for all symbols...")
        try:
            subprocess.run(
                [sys.executable, sync_path, "--populate-splits"],
                cwd=SCRIPT_DIR,
                check=True,
                text=True,
            )
            print("✅ Splits cache population completed.")
        except subprocess.CalledProcessError as e:
            print(f"⚠️  Splits population failed: {e}. Continuing with partial cache...")
        except Exception as e:
            print(f"⚠️  Splits population error: {e}")

    # Phase 2: Sync files (full on second Sunday to regenerate all JS with splits)
    cmd_args = [sys.executable, sync_path]
    if is_second_sunday:
        cmd_args.append("--full")
        print(f"\n📊 Syncing Technical Data (Full - applying cached splits)...")
    else:
        print(f"\n📊 Syncing Technical Data (Incremental)...")

    try:
        subprocess.run(
            cmd_args,
            cwd=SCRIPT_DIR,
            check=True,
            text=True,
        )
        print("✅ Technical data sync completed.")
    except subprocess.CalledProcessError as e:
        print(f"⚠️  Sync failed: {e}")
    except Exception as e:
        print(f"⚠️  Sync error: {e}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Prepare dashboard data with optional scraping.")
    parser.add_argument("--offline", action="store_true", help="Force offline mode, skip all network requests.")
    args, unknown = parser.parse_known_args()
    
    if args.offline:
        FORCE_OFFLINE = True
        print(">>> RUNNING IN STRICT OFFLINE MODE (No network requests)")
    
    prepare_data()
