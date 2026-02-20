/**
 * Company Analysis App
 * Combines Sidebar Watchlist logic (from chart_app.js) with Company Analysis logic (from dashboard_app.js).
 */

// ==========================================
// 1. GLOBAL STATE & VARIABLES
// ==========================================
let allSymbols = [];
let stockData = [];
let setTimeoutId = null;
let currentSymbol = '';
let stockLabels = {};
let annualChart = null;
let quarterlyMetricsChart = null;
let currentChart = null;
let candleChart = null;
let candleSeries = null;
let volumeSeries = null;
let notesTextarea = null;

// Watchlist state
let userWatchlists = { 'Watchlist': [] };
let activeWatchlistName = '';
let dashboardBookmarks = [];
let dashboardBuyList = [];
let lynchCategories = {};
let companyNotes = {};

// Symbol metadata maps
let resultsSymbols = [];
let resultDateMap = {};
let netOpGrowthMap = {};
let deLowMap = {};

// Filter & sort state
let netOpGrowthFilterActive = true;
let deLowFilterActive = true;
let sortColumn = 'changePct';
let sortDirection = 'desc';

// Constants
const RIBBON_COLORS = ['red', 'blue', 'green', 'orange', 'purple', 'cyan', 'pink', 'none'];
const RIBBON_COLOR_MAP = {
    'red': '#f23645',
    'blue': '#2962ff',
    'green': '#089981',
    'orange': '#ff9800',
    'purple': '#9c27b0',
    'cyan': '#00bcd4',
    'pink': '#ff4081',
    'none': null
};
const LYNCH_OPTIONS = [
    { value: 'slow-grower', label: 'Slow Grower' },
    { value: 'stalwart', label: 'Stalwart' },
    { value: 'fast-grower', label: 'Fast Grower' },
    { value: 'cyclical', label: 'Cyclical' },
    { value: 'turnaround', label: 'Turnaround' },
    { value: 'asset-play', label: 'Asset Play' },
    { value: 'avoid', label: 'Avoid' },
];

// ==========================================
// 2. INITIALIZATION
// ==========================================
window.onload = () => {
    notesTextarea = document.getElementById('analysis-notes');
    loadData();
    initCandlestickChart();
    setupTabNavigation();
    setupCompanyAnalysisListeners();
    loadSymbols();
};

function initCandlestickChart() {
    const container = document.getElementById('tv-chart');
    if (!container) return;

    candleChart = LightweightCharts.createChart(container, {
        layout: {
            background: { color: '#1e222d' },
            textColor: '#d1d4dc',
        },
        grid: {
            vertLines: { color: 'rgba(42, 46, 57, 0.5)' },
            horzLines: { visible: false },
        },
        crosshair: {
            mode: LightweightCharts.CrosshairMode.Normal,
        },
        rightPriceScale: {
            borderColor: 'rgba(197, 203, 206, 0.1)',
        },
        timeScale: {
            borderColor: 'rgba(197, 203, 206, 0.1)',
            timeVisible: true,
            secondsVisible: false,
        },
    });

    // Support both v3/v4 and v5 APIs (same fallback as chart_app.js)
    const candleOpts = {
        upColor: '#26a69a',
        downColor: '#ef5350',
        borderVisible: false,
        wickUpColor: '#26a69a',
        wickDownColor: '#ef5350',
    };
    const volumeOpts = {
        color: '#26a69a',
        priceFormat: { type: 'volume' },
        priceScaleId: '',
        priceLineVisible: false,
        lastValueVisible: false,
    };

    try {
        if (typeof candleChart.addCandlestickSeries === 'function') {
            candleSeries = candleChart.addCandlestickSeries(candleOpts);
            volumeSeries = candleChart.addHistogramSeries(volumeOpts);
        } else {
            candleSeries = candleChart.addSeries(LightweightCharts.CandlestickSeries, candleOpts);
            volumeSeries = candleChart.addSeries(LightweightCharts.HistogramSeries, volumeOpts);
        }
    } catch (e) {
        console.error('Failed to initialize chart series:', e);
        return;
    }

    candleChart.priceScale('').applyOptions({
        scaleMargins: { top: 0.8, bottom: 0 },
        borderVisible: false,
    });

    // Resize handler
    new ResizeObserver(entries => {
        if (entries.length === 0 || !entries[0].contentRect) return;
        const { width, height } = entries[0].contentRect;
        candleChart.applyOptions({ width, height });
    }).observe(container);
}

// Fetch and Render functions will be added in updateDetails

function loadData() {
    // Sidebar Data
    const labels = localStorage.getItem('stockLabels');
    if (labels) stockLabels = JSON.parse(labels);

    const watchlists = localStorage.getItem('userWatchlists');
    if (watchlists) {
        userWatchlists = JSON.parse(watchlists);
    } else {
        userWatchlists = { 'Watchlist': [] };
    }

    // Load System Lists from Dashboard (Corrected Keys)
    dashboardBookmarks = JSON.parse(localStorage.getItem('stockBookmarks') || '[]');
    dashboardBuyList = JSON.parse(localStorage.getItem('stockBuyList') || '[]');
    lynchCategories = JSON.parse(localStorage.getItem('lynchCategories') || '{}');
    companyNotes = JSON.parse(localStorage.getItem('companyNotes') || '{}');

    // Set default active list if not set
    if (!activeWatchlistName) activeWatchlistName = 'All Symbols';
}

function saveData() {
    localStorage.setItem('stockLabels', JSON.stringify(stockLabels));
    localStorage.setItem('userWatchlists', JSON.stringify(userWatchlists));
    // Note: We don't save system lists here, they are managed by dashboard_app.js logic mostly, 
    // but for Lynch we update lynchCategories which updates the derived list.
}

// ==========================================
// 3. SIDEBAR LOGIC (from chart_app.js)
// ==========================================
async function loadSymbols() {
    if (typeof SYMBOLS_DATA !== 'undefined') {
        allSymbols = SYMBOLS_DATA;

        if (allSymbols.length > 0 && typeof allSymbols[0] === 'string') {
            allSymbols = allSymbols.map(s => ({ symbol: s, name: '' }));
        }

        try {
            const res = await fetch('/api/stocks/meta');
            if (res.ok) {
                stockData = await res.json();
                resultsSymbols = [];
                stockData.forEach(item => {
                    if (item.Symbol && item.Result_Date) {
                        resultDateMap[item.Symbol] = item.Result_Date;
                        resultsSymbols.push(item.Symbol);
                    }
                    if (item.Symbol) {
                        netOpGrowthMap[item.Symbol] = !!item.Net_OP_Growth_Positive;
                        deLowMap[item.Symbol] = !!item.DE_Below_Threshold;
                    }
                });

                if (activeWatchlistName === 'All Symbols' && resultsSymbols.length > 0) {
                    activeWatchlistName = '📋 Results';
                }
            }
        } catch (e) { console.error("Could not fetch metadata", e); }

        setupWatchlistEvents();
        document.getElementById('currentWatchlistLabel').innerText = activeWatchlistName;
        renderStockList();
        renderMarketPulse();

        const urlParams = new URLSearchParams(window.location.search);
        const urlSymbol = urlParams.get('s');
        if (urlSymbol) {
            selectStock(urlSymbol.toUpperCase());
        }
    } else {
        console.error('SYMBOLS_DATA not found.');
    }
}

