# Stock Intelligence Dashboard

A comprehensive stock analysis tool that scrapes data from Screener.in and displays it in a modern, interactive dashboard with TradingView-style charts.

## Features
- **Automated Data Scraping**: Fetches financial data and quarterly results.
- **Interactive Dashboard**: View key metrics, company analysis, and sector performance.
- **Advanced Charting**: Technical charts with volume, delivery %, and custom indicators.
- **Watchlist Management**: Create custom lists, use system lists (Bookmarks, Buy List), and filter by Tijori/Lynch categories.

## Installation

1.  **Install Python**: Ensure you have Python 3.8+ installed.
2.  **Install Dependencies**:
    ```bash
    pip install -r requirements.txt
    ```

## Usage

### Quick Start
Run the main launch script to update data and open the dashboard:

```bash
python run_app.py
```

### Manual Steps
1.  **Update Data**:
    ```bash
    python consolidated_run.py
    ```
    This script will:
    - Scrape latest data from Screener.in
    - Process Excel files
    - Generate JSON data for the dashboard

2.  **View Dashboard**:
    Open `dashboard.html` in your web browser.

## Project Structure
- `dashboard.html` - Main entry point.
- `chart.html` - Technical charting chart.
- `company_analysis.html` - Detailed fundamental analysis.
- `consolidated_run.py` - Main data pipeline script.
- `scraper.py` - Core scraping logic (includes anti-blocking).
- `tijori_manager.py` - Manages Tijori finance data integration.

## License
Personal Use License.
