/**
 * Chart App - Full-featured TradingView-style charting for Screener Dashboard
 * Based on Jugaad Data chart engine, adapted for screener integration.
 * 
 * Features: Candlestick + Volume + Delivery overlay, Watchlists with CRUD,
 * Color labels/flags, Sort/Filter, Spacebar navigation, Index support,
 * URL parameter integration with main dashboard.
 */

// Global State
let chart, candlestickSeries;
let allSymbols = [];
let currentSymbol = '';
let stockLabels = {};
let userWatchlists = { 'Watchlist': [] };
let activeWatchlistName = 'All Symbols';
let showDelivery = true;
let sortColumn = 'symbol';
let sortDirection = 'asc';
let resultDateMap = {};  // symbol -> result date from dashboard data
let resultsSymbols = []; // symbols from dashboard data (companies with results)

const RIBBON_COLORS = ['red', 'blue', 'green', 'orange', 'purple', 'cyan', 'pink', 'none'];
const RIBBON_COLOR_MAP = {
    red: '#f23645', blue: '#2962ff', green: '#089981',
    orange: '#ff9800', purple: '#9c27b0', cyan: '#00bcd4', pink: '#ff4081'
};

const LYNCH_OPTIONS = [
    { value: 'slow-grower', label: 'Slow Grower' },
    { value: 'stalwart', label: 'Stalwart' },
    { value: 'fast-grower', label: 'Fast Grower' },
    { value: 'cyclical', label: 'Cyclical' },
    { value: 'turnaround', label: 'Turnaround' },
    { value: 'asset-play', label: 'Asset Play' },
    { value: 'avoid', label: 'Avoid' }
];

let lynchCategories = {};
let companyNotes = {};
let dashboardBookmarks = []; // From dashboard
let dashboardBuyList = [];   // From dashboard

// DATA_DIR: path to per-symbol JS files (converted from CSV, works with file:// protocol)
const DATA_DIR = 'technical_data_js';

// Load/Save labels & Watchlists
function loadData() {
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

    if (!activeWatchlistName) activeWatchlistName = 'All Symbols';
}

function saveData() {
    localStorage.setItem('stockLabels', JSON.stringify(stockLabels));
    localStorage.setItem('userWatchlists', JSON.stringify(userWatchlists));
    // Also save Lynch/Notes to stay in sync
    localStorage.setItem('lynchCategories', JSON.stringify(lynchCategories));
}

// Color Picker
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

    const pickerRect = picker.getBoundingClientRect();
    if (pickerRect.bottom > window.innerHeight) {
        picker.style.top = `${window.innerHeight - pickerRect.height - 10}px`;
    }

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