function renderStockList() {
    const container = document.getElementById('stockList');
    if (!container) return;

    const filtered = getProcessedSymbols();
    updateSortIndicators();
    container.innerHTML = '';

    if (!filtered || filtered.length === 0) {
        container.innerHTML = '<div style="padding: 20px; color: #9ca3af;">No stocks found</div>';
        return;
    }

    filtered.forEach(item => {
        const div = document.createElement('div');
        const changeClass = (item.changePct || 0) >= 0 ? 'up' : 'down';
        div.className = `stock-item ${changeClass}`;
        if (item.symbol === currentSymbol) div.classList.add('active');

        const symbol = item.symbol || (typeof item === 'string' ? item : 'N/A');
        const changePct = item.changePct || 0;

        // Ribbon
        const ribbon = document.createElement('div');
        const savedColor = stockLabels[symbol] || 'none';
        ribbon.className = `stock-ribbon ribbon-${savedColor}`;
        ribbon.onclick = (e) => showColorPicker(symbol, ribbon, e);
        div.appendChild(ribbon);

        // Left Col
        const leftCol = document.createElement('div');
        leftCol.className = 'stock-item-left';

        const logo = document.createElement('div');
        logo.className = 'stock-logo';
        logo.innerText = symbol.substring(0, 2);
        logo.style.backgroundColor = (savedColor !== 'none' && RIBBON_COLOR_MAP[savedColor]) ? RIBBON_COLOR_MAP[savedColor] : '#5d606b';

        const symbolContainer = document.createElement('div');
        symbolContainer.className = 'stock-symbol-container';
        const symbolEl = document.createElement('span');
        symbolEl.className = 'stock-symbol';
        const notesIndicator = companyNotes[symbol] ? '<span style="color:#fbbf24; margin-left:4px;">📝</span>' : '';
        symbolEl.innerHTML = `${symbol}${notesIndicator}`;
        symbolContainer.appendChild(symbolEl);

        leftCol.appendChild(logo);
        leftCol.appendChild(symbolContainer);

        // Right Col
        const rightCol = document.createElement('div');
        rightCol.className = 'stock-item-right';
        rightCol.style.flexDirection = 'row';
        rightCol.style.alignItems = 'center';

        // Only show remove button for Custom User Watchlists
        if (userWatchlists[activeWatchlistName]) {
            const removeBtn = document.createElement('span');
            removeBtn.className = 'remove-btn';
            removeBtn.innerHTML = '&times;';
            removeBtn.onclick = (e) => {
                e.stopPropagation();
                removeFromWatchlist(symbol);
            };
            rightCol.appendChild(removeBtn);
        }

        // Show result date when Results watchlist is active
        if (activeWatchlistName === '📋 Results' && resultDateMap[symbol]) {
            const dateEl = document.createElement('span');
            dateEl.style.cssText = 'font-size:11px; color:#787b86; margin-right:8px; white-space:nowrap;';
            const d = resultDateMap[symbol];
            const parts = d.split('-');
            const months = ['', 'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
            dateEl.innerText = `${parseInt(parts[2])} ${months[parseInt(parts[1])]}`;
            rightCol.appendChild(dateEl);
        }

        const changeEl = document.createElement('span');
        changeEl.className = `stock-change ${changeClass}`;
        changeEl.innerText = `${changePct.toFixed(2)}%`;

        rightCol.appendChild(changeEl);
        div.appendChild(leftCol);
        div.appendChild(rightCol);

        div.onclick = () => selectStock(symbol, div);
        div.oncontextmenu = (e) => {
            e.preventDefault();
            e.stopPropagation();
            showContextMenu(symbol, e.clientX, e.clientY);
        };
        container.appendChild(div);
    });
}

async function selectStock(symbol, element) {
    document.querySelectorAll('.stock-item').forEach(el => el.classList.remove('active'));
    if (element) {
        element.classList.add('active');
    } else {
        const items = document.querySelectorAll('.stock-item');
        for (let item of items) {
            if (item.querySelector('.stock-symbol') && item.querySelector('.stock-symbol').textContent.includes(symbol)) {
                item.classList.add('active');
                item.scrollIntoView({ block: 'nearest' });
                break;
            }
        }
    }

    currentSymbol = symbol;

    const url = new URL(window.location);
    url.searchParams.set('s', symbol);
    window.history.replaceState({}, '', url);

    ['addToWatchlistHeaderBtn', 'analysis-lynch-select', 'screener-link', 'chart-link'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.style.display = id === 'addToWatchlistHeaderBtn' ? 'inline-block' : (el.tagName === 'SELECT' ? 'inline-block' : 'inline-flex');
    });

    // DISPLAY ANALYSIS
    await displayCompanyDetails(symbol);
}

// Watchlist Utils
function switchWatchlist(name) {
    activeWatchlistName = name;
    document.getElementById('currentWatchlistLabel').innerText = name;
    sortColumn = 'changePct';
    sortDirection = 'desc';
    // No saveData() needed here, just UI state
    renderStockList();
}

function getFilteredSymbols() {
    // 1. All Symbols
    if (activeWatchlistName === 'All Symbols') return allSymbols.filter(s => !s.isIndex);

    // 2. Indices
    if (activeWatchlistName === 'Major Indices') return allSymbols.filter(s => s.isIndex);

    // 3. Results
    if (activeWatchlistName === '📋 Results') return allSymbols.filter(s => resultsSymbols.includes(s.symbol));

    // 4. Color Flags
    if (activeWatchlistName.startsWith('Flagged (')) {
        const color = activeWatchlistName.match(/\((.*?)\)/)[1].toLowerCase();
        return allSymbols.filter(s => (stockLabels[s.symbol] || 'none') === color);
    }

    // 5. System Lists
    if (activeWatchlistName === '★ Bookmarks') return allSymbols.filter(s => dashboardBookmarks.includes(s.symbol));
    if (activeWatchlistName === '⚡ Buy List') return allSymbols.filter(s => dashboardBuyList.includes(s.symbol));

    // 6. Lynch Categories
    const lynchMatch = LYNCH_OPTIONS.find(opt => activeWatchlistName === `🧠 ${opt.label}`);
    if (lynchMatch) {
        return allSymbols.filter(s => lynchCategories[s.symbol] === lynchMatch.value);
    }

    // 7. User Custom Lists
    const listSymbols = userWatchlists[activeWatchlistName] || [];
    return allSymbols.filter(s => listSymbols.includes(s.symbol));
}

function getProcessedSymbols() {
    const symbols = getFilteredSymbols();
    // Use the search box value if it exists (Sidebar search / Header Search)
    const searchBox = document.getElementById('searchBox');
    const query = searchBox ? searchBox.value.toLowerCase() : '';

    let filtered = symbols.filter(item => {
        const symbol = item.symbol || (typeof item === 'string' ? item : 'N/A');

        // Net OP Growth Filter
        if (netOpGrowthFilterActive && !netOpGrowthMap[symbol]) return false;

        // D/E < 0.25 Filter
        if (deLowFilterActive && !deLowMap[symbol]) return false;

        const name = item.name || '';
        return symbol.toLowerCase().includes(query) || name.toLowerCase().includes(query);
    });

    filtered.sort((a, b) => {
        let valA = a[sortColumn];
        let valB = b[sortColumn];

        if (sortColumn === 'symbol') {
            valA = (valA || '').toLowerCase();
            valB = (valB || '').toLowerCase();
            return sortDirection === 'asc' ? valA.localeCompare(valB) : valB.localeCompare(valA);
        } else if (sortColumn === 'resultDate') {
            valA = resultDateMap[a.symbol] || '1900-01-01';
            valB = resultDateMap[b.symbol] || '1900-01-01';
            return sortDirection === 'asc' ? valA.localeCompare(valB) : valB.localeCompare(valA);
        } else {
            valA = parseFloat(valA) || 0;
            valB = parseFloat(valB) || 0;
            return sortDirection === 'asc' ? valA - valB : valB - valA;
        }
    });
    return filtered;
}

function handleSort(column) {
    if (sortColumn === column) {
        sortDirection = sortDirection === 'asc' ? 'desc' : 'asc';
    } else {
        sortColumn = column;
        sortDirection = column === 'symbol' ? 'asc' : 'desc';
    }
    renderStockList();
}

function updateSortIndicators() {
    const symbolInd = document.getElementById('sortSymbolInd');
    const changeInd = document.getElementById('sortChangeInd');
    const dateInd = document.getElementById('sortDateInd');
    const dateCol = document.getElementById('sortDate');

    const showDate = activeWatchlistName === '📋 Results';
    if (dateCol) dateCol.style.display = showDate ? '' : 'none';

    symbolInd.classList.toggle('active', sortColumn === 'symbol');
    changeInd.classList.toggle('active', sortColumn === 'changePct');
    if (dateInd) dateInd.classList.toggle('active', sortColumn === 'resultDate');

    const arrow = sortDirection === 'asc' ? '▲' : '▼';
    if (sortColumn === 'symbol') symbolInd.innerText = arrow;
    else if (sortColumn === 'resultDate' && dateInd) dateInd.innerText = arrow;
    else changeInd.innerText = arrow;
}

function showColorPicker(symbol, ribbonElement, event) {
    event.stopPropagation();
    const picker = document.getElementById('colorPicker');
    picker.innerHTML = '';
    RIBBON_COLORS.forEach(color => {
        const swatch = document.createElement('div');
        const currentColor = stockLabels[symbol] || 'none';
        swatch.className = `color-swatch swatch-${color} ${currentColor === color ? 'active' : ''}`;
        swatch.onclick = (e) => {
            e.stopPropagation();
            stockLabels[symbol] = color;
            saveData();
            renderStockList();
            hideColorPicker();
        };
        picker.appendChild(swatch);
    });
    picker.style.display = 'flex';
    const rect = ribbonElement.getBoundingClientRect();
    picker.style.top = `${rect.top}px`;
    picker.style.left = `${rect.right + 10}px`;

    const onMouseDown = (e) => {
        if (!picker.contains(e.target) && e.target !== ribbonElement) {
            hideColorPicker();
            document.removeEventListener('mousedown', onMouseDown);
        }
    };
    document.addEventListener('mousedown', onMouseDown);
}

function hideColorPicker() {
    const picker = document.getElementById('colorPicker');
    if (picker) picker.style.display = 'none';
}

