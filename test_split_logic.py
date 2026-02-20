import yfinance as yf
from technical_data_js import * # wait, no
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sync_technical_data import get_splits, adjust_data

symbol = "TATASTEEL"
splits = get_splits(symbol, {}, allow_refresh=True)
print("Splits:", splits)

rows = [
    {'t': '2022-07-27', 'o': 1000, 'h': 1000, 'l': 1000, 'c': 1000, 'v': 100, 'd': 50},
    {'t': '2022-07-29', 'o': 100, 'h': 100, 'l': 100, 'c': 100, 'v': 1000, 'd': 500}
]
adj = adjust_data(rows, splits)
print("Adj:", adj)