// Initialize Chart
function initChart() {
    const chartContainer = document.getElementById('chart');
    // Helper: format ordinal bar index to date label using window._barDates
    function _formatBarTime(time) {
        const dates = window._barDates;
        if (dates && dates[time]) {
            const [y, m, d] = dates[time].split('-');
            const months = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
            return `${d} ${months[parseInt(m,10)-1]} '${y.slice(2)}`;
        }
        return String(time);
    }

    chart = LightweightCharts.createChart(chartContainer, {
        layout: {
            background: { color: '#0d0e12' },
            textColor: '#d1d4dc',
        },
        grid: {
            vertLines: { color: 'rgba(42, 46, 57, 0.5)', visible: true },
            horzLines: { visible: false },
        },
        crosshair: {
            mode: LightweightCharts.CrosshairMode.Normal,
        },
        localization: {
            timeFormatter: (time) => _formatBarTime(time),
        },
        rightPriceScale: {
            borderColor: 'rgba(197, 203, 206, 0.1)',
        },
        timeScale: {
            borderColor: 'rgba(197, 203, 206, 0.1)',
            timeVisible: true,
            secondsVisible: false,
            tickMarkFormatter: (time) => _formatBarTime(time),
        },
    });

    // Add Series with fallback for different library versions
    try {
        if (typeof chart.addCandlestickSeries === 'function') {
            candlestickSeries = chart.addCandlestickSeries({
                upColor: '#26a69a',
                downColor: '#ef5350',
                borderVisible: false,
                wickUpColor: '#26a69a',
                wickDownColor: '#ef5350',
            });
        } else {
            candlestickSeries = chart.addSeries(LightweightCharts.CandlestickSeries, {
                upColor: '#26a69a',
                downColor: '#ef5350',
                borderVisible: false,
                wickUpColor: '#26a69a',
                wickDownColor: '#ef5350',
            });
        }

        const volumeOptions = {
            color: '#26a69a',
            priceFormat: { type: 'volume' },
            priceScaleId: '',
            priceLineVisible: false,
            lastValueVisible: false,
        };

        const deliveryOptions = {
            color: 'rgba(255, 235, 59, 0.7)',
            priceFormat: { type: 'volume' },
            priceScaleId: '',
            priceLineVisible: false,
            lastValueVisible: false,
        };

        if (typeof chart.addHistogramSeries === 'function') {
            window.volumeSeries = chart.addHistogramSeries(volumeOptions);
            window.deliverySeries = chart.addHistogramSeries(deliveryOptions);
        } else {
            window.volumeSeries = chart.addSeries(LightweightCharts.HistogramSeries, volumeOptions);
            window.deliverySeries = chart.addSeries(LightweightCharts.HistogramSeries, deliveryOptions);
        }

        // Volume overlay scale
        chart.priceScale('').applyOptions({
            scaleMargins: { top: 0.8, bottom: 0 },
            borderVisible: false,
        });

        // Delivery Toggle
        const toggle = document.getElementById('deliveryToggle');
        if (toggle) {
            toggle.onclick = () => {
                showDelivery = !showDelivery;
                toggle.classList.toggle('active', showDelivery);
                if (window.deliverySeries) {
                    window.deliverySeries.applyOptions({ visible: showDelivery });
                }
            };
        }

    } catch (e) {
        console.error('Failed to initialize chart series:', e);
    }

    // Handle Resize
    window.addEventListener('resize', () => {
        chart.applyOptions({
            width: chartContainer.clientWidth,
            height: chartContainer.clientHeight,
        });
    });
}

// Load Symbols from the global SYMBOLS_DATA variable (loaded via <script> tag)
function loadSymbols() {
    if (typeof SYMBOLS_DATA !== 'undefined') {
        allSymbols = SYMBOLS_DATA;

        if (allSymbols.length > 0 && typeof allSymbols[0] === 'string') {
            allSymbols = allSymbols.map(s => ({ symbol: s, name: '' }));
        }

        // Build results data from dashboard_data.js (if loaded)
        if (typeof stockData !== 'undefined' && Array.isArray(stockData)) {
            resultsSymbols = [];
            stockData.forEach(item => {
                if (item.Symbol && item.Result_Date) {
                    resultDateMap[item.Symbol] = item.Result_Date;
                    resultsSymbols.push(item.Symbol);
                }
            });
            console.log(`Loaded ${resultsSymbols.length} companies with results dates.`);

            // NEW: Default to Results Watchlist if available
            if (activeWatchlistName === 'All Symbols' && resultsSymbols.length > 0) {
                activeWatchlistName = '📋 Results';
                sortColumn = 'resultDate';
                sortDirection = 'desc';
            }
        }

        setupWatchlistEvents();
        document.getElementById('currentWatchlistLabel').innerText = activeWatchlistName;
        renderStockList();

        // Check URL for symbol after symbols are loaded; fall back to first symbol
        const urlParams = new URLSearchParams(window.location.search);
        const urlSymbol = urlParams.get('s');
        if (urlSymbol) {
            selectStock(urlSymbol.toUpperCase());
        } else if (allSymbols.length > 0) {
            selectStock(allSymbols[0].symbol);
        }
    } else {
        console.error('SYMBOLS_DATA not found. Make sure symbols_data.js is loaded.');
    }
}