// ==========================================
// MARKET PULSE (No-Selection Landing)
// ==========================================
function renderMarketPulse() {
    if (typeof stockData === 'undefined' || !stockData.length) return;

    // Date
    const dateEl = document.getElementById('pulse-date');
    if (dateEl) {
        const now = new Date();
        dateEl.textContent = now.toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' });
    }

    // Use filtered symbols (apply current filters) enriched with stockData
    const filtered = getProcessedSymbols();
    const enriched = filtered.map(item => {
        const sd = stockData.find(c => c.Symbol === item.symbol);
        return {
            symbol: item.symbol,
            name: (sd && sd.Company) ? sd.Company : item.symbol,
            changePct: item.changePct || 0,
            mcap: sd ? (sd.Market_Cap || 0) : 0,
            price: sd ? (sd.Current_Price || 0) : 0,
            url: sd ? sd.Url : null,
        };
    });

    const gainers = [...enriched].filter(s => s.changePct > 0).sort((a, b) => b.changePct - a.changePct).slice(0, 10);
    const losers = [...enriched].filter(s => s.changePct < 0).sort((a, b) => a.changePct - b.changePct).slice(0, 10);
    const largeCap = [...enriched].sort((a, b) => b.mcap - a.mcap).slice(0, 10);

    const upCount = enriched.filter(s => s.changePct > 0).length;
    const downCount = enriched.filter(s => s.changePct < 0).length;
    const total = enriched.length;

    // Up/down counts
    const upEl = document.getElementById('pulse-up-count');
    const downEl = document.getElementById('pulse-down-count');
    if (upEl) upEl.textContent = `▲ ${upCount} up`;
    if (downEl) downEl.textContent = `▼ ${downCount} down`;

    // Stat pills
    const avgChg = total ? (enriched.reduce((s, c) => s + c.changePct, 0) / total) : 0;
    const medianChg = (() => {
        const sorted = [...enriched].map(s => s.changePct).sort((a, b) => a - b);
        const mid = Math.floor(sorted.length / 2);
        return sorted.length ? (sorted.length % 2 !== 0 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2) : 0;
    })();
    const statsEl = document.getElementById('pulse-stats');
    if (statsEl) {
        const pills = [
            { label: 'Filtered stocks', value: total },
            { label: 'Avg change', value: `${avgChg >= 0 ? '+' : ''}${avgChg.toFixed(2)}%`, color: avgChg >= 0 ? '#089981' : '#f23645' },
            { label: 'Median change', value: `${medianChg >= 0 ? '+' : ''}${medianChg.toFixed(2)}%`, color: medianChg >= 0 ? '#089981' : '#f23645' },
            { label: 'Advancing', value: `${upCount} / ${total}` },
        ];
        statsEl.innerHTML = pills.map(p => `
            <div class="pulse-stat-pill">
                <span class="pulse-stat-label">${p.label}</span>
                <span style="font-weight:700; ${p.color ? `color:${p.color}` : ''}">${p.value}</span>
            </div>`).join('');
    }

    // Render card helper
    function makeCard(item, isGainer) {
        const color = isGainer === null
            ? (item.changePct >= 0 ? '#089981' : '#f23645')
            : (isGainer ? '#089981' : '#f23645');
        const bg = isGainer === null
            ? (item.changePct >= 0 ? 'rgba(8,153,129,0.07)' : 'rgba(242,54,69,0.07)')
            : (isGainer ? 'rgba(8,153,129,0.07)' : 'rgba(242,54,69,0.07)');
        const sign = item.changePct >= 0 ? '+' : '';
        const mcapStr = item.mcap >= 10000 ? `₹${(item.mcap / 1000).toFixed(0)}K Cr` :
            item.mcap >= 1000 ? `₹${(item.mcap / 1000).toFixed(1)}K Cr` :
                item.mcap > 0 ? `₹${item.mcap.toFixed(0)} Cr` : '';
        const div = document.createElement('div');
        div.className = 'pulse-card';
        div.style.borderColor = color + '33';
        div.style.background = bg;
        div.innerHTML = `
            <span class="pulse-card-symbol">${item.symbol}</span>
            <span class="pulse-card-name" title="${item.name}">${item.name}</span>
            <span class="pulse-card-chg" style="color:${color}">${sign}${item.changePct.toFixed(2)}%</span>
            ${mcapStr ? `<span class="pulse-card-mcap">${mcapStr}</span>` : ''}
        `;
        div.onclick = () => selectStock(item.symbol);
        return div;
    }

    const gainersEl = document.getElementById('pulse-gainers');
    if (gainersEl) {
        gainersEl.innerHTML = '';
        gainers.forEach(g => gainersEl.appendChild(makeCard(g, true)));
    }

    const losersEl = document.getElementById('pulse-losers');
    if (losersEl) {
        losersEl.innerHTML = '';
        losers.forEach(l => losersEl.appendChild(makeCard(l, false)));
    }

    const largecapEl = document.getElementById('pulse-largecap');
    if (largecapEl) {
        largecapEl.innerHTML = '';
        largeCap.forEach(l => largecapEl.appendChild(makeCard(l, null)));
    }

    // Breadth bar
    const barEl = document.getElementById('pulse-breadth-bar');
    const barLabelEl = document.getElementById('pulse-breadth-label');
    if (barEl && total > 0) {
        const upPct = (upCount / total) * 100;
        const downPct = (downCount / total) * 100;
        const flatPct = 100 - upPct - downPct;
        barEl.innerHTML = `
            <div style="width:${upPct}%; background:#089981;"></div>
            <div style="width:${flatPct}%; background:#363c4e;"></div>
            <div style="width:${downPct}%; background:#f23645;"></div>
        `;
    }
    if (barLabelEl && total > 0) {
        barLabelEl.textContent = `${upCount} advancing · ${total - upCount - downCount} flat · ${downCount} declining  (${total} total)`;
    }
}

// ==========================================
// TV-STYLE CONTEXT MENU
// ==========================================
let ctxMenuSymbol = null;

function showContextMenu(symbol, x, y) {
    ctxMenuSymbol = symbol;
    const menu = document.getElementById('stockContextMenu');
    if (!menu) return;

    // Title
    document.getElementById('ctxMenuSymbolLabel').textContent = symbol;

    // Note label
    const hasNote = !!companyNotes[symbol];
    document.getElementById('ctxAddNoteLabel').textContent = hasNote ? 'Edit note' : 'Add note';

    // Color swatches
    const swatchContainer = document.getElementById('ctxColorSwatches');
    swatchContainer.innerHTML = '';
    const currentColor = stockLabels[symbol] || 'none';
    RIBBON_COLORS.forEach(color => {
        const sw = document.createElement('div');
        sw.className = `ctx-color-swatch swatch-${color} ${currentColor === color ? 'active' : ''}`;
        if (color !== 'none' && RIBBON_COLOR_MAP[color]) sw.style.background = RIBBON_COLOR_MAP[color];
        sw.title = color === 'none' ? 'Remove flag' : color;
        sw.onclick = (e) => {
            e.stopPropagation();
            stockLabels[symbol] = color;
            saveData();
            renderStockList();
            hideContextMenu();
        };
        swatchContainer.appendChild(sw);
    });

    // Watchlist submenu — collapse by default, expand on hover of "Add to watchlist" row
    const submenu = document.getElementById('ctxWatchlistSubmenu');
    submenu.innerHTML = '';
    submenu.style.display = 'none';
    const lists = Object.keys(userWatchlists);
    if (lists.length > 0) {
        lists.forEach(listName => {
            const inList = userWatchlists[listName] && userWatchlists[listName].includes(symbol);
            const row = document.createElement('div');
            row.className = 'ctx-menu-item';
            row.style.paddingLeft = '28px';
            row.style.fontSize = '12px';
            row.innerHTML = `<span style="color:${inList ? '#089981' : '#787b86'}; width:14px; flex-shrink:0;">${inList ? '✓' : '+'}</span> ${listName}`;
            row.onclick = (e) => {
                e.stopPropagation();
                toggleWatchlistMembership(listName, symbol, !inList);
                hideContextMenu();
            };
            submenu.appendChild(row);
        });
    }

    // Screener / chart links
    const company = (typeof stockData !== 'undefined') ? stockData.find(c => c.Symbol === symbol) : null;
    document.getElementById('ctxViewScreener').onclick = () => {
        if (company && company.Url) window.open(company.Url, '_blank');
        hideContextMenu();
    };
    document.getElementById('ctxViewChart').onclick = () => {
        window.open(`chart.html?s=${symbol}`, '_blank');
        hideContextMenu();
    };

    // Add to watchlist row — toggle submenu
    const addRow = document.getElementById('ctxAddToWatchlist');
    addRow.onclick = (e) => {
        e.stopPropagation();
        submenu.style.display = submenu.style.display === 'none' ? 'block' : 'none';
    };
    document.getElementById('ctxAddToWatchlistLabel').textContent =
        lists.length > 0 ? 'Add to watchlist' : 'No watchlists';

    // Add note row
    document.getElementById('ctxAddNote').onclick = () => {
        selectStock(symbol);
        const ta = document.getElementById('analysis-notes');
        if (ta) { ta.focus(); ta.select(); }
        hideContextMenu();
    };

    // Position menu
    menu.style.display = 'block';
    const menuW = menu.offsetWidth || 220;
    const menuH = menu.offsetHeight || 200;
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    menu.style.left = (x + menuW > vw ? vw - menuW - 8 : x) + 'px';
    menu.style.top = (y + menuH > vh ? vh - menuH - 8 : y) + 'px';
}

