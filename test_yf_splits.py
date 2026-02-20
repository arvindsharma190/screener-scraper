import yfinance as yf
t = yf.Ticker("TATASTEEL.NS")
print(t.splits.tail())