// Watchlist Management
function switchWatchlist(name) {
    activeWatchlistName = name;
    document.getElementById('currentWatchlistLabel').innerText = name;
    // Auto-sort by newest date when switching to Results
    if (name === '📋 Results') {
        sortColumn = 'resultDate';
        sortDirection = 'desc';
    }
    saveData();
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

    // 7. Tijori Categories
    if (activeWatchlistName.startsWith('📦 ')) {
        const category = activeWatchlistName.replace('📦 ', '');
        // Find companies in this category from tijoriData
        if (typeof tijoriData !== 'undefined' && tijoriData) {
            const matchingSymbols = tijoriData
                .filter(d => d.category === category)
                .map(d => d.symbol ? d.symbol.toUpperCase().replace('.NS', '') : '');
            return allSymbols.filter(s => matchingSymbols.includes(s.symbol));
        }
        return [];
    }

    // 8. User Custom Lists
    const listSymbols = userWatchlists[activeWatchlistName] || [];
    return allSymbols.filter(s => listSymbols.includes(s.symbol));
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

    // 4. Tijori Lists (System)
    if (typeof tijoriData !== 'undefined' && tijoriData) {
        const categories = [...new Set(tijoriData.map(d => d.category))].sort();
        if (categories.length > 0) {
            const tijoriHeader = document.createElement('div');
            tijoriHeader.style.padding = '8px 15px 4px';
            tijoriHeader.style.fontSize = '11px';
            tijoriHeader.style.color = '#787b86';
            tijoriHeader.style.fontWeight = '600';
            tijoriHeader.innerText = 'TIJORI LISTS';
            dropdown.appendChild(tijoriHeader);

            categories.forEach(cat => {
                // Count items in this category
                const count = tijoriData.filter(d => d.category === cat).length;
                // Format label: "promoter-buying" -> "Promoter Buying"
                const label = cat.replace(/-/g, ' ').replace(/\b\w/g, l => l.toUpperCase());
                addDropdownItem(`📦 ${cat}`, dropdown, `📦 ${label} (${count})`);
            });
            dropdown.appendChild(document.createElement('div')).className = 'dropdown-divider';
        }
    }

    // 5. Color Flags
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

function addDropdownItem(name, parent, labelOverride = null) {
    const item = document.createElement('div');
    item.className = `dropdown-item ${activeWatchlistName === name ? 'active' : ''}`;
    item.innerText = labelOverride || name;
    item.onclick = (e) => {
        e.stopPropagation();
        switchWatchlist(name);
        document.getElementById('watchlistDropdown').style.display = 'none';
    };
    parent.appendChild(item);
    return item;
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

function hideListModal() {
    document.getElementById('listModal').style.display = 'none';
}

// Symbol Search & Addition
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

function removeFromWatchlist(symbol) {
    if (userWatchlists[activeWatchlistName]) {
        userWatchlists[activeWatchlistName] = userWatchlists[activeWatchlistName].filter(s => s !== symbol);
        saveData();
        renderStockList();
    }
}

function isSymbolInList(listName, symbol) {
    return userWatchlists[listName] && userWatchlists[listName].includes(symbol);
}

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
        checkbox.checked = isSymbolInList(listName, symbol);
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
        if (!userWatchlists[listName].includes(symbol)) {
            userWatchlists[listName].push(symbol);
        }
    } else {
        userWatchlists[listName] = userWatchlists[listName].filter(s => s !== symbol);
    }
    saveData();
    if (activeWatchlistName === listName) renderStockList();
}