function hideContextMenu() {
    const menu = document.getElementById('stockContextMenu');
    if (menu) menu.style.display = 'none';
    ctxMenuSymbol = null;
}

// Close context menu on any outside click
document.addEventListener('click', () => hideContextMenu());
document.addEventListener('contextmenu', (e) => {
    // Only hide if click is outside the menu itself
    const menu = document.getElementById('stockContextMenu');
    if (menu && !menu.contains(e.target)) hideContextMenu();
});

function removeFromWatchlist(symbol) {
    if (userWatchlists[activeWatchlistName]) {
        userWatchlists[activeWatchlistName] = userWatchlists[activeWatchlistName].filter(s => s !== symbol);
        saveData();
        renderStockList();
    }
}

function selectNextStock() {
    const symbols = getProcessedSymbols();
    if (symbols.length === 0) return;
    let index = symbols.findIndex(s => s.symbol === currentSymbol);
    let nextIndex = (index + 1) % symbols.length;
    selectStock(symbols[nextIndex].symbol);
}

// Watchlist Dropdown & UI Events
function updateWatchlistDropdown() {
    const dropdown = document.getElementById('watchlistDropdown');
    dropdown.innerHTML = '';

    // 1. Standard Lists
    addDropdownItem('All Symbols', dropdown);
    if (resultsSymbols.length > 0) addDropdownItem('📋 Results', dropdown);
    addDropdownItem('Major Indices', dropdown);

    dropdown.appendChild(document.createElement('div')).className = 'dropdown-divider';

    // 2. Dashboard Lists (System)
    if (dashboardBookmarks.length > 0) addDropdownItem('★ Bookmarks', dropdown);
    if (dashboardBuyList.length > 0) addDropdownItem('⚡ Buy List', dropdown);

    // 3. Lynch Categories (System)
    const activeLynch = Object.values(lynchCategories);
    if (activeLynch.length > 0) {
        LYNCH_OPTIONS.forEach(opt => {
            const count = activeLynch.filter(v => v === opt.value).length;
            if (count > 0) addDropdownItem(`🧠 ${opt.label}`, dropdown);
        });
    }

    dropdown.appendChild(document.createElement('div')).className = 'dropdown-divider';

    // 4. Color Flags
    RIBBON_COLORS.filter(c => c !== 'none').forEach(color => {
        const count = allSymbols.filter(s => (stockLabels[s.symbol] || 'none') === color).length;
        if (count > 0) addDropdownItem(`Flagged (${color.charAt(0).toUpperCase() + color.slice(1)})`, dropdown);
    });

    if (dropdown.lastChild && dropdown.lastChild.className !== 'dropdown-divider') {
        dropdown.appendChild(document.createElement('div')).className = 'dropdown-divider';
    }

    // 5. User Custom Lists
    Object.keys(userWatchlists).forEach(name => {
        const item = addDropdownItem(name, dropdown);
        if (name !== 'Watchlist') {
            const deleteBtn = document.createElement('span');
            deleteBtn.className = 'delete-watchlist-btn';
            deleteBtn.innerHTML = '&times;';
            deleteBtn.onclick = (e) => { e.stopPropagation(); deleteWatchlist(name); };
            item.appendChild(deleteBtn);
        }
    });

    dropdown.appendChild(document.createElement('div')).className = 'dropdown-divider';
    const createBtn = document.createElement('div');
    createBtn.className = 'dropdown-footer';
    createBtn.innerText = '+ Create New List';
    createBtn.onclick = () => showListModal();
    dropdown.appendChild(createBtn);
}


// Watchlist Helpers
function addDropdownItem(name, parent) {
    const item = document.createElement('div');
    item.className = `dropdown-item ${activeWatchlistName === name ? 'active' : ''}`;
    item.innerText = name;
    item.onclick = (e) => {
        e.stopPropagation();
        switchWatchlist(name);
        document.getElementById('watchlistDropdown').style.display = 'none';
    };
    parent.appendChild(item);
    return item;
}

function createNewWatchlist(name) {
    if (!name || userWatchlists[name]) return;
    userWatchlists[name] = [];
    saveData();
    updateWatchlistDropdown();
    switchWatchlist(name);
}

function deleteWatchlist(name) {
    if (confirm(`Delete watchlist "${name}"?`)) {
        delete userWatchlists[name];
        if (activeWatchlistName === name) activeWatchlistName = 'All Symbols';
        saveData();
        updateWatchlistDropdown();
        renderStockList();
    }
}

function showListModal(isRename = false) {
    const modal = document.getElementById('listModal');
    const title = document.getElementById('modalTitle');
    const input = document.getElementById('listNameInput');
    title.innerText = isRename ? 'Rename Watchlist' : 'Create New Watchlist';
    input.value = isRename ? activeWatchlistName : '';
    modal.style.display = 'flex';
    input.focus();
}

function hideListModal() { document.getElementById('listModal').style.display = 'none'; }

// Watchlist Membership UI
function openWatchlistManager(symbol) {
    const modal = document.getElementById('addToWatchlistModal');
    const container = document.getElementById('watchlistChecklist');
    container.innerHTML = '';
    modal.querySelector('.modal-header h3').innerText = `Manage: ${symbol}`;
    Object.keys(userWatchlists).forEach(listName => {
        const div = document.createElement('div');
        div.className = 'watchlist-option';
        div.style.padding = '8px 0';
        div.style.borderBottom = '1px solid #2a2e39';
        div.style.display = 'flex';
        div.style.alignItems = 'center';
        div.style.justifyContent = 'space-between';

        const label = document.createElement('span');
        label.innerText = listName;
        const checkbox = document.createElement('input');
        checkbox.type = 'checkbox';
        checkbox.checked = userWatchlists[listName] && userWatchlists[listName].includes(symbol);
        checkbox.onchange = () => toggleWatchlistMembership(listName, symbol, checkbox.checked);
        div.appendChild(label);
        div.appendChild(checkbox);
        container.appendChild(div);
    });
    modal.style.display = 'flex';
}

function toggleWatchlistMembership(listName, symbol, isChecked) {
    if (!userWatchlists[listName]) return;
    if (isChecked) {
        if (!userWatchlists[listName].includes(symbol)) userWatchlists[listName].push(symbol);
    } else {
        userWatchlists[listName] = userWatchlists[listName].filter(s => s !== symbol);
    }
    saveData();
    if (activeWatchlistName === listName) renderStockList();
}

// Search
function showSymbolSearch() {
    document.getElementById('symbolSearchModal').style.display = 'flex';
    document.getElementById('symbolSearchInput').value = '';
    document.getElementById('symbolSearchInput').focus();
    updateSearchResultList('');
}

function updateSearchResultList(query) {
    const list = document.getElementById('searchResultList');
    list.innerHTML = '';
    if (!query) return;
    const filtered = allSymbols.filter(s =>
        s.symbol.toLowerCase().includes(query.toLowerCase()) ||
        (s.name && s.name.toLowerCase().includes(query.toLowerCase()))
    ).slice(0, 50);

    filtered.forEach(item => {
        const div = document.createElement('div');
        div.className = 'stock-item';
        div.innerHTML = `
            <div class="stock-item-left">
                <span class="stock-symbol">${item.symbol}</span>
                <span class="stock-name" style="font-size: 11px; color: #787b86; margin-left: 10px;">${item.name || ''}</span>
            </div>
        `;
        div.onclick = () => {
            addToWatchlist(item.symbol);
            document.getElementById('symbolSearchModal').style.display = 'none';
        };
        list.appendChild(div);
    });
}

function addToWatchlist(symbol) {
    let targetList = activeWatchlistName;
    if (activeWatchlistName === 'All Symbols' || activeWatchlistName.startsWith('Flagged (')) {
        targetList = Object.keys(userWatchlists)[0] || 'Watchlist';
        if (!userWatchlists[targetList]) userWatchlists[targetList] = [];
    }
    if (userWatchlists[targetList] && !userWatchlists[targetList].includes(symbol)) {
        userWatchlists[targetList].push(symbol);
        saveData();
        if (activeWatchlistName === targetList) renderStockList();
        else switchWatchlist(targetList);
    }
}

