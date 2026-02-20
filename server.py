import os
import sys
import json
import sqlite3
import subprocess
import threading
from typing import Optional
from datetime import datetime

from fastapi import FastAPI, Query, HTTPException, BackgroundTasks
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse, FileResponse
import uvicorn

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(SCRIPT_DIR, "dashboard.db")

app = FastAPI(title="Stock Intelligence API")

# =============================================================================
# BACKGROUND UPDATE STATE
# =============================================================================
update_state = {
    "running": False,
    "log": [],
    "started_at": None,
    "finished_at": None,
    "exit_code": None,
}
update_lock = threading.Lock()

def bg_run_update(mode="full"):
    """Run consolidated_run.py in a background thread, capturing output."""
    global update_state
    
    cmd = [sys.executable, os.path.join(SCRIPT_DIR, "consolidated_run.py")]
    if mode == "quick":
        cmd.append("--quick")

    try:
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            cwd=SCRIPT_DIR,
        )

        for line in iter(process.stdout.readline, ""):
            if line:
                with update_lock:
                    update_state["log"].append(line.rstrip())

        process.wait()
        with update_lock:
            update_state["exit_code"] = process.returncode
            update_state["finished_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            update_state["running"] = False

    except Exception as e:
        with update_lock:
            update_state["log"].append(f"ERROR: Failed to run update script: {e}")
            update_state["exit_code"] = -1
            update_state["finished_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            update_state["running"] = False

# =============================================================================
# API ENDPOINTS
# =============================================================================

@app.get("/api/stocks")
def get_stocks(
    limit: int = 50,
    offset: int = 0,
    sort_by: Optional[str] = "Market_Cap",
    order: str = "desc",
    sector: Optional[str] = None,
    search: Optional[str] = None,
    symbols: Optional[str] = None
):
    """
    Fetch a paginated, sorted, and filtered list of companies.
    Returns the core columns (for table performance) + the full raw JSON.
    """
    if not os.path.exists(DB_PATH):
        return JSONResponse({"status": "error", "message": "Database not generated yet."}, status_code=503)

    # Validate sorting
    if order.lower() not in ["asc", "desc"]:
        order = "desc"
    
    valid_sort_cols = [
        "Market_Cap", "Current_Price", "Stock_P_E", "ROCE", "ROE", "Dividend_Yield", 
        "Debt_to_Equity", "Face_Value", "W_Consistency_Score", "X_Growth_Score", 
        "Y_Trend_Score", "Z_Quarterly_Score", "Day_Change_Pct"
    ]
    if sort_by not in valid_sort_cols:
        sort_by = "Market_Cap"

    order_clause = f"CAST(IFNULL({sort_by}, 0) AS REAL) {order.upper()}"
    
    query = "SELECT raw_data FROM companies WHERE 1=1"
    params = []

    if sector:
        query += " AND Sector = ?"
        params.append(sector)

    if search:
        query += " AND (Symbol LIKE ? OR Company LIKE ?)"
        params.extend([f"%{search}%", f"%{search}%"])

    if symbols:
        symbol_list = [s.strip().upper() for s in symbols.split(",") if s.strip()]
        if symbol_list:
            placeholders = ",".join(["?"] * len(symbol_list))
            query += f" AND Symbol IN ({placeholders})"
            params.extend(symbol_list)

    query += f" ORDER BY {order_clause} LIMIT ? OFFSET ?"
    params.extend([limit, offset])

    try:
        with sqlite3.connect(DB_PATH) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            # Count total matching rows for pagination
            count_query = query.split(" ORDER BY ")[0].replace("SELECT raw_data", "SELECT COUNT(*)")
            count_params = params[:-2]
            cursor.execute(count_query, count_params)
            total_count = cursor.fetchone()[0]

            # Fetch paginated data
            cursor.execute(query, params)
            rows = cursor.fetchall()
            
            # Extract JSON from the raw_data column
            results = [json.loads(row["raw_data"]) for row in rows if row["raw_data"]]
            
            return {
                "total": total_count,
                "limit": limit,
                "offset": offset,
                "data": results
            }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/stocks/meta")
def get_stocks_meta():
    """Fetch lightweight metadata for all companies (used for purely client-side siderbars without pagination)."""
    if not os.path.exists(DB_PATH):
        raise HTTPException(status_code=503, detail="Database not generated yet.")
    
    try:
        with sqlite3.connect(DB_PATH) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT raw_data FROM companies")
            rows = cursor.fetchall()
            
            meta_list = []
            for row in rows:
                if row[0]:
                    data = json.loads(row[0])
                    meta_list.append({
                        "Symbol": data.get("Symbol"),
                        "Company": data.get("Company"),
                        "Market_Cap": data.get("Market_Cap"),
                        "Result_Date": data.get("Result_Date"),
                        "Net_OP_Growth_Positive": data.get("Net_OP_Growth_Positive", False),
                        "DE_Below_Threshold": data.get("DE_Below_Threshold", False),
                    })
            return meta_list
    except sqlite3.Error as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/stocks/{symbol}")
def get_stock(symbol: str):
    """Fetch all data for a single company."""
    if not os.path.exists(DB_PATH):
        raise HTTPException(status_code=503, detail="Database not generated yet.")

    try:
        with sqlite3.connect(DB_PATH) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT raw_data FROM companies WHERE Symbol = ? LIMIT 1", (symbol.upper(),))
            row = cursor.fetchone()
            
            if not row or not row[0]:
                raise HTTPException(status_code=404, detail="Company not found")
                
            return json.loads(row[0])
    except sqlite3.Error as e:
        raise HTTPException(status_code=500, detail=str(e))


# =============================================================================
# BACKGROUND UPDATE ENDPOINTS
# =============================================================================

@app.get("/api/update/status")
@app.post("/api/update/status")
def get_update_status(since: int = 0):
    with update_lock:
        return {
            "running": update_state["running"],
            "log": update_state["log"][since:],
            "total_lines": len(update_state["log"]),
            "started_at": update_state["started_at"],
            "finished_at": update_state["finished_at"],
            "exit_code": update_state["exit_code"],
        }


@app.post("/api/update/start")
def start_update(bg_tasks: BackgroundTasks, mode: str = Query("full")):
    with update_lock:
        if update_state["running"]:
            raise HTTPException(status_code=409, detail="Update already running")
        
        update_state["running"] = True
        update_state["log"] = [f"Starting {mode} update..."]
        update_state["started_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        update_state["finished_at"] = None
        update_state["exit_code"] = None
        
    bg_tasks.add_task(bg_run_update, mode)
    return {"status": "started", "mode": mode}

# =============================================================================
# STATIC FILES ROUTING
# =============================================================================

# Mount the entire directory as static files for HTML/JS/CSS
app.mount("/", StaticFiles(directory=SCRIPT_DIR, html=True), name="static")

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Stock Intelligence API Server")
    parser.add_argument("--port", type=int, default=8000, help="Port (default: 8000)")
    args = parser.parse_args()

    print(f"🚀 FastAPI Dashboard Server running at http://localhost:{args.port}")
    print(f"   API Docs available at http://localhost:{args.port}/docs")
    
    # Run uvicorn server
    uvicorn.run(app, host="0.0.0.0", port=args.port, log_level="warning")