// Global UI Setup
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

    searchBox.oninput = (e) => {
        const query = e.target.value.trim().toLowerCase();
        const suggestions = document.getElementById('searchSuggestions');

        renderStockList();

        if (!query) {
            suggestions.style.display = 'none';
            return;
        }

        const filtered = allSymbols.filter(s =>
            s.symbol.toLowerCase().includes(query) ||
            (s.name && s.name.toLowerCase().includes(query))
        ).slice(0, 10);

        if (filtered.length > 0) {
            suggestions.innerHTML = '';
            filtered.forEach(item => {
                const div = document.createElement('div');
                div.className = 'suggestion-item';
                div.innerHTML = `
                    <span class="suggestion-symbol">${item.symbol}</span>
                    <span class="suggestion-name">${item.name || ''}</span>
                `;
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
    };

    window.addEventListener('click', () => {
        document.getElementById('searchSuggestions').style.display = 'none';
    });

    document.getElementById('modalCancelBtn').onclick = hideListModal;
    document.getElementById('modalSaveBtn').onclick = () => {
        const name = document.getElementById('listNameInput').value.trim();
        if (name) createNewWatchlist(name);
        hideListModal();
    };

    document.getElementById('searchCancelBtn').onclick = () => {
        document.getElementById('symbolSearchModal').style.display = 'none';
    };

    document.getElementById('symbolSearchInput').oninput = (e) => {
        updateSearchResultList(e.target.value);
    };

    // Sort Events
    document.getElementById('sortSymbol').onclick = () => handleSort('symbol');
    document.getElementById('sortChange').onclick = () => handleSort('changePct');
    document.getElementById('sortDate').onclick = () => handleSort('resultDate');

    // Spacebar navigation
    window.addEventListener('keydown', (e) => {
        if (e.code === 'Space') {
            if (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA') return;
            e.preventDefault();
            selectNextStock();
        }
    });

    // Wire up the "+" header button
    const headerAddBtn = document.getElementById('addToWatchlistHeaderBtn');
    if (headerAddBtn) {
        headerAddBtn.onclick = (e) => {
            e.stopPropagation();
            if (currentSymbol) openWatchlistManager(currentSymbol);
        };
    }

    const closeMgrBtn = document.getElementById('closeWatchlistManagerBtn');
    if (closeMgrBtn) {
        closeMgrBtn.onclick = () => {
            document.getElementById('addToWatchlistModal').style.display = 'none';
        }
    }

    // Hide context menu on click
    window.addEventListener('click', () => {
        const menu = document.getElementById('contextMenu');
        if (menu) menu.style.display = 'none';
    });
}

// Context Menu
function showContextMenu(e, symbol) {
    e.preventDefault();
    const menu = document.getElementById('contextMenu');
    menu.innerHTML = '';

    // Header
    const header = document.createElement('div');
    header.style.padding = '8px 15px';
    header.style.fontSize = '12px';
    header.style.color = '#787b86';
    header.style.borderBottom = '1px solid #2a2e39';
    header.innerText = `Actions for ${symbol}`;
    menu.appendChild(header);

    // 1. Add to Bookmarks
    const isBookmarked = dashboardBookmarks.includes(symbol);
    addContextItem(isBookmarked ? '★ Bookmarked' : '★ Add to Bookmarks', menu, () => {
        isBookmarked ? removeFromSpecificWatchlist(symbol, '★ Bookmarks') : addToSpecificWatchlist(symbol, '★ Bookmarks');
    }, isBookmarked);

    // 2. Add to Buy List
    const isBuyListed = dashboardBuyList.includes(symbol);
    addContextItem(isBuyListed ? '⚡ On Buy List' : '⚡ Add to Buy List', menu, () => {
        isBuyListed ? removeFromSpecificWatchlist(symbol, '⚡ Buy List') : addToSpecificWatchlist(symbol, '⚡ Buy List');
    }, isBuyListed);

    menu.appendChild(document.createElement('div')).className = 'context-divider';

    // 3. Add to User Lists
    const userLists = Object.keys(userWatchlists).filter(l => l !== 'Watchlist');
    if (userLists.length > 0) {
        userLists.forEach(listName => {
            const inList = userWatchlists[listName].includes(symbol);
            addContextItem(inList ? `✓ ${listName}` : `+ Add to ${listName}`, menu, () => {
                inList ? removeFromSpecificWatchlist(symbol, listName) : addToSpecificWatchlist(symbol, listName);
            }, inList);
        });
    } else {
        const noLists = document.createElement('div');
        noLists.style.padding = '8px 15px';
        noLists.style.fontSize = '12px';
        noLists.style.color = '#787b86';
        noLists.innerText = 'No custom lists';
        menu.appendChild(noLists);
    }

    menu.appendChild(document.createElement('div')).className = 'context-divider';

    // 4. Lynch Category
    const lynchHeader = document.createElement('div');
    lynchHeader.style.padding = '4px 15px';
    lynchHeader.style.fontSize = '11px';
    lynchHeader.style.color = '#787b86';
    lynchHeader.style.fontWeight = '600';
    lynchHeader.innerText = 'SET CATEGORY';
    menu.appendChild(lynchHeader);

    const currentCat = lynchCategories[symbol];
    LYNCH_OPTIONS.forEach(opt => {
        const isSelected = currentCat === opt.value;
        const label = isSelected ? `✓ ${opt.label}` : opt.label;
        addContextItem(label, menu, () => setLynchCategory(symbol, opt.value), isSelected);
    });

    // Position Menu
    menu.style.display = 'flex';

    // Adjust position to stay within viewport
    let x = e.clientX;
    let y = e.clientY;

    const rect = menu.getBoundingClientRect();
    if (x + rect.width > window.innerWidth) x -= rect.width;
    if (y + rect.height > window.innerHeight) y -= rect.height;

    menu.style.left = `${x}px`;
    menu.style.top = `${y}px`;
}

function addContextItem(text, parent, onClick, isActive = false) {
    const item = document.createElement('div');
    item.className = `context-item ${isActive ? 'active' : ''}`;
    item.innerText = text;
    item.onclick = (e) => {
        e.stopPropagation();
        onClick();
        document.getElementById('contextMenu').style.display = 'none';
    };
    parent.appendChild(item);
}

function addToSpecificWatchlist(symbol, listName) {
    // Handle System Lists
    if (listName === '★ Bookmarks') {
        if (!dashboardBookmarks.includes(symbol)) {
            dashboardBookmarks.push(symbol);
            localStorage.setItem('stockBookmarks', JSON.stringify(dashboardBookmarks));
            // Also add to active view if watching bookmarks
            if (activeWatchlistName === '★ Bookmarks') renderStockList();
        }
    } else if (listName === '⚡ Buy List') {
        if (!dashboardBuyList.includes(symbol)) {
            dashboardBuyList.push(symbol);
            localStorage.setItem('stockBuyList', JSON.stringify(dashboardBuyList));
            if (activeWatchlistName === '⚡ Buy List') renderStockList();
        }
    } else {
        // User Lists
        if (userWatchlists[listName] && !userWatchlists[listName].includes(symbol)) {
            userWatchlists[listName].push(symbol);
            saveData();
            if (activeWatchlistName === listName) renderStockList();
        }
    }
}

function removeFromSpecificWatchlist(symbol, listName) {
    if (listName === '★ Bookmarks') {
        dashboardBookmarks = dashboardBookmarks.filter(s => s !== symbol);
        localStorage.setItem('stockBookmarks', JSON.stringify(dashboardBookmarks));
    } else if (listName === '⚡ Buy List') {
        dashboardBuyList = dashboardBuyList.filter(s => s !== symbol);
        localStorage.setItem('stockBuyList', JSON.stringify(dashboardBuyList));
    }
    if (activeWatchlistName === listName) renderStockList();
}

function setLynchCategory(symbol, category) {
    if (lynchCategories[symbol] === category) {
        delete lynchCategories[symbol]; // Toggle off
    } else {
        lynchCategories[symbol] = category;
    }
    saveData();
    // Refresh if viewing a Lynch list or to update any indicators
    if (activeWatchlistName.startsWith('🧠 ')) renderStockList();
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

    // Show date column only when Results watchlist is active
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

function getProcessedSymbols() {
    const symbols = getFilteredSymbols();
    const query = document.getElementById('searchBox').value.toLowerCase();
    let filtered = symbols.filter(item => {
        const symbol = item.symbol || (typeof item === 'string' ? item : 'N/A');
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

function selectNextStock() {
    const symbols = getProcessedSymbols();
    if (symbols.length === 0) return;

    let index = symbols.findIndex(s => s.symbol === currentSymbol);
    let nextIndex = (index + 1) % symbols.length;
    selectStock(symbols[nextIndex].symbol);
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

        const symbol = item.symbol || (typeof item === 'string' ? item : 'N/A');
        const changePct = item.changePct || 0;

        // Ribbon (Flag)
        const ribbon = document.createElement('div');
        const savedColor = stockLabels[symbol] || 'none';
        ribbon.className = `stock-ribbon ribbon-${savedColor}`;
        ribbon.onclick = (e) => showColorPicker(symbol, ribbon, e);
        div.appendChild(ribbon);

        // Left Column: Logo + Symbol
        const leftCol = document.createElement('div');
        leftCol.className = 'stock-item-left';

        const logo = document.createElement('div');
        logo.className = 'stock-logo';
        logo.innerText = symbol.substring(0, 2);

        if (savedColor !== 'none' && RIBBON_COLOR_MAP[savedColor]) {
            logo.style.backgroundColor = RIBBON_COLOR_MAP[savedColor];
        } else {
            logo.style.backgroundColor = '#5d606b';
        }

        const symbolContainer = document.createElement('div');
        symbolContainer.className = 'stock-symbol-container';

        const symbolEl = document.createElement('span');
        symbolEl.className = 'stock-symbol';
        const notesIndicator = companyNotes[symbol] ? '<span style="color:#fbbf24; margin-left:4px;">📝</span>' : '';
        symbolEl.innerHTML = `${symbol}${notesIndicator}`;

        symbolContainer.appendChild(symbolEl);
        leftCol.appendChild(logo);
        leftCol.appendChild(symbolContainer);

        // Right Column: Remove button + Change %
        const rightCol = document.createElement('div');
        rightCol.className = 'stock-item-right';
        rightCol.style.flexDirection = 'row';
        rightCol.style.alignItems = 'center';

        if (userWatchlists[activeWatchlistName] && activeWatchlistName !== 'All Symbols' && !activeWatchlistName.startsWith('Flagged (')) {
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
            const d = resultDateMap[symbol]; // YYYY-MM-DD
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

        div.appendChild(rightCol);

        div.onclick = () => selectStock(symbol, div);

        // Context Menu Handler
        div.oncontextmenu = (e) => showContextMenu(e, symbol);

        container.appendChild(div);
    });
}

// Select Stock & Load Chart Data
function selectStock(symbol, element) {
    // UI update
    document.querySelectorAll('.stock-item').forEach(el => el.classList.remove('active'));
    if (element) {
        element.classList.add('active');
    } else {
        const items = document.querySelectorAll('.stock-item');
        for (let item of items) {
            if (item.querySelector('.stock-symbol').innerText === symbol) {
                item.classList.add('active');
                item.scrollIntoView({ block: 'nearest' });
                break;
            }
        }
    }

    console.debug('Switching to', symbol); // Debug log
    currentSymbol = symbol;

    // Inject Title + Categories
    const categoriesHtml = getTijoriCategories(symbol);
    document.getElementById('symbolTitle').innerHTML = `
        <div style="display: flex; flex-direction: column; line-height: 1.2;">
            <span>${symbol}</span>
            ${categoriesHtml}
        </div>
    `;

    // Helper Function
    function getTijoriCategories(symbol) {
        if (typeof tijoriData === 'undefined' || !tijoriData) return '';
        const cleanSym = symbol ? symbol.toUpperCase().replace('.NS', '') : '';
        const records = tijoriData.filter(d => {
            const dSym = d.symbol ? d.symbol.toUpperCase().replace('.NS', '') : '';
            return dSym === cleanSym;
        });
        if (records.length === 0) return '';
        const categories = [...new Set(records.map(r => r.category))];
        if (categories.length === 0) return '';

        return `<div class="tijori-categories" style="font-size: 0.7rem; color: #818cf8; display: flex; flex-wrap: wrap; gap: 4px; margin-top: 2px;">
            ${categories.map(c => {
            const label = c.replace(/-/g, ' ').replace(/\b\w/g, l => l.toUpperCase());
            return `<span class="tijori-badge" style="background: rgba(99, 102, 241, 0.15); padding: 1px 5px; border-radius: 3px;">${label}</span>`;
        }).join('')}
        </div>`;
    }

    // Update URL without reload
    const url = new URL(window.location);
    url.searchParams.set('s', symbol);
    window.history.replaceState({}, '', url);

    // Show the + button
    const addBtn = document.getElementById('addToWatchlistHeaderBtn');
    if (addBtn) addBtn.style.display = 'inline-block';

    // Show/Update "View Fundamentals" link
    const fundLink = document.getElementById('fundamentalsLink');
    if (fundLink) {
        fundLink.href = `company_analysis.html?s=${symbol}`;
        fundLink.style.display = 'inline-block';
    }

    // Hide/Show Delivery Toggle based on isIndex
    const symbolData = allSymbols.find(s => s.symbol === symbol);
    const deliveryToggle = document.getElementById('deliveryToggle');
    if (deliveryToggle) {
        if (symbolData && symbolData.isIndex) {
            deliveryToggle.style.visibility = 'hidden';
            if (window.deliverySeries) window.deliverySeries.applyOptions({ visible: false });
        } else {
            deliveryToggle.style.visibility = 'visible';
            if (window.deliverySeries) window.deliverySeries.applyOptions({ visible: showDelivery });
        }
    }

    document.getElementById('loadingOverlay').style.display = 'flex';

    // Load data via dynamic <script> tag injection (works with file:// protocol)
    window._chartCallback = function (data) {
        if (!data || data.length === 0 || !candlestickSeries) {
            console.warn('No data for', symbol);
            document.getElementById('loadingOverlay').style.display = 'none';
            return;
        }

        // Sort data by date ascending (defensive)
        data.sort((a, b) => (a.t < b.t ? -1 : a.t > b.t ? 1 : 0));

        // Build ordinal index mapping: index → date string
        // Using ordinal integers as `time` eliminates calendar gaps in the chart
        // (LightweightCharts renders gap-free when time values are sequential integers)
        window._barDates = {};
        const parsed = data.map((d, i) => {
            window._barDates[i] = d.t;
            return {
                time: i,
                open: d.o,
                high: d.h,
                low: d.l,
                close: d.c,
                volume: d.v,
                delivery: d.d || 0,
                _date: d.t,
            };
        });

        candlestickSeries.setData(parsed);

        // Set Volume and Delivery data
        if (window.volumeSeries) {
            const volumeData = parsed.map(d => ({
                time: d.time,
                value: d.volume,
                color: d.close >= d.open ? 'rgba(38, 166, 154, 0.3)' : 'rgba(239, 83, 80, 0.3)'
            }));
            window.volumeSeries.setData(volumeData);

            if (window.deliverySeries) {
                const deliveryData = parsed.map(d => ({
                    time: d.time,
                    value: d.delivery || 0,
                    color: d.close >= d.open ? 'rgba(38, 166, 154, 0.8)' : 'rgba(239, 83, 80, 0.8)'
                }));
                window.deliverySeries.setData(deliveryData);
            }
        }

        chart.timeScale().fitContent();
        chart.priceScale('right').applyOptions({ autoScale: true });

        // Default zoom: last 250 bars (~1 year)
        if (parsed.length > 250) {
            chart.timeScale().setVisibleRange({
                from: parsed[parsed.length - 250].time,
                to: parsed[parsed.length - 1].time,
            });
        }

        // Update Price in Header
        const lastCandle = parsed[parsed.length - 1];
        const prevCandle = parsed.length > 1 ? parsed[parsed.length - 2] : lastCandle;
        const change = lastCandle.close - prevCandle.close;
        const changePct = prevCandle.close !== 0 ? (change / prevCandle.close) * 100 : 0;
        const sign = change >= 0 ? '+' : '';
        const color = change >= 0 ? '#089981' : '#f23645';

        const statusEl = document.getElementById('marketStatus');
        if (statusEl) {
            statusEl.innerHTML = `
                <span style="color: ${color}; font-weight: bold; font-size: 16px;">
                    ${lastCandle.close.toFixed(2)} 
                    <span style="font-size: 14px; margin-left: 5px;">
                        ${sign}${change.toFixed(2)} (${sign}${changePct.toFixed(2)}%)
                    </span>
                </span>
            `;
        }

        document.getElementById('loadingOverlay').style.display = 'none';
    };

    // Remove old script if exists
    const oldScript = document.getElementById('chart-data-script');
    if (oldScript) oldScript.remove();

    // Inject new script tag
    const script = document.createElement('script');
    script.id = 'chart-data-script';
    script.src = `${DATA_DIR}/${symbol}.js`;
    script.onerror = function () {
        console.error('Failed to load data for', symbol);
        document.getElementById('loadingOverlay').style.display = 'none';
    };
    document.body.appendChild(script);
}

// Parse CSV
function parseCSV(csvText) {
    const lines = csvText.trim().split('\n');
    const header = lines[0].split(',');

    const data = [];
    for (let i = 1; i < lines.length; i++) {
        const cols = lines[i].split(',');
        if (cols.length < 6) continue;

        data.push({
            time: cols[0],
            open: parseFloat(cols[1]),
            high: parseFloat(cols[2]),
            low: parseFloat(cols[3]),
            close: parseFloat(cols[4]),
            volume: parseFloat(cols[5]),
            delivery: parseFloat(cols[6]),
        });
    }

    // Sort by time and remove duplicates
    data.sort((a, b) => a.time.localeCompare(b.time));
    const uniqueData = data.filter((item, index, self) =>
        index === 0 || item.time !== self[index - 1].time
    );

    return uniqueData;
}

// App Init
window.onload = () => {
    loadData();
    initChart();
    loadSymbols(); // URL params handled inside loadSymbols after data loads
};