function setupWatchlistEvents() {
    const selectorBtn = document.getElementById('watchlistSelectorBtn');
    const dropdown = document.getElementById('watchlistDropdown');
    const addBtn = document.getElementById('addSymbolBtn');
    const searchBox = document.getElementById('searchBox');

    selectorBtn.onclick = (e) => {
        e.stopPropagation();
        const isVisible = dropdown.style.display === 'flex';
        dropdown.style.display = isVisible ? 'none' : 'flex';
        if (!isVisible) updateWatchlistDropdown();
    };

    window.addEventListener('click', () => {
        if (dropdown) dropdown.style.display = 'none';
        hideColorPicker();
    });

    addBtn.onclick = (e) => {
        e.stopPropagation();
        showSymbolSearch();
    };

    if (searchBox) {
        searchBox.oninput = (e) => {
            renderStockList();
            const query = e.target.value.trim().toLowerCase();
            const suggestions = document.getElementById('searchSuggestions');
            if (!query) {
                if (suggestions) suggestions.style.display = 'none';
                return;
            }
            const filtered = allSymbols.filter(s =>
                s.symbol.toLowerCase().includes(query) ||
                (s.name && s.name.toLowerCase().includes(query))
            ).slice(0, 10);

            if (suggestions) {
                if (filtered.length > 0) {
                    suggestions.innerHTML = '';
                    filtered.forEach(item => {
                        const div = document.createElement('div');
                        div.className = 'suggestion-item';
                        div.innerHTML = `<span class="suggestion-symbol">${item.symbol}</span><span class="suggestion-name">${item.name || ''}</span>`;
                        div.onclick = (e) => {
                            e.stopPropagation();
                            selectStock(item.symbol);
                            searchBox.value = '';
                            suggestions.style.display = 'none';
                            renderStockList();
                        };
                        suggestions.appendChild(div);
                    });
                    suggestions.style.display = 'flex';
                } else {
                    suggestions.style.display = 'none';
                }
            }
        };
    }

    document.getElementById('modalCancelBtn').onclick = hideListModal;
    document.getElementById('modalSaveBtn').onclick = () => {
        const name = document.getElementById('listNameInput').value.trim();
        if (name) createNewWatchlist(name);
        hideListModal();
    };
    document.getElementById('searchCancelBtn').onclick = () => {
        document.getElementById('symbolSearchModal').style.display = 'none';
    };
    document.getElementById('symbolSearchInput').oninput = (e) => updateSearchResultList(e.target.value);

    document.getElementById('sortSymbol').onclick = () => handleSort('symbol');
    document.getElementById('sortChange').onclick = () => handleSort('changePct');
    const dateSort = document.getElementById('sortDate');
    if (dateSort) dateSort.onclick = () => handleSort('resultDate');

    window.addEventListener('keydown', (e) => {
        if (e.code === 'Space') {
            if (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA') return;
            e.preventDefault();
            selectNextStock();
        }
    });

    const headerAddBtn = document.getElementById('addToWatchlistHeaderBtn');
    if (headerAddBtn) {
        headerAddBtn.onclick = (e) => {
            e.stopPropagation();
            if (currentSymbol) openWatchlistManager(currentSymbol);
        };
    }
    const closeMgrBtn = document.getElementById('closeWatchlistManagerBtn');
    if (closeMgrBtn) closeMgrBtn.onclick = () => document.getElementById('addToWatchlistModal').style.display = 'none';

    // Net OP Toggle Button
    const netOpToggle = document.getElementById('sidebar-net-op-toggle');
    if (netOpToggle) {
        netOpToggle.classList.toggle('active', netOpGrowthFilterActive);
        netOpToggle.onclick = (e) => {
            e.stopPropagation();
            netOpGrowthFilterActive = !netOpGrowthFilterActive;
            netOpToggle.classList.toggle('active', netOpGrowthFilterActive);
            renderStockList();
        };
    }

    // D/E Low Toggle Button
    const deLowToggle = document.getElementById('sidebar-de-low-toggle');
    if (deLowToggle) {
        deLowToggle.classList.toggle('active', deLowFilterActive);
        deLowToggle.onclick = (e) => {
            e.stopPropagation();
            deLowFilterActive = !deLowFilterActive;
            deLowToggle.classList.toggle('active', deLowFilterActive);
            renderStockList();
        };
    }
}


// ==========================================
// 4. ANALYSIS LOGIC (from dashboard_app.js)
// ==========================================

async function displayCompanyDetails(symbol) {
    document.getElementById('company-details').style.display = 'block';

    try {
        const response = await fetch('/api/stocks/' + symbol);
        if (!response.ok) throw new Error('Company not found');
        const company = await response.json();

        // Header bar — company name, price, change, tijori
        const dataType = company.Data_Type || 'Standalone';
        const categoriesHtml = getTijoriCategories(company.Symbol, company.Company);

        const headerName = document.getElementById('header-company-name');
        if (headerName) headerName.textContent = company.Company || symbol;

        const headerPrice = document.getElementById('header-price');
        if (headerPrice) headerPrice.textContent = company.Current_Price ? `₹${company.Current_Price}` : '';

        const headerChange = document.getElementById('header-change');
        if (headerChange) {
            const change = company.Day_Change_Pct || 0;
            const sign = change >= 0 ? '+' : '';
            const isUp = change >= 0;
            headerChange.textContent = `${sign}${change.toFixed(2)}%`;
            headerChange.style.color = isUp ? '#089981' : '#f23645';
            headerChange.style.background = isUp ? 'rgba(8,153,129,0.1)' : 'rgba(242,54,69,0.1)';
        }

        const headerTijori = document.getElementById('header-tijori');
        if (headerTijori) headerTijori.innerHTML = categoriesHtml;

        const screenerLink = document.getElementById('screener-link');
        if (screenerLink && company.Url) screenerLink.href = company.Url;

        const chartLink = document.getElementById('chart-link');
        if (chartLink) chartLink.href = `chart.html?s=${company.Symbol}`;

        // Metrics
        setRatioValue('sr-mcap', company.Market_Cap ? `₹ ${company.Market_Cap.toLocaleString()} Cr.` : '-');
        setRatioValue('sr-price', company.Current_Price ? `₹ ${company.Current_Price}` : '-');
        setRatioValue('sr-highlow', (company.High_52W && company.Low_52W) ? `₹ ${company.High_52W} / ${company.Low_52W}` : '-');
        setRatioValue('sr-pe', company.Stock_P_E != null ? company.Stock_P_E : '-');
        setRatioValue('sr-bv', company.Book_Value ? `₹ ${company.Book_Value}` : '-');
        setRatioValue('sr-div', company.Dividend_Yield ? `${company.Dividend_Yield} %` : '-');
        setRatioValue('sr-roce', company.ROCE ? `${company.ROCE} %` : '-');
        setRatioValue('sr-roe', company.ROE ? `${company.ROE} %` : '-');
        setRatioValue('sr-debt', (company.Custom_DE_Ratio != null) ? company.Custom_DE_Ratio : (company.Debt_to_Equity != null ? company.Debt_to_Equity : '-'));
        setRatioValue('sr-face', company.Face_Value ? `₹ ${company.Face_Value}` : '-');
        setRatioValue('sr-pb', company.Price_to_Book ? company.Price_to_Book : '-');
        setRatioValue('sr-pledged', company.Pledged_Percentage != null ? `${company.Pledged_Percentage} %` : '-');
        setRatioValue('sr-high-price', company.All_Time_High ? `₹ ${company.All_Time_High.toLocaleString('en-IN')}` : '-');
        setRatioValue('sr-target', company.Target_Upside != null ? `${company.Target_Upside} %` : '-');
        setRatioValue('sr-roa', company.Return_on_Assets ? `${company.Return_on_Assets} %` : '-');

        renderScreenerQuarterlyTable(company);
        renderScreenerProfitLossTable(company);
        renderScreenerBalanceSheetTable(company);
        renderScreenerCashFlowTable(company);
        renderScreenerRatiosTable(company);
        renderScreenerShareholdingTable(company);

        // Charts
        renderAnnualMetricsChart(company);

        const quarterlySalesKeys = Object.keys(company).filter(k => k.startsWith('Sales_') && !k.startsWith('Annual_') && !k.toLowerCase().includes('yoy') && !k.toLowerCase().includes('qoq') && !k.toLowerCase().includes('growth'));
        const quarters = quarterlySalesKeys.map(k => k.replace('Sales_', '')).sort((a, b) => parseDateKey(a) - parseDateKey(b));
        if (quarters.length > 0) renderQuarterlyMetricsChart(company, quarters);

        const annualSalesKeys = Object.keys(company).filter(k => k.startsWith('Annual_Sales_'));
        const years = annualSalesKeys.map(k => k.replace('Annual_Sales_', '')).sort((a, b) => parseDateKey(a) - parseDateKey(b));
        if (years.length > 0) renderReservesChart(company, years);

        // Lynch & Notes
        const lynchSelect = document.getElementById('analysis-lynch-select');
        if (lynchSelect) {
            const currentCategory = lynchCategories[symbol] || '';
            lynchSelect.value = currentCategory;
            lynchSelect.className = 'analysis-lynch-select ' + currentCategory;
        }
        if (notesTextarea) {
            notesTextarea.value = companyNotes[symbol] || '';
        }

        // NEW: Render Candlestick Chart
        fetchAndRenderCandlestick(symbol);
    } catch (err) {
        console.error('Failed fetching company data', err);
    }
}

// ==========================================
// NEW: Fetch and Render Candlestick Data
// ==========================================
function fetchAndRenderCandlestick(symbol) {
    if (!candleSeries || !symbol) return;

    const spinner = document.getElementById('loadingOverlay');
    if (spinner) spinner.style.display = 'flex';

    // Use the same callback pattern as chart_app.js
    window._chartCallback = function (data) {
        if (!data || data.length === 0 || !candleSeries) {
            if (spinner) spinner.style.display = 'none';
            return;
        }

        // Convert compact format {t,o,h,l,c,v,d} to chart format
        const parsed = data.map(d => ({
            time: d.t,
            open: d.o,
            high: d.h,
            low: d.l,
            close: d.c,
            volume: d.v
        }));

        candleSeries.setData(parsed);

        const volumeData = parsed.map(d => ({
            time: d.time,
            value: d.volume,
            color: d.close >= d.open ? 'rgba(38, 166, 154, 0.3)' : 'rgba(239, 83, 80, 0.3)'
        }));
        volumeSeries.setData(volumeData);

        candleChart.timeScale().fitContent();

        // Default zoom: last 250 bars (~1 year)
        if (parsed.length > 250) {
            candleChart.timeScale().setVisibleRange({
                from: parsed[parsed.length - 250].time,
                to: parsed[parsed.length - 1].time,
            });
        }

        // Update header price and % change from latest chart bar (always most current)
        if (parsed.length >= 2) {
            const last = parsed[parsed.length - 1];
            const prev = parsed[parsed.length - 2];
            const latestClose = last.close;
            const changePct = prev.close > 0 ? ((latestClose - prev.close) / prev.close) * 100 : 0;

            const headerPrice = document.getElementById('header-price');
            if (headerPrice) headerPrice.textContent = `₹${latestClose.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

            const headerChange = document.getElementById('header-change');
            if (headerChange) {
                const sign = changePct >= 0 ? '+' : '';
                const isUp = changePct >= 0;
                headerChange.textContent = `${sign}${changePct.toFixed(2)}%`;
                headerChange.style.color = isUp ? '#089981' : '#f23645';
                headerChange.style.background = isUp ? 'rgba(8,153,129,0.1)' : 'rgba(242,54,69,0.1)';
            }
        }

        if (spinner) spinner.style.display = 'none';
    };

    // Remove old script if exists
    const oldScript = document.getElementById('chart-data-script');
    if (oldScript) oldScript.remove();

    // Inject new script tag (works with file:// protocol)
    const script = document.createElement('script');
    script.id = 'chart-data-script';
    script.src = `technical_data_js/${symbol}.js`;
    script.onerror = function () {
        console.error('Failed to load technical data for', symbol);
        if (spinner) spinner.style.display = 'none';
    };
    document.body.appendChild(script);
}

function setupCompanyAnalysisListeners() {
    const lynchSelect = document.getElementById('analysis-lynch-select');
    const saveNotesBtn = document.getElementById('save-analysis-notes');

    if (lynchSelect) {
        lynchSelect.addEventListener('change', (e) => {
            const symbol = currentSymbol;
            if (symbol) {
                if (e.target.value) lynchCategories[symbol] = e.target.value;
                else delete lynchCategories[symbol];
                localStorage.setItem('lynchCategories', JSON.stringify(lynchCategories));
                lynchSelect.className = 'analysis-lynch-select ' + (e.target.value || '');
            }
        });
    }

    if (saveNotesBtn) {
        saveNotesBtn.addEventListener('click', () => {
            const symbol = currentSymbol;
            const notesText = document.getElementById('analysis-notes').value.trim();
            if (symbol) {
                if (notesText) companyNotes[symbol] = notesText;
                else delete companyNotes[symbol];
                localStorage.setItem('companyNotes', JSON.stringify(companyNotes));
                alert('Notes saved!');
            }
        });
    }
}

// Tijori Categories
function getTijoriCategories(symbol, companyName) {
    if (typeof tijoriData === 'undefined' || !tijoriData) return '';

    const cleanSym = symbol ? symbol.toUpperCase().replace('.NS', '') : '';

    const records = tijoriData.filter(d => {
        const dSym = d.symbol ? d.symbol.toUpperCase().replace('.NS', '') : '';
        if (cleanSym && dSym === cleanSym) return true;
        if (!cleanSym && d.company === companyName) return true;
        return false;
    });

    if (records.length === 0) return '';

    const categories = [...new Set(records.map(r => r.category))];
    if (categories.length === 0) return '';

    return `<div class="tijori-categories" style="font-size: 0.75rem; color: #818cf8; margin-top: 2px;">
        ${categories.map(c => {
        const label = c.replace(/-/g, ' ').replace(/\b\w/g, l => l.toUpperCase());
        return `<span class="tijori-badge" style="background: rgba(99, 102, 241, 0.1); padding: 1px 4px; border-radius: 3px; margin-right: 4px;">${label}</span>`;
    }).join('')}
    </div>`;
}

// Helpers
function setRatioValue(id, value) {
    const el = document.getElementById(id);
    if (el) el.textContent = value;
}

function parseDateKey(key) {
    if (!key) return 0;
    const months = { 'Jan': 0, 'Feb': 1, 'Mar': 2, 'Apr': 3, 'May': 4, 'Jun': 5, 'Jul': 6, 'Aug': 7, 'Sep': 8, 'Oct': 9, 'Nov': 10, 'Dec': 11 };
    const parts = key.split('_');
    if (parts.length !== 2) return 0;
    const monthNum = months[parts[0]] || 0;
    const yearNum = parseInt(parts[1], 10);
    return new Date(yearNum, monthNum).getTime();
}

function formatNumber(val) {
    if (val === null || val === undefined) return '-';
    const num = parseFloat(val);
    if (isNaN(num)) return val;
    if (Math.abs(num) >= 1000) return num.toLocaleString('en-IN', { maximumFractionDigits: 2 });
    return num.toFixed(2);
}

function isFinancialSector(company) {
    if (!company) return false;
    const sector = (company.Sector || '').toLowerCase();
    const industry = (company.Industry || '').toLowerCase();
    const name = (company.Company || '').toLowerCase();
    const keywords = ['bank', 'nbfc', 'insurance', 'finance', 'investment', 'financial services', 'housing', 'mortgage', 'lending', 'mfsl', 'hdfc', 'sbi', 'icici', 'axis', 'kotak', 'bajaj', 'muthoot', 'cholamandalam', 'shriram', 'sundaram', 'manappuram', 'pfc', 'rec', 'lic', 'gic'];
    return sector.includes('financial') || keywords.some(kw => industry.includes(kw)) || keywords.some(kw => name.includes(kw));
}

// ==========================================
// 5. CHART RENDERERS
// ==========================================

function renderAnnualMetricsChart(company) {
    const ctx = document.getElementById('annual-metrics-chart');
    if (!ctx) return;
    if (annualChart) annualChart.destroy();

    const salesKeys = Object.keys(company).filter(k => k.startsWith('Annual_Sales_') && !k.toLowerCase().includes('yoy') && !k.toLowerCase().includes('growth'));
    const years = salesKeys.map(k => k.replace('Annual_Sales_', '')).sort((a, b) => parseDateKey(a) - parseDateKey(b));
    if (years.length === 0) return;

    const isFin = isFinancialSector(company);
    const profitData = years.map(y => {
        const op = company[`Annual_OperatingProfit_${y}`] || 0;
        const interest = company[`Annual_Interest_${y}`] || 0;
        const otherIncome = isFin ? (company[`Annual_OtherIncome_${y}`] || 0) : 0;
        return (op || interest || otherIncome) ? op - interest + otherIncome : null;
    });

    // Calculate Annual Growth
    let growthParts = [];
    const len = profitData.length;
    if (len >= 2) {
        const latest = profitData[len - 1];
        const oneYrAgo = profitData[len - 2];
        if (latest !== null && oneYrAgo !== null && oneYrAgo !== 0) {
            const g1 = ((latest - oneYrAgo) / Math.abs(oneYrAgo) * 100).toFixed(1);
            growthParts.push(`1Y: ${g1 >= 0 ? '+' : ''}${g1}%`);
        }
    }
    if (len >= 3) {
        const latest = profitData[len - 1];
        const twoYrAgo = profitData[len - 3];
        if (latest !== null && twoYrAgo !== null && twoYrAgo !== 0) {
            const g2 = ((latest - twoYrAgo) / Math.abs(twoYrAgo) * 100).toFixed(1);
            growthParts.push(`2Y: ${g2 >= 0 ? '+' : ''}${g2}%`);
        }
    }
    const growthText = growthParts.length > 0 ? growthParts.join('   |   ') : '';
    const profitLabel = isFin ? 'OP - Int + OI' : 'OP - Interest';

    annualChart = new Chart(ctx, {
        type: 'line',
        data: {
            labels: years.map(y => y.replace('_', ' ')),
            datasets: [
                { label: 'Sales', data: years.map(y => parseFloat(company[`Annual_Sales_${y}`]) || null), borderColor: '#6366f1', borderWidth: 3, pointRadius: 3, tension: 0.3, fill: false, yAxisID: 'y' },
                { label: profitLabel, data: profitData, borderColor: '#22c55e', borderWidth: 3, pointRadius: 3, tension: 0.3, fill: false, yAxisID: 'y1' }
            ]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { display: true, position: 'top', labels: { color: '#f8fafc', boxWidth: 12, font: { family: "'Inter', sans-serif", size: 10, weight: '500' } } },
                title: { display: true, text: 'Annual Sales & Profit (Cr.)', color: '#f8fafc', font: { family: "'Outfit', sans-serif", size: 14, weight: '600' } },
                subtitle: { display: growthText.length > 0, text: 'OP Growth  ' + growthText, color: '#94a3b8', font: { family: "'Inter', sans-serif", size: 11, weight: '600' } }
            },
            scales: {
                x: { display: true, grid: { color: 'rgba(255, 255, 255, 0.08)' }, ticks: { color: '#94a3b8', font: { family: "'Inter', sans-serif", size: 9 } } },
                y: { display: true, position: 'left', grid: { color: 'rgba(255, 255, 255, 0.08)' }, ticks: { color: '#6366f1', font: { family: "'Inter', sans-serif", size: 9, weight: '600' } } },
                y1: { display: true, position: 'right', grid: { drawOnChartArea: false }, ticks: { color: '#22c55e', font: { family: "'Inter', sans-serif", size: 9, weight: '600' } } }
            }
        }
    });
}

function renderQuarterlyMetricsChart(company, quarters) {
    const ctx = document.getElementById('quarterly-metrics-chart');
    if (!ctx) return;
    if (quarterlyMetricsChart) quarterlyMetricsChart.destroy();

    const isFin = isFinancialSector(company);
    const profitLabel = isFin ? 'OP - Int + OI' : 'OP - Interest';

    const profitData = quarters.map(q => {
        const opRaw = company[`Operating_Profit_${q}`] ?? company[`EBIDT_${q}`];
        const intRaw = company[`Interest_${q}`];
        const oiRaw = isFin ? (company[`Other_Income_${q}`] || 0) : 0;
        if (opRaw == null && intRaw == null) return null;
        return (parseFloat(opRaw) || 0) - (parseFloat(intRaw) || 0) + oiRaw;
    });

    // Calculate Growth
    let qGrowthParts = [];
    const qLen = profitData.length;
    if (qLen >= 5) {
        const latest = profitData[qLen - 1];
        const yoyPrev = profitData[qLen - 5];
        if (latest !== null && yoyPrev !== null && yoyPrev !== 0) {
            const g = ((latest - yoyPrev) / Math.abs(yoyPrev) * 100).toFixed(1);
            qGrowthParts.push(`YoY: ${g >= 0 ? '+' : ''}${g}%`);
        }
    }
    if (qLen >= 2) {
        const latest = profitData[qLen - 1];
        const qoqPrev = profitData[qLen - 2];
        if (latest !== null && qoqPrev !== null && qoqPrev !== 0) {
            const g = ((latest - qoqPrev) / Math.abs(qoqPrev) * 100).toFixed(1);
            qGrowthParts.push(`QoQ: ${g >= 0 ? '+' : ''}${g}%`);
        }
    }
    const qGrowthText = qGrowthParts.length > 0 ? qGrowthParts.join('   |   ') : '';

    quarterlyMetricsChart = new Chart(ctx, {
        type: 'line',
        data: {
            labels: quarters.map(q => q.replace('_', ' ')),
            datasets: [
                { label: 'Sales', data: quarters.map(q => parseFloat(company[`Sales_${q}`]) || null), borderColor: '#6366f1', borderWidth: 3, pointRadius: 3, tension: 0.3, fill: false, yAxisID: 'y' },
                { label: profitLabel, data: profitData, borderColor: '#22c55e', borderWidth: 3, pointRadius: 3, tension: 0.3, fill: false, yAxisID: 'y1' }
            ]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { display: true, position: 'top', labels: { color: '#f8fafc', boxWidth: 12, font: { family: "'Inter', sans-serif", size: 10, weight: '500' } } },
                title: { display: true, text: 'Quarterly Sales & Profit (Cr.)', color: '#f8fafc', font: { family: "'Outfit', sans-serif", size: 14, weight: '600' } },
                subtitle: { display: qGrowthText.length > 0, text: 'OP Growth  ' + qGrowthText, color: '#94a3b8', font: { family: "'Inter', sans-serif", size: 11, weight: '600' } }
            },
            scales: {
                x: { display: true, grid: { color: 'rgba(255, 255, 255, 0.08)' }, ticks: { color: '#94a3b8', font: { family: "'Inter', sans-serif", size: 9 } } },
                y: { display: true, position: 'left', grid: { color: 'rgba(255, 255, 255, 0.08)' }, ticks: { color: '#6366f1', font: { family: "'Inter', sans-serif", size: 9, weight: '600' } } },
                y1: { display: true, position: 'right', grid: { drawOnChartArea: false }, ticks: { color: '#22c55e', font: { family: "'Inter', sans-serif", size: 9, weight: '600' } } }
            }
        }
    });
}

function renderReservesChart(company, years) {
    const ctx = document.getElementById('company-chart');
    if (!ctx) return;
    if (currentChart) currentChart.destroy();

    const reserves = years.map(y => parseFloat(company[`Annual_Reserves_${y}`]) || null);
    const borrowings = years.map(y => parseFloat(company[`Annual_Borrowings_${y}`]) || null);

    currentChart = new Chart(ctx, {
        type: 'line',
        data: {
            labels: years.map(y => y.replace('_', ' ')),
            datasets: [
                { label: 'Reserves', data: reserves, borderColor: '#3b82f6', borderWidth: 3, pointRadius: 3, tension: 0.3, fill: false, yAxisID: 'y' },
                { label: 'Borrowings', data: borrowings, borderColor: '#ef4444', borderWidth: 3, pointRadius: 3, tension: 0.3, fill: false, yAxisID: 'y' }
            ]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            animation: false,
            plugins: {
                legend: { display: true, position: 'top', labels: { color: '#f8fafc', boxWidth: 12, font: { family: "'Inter', sans-serif", size: 10, weight: '500' } } },
                title: { display: true, text: 'Reserves & Borrowings (Cr.)', color: '#f8fafc', font: { family: "'Outfit', sans-serif", size: 14, weight: '600' } }
            },
            scales: {
                x: { display: true, grid: { color: 'rgba(255, 255, 255, 0.08)' }, ticks: { color: '#94a3b8', font: { family: "'Inter', sans-serif", size: 9 } } },
                y: { display: true, position: 'left', beginAtZero: true, grace: '10%', grid: { color: 'rgba(255, 255, 255, 0.08)' }, ticks: { color: '#94a3b8', font: { family: "'Inter', sans-serif", size: 9 } } }
            }
        }
    });
}

// ==========================================
// 6. TABLE & SUMMARY RENDERERS
// ==========================================


function setupTabNavigation() {
    const tabs = document.querySelectorAll('.screener-tab');
    tabs.forEach(tab => {
        tab.addEventListener('click', () => {
            tabs.forEach(t => t.classList.remove('active'));
            tab.classList.add('active');
            document.querySelectorAll('.financial-tab-content').forEach(c => c.classList.remove('active'));
            const content = document.getElementById(tab.getAttribute('data-financial-tab') + '-tab');
            if (content) content.classList.add('active');
        });
    });
}

function renderScreenerQuarterlyTable(company) {
    const table = document.getElementById('quarterly-table');
    if (!table) return;
    const salesKeys = Object.keys(company).filter(k => k.startsWith('Sales_') && !k.toLowerCase().includes('yoy') && !k.startsWith('Annual_'));
    const quarters = salesKeys.map(k => k.replace('Sales_', '')).sort((a, b) => parseDateKey(a) - parseDateKey(b));
    let html = '<thead><tr><th></th>' + quarters.map(q => `<th>${q.replace('_', ' ')}</th>`).join('') + '</tr></thead><tbody>';
    const rows = [
        { label: 'Sales', prefix: 'Sales' }, { label: 'Expenses', prefix: 'Expenses' },
        { label: 'Operating Profit', prefix: 'Operating_Profit', highlight: true }, { label: 'Other Income', prefix: 'Other_Income' },
        { label: 'Depreciation', prefix: 'Depreciation' }, { label: 'Interest', prefix: 'Interest' },
        { label: 'Profit before tax', prefix: 'PBT' }, { label: 'Tax', prefix: 'Tax' },
        { label: 'Net Profit', prefix: 'Net_profit', highlight: true }
    ];
    rows.forEach(r => {
        html += `<tr class="${r.highlight ? 'highlight-row' : ''}"><td>${r.label}</td>`;
        quarters.forEach(q => {
            let val = company[`${r.prefix}_${q}`];
            if (val == null) { if (r.prefix === 'Operating_Profit') val = company[`EBIDT_${q}`]; if (r.prefix === 'Net_profit') val = company[`Net_Profit_${q}`]; }
            let colorStyle = '';
            if (r.prefix === 'Net_profit' || r.prefix === 'Operating_Profit') {
                const numVal = parseFloat(val);
                if (!isNaN(numVal)) {
                    if (numVal > 0) colorStyle = ' style="color: #4ade80;"';
                    else if (numVal < 0) colorStyle = ' style="color: #f87171;"';
                }
            }
            html += `<td${colorStyle}>${val != null ? formatNumber(val) : '-'}</td>`;
        });
        html += '</tr>';
    });
    table.innerHTML = html + '</tbody>';
}

function renderScreenerProfitLossTable(company) {
    const table = document.getElementById('profit-loss-table');
    if (!table) return;
    const salesKeys = Object.keys(company).filter(k => k.startsWith('Annual_Sales_'));
    const years = salesKeys.map(k => k.replace('Annual_Sales_', '')).sort((a, b) => parseDateKey(a) - parseDateKey(b));
    let html = '<thead><tr><th></th>' + years.map(y => `<th>${y.replace('_', ' ')}</th>`).join('') + '</tr></thead><tbody>';
    const rows = [
        { label: 'Sales', prefix: 'Annual_Sales', highlight: true }, { label: 'Expenses', prefix: 'Annual_Expenses' },
        { label: 'Operating Profit', prefix: 'Annual_OperatingProfit', highlight: true }, { label: 'Other Income', prefix: 'Annual_OtherIncome' },
        { label: 'Depreciation', prefix: 'Annual_Depreciation' }, { label: 'Interest', prefix: 'Annual_Interest' },
        { label: 'PBT', prefix: 'Annual_PBT' }, { label: 'Tax', prefix: 'Annual_Tax' },
        { label: 'Net Profit', prefix: 'Annual_NetProfit', highlight: true }, { label: 'EPS', prefix: 'Annual_EPS' }
    ];
    rows.forEach(r => {
        html += `<tr class="${r.highlight ? 'highlight-row' : ''}"><td>${r.label}</td>`;
        years.forEach(y => { html += `<td>${formatNumber(company[`${r.prefix}_${y}`])}</td>`; });
        html += '</tr>';
    });
    table.innerHTML = html + '</tbody>';
}

function renderScreenerBalanceSheetTable(company) {
    const table = document.getElementById('balance-sheet-table');
    if (!table) return;
    const eqKeys = Object.keys(company).filter(k => k.startsWith('Annual_Equity_'));
    const years = eqKeys.map(k => k.replace('Annual_Equity_', '')).sort((a, b) => parseDateKey(a) - parseDateKey(b));
    if (years.length === 0) return;
    let html = '<thead><tr><th></th>' + years.map(y => `<th>${y.replace('_', ' ')}</th>`).join('') + '</tr></thead><tbody>';
    const rows = [
        { label: 'Equity Capital', prefix: 'Annual_Equity' }, { label: 'Reserves', prefix: 'Annual_Reserves' },
        { label: 'Borrowings', prefix: 'Annual_Borrowings' }, { label: 'Other Liab', prefix: 'Annual_OtherLiab' },
        { label: 'Total Liab', prefix: 'Annual_TotalLiab', highlight: true },
        { label: 'Fixed Assets', prefix: 'Annual_FixedAssets' }, { label: 'CWIP', prefix: 'Annual_CWIP' },
        { label: 'Investments', prefix: 'Annual_Investments' }, { label: 'Total Assets', prefix: 'Annual_TotalAssets', highlight: true }
    ];
    rows.forEach(r => {
        html += `<tr class="${r.highlight ? 'highlight-row' : ''}"><td>${r.label}</td>`;
        years.forEach(y => {
            const val = company[`${r.prefix}_${y}`];
            let colorStyle = '';
            if (r.prefix === 'Annual_NetProfit' || r.prefix === 'Annual_OperatingProfit') {
                const numVal = parseFloat(val);
                if (!isNaN(numVal)) {
                    if (numVal > 0) colorStyle = ' style="color: #4ade80;"';
                    else if (numVal < 0) colorStyle = ' style="color: #f87171;"';
                }
            }
            html += `<td${colorStyle}>${formatNumber(val)}</td>`;
        });
        html += '</tr>';
    });
    table.innerHTML = html + '</tbody>';
}

function renderScreenerCashFlowTable(company) {
    const table = document.getElementById('cash-flow-table');
    if (!table) return;
    const cfKeys = Object.keys(company).filter(k => k.startsWith('Annual_CF_Operating_'));
    const years = cfKeys.map(k => k.replace('Annual_CF_Operating_', '')).sort((a, b) => parseDateKey(a) - parseDateKey(b));
    let html = '<thead><tr><th></th>' + years.map(y => `<th>${y.replace('_', ' ')}</th>`).join('') + '</tr></thead><tbody>';
    const rows = [
        { label: 'Cash from Operating', prefix: 'Annual_CF_Operating' },
        { label: 'Cash from Investing', prefix: 'Annual_CF_Investing' },
        { label: 'Cash from Financing', prefix: 'Annual_CF_Financing' },
        { label: 'Net Cash Flow', prefix: 'Annual_CF_Net', highlight: true }
    ];
    rows.forEach(r => {
        html += `<tr class="${r.highlight ? 'highlight-row' : ''}"><td>${r.label}</td>`;
        years.forEach(y => { html += `<td>${formatNumber(company[`${r.prefix}_${y}`])}</td>`; });
        html += '</tr>';
    });
    table.innerHTML = html + '</tbody>';
}

function renderScreenerRatiosTable(company) {
    const table = document.getElementById('ratios-table');
    if (!table) return;

    // Detect available ratios
    const ratioPrefixes = new Set();
    const yearsSet = new Set();
    Object.keys(company).forEach(k => {
        if (k.startsWith('Ratio_')) {
            const parts = k.split('_');
            const year = parts.pop();
            const prefix = parts.join('_');
            ratioPrefixes.add(prefix);
            yearsSet.add(year);
        }
    });

    const years = Array.from(yearsSet).sort((a, b) => parseDateKey(a) - parseDateKey(b));
    if (years.length === 0) return;

    let html = '<thead><tr><th></th>' + years.map(y => `<th>${y.replace('_', ' ')}</th>`).join('') + '</tr></thead><tbody>';
    Array.from(ratioPrefixes).sort().forEach(prefix => {
        const label = prefix.replace('Ratio_', '').replace(/_/g, ' ').replace('Pct', '%');
        html += `<tr><td>${label}</td>`;
        years.forEach(y => {
            const val = company[`${prefix}_${y}`];
            html += `<td>${val != null ? formatNumber(val) : '-'}</td>`;
        });
        html += '</tr>';
    });
    table.innerHTML = html + '</tbody>';
}

function renderScreenerShareholdingTable(company) {
    const table = document.getElementById('shareholding-table');
    if (!table) return;

    const shPrefixes = new Set();
    const quartersSet = new Set();
    Object.keys(company).forEach(k => {
        if (k.startsWith('SH_')) {
            const parts = k.split('_');
            const q = parts.pop();
            const prefix = parts.join('_');
            shPrefixes.add(prefix);
            quartersSet.add(q);
        }
    });

    const quarters = Array.from(quartersSet).sort((a, b) => parseDateKey(a) - parseDateKey(b));
    if (quarters.length === 0) return;

    let html = '<thead><tr><th></th>' + quarters.map(q => `<th>${q.replace('_', ' ')}</th>`).join('') + '</tr></thead><tbody>';
    const categories = Array.from(shPrefixes).sort();
    categories.forEach(prefix => {
        const label = prefix.replace('SH_', '').replace(/_/g, ' ').replace('Pct', '%');
        html += `<tr><td>${label}</td>`;
        quarters.forEach(q => {
            const val = company[`${prefix}_${q}`];
            html += `<td>${val != null ? val + '%' : '-'}</td>`;
        });
        html += '</tr>';
    });
    table.innerHTML = html + '</tbody>';
}
