#!/usr/bin/env python3
import os
import subprocess
import sys
from datetime import datetime
# from state_manager import should_run_chartink, update_chartink_run_state
# from market_hours_checker import is_market_hours, get_next_safe_time

# Paths
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CHARTINK_DATA_DIR = os.path.join(SCRIPT_DIR, "chartink_data", "daily")

def run_command(command_str, description):
    print(f"\n>>> Running: {description}")
    
    # Split the command string to get script name and arguments
    parts = command_str.split()
    script_name = parts[0]
    args = parts[1:]
    
    # Construct absolute path to the script in the same directory
    script_path = os.path.join(SCRIPT_DIR, script_name)
    
    print(f"Command: {script_path} {' '.join(args)}")
    try:
        # Using sys.executable to ensure we use the same python environment
        result = subprocess.run([sys.executable, script_path] + args, check=True, text=True)
        print(f"✅ {description} completed successfully.")
        return True
    except subprocess.CalledProcessError as e:
        print(f"❌ Error during {description}: {e}")
        return False

def main():
    print(f"🚀 Starting Consolidated Stock Analysis Pipeline")
    print(f"Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 60)

# Market Hours Check
    # if is_market_hours():
    #     print("\n⚠️  MARKET HOURS PROTECTION ACTIVATED")
    #     print(f"   {get_next_safe_time()}")
    #     print(f"   Chartink scans are disabled during trading hours to avoid stale data.")
    #     print(f"   Other operations will continue normally.\n")
    #     print("=" * 60)
    #     skip_chartink = True
    # else:
    #     skip_chartink = False

    # Step 1: Chartink Scan (Limited to once per day)
    # if not skip_chartink and should_run_chartink():
    #     print("📊 Chartink scan has not run today. Starting scan...")
    #     if run_command("fetch_fresh_chartink.py", "Automated Chartink Scan"):
    #         update_chartink_run_state()
    #         print("💾 Chartink run state updated.")
    #     else:
    #         print("⚠️  Chartink scan failed. Continuing with existing data if available.")
    # else:
    #     print("⏩ Skipping Chartink scan: Already run today.")

    # Step 2: Process Price Action Data
    # This creates price_action_data.js from the latest Chartink CSV
    # if not run_command("prepare_price_action_data.py", "Processing Price Action Data"):
    #     print("🛑 Pipeline stopped due to error.")
    #     return

    # Step 3: Screener Scraper
    # This updates quarterly_results.xlsx
    if not run_command("scraper.py", "Running Screener Scraper"):
        print("🛑 Pipeline stopped due to error.")
        return

    # Step 4a: Market & Sector Scraper (Way 2 - PRIMARY SOURCE)
    # This fetches the raw industry list and company mappings from /market/
    # NOW: Runs once a month unless forced.
    
    industry_args = []
    if "--force-industry" in sys.argv:
        industry_args.append("--force")
        print("⚡ Forcing industry scraper run...")
        
    cmd = "industry_scraper.py"
    if industry_args:
        cmd += " " + " ".join(industry_args)
        
    if not run_command(cmd, "Fetching Market & Sector Data (Way 2 - Primary)"):
        print("⚠️  Market scraper failed or skipped.")

    # Step 5: Dashboard Prep
    # This updates dashboard_data.js
    if not run_command("prepare_dashboard_data.py --offline", "Preparing Dashboard Data"):
        print("🛑 Pipeline stopped due to error.")
        return

    # Step 6: Tijori Analysis
    # This handles scraping, symbol linking, and price consolidation in one go
    if not run_command("tijori_manager.py", "Tijori Integrated Management"):
        print("⚠️  Tijori step failed. Tijori dashboard might be outdated.")

    print("\n" + "=" * 60)
    print("🎉 All steps completed successfully!")
    
if __name__ == "__main__":
    main()
