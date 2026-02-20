import os
import sys
import subprocess
import webbrowser
import time

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

def check_dependencies():
    print("Checking dependencies...")
    try:
        import pandas
        import bs4
        import requests
        import openpyxl
        print("Dependencies found.")
    except ImportError:
        print("Missing dependencies. Installing...")
        requirements_path = os.path.join(BASE_DIR, "requirements.txt")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-r", requirements_path])

def run_scraper():
    print("\nStarting Data Update (Consolidated Run)...")
    try:
        # Run consolidated_run.py
        script_path = os.path.join(BASE_DIR, "consolidated_run.py")
        result = subprocess.run([sys.executable, script_path], check=True)
        if result.returncode == 0:
            print("Data update completed successfully.")
        else:
            print("Data update failed.")
    except subprocess.CalledProcessError as e:
        print(f"Error running scraper: {e}")
    except Exception as e:
        print(f"An error occurred: {e}")

def open_dashboard():
    print("\nOpening Dashboard...")
    dashboard_path = os.path.join(BASE_DIR, "dashboard.html")
    if os.path.exists(dashboard_path):
        webbrowser.open(f"file://{dashboard_path}")
        print(f"Opened {dashboard_path}")
    else:
        print("Error: dashboard.html not found.")

def main():
    print("=== Stock Intelligence Dashboard Launcher ===")
    check_dependencies()
    
    choice = input("\nDo you want to update data first? (y/n): ").lower()
    if choice == 'y':
        run_scraper()
    
    open_dashboard()
    print("\nDone. You can close this window.")

if __name__ == "__main__":
    main()
