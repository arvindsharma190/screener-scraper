from sync_technical_data import adjust_data

# test chronological application
rows = [
    {'t': '2005', 'o': 100, 'h': 100, 'l': 100, 'c': 100, 'v': 100, 'd': 50}
]
splits = [{'date': '2010', 'ratio': 2.0}, {'date': '2020', 'ratio': 5.0}]
print("Adjusted chronological:", adjust_data(rows, splits))

splits = [{'date': '2020', 'ratio': 5.0}, {'date': '2010', 'ratio': 2.0}]
print("Adjusted reverse:", adjust_data(rows, splits))

