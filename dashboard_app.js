document.addEventListener('DOMContentLoaded', () => {
    let currentChart = null;
    let annualChart = null;
    let quarterlyMetricsChart = null;
    let hoverCharts = {
        quarterly: null,
        annual: null,
        reserves: null
    };

    // Pagination and State
    let currentPage = 0;
    let limit = 50;
    let currentData = [];
    let sortState = { key: 'Market_Cap', direction: 'desc' };

    let bookmarks = JSON.parse(localStorage.getItem('stockBookmarks') || '[]');
    let buyList = JSON.parse(localStorage.getItem('stockBuyList') || '[]');
    let lynchCategories = JSON.parse(localStorage.getItem('lynchCategories') || '{}');

    const LYNCH_OPTIONS = [
        { value: '', label: 'Select...' },
        { value: 'slow-grower', label: 'Slow Grower' },
        { value: 'stalwart', label: 'Stalwart' },
        { value: 'fast-grower', label: 'Fast Grower' },
        { value: 'cyclical', label: 'Cyclical' },
        { value: 'turnaround', label: 'Turnaround' },
        { value: 'asset-play', label: 'Asset Play' },
        { value: 'avoid', label: 'Avoid' }
    ];

    const searchInput = document.getElementById('search-input');
    const salesMin = document.getElementById('sales-min');
    const salesMax = document.getElementById('sales-max');
    const profitMin = document.getElementById('profit-min');
    const profitMax = document.getElementById('profit-max');
    const capMin = document.getElementById('cap-min');
    const capMax = document.getElementById('cap-max');
    const debtMin = document.getElementById('debt-min');
    const debtMax = document.getElementById('debt-max');
    const salesGrowthFilter = document.getElementById('sales-growth-filter');
    const salesQoqFilter = document.getElementById('sales-qoq-filter');
    const profitYoyFilter = document.getElementById('profit-yoy-filter');
    const profitQoqFilter = document.getElementById('profit-qoq-filter');
    const resultDaysMin = document.getElementById('result-days-min');
    const resultDaysMax = document.getElementById('result-days-max');
    const netOpGrowthFilter = document.getElementById('net-op-growth-filter');
    const netOpToggleBtn = document.getElementById('net-op-toggle-btn');
    const deLowToggleBtn = document.getElementById('de-low-toggle-btn');
    const totalCount = document.getElementById('total-count');
    const companyList = document.getElementById('company-list');

    window.toggleBookmark = toggleBookmark; // Expose to global for onclick
    window.toggleBuy = toggleBuy; // Expose to global for onclick
    window.setLynchCategory = setLynchCategory; // Expose to global for onchange
    window.openNotesModal = openNotesModal;
    window.closeNotesModal = closeNotesModal;
    window.saveNotes = saveNotes;

    let companyNotes = JSON.parse(localStorage.getItem('companyNotes') || '{}');
    let currentNotesSymbol = null;

    function setLynchCategory(symbol, category) {
        if (category) {
            lynchCategories[symbol] = category;
        } else {
            delete lynchCategories[symbol];
        }
        localStorage.setItem('lynchCategories', JSON.stringify(lynchCategories));
    }

    function openNotesModal(symbol, companyName) {
        currentNotesSymbol = symbol;
        document.getElementById('notes-company-name').textContent = companyName + ' Notes';
        document.getElementById('notes-textarea').value = companyNotes[symbol] || '';
        document.getElementById('notes-modal').style.display = 'flex';
        document.getElementById('notes-textarea').focus();
    }

    function closeNotesModal() {
        document.getElementById('notes-modal').style.display = 'none';
        currentNotesSymbol = null;
    }

    function saveNotes() {
        if (currentNotesSymbol) {
            const noteText = document.getElementById('notes-textarea').value.trim();
            if (noteText) {
                companyNotes[currentNotesSymbol] = noteText;
            } else {
                delete companyNotes[currentNotesSymbol];
            }
            localStorage.setItem('companyNotes', JSON.stringify(companyNotes));
            renderList();
        }
        closeNotesModal();
    }

    function init() {
        setupEventListeners();
        setupPaginationControls();
        fetchData();
        initHoverPreview();
    }

    function setupPaginationControls() {
        // Create pagination UI dynamically and insert below company list
        const main = document.getElementById('main-dashboard');
        const pagHTML = `
            <div id="pagination-controls" style="display: flex; justify-content: center; gap: 15px; margin: 20px 0; align-items: center;">
                <button id="prev-page" class="view-watchlist-btn" style="background: #363c4e; border: none; cursor: pointer;">← Previous</button>
                <span id="page-info" style="color: #94a3b8; font-weight: 600;">Page 1</span>
                <button id="next-page" class="view-watchlist-btn" style="background: #363c4e; border: none; cursor: pointer;">Next →</button>
            </div>
        `;
        document.querySelector('.visuals').insertAdjacentHTML('beforeend', pagHTML);

        document.getElementById('prev-page').addEventListener('click', () => {
            if (currentPage > 0) {
                currentPage--;
                fetchData();
            }
        });

        document.getElementById('next-page').addEventListener('click', () => {
            currentPage++;
            fetchData();
        });
    }

    async function fetchData() {
        // Show loading state
        companyList.innerHTML = '<div style="text-align:center; padding: 40px; color: #94a3b8;">Loading data from server...</div>';

        const searchTerm = searchInput.value.trim();
        const activeLynchBtn = document.querySelector('.lynch-filter-btn.active');
        const lynchFilter = activeLynchBtn && activeLynchBtn.getAttribute('data-category') ? activeLynchBtn.getAttribute('data-category') : '';

        // Build URL
        const url = new URL('/api/stocks', window.location.origin);
        url.searchParams.append('limit', limit);
        url.searchParams.append('offset', currentPage * limit);
        url.searchParams.append('sort_by', sortState.key);
        url.searchParams.append('order', sortState.direction);

        if (searchTerm) {
            url.searchParams.append('search', searchTerm);
        }

        if (lynchFilter) {
            const lynchSymbols = Object.keys(lynchCategories).filter(sym => lynchCategories[sym] === lynchFilter);
            if (lynchSymbols.length > 0) {
                url.searchParams.append('symbols', lynchSymbols.join(','));
            } else {
                url.searchParams.append('symbols', 'NONE_MATCHING_123');
            }
        }

        try {
            const response = await fetch(url);
            if (!response.ok) throw new Error('Network response was not ok');
            const result = await response.json();

            currentData = result.data;
            totalCount.textContent = result.total;

            // Update Pagination UI
            document.getElementById('page-info').textContent = `Page ${currentPage + 1} of ${Math.ceil(result.total / limit) || 1}`;
            document.getElementById('prev-page').disabled = currentPage === 0;
            document.getElementById('prev-page').style.opacity = currentPage === 0 ? '0.5' : '1';
            document.getElementById('next-page').disabled = (currentPage + 1) * limit >= result.total;
            document.getElementById('next-page').style.opacity = (currentPage + 1) * limit >= result.total ? '0.5' : '1';

            // Filter remaining criteria locally for now until backend fully supports them
            // In a full production app, these would all be backend query params
            applyLocalFiltersAndRender();

        } catch (error) {
            console.error('Error fetching data:', error);
            companyList.innerHTML = '<div style="text-align:center; padding: 40px; color: #ef4444;">Error loading data. Ensure server.py is running.</div>';
        }

        updateStats();
    }

    function toggleBookmark(symbol) {
        const index = bookmarks.indexOf(symbol);
        if (index === -1) {
            bookmarks.push(symbol);
        } else {
            bookmarks.splice(index, 1);
        }
        localStorage.setItem('stockBookmarks', JSON.stringify(bookmarks));
        applyLocalFiltersAndRender();
        updateStats();
    }

    function toggleBuy(symbol) {
        const index = buyList.indexOf(symbol);
        if (index === -1) {
            buyList.push(symbol);
        } else {
            buyList.splice(index, 1);
        }
        localStorage.setItem('stockBuyList', JSON.stringify(buyList));
        applyLocalFiltersAndRender();
        updateStats();
    }

    function updateStats() {
        // Update Watchlist count
        const watchlistLink = document.querySelector('.view-watchlist-btn');
        if (watchlistLink) {
            watchlistLink.textContent = `Watchlist (${bookmarks.length}) ⭐`;
        }

        // Update Buy List count
        const buylistLink = document.querySelector('.view-buylist-btn');
        if (buylistLink) {
            buylistLink.textContent = `Buy List (${buyList.length}) 🛒`;
        }
    }

    function isFinancialSector(company) {
        if (!company) return false;
        const sector = (company.Sector || '').toLowerCase();
        const industry = (company.Industry || '').toLowerCase();
        const name = (company.Company || '').toLowerCase();
        // Removed leading spaces to catch 'HDFC Bank' etc. more reliably
        const keywords = ['bank', 'nbfc', 'insurance', 'finance', 'investment', 'financial services', 'housing', 'mortgage', 'lending', 'mfsl', 'hdfc', 'sbi', 'icici', 'axis', 'kotak', 'bajaj', 'muthoot', 'cholamandalam', 'shriram', 'sundaram', 'manappuram', 'pfc', 'rec', 'lic', 'gic'];

        return sector.includes('financial') ||
            keywords.some(kw => industry.includes(kw)) ||
            keywords.some(kw => name.includes(kw));
    }





    function getAnnualData(company, fieldPrefix) {
        // Find all keys like Annual_Sales_MAR_2024
        const keys = Object.keys(company).filter(k => k.startsWith(fieldPrefix + '_'));
        const sortedKeys = keys.sort(); // Sort by date key
        return sortedKeys.map(k => company[k]);
    }

    function getTijoriCategories(symbol, companyName) {
        if (typeof tijoriData === 'undefined' || !tijoriData) return '';

        // Normalize for matching if needed, but symbol is best
        const cleanSym = symbol ? symbol.toUpperCase().replace('.NS', '') : '';

        // Find all records for this company
        const records = tijoriData.filter(d => {
            const dSym = d.symbol ? d.symbol.toUpperCase().replace('.NS', '') : '';
            if (cleanSym && dSym === cleanSym) return true;
            // Fallback to name match if symbol missing (less reliable)
            if (!cleanSym && d.company === companyName) return true;
            return false;
        });

        if (records.length === 0) return '';

        // Extract unique categories
        const categories = [...new Set(records.map(r => r.category))];

        if (categories.length === 0) return '';

        // Format for display
        return `<div class="tijori-categories" style="font-size: 0.75rem; color: #818cf8; margin-top: 2px;">
                ${categories.map(c => {
            const label = c.replace(/-/g, ' ').replace(/\b\w/g, l => l.toUpperCase());
            return `<span class="tijori-badge" style="background: rgba(99, 102, 241, 0.1); padding: 1px 4px; border-radius: 3px; margin-right: 4px;">${label}</span>`;
        }).join('')
            }
        </div>`;
    }

    function generateSparklineSVG(prices) {
        if (!prices || prices.length < 2) return '';

        const width = 100;
        const height = 30;
        let min = prices[0];
        let max = prices[0];

        // Manual min/max for speed
        for (let i = 1; i < prices.length; i++) {
            if (prices[i] < min) min = prices[i];
            if (prices[i] > max) max = prices[i];
        }

        const range = max - min;

        // Define color based on trend (Last vs First)
        const isUp = prices[prices.length - 1] >= prices[0];
        const color = isUp ? '#22c55e' : '#ef4444';

        let pathD = '';
        const step = width / (prices.length - 1);

        // Optimization: Reduce points if too many (SVG path limit)
        // Draw every Nth point if length > 100
        const skip = prices.length > 150 ? Math.ceil(prices.length / 100) : 1;

        for (let i = 0; i < prices.length; i += skip) {
            const p = prices[i];
            const x = (i / (prices.length - 1)) * width;
            // Invert Y because SVG 0 is top. Padding 2px.
            const y = height - ((range === 0 ? 0.5 : (p - min) / range) * (height - 4)) - 2;
            pathD += (i === 0 ? 'M' : 'L') + `${x.toFixed(1)},${y.toFixed(1)}`;
        }

        // Always include last point
        const lastI = prices.length - 1;
        const lastP = prices[lastI];
        const lastX = width;
        const lastY = height - ((range === 0 ? 0.5 : (lastP - min) / range) * (height - 4)) - 2;
        pathD += `L${lastX.toFixed(1)},${lastY.toFixed(1)}`;

        return `<svg class="sparkline-svg" viewBox="0 0 ${width} ${height}" preserveAspectRatio="none">
                <path d="${pathD}" stroke="${color}" fill="none" class="sparkline-path" />
        </svg>`;
    }

    function applyLocalFiltersAndRender() {
        const sMin = parseFloat(salesMin.value);
        const sMax = parseFloat(salesMax.value);
        const pMin = parseFloat(profitMin.value);
        const pMax = parseFloat(profitMax.value);
        const cMin = parseFloat(capMin.value);
        const cMax = parseFloat(capMax.value);
        const dMin = parseFloat(debtMin.value);
        const dMax = parseFloat(debtMax.value);

        const locallyFiltered = currentData.filter(d => {
            // Range Filters
            if (!isNaN(sMin) && (d.Sales_YOY || 0) < sMin) return false;
            if (!isNaN(sMax) && (d.Sales_YOY || 0) > sMax) return false;

            if (!isNaN(pMin) && (d.Net_profit_YOY || 0) < pMin) return false;
            if (!isNaN(pMax) && (d.Net_profit_YOY || 0) > pMax) return false;

            if (!isNaN(cMin) && (d.Market_Cap || 0) < cMin) return false;
            if (!isNaN(cMax) && (d.Market_Cap || 0) > cMax) return false;

            if (!isNaN(dMin) && (d.Debt_to_Equity === null || d.Debt_to_Equity < dMin)) return false;
            if (!isNaN(dMax) && (d.Debt_to_Equity === null || d.Debt_to_Equity > dMax)) return false;

            // Quarterly Sales Growth Filter (YoY positive)
            if (salesGrowthFilter && salesGrowthFilter.checked) {
                if (!d.Quarterly_Sales_Increased) return false;
            }

            // Sales QoQ Filter
            if (salesQoqFilter && salesQoqFilter.checked) {
                if (!d.Sales_QoQ_Increased) return false;
            }

            // Profit YoY Filter
            if (profitYoyFilter && profitYoyFilter.checked) {
                if (!d.Profit_YoY_Increased) return false;
            }

            // Profit QoQ Filter
            if (profitQoqFilter && profitQoqFilter.checked) {
                if (!d.Profit_QoQ_Increased) return false;
            }

            // Net OP Growth Filter (YoY or QoQ) logic using the toggle button
            if (netOpToggleBtn && netOpToggleBtn.classList.contains('active')) {
                if (!d.Net_OP_Growth_Positive) return false;
            }

            // D/E Below 0.25 Filter logic
            if (deLowToggleBtn && deLowToggleBtn.classList.contains('active')) {
                if (!d.DE_Below_Threshold) return false;
            }

            // Days Since Result Filter
            const rMin = resultDaysMin ? parseInt(resultDaysMin.value) : NaN;
            const rMax = resultDaysMax ? parseInt(resultDaysMax.value) : NaN;
            if (!isNaN(rMin) && (d.Days_Ago === null || d.Days_Ago === undefined || d.Days_Ago < rMin)) return false;
            if (!isNaN(rMax) && (d.Days_Ago === null || d.Days_Ago === undefined || d.Days_Ago > rMax)) return false;

            return true;
        });

        renderList(locallyFiltered);
    }

    function renderList(dataToRender) {
        companyList.innerHTML = '';

        if (!dataToRender || dataToRender.length === 0) {
            companyList.innerHTML = '<div style="text-align:center; padding: 40px; color: #94a3b8;">No companies found matching criteria.</div>';
            return;
        }

        dataToRender.forEach(company => {
            const card = document.createElement('div');
            card.className = 'company-item';

            const sGrowthClass = (company.Sales_YOY || 0) > 0 ? 'positive' : 'negative';
            const pGrowthClass = (company.Net_profit_YOY || 0) > 0 ? 'positive' : 'negative';

            const debt = company.Debt_to_Equity != null ? company.Debt_to_Equity : 'N/A';
            const debtClass = (debt !== 'N/A' && debt > 1.5) ? 'debt-high' : (debt !== 'N/A' && debt < 0.5) ? 'debt-low' : '';

            const res = company.Reserves_Health || 'Unknown';
            const resClass = res === 'Growing' ? 'reserves-growing' : res === 'Declining' ? 'reserves-declining' : '';


            const isBookmarked = bookmarks.includes(company.Symbol);
            const isBuy = buyList.includes(company.Symbol);

            // Result Date Logic - format and determine age
            const formatResultDate = (dateStr) => {
                if (!dateStr) return '-';
                const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
                const parts = dateStr.split('-');
                if (parts.length !== 3) return dateStr;
                const day = parseInt(parts[2], 10);
                const month = months[parseInt(parts[1], 10) - 1];
                return `${day} ${month}`;
            };

            // Determine age styling
            const getResultDateClass = (daysAgo) => {
                if (daysAgo === null || daysAgo === undefined) return '';
                if (daysAgo <= 7) return 'recent';
                if (daysAgo <= 30) return 'moderate';
                return 'old';
            };

            const resultDateDisplay = formatResultDate(company.Result_Date);
            const resultDateClass = getResultDateClass(company.Days_Ago);

            card.innerHTML = `
                <div class="col-bookmark text-center">
                    <button class="bookmark-btn ${isBookmarked ? 'active' : ''}"
                        onclick="window.toggleBookmark('${company.Symbol}')"
                        title="Bookmark ${company.Company}">
                        ${isBookmarked ? '★' : '☆'}
                    </button>
                </div>
                <div class="col-buy text-center">
                    <button class="buy-btn ${isBuy ? 'active' : ''}"
                            onclick="window.toggleBuy('${company.Symbol}')"
                            title="Add to Buy List">
                        ${isBuy ? 'Buy' : 'Add'}
                    </button>
                </div>
                <div class="col-result-date text-center">
                    <span class="result-date ${resultDateClass}">${resultDateDisplay}</span>
                </div>
                <div class="col-company">
                    <h3><a href="${company.Url || 'https://www.screener.in/search/?q=' + company.Symbol}" 
                           target="_blank" 
                           class="company-link" 
                           data-symbol="${company.Symbol}">${company.Company}</a></h3>
                    ${getTijoriCategories(company.Symbol, company.Company)}
                </div>
                <div class="col-sector">
                    <span class="sector-text">${company.Sector || 'N/A'}</span>
                </div>
                <div class="col-trend-2y text-center">
                    ${generateSparklineSVG((window.SPARKLINE_DATA && window.SPARKLINE_DATA[company.Symbol]) || [])}
                </div>
                <div class="col-change text-center">
                    ${company.Day_Change_Pct != null ?
                    `<span class="day-change-badge ${company.Day_Change_Pct >= 0 ? 'positive' : 'negative'}">${company.Day_Change_Pct >= 0 ? '+' : ''}${company.Day_Change_Pct.toFixed(1)}%</span>`
                    : '<span class="text-muted">-</span>'}
                </div>
                <div class="col-market-cap text-center">
                    <span>${company.Market_Cap ? Math.round(company.Market_Cap).toLocaleString() : '-'}</span>
                </div>
                <div class="col-debt text-center">
                    <span class="debt-value">${company.Debt_to_Equity != null ? company.Debt_to_Equity : '-'}</span>
                </div>
                <div class="col-qoq-profit text-center">
                    ${company.Profit_QoQ_Growth != null ?
                    `<span style="color: ${company.Profit_QoQ_Growth >= 0 ? '#10b981' : '#ef4444'}; font-weight: 600;">${company.Profit_QoQ_Growth >= 0 ? '+' : ''}${company.Profit_QoQ_Growth}%</span>`
                    : '<span class="text-muted">-</span>'}
                </div>
                <div class="col-lynch text-center">
                    <select class="lynch-select ${lynchCategories[company.Symbol] || ''}" onchange="window.setLynchCategory('${company.Symbol}', this.value); this.className='lynch-select ' + this.value;">
                        ${LYNCH_OPTIONS.map(opt => `<option value="${opt.value}" ${lynchCategories[company.Symbol] === opt.value ? 'selected' : ''}>${opt.label}</option>`).join('')}
                    </select>
                </div>
                <div class="col-notes text-center">
                    <button class="notes-btn ${companyNotes[company.Symbol] ? 'has-notes' : ''}" 
                            onclick="window.openNotesModal('${company.Symbol}', '${company.Company.replace(/'/g, "\\'")}')">
                        ${companyNotes[company.Symbol] ? '📝' : '📋'}
                    </button>
                </div>
            `;
            companyList.appendChild(card);
        });
    }

    function applyFilters() {
        // Reset to first page when filtering changes
        currentPage = 0;

        // Debounce network requests on input
        clearTimeout(window.filterTimeout);
        window.filterTimeout = setTimeout(() => {
            fetchData();
        }, 300);
    }

    function setupEventListeners() {
        const inputs = [
            searchInput, salesMin, salesMax, profitMin, profitMax,
            capMin, capMax, debtMin, debtMax,
            salesGrowthFilter, salesQoqFilter, profitYoyFilter, profitQoqFilter,
            netOpGrowthFilter,
            resultDaysMin, resultDaysMax
        ];
        inputs.forEach(input => {
            if (input) {
                input.addEventListener('input', applyFilters);
                if (input.tagName === 'SELECT') {
                    input.addEventListener('change', applyFilters);
                }
            }
        });

        // Filter Toggle Button
        const filterToggleBtn = document.getElementById('filter-toggle-btn');
        const filtersGrid = document.getElementById('filters-grid');
        if (filterToggleBtn) {
            filterToggleBtn.addEventListener('click', () => {
                const isHidden = filtersGrid.style.display === 'none';
                filtersGrid.style.display = isHidden ? 'grid' : 'none';
                filterToggleBtn.classList.toggle('active');
            });
        }

        // Lynch Category Filter Buttons
        document.querySelectorAll('.lynch-filter-btn').forEach(btn => {
            btn.addEventListener('click', () => {
                document.querySelectorAll('.lynch-filter-btn').forEach(b => b.classList.remove('active'));
                btn.classList.add('active');
                applyFilters();
            });
        });
        // Set "All" as active by default
        const allBtn = document.querySelector('.lynch-filter-btn[data-category=""]');
        if (allBtn) allBtn.classList.add('active');

        // Market Cap Sort Buttons
        const sortCapHigh = document.getElementById('sort-cap-high');
        const sortCapLow = document.getElementById('sort-cap-low');
        if (sortCapHigh) {
            sortCapHigh.addEventListener('click', () => {
                sortState.key = 'Download_Order';
                sortState.direction = 'asc';
                updateSortButtonStates('high');
                fetchData();
            });
        }
        if (sortCapLow) {
            sortCapLow.addEventListener('click', () => {
                sortState.key = 'Download_Order';
                sortState.direction = 'desc';
                updateSortButtonStates('low');
                fetchData();
            });
        }

        // Sorting Headers
        document.querySelectorAll('.sortable').forEach(header => {
            header.addEventListener('click', () => {
                const key = header.getAttribute('data-sort');
                if (sortState.key === key) {
                    sortState.direction = sortState.direction === 'asc' ? 'desc' : 'asc';
                } else {
                    sortState.key = key;
                    sortState.direction = 'desc';
                }
                updateSortButtonStates(null);
                fetchData();
            });
        });

        // Net OP Toggle Button
        if (netOpToggleBtn) {
            netOpToggleBtn.addEventListener('click', () => {
                netOpToggleBtn.classList.toggle('active');
                applyFilters();
            });
        }

        // D/E Low Toggle Button
        if (deLowToggleBtn) {
            deLowToggleBtn.addEventListener('click', () => {
                deLowToggleBtn.classList.toggle('active');
                applyFilters();
            });
        }
    }

    function updateSortButtonStates(activeButton) {
        const sortCapHigh = document.getElementById('sort-cap-high');
        const sortCapLow = document.getElementById('sort-cap-low');
        if (sortCapHigh) sortCapHigh.classList.remove('active');
        if (sortCapLow) sortCapLow.classList.remove('active');
        if (activeButton === 'high' && sortCapHigh) sortCapHigh.classList.add('active');
        if (activeButton === 'low' && sortCapLow) sortCapLow.classList.add('active');
    }

    // =================================
    // COMPANY ANALYSIS TAB FUNCTIONS
    // =================================



    function parseDateKey(key) {
        if (!key) return 0;
        const months = { 'Jan': 0, 'Feb': 1, 'Mar': 2, 'Apr': 3, 'May': 4, 'Jun': 5, 'Jul': 6, 'Aug': 7, 'Sep': 8, 'Oct': 9, 'Nov': 10, 'Dec': 11 };
        const parts = key.split('_');
        if (parts.length !== 2) return 0;
        const monthNum = months[parts[0]] || 0;
        const yearNum = parseInt(parts[1], 10);
        return new Date(yearNum, monthNum).getTime();
    }



    // Hover Preview Implementation
    function initHoverPreview() {
        const tooltip = document.getElementById('hover-preview-tooltip');
        if (!tooltip) return;

        let activeSymbol = null;

        document.addEventListener('mouseover', (e) => {
            const link = e.target.closest('.company-link');
            if (!link) return;

            const symbol = link.getAttribute('data-symbol');
            if (!symbol || symbol === activeSymbol) return;

            activeSymbol = symbol;
            const company = currentData.find(c => c.Symbol === symbol);
            if (!company) return;

            // Show tooltip
            tooltip.style.display = 'block';

            // Populate content
            document.getElementById('hover-company-name').textContent = company.Company;
            populateHoverMetrics(company);
            renderHoverCharts(company);

            // Position tooltip
            updateTooltipPosition(e);
        });

        document.addEventListener('mousemove', (e) => {
            if (tooltip.style.display === 'block') {
                updateTooltipPosition(e);
            }
        });

        document.addEventListener('mouseout', (e) => {
            const link = e.target.closest('.company-link');
            if (link) {
                // Check if we are really leaving the link (not moving to a child)
                const related = e.relatedTarget;
                if (!related || !link.contains(related)) {
                    tooltip.style.display = 'none';
                    activeSymbol = null;
                    destroyHoverCharts();
                }
            }
        });

        function updateTooltipPosition(e) {
            const xOffset = 20;
            const yOffset = 20;
            let x = e.clientX + xOffset;
            let y = e.clientY + yOffset;

            // Constraints
            if (x + tooltip.offsetWidth > window.innerWidth) {
                x = e.clientX - tooltip.offsetWidth - xOffset;
            }
            if (y + tooltip.offsetHeight > window.innerHeight) {
                y = e.clientY - tooltip.offsetHeight - yOffset;
            }
            if (y < 0) y = 10;
            if (x < 0) x = 10;

            tooltip.style.left = `${x}px`;
            tooltip.style.top = `${y}px`;
        }
    }

    function populateHoverMetrics(company) {
        const grid = document.getElementById('hover-metrics-grid');
        if (!grid) return;

        const metrics = [
            { label: 'Market Cap', value: company.Market_Cap ? `₹${company.Market_Cap.toLocaleString()} Cr` : '-' },
            { label: 'Price', value: company.Current_Price ? `₹${company.Current_Price} ` : '-' },
            {
                label: 'High / Low', value: (company.High_52W && company.Low_52W) ? `₹${company.High_52W} / ${company.Low_52W}` : '-'
            },
            { label: 'P/E', value: company.Stock_P_E ?? '-' },
            { label: 'Book Value', value: company.Book_Value ? `₹${company.Book_Value}` : '-' },
            { label: 'Dividend Yield', value: company.Dividend_Yield ? `${company.Dividend_Yield}%` : '-' },
            { label: 'ROCE', value: company.ROCE ? `${company.ROCE}%` : '-' },
            { label: 'ROE', value: company.ROE ? `${company.ROE}%` : '-' },
            { label: 'Debt/Eq', value: company.Debt_to_Equity ?? '-' },
            { label: 'Face Value', value: company.Face_Value ? `₹${company.Face_Value}` : '-' },
            { label: 'P/B', value: company.Price_to_Book ?? '-' },
            { label: 'Pledged %', value: company.Pledged_Percentage ? `${company.Pledged_Percentage}%` : '-' },
            { label: 'ATH', value: company.All_Time_High ? `₹${company.All_Time_High.toLocaleString('en-IN')}` : '-' },
            { label: 'Target Upside', value: company.Target_Upside ? `${company.Target_Upside}%` : '-' },
            { label: 'ROA', value: company.Return_on_Assets ? `${company.Return_on_Assets}%` : '-' }
        ];

        grid.innerHTML = metrics.map(m => `
            <div class="hover-metric-item">
                <span class="hover-metric-label">${m.label}</span>
                <span class="hover-metric-value">${m.value}</span>
            </div>
        `).join('');
    }

    function renderHoverCharts(company) {
        destroyHoverCharts();

        // 1. Quarterly Mini Chart
        const quarterlySalesKeys = Object.keys(company).filter(k => k.startsWith('Sales_') && !k.startsWith('Annual_') && !k.toLowerCase().includes('yoy') && !k.toLowerCase().includes('qoq') && !k.toLowerCase().includes('growth'));
        const quarters = quarterlySalesKeys.map(k => k.replace('Sales_', '')).sort((a, b) => parseDateKey(a) - parseDateKey(b));

        if (quarters.length > 0) {
            const qCanvas = document.getElementById('hover-quarterly-chart');
            if (qCanvas) {
                const qCtx = qCanvas.getContext('2d');
                const isFin = isFinancialSector(company);
                const qProfitData = quarters.map(q => {
                    const op = parseFloat(company[`Operating_Profit_${q}`] ?? company[`EBIDT_${q}`]) || 0;
                    const int = parseFloat(company[`Interest_${q}`]) || 0;
                    const oi = isFin ? (parseFloat(company[`Other_Income_${q}`]) || 0) : 0;
                    // Financials: (OP - Int) + OI. Non-financials: OP - Int
                    const val = op - int + oi;
                    return (op || int || oi) ? val : null;
                });

                // Calculate OP Growth YoY and QoQ for hover
                let qGrowthParts = [];
                const qLen = qProfitData.length;
                if (qLen >= 5) {
                    const latest = qProfitData[qLen - 1];
                    const yoyPrev = qProfitData[qLen - 5];
                    if (latest !== null && yoyPrev !== null && yoyPrev !== 0) {
                        const g = ((latest - yoyPrev) / Math.abs(yoyPrev) * 100).toFixed(1);
                        qGrowthParts.push(`YoY: ${g >= 0 ? '+' : ''}${g}%`);
                    }
                }
                if (qLen >= 2) {
                    const latest = qProfitData[qLen - 1];
                    const qoqPrev = qProfitData[qLen - 2];
                    if (latest !== null && qoqPrev !== null && qoqPrev !== 0) {
                        const g = ((latest - qoqPrev) / Math.abs(qoqPrev) * 100).toFixed(1);
                        qGrowthParts.push(`QoQ: ${g >= 0 ? '+' : ''}${g}%`);
                    }
                }
                const qGrowthText = qGrowthParts.length > 0 ? 'OP Growth  ' + qGrowthParts.join('   |   ') : '';
                const profitLabel = isFin ? 'OP - Int + OI' : 'OP - Interest';

                hoverCharts.quarterly = new Chart(qCtx, {
                    type: 'line',
                    data: {
                        labels: quarters.map(q => q.replace('_', ' ')),
                        datasets: [
                            { label: 'Sales', data: quarters.map(q => parseFloat(company[`Sales_${q}`]) || null), borderColor: '#6366f1', borderWidth: 3, pointRadius: 3, tension: 0.3, fill: false, yAxisID: 'y' },
                            { label: profitLabel, data: qProfitData, borderColor: '#22c55e', borderWidth: 3, pointRadius: 3, tension: 0.3, fill: false, yAxisID: 'y1' }
                        ]
                    },
                    options: {
                        responsive: true,
                        maintainAspectRatio: false,
                        animation: false,
                        plugins: {
                            legend: { display: true, position: 'top', labels: { color: '#e2e8f0', boxWidth: 12, font: { size: 10 } } },
                            title: { display: true, text: 'Quarterly Sales & Profit (Cr.)', color: '#e2e8f0', font: { size: 12 } },
                            subtitle: { display: qGrowthText.length > 0, text: qGrowthText, color: '#94a3b8', font: { size: 11, weight: 'bold' } }
                        },
                        scales: {
                            x: { display: true, grid: { color: 'rgba(255, 255, 255, 0.05)' }, ticks: { color: '#94a3b8', font: { size: 9 } } },
                            y: { display: true, position: 'left', grid: { color: 'rgba(255, 255, 255, 0.05)' }, ticks: { color: '#6366f1', font: { size: 9 } } },
                            y1: { display: true, position: 'right', grid: { drawOnChartArea: false }, ticks: { color: '#22c55e', font: { size: 9 } } }
                        }
                    }
                });
            }
        }

        // 2. Annual Mini Chart
        const salesKeys = Object.keys(company).filter(k => k.startsWith('Annual_Sales_'));
        const years = salesKeys.map(k => k.replace('Annual_Sales_', '')).sort();

        if (years.length > 0) {
            const aCanvas = document.getElementById('hover-annual-chart');
            if (aCanvas) {
                const aCtx = aCanvas.getContext('2d');
                const isFin = isFinancialSector(company);
                const aProfitData = years.map(y => {
                    const op = parseFloat(company[`Annual_OperatingProfit_${y}`]) || 0;
                    const int = parseFloat(company[`Annual_Interest_${y}`]) || 0;
                    const oi = isFin ? (parseFloat(company[`Annual_OtherIncome_${y}`]) || 0) : 0;
                    return (op || int || oi) ? op - int + oi : null;
                });

                // Calculate Annual Growth
                let growthParts = [];
                const len = aProfitData.length;
                if (len >= 2) {
                    const latest = aProfitData[len - 1];
                    const oneYrAgo = aProfitData[len - 2];
                    if (oneYrAgo && oneYrAgo !== 0) {
                        const g1 = ((latest - oneYrAgo) / Math.abs(oneYrAgo) * 100).toFixed(1);
                        growthParts.push(`1Y: ${g1 >= 0 ? '+' : ''}${g1}%`);
                    }
                }
                if (len >= 3) {
                    const latest = aProfitData[len - 1];
                    const twoYrAgo = aProfitData[len - 3];
                    if (twoYrAgo && twoYrAgo !== 0) {
                        const g2 = ((latest - twoYrAgo) / Math.abs(twoYrAgo) * 100).toFixed(1);
                        growthParts.push(`2Y: ${g2 >= 0 ? '+' : ''}${g2}%`);
                    }
                }
                const growthText = growthParts.length > 0 ? 'OP Growth  ' + growthParts.join('   |   ') : '';

                hoverCharts.annual = new Chart(aCtx, {
                    type: 'line',
                    data: {
                        labels: years.map(y => y.replace('_', ' ')),
                        datasets: [
                            { label: 'Sales', data: years.map(y => parseFloat(company[`Annual_Sales_${y}`]) || null), borderColor: '#6366f1', borderWidth: 3, pointRadius: 3, tension: 0.3, fill: false, yAxisID: 'y' },
                            { label: isFin ? 'OP - Int + OI' : 'OP - Interest', data: aProfitData, borderColor: '#22c55e', borderWidth: 3, pointRadius: 3, tension: 0.3, fill: false, yAxisID: 'y1' }
                        ]
                    },
                    options: {
                        responsive: true,
                        maintainAspectRatio: false,
                        animation: false,
                        plugins: {
                            legend: { display: true, position: 'top', labels: { color: '#e2e8f0', boxWidth: 12, font: { size: 10 } } },
                            title: { display: true, text: 'Annual Sales & Profit (Cr.)', color: '#e2e8f0', font: { size: 12 } },
                            subtitle: { display: growthText.length > 0, text: growthText, color: '#94a3b8', font: { size: 11, weight: 'bold' } }
                        },
                        scales: {
                            x: { display: true, grid: { color: 'rgba(255, 255, 255, 0.05)' }, ticks: { color: '#94a3b8', font: { size: 9 } } },
                            y: { display: true, position: 'left', grid: { color: 'rgba(255, 255, 255, 0.05)' }, ticks: { color: '#6366f1', font: { size: 9 } } },
                            y1: { display: true, position: 'right', grid: { drawOnChartArea: false }, ticks: { color: '#22c55e', font: { size: 9 } } }
                        }
                    }
                });
            }
        }

        // 3. Reserves Mini Chart
        const resKeys = Object.keys(company).filter(k => k.startsWith('Annual_Reserves_')).sort();
        if (resKeys.length > 0) {
            const rYears = resKeys.map(k => k.replace('Annual_Reserves_', ''));
            const rCanvas = document.getElementById('hover-reserves-chart');
            if (rCanvas) {
                const rCtx = rCanvas.getContext('2d');
                hoverCharts.reserves = new Chart(rCtx, {
                    type: 'line',
                    data: {
                        labels: rYears.map(y => y.replace('_', ' ')),
                        datasets: [
                            { label: 'Reserves', data: rYears.map(y => parseFloat(company[`Annual_Reserves_${y}`]) || null), borderColor: '#3b82f6', borderWidth: 3, pointRadius: 3, tension: 0.3, fill: false, yAxisID: 'y' },
                            { label: 'Borrowings', data: rYears.map(y => parseFloat(company[`Annual_Borrowings_${y}`]) || null), borderColor: '#ef4444', borderWidth: 3, pointRadius: 3, tension: 0.3, fill: false, yAxisID: 'y' }
                        ]
                    },
                    options: {
                        responsive: true,
                        maintainAspectRatio: false,
                        animation: false,
                        plugins: {
                            legend: { display: true, position: 'top', labels: { color: '#e2e8f0', boxWidth: 12, font: { size: 10 } } },
                            title: { display: true, text: 'Reserves & Borrowings (Cr.)', color: '#e2e8f0', font: { size: 12 } }
                        },
                        scales: {
                            x: { display: true, grid: { color: 'rgba(255, 255, 255, 0.05)' }, ticks: { color: '#94a3b8', font: { size: 9 } } },
                            y: { display: true, position: 'left', beginAtZero: true, grace: '10%', grid: { color: 'rgba(255, 255, 255, 0.05)' }, ticks: { color: '#94a3b8', font: { size: 9 } } }
                        }
                    }
                });
            }
        }
    }

    function destroyHoverCharts() {
        if (hoverCharts.quarterly) hoverCharts.quarterly.destroy();
        if (hoverCharts.annual) hoverCharts.annual.destroy();
        if (hoverCharts.reserves) hoverCharts.reserves.destroy();
        hoverCharts.quarterly = null;
        hoverCharts.annual = null;
        hoverCharts.reserves = null;
    }

    function setDetailValueWithColor(id, value, suffix = '') {
        const el = document.getElementById(id);
        if (el) {
            if (value !== null && value !== undefined) {
                el.textContent = `${value >= 0 ? '+' : ''}${value}${suffix}`;
                el.className = 'detail-value ' + (value >= 0 ? 'positive' : 'negative');
            } else {
                el.textContent = '-';
                el.className = 'detail-value';
            }
        }
    }

    function formatDate(dateStr) {
        if (!dateStr) return '-';
        const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
        const parts = dateStr.split('-');
        if (parts.length !== 3) return dateStr;
        const day = parseInt(parts[2], 10);
        const month = months[parseInt(parts[1], 10) - 1];
        const year = parts[0];
        return `${day} ${month} ${year}`;
    }

    function renderQuarterlyData(company) {
        const container = document.getElementById('quarterly-data-grid');
        if (!container) return;

        // Get quarter names
        const quarters = [company._Q1, company._Q2, company._Q3, company._Q4].filter(q => q);

        if (quarters.length === 0) {
            container.innerHTML = '<p style="color: var(--text-muted);">No quarterly data available</p>';
            return;
        }

        // Build table
        let html = '<table class="quarterly-table"><thead><tr><th>Metric</th>';
        quarters.forEach(q => {
            html += `<th>${q.replace('_', ' ')}</th>`;
        });
        html += '</tr></thead><tbody>';

        // Sales row
        html += '<tr><td>Sales</td>';
        quarters.forEach(q => {
            const key = `Sales_${q}`;
            const val = company[key];
            html += `<td>${val !== null && val !== undefined ? val : '-'}</td>`;
        });
        html += '</tr>';

        // Net Profit row
        html += '<tr><td>Net Profit</td>';
        quarters.forEach(q => {
            const key = `Net_profit_${q}`;
            const val = company[key];
            html += `<td>${val !== null && val !== undefined ? val : '-'}</td>`;
        });
        html += '</tr>';

        // Operating Profit row (was EBIDT)
        html += '<tr><td>Operating Profit</td>';
        quarters.forEach(q => {
            const key = `Operating_Profit_${q}`;
            const fallbackKey = `EBIDT_${q}`;
            const val = company[key] !== undefined ? company[key] : company[fallbackKey];
            html += `<td>${val !== null && val !== undefined ? formatNumber(val) : '-'}</td>`;
        });
        html += '</tr>';

        // EPS row
        html += '<tr><td>EPS</td>';
        quarters.forEach(q => {
            const key = `EPS_${q}`;
            const val = company[key];
            html += `<td>${val !== null && val !== undefined ? val : '-'}</td>`;
        });
        html += '</tr>';

        html += '</tbody></table>';
        container.innerHTML = html;
    }

    function renderAdditionalQuarterlyData(company) {
        const container = document.getElementById('quarterly-additional-grid');
        if (!container) return;

        // Get all available quarters from PBT data keys
        const pbtKeys = Object.keys(company).filter(k => k.startsWith('PBT_'));
        const quarters = pbtKeys.map(k => k.replace('PBT_', '')).sort(); // All quarters

        if (quarters.length === 0) {
            container.innerHTML = '<p style="color: var(--text-muted);">No additional quarterly data available</p>';
            return;
        }

        // Build table
        let html = '<table class="quarterly-table"><thead><tr><th>Metric</th>';
        quarters.forEach(q => {
            html += `<th>${q.replace('_', ' ')}</th>`;
        });
        html += '</tr></thead><tbody>';

        // PBT row
        html += '<tr><td>PBT (Profit Before Tax)</td>';
        quarters.forEach(q => {
            const key = `PBT_${q}`;
            const val = company[key];
            html += `<td>${val !== null && val !== undefined ? val : '-'}</td>`;
        });
        html += '</tr>';

        // Depreciation row
        html += '<tr><td>Depreciation</td>';
        quarters.forEach(q => {
            const key = `Depreciation_${q}`;
            const val = company[key];
            html += `<td>${val !== null && val !== undefined ? val : '-'}</td>`;
        });
        html += '</tr>';

        // Other Income row
        html += '<tr><td>Other Income</td>';
        quarters.forEach(q => {
            const key = `Other_Income_${q}`;
            const val = company[key];
            html += `<td>${val !== null && val !== undefined ? val : '-'}</td>`;
        });
        html += '</tr>';

        html += '</tbody></table>';
        container.innerHTML = html;
    }

    function renderQuarterlyExpensesData(company) {
        const container = document.getElementById('quarterly-expenses-grid');
        if (!container) return;

        // Get all available quarters from Expenses data keys
        const expensesKeys = Object.keys(company).filter(k => k.startsWith('Expenses_'));
        const quarters = expensesKeys.map(k => k.replace('Expenses_', '')).sort(); // All quarters

        if (quarters.length === 0) {
            container.innerHTML = '<p style="color: var(--text-muted);">No expenses data available</p>';
            return;
        }

        // Build table
        let html = '<table class="quarterly-table"><thead><tr><th>Metric</th>';
        quarters.forEach(q => {
            html += `<th>${q.replace('_', ' ')}</th>`;
        });
        html += '</tr></thead><tbody>';

        // Expenses row
        html += '<tr><td>Expenses</td>';
        quarters.forEach(q => {
            const key = `Expenses_${q}`;
            const val = company[key];
            html += `<td>${val !== null && val !== undefined ? val : '-'}</td>`;
        });
        html += '</tr>';

        // Interest row
        html += '<tr><td>Interest</td>';
        quarters.forEach(q => {
            const key = `Interest_${q}`;
            const val = company[key];
            html += `<td>${val !== null && val !== undefined ? val : '-'}</td>`;
        });
        html += '</tr>';

        // Tax row
        html += '<tr><td>Tax</td>';
        quarters.forEach(q => {
            const key = `Tax_${q}`;
            const val = company[key];
            html += `<td>${val !== null && val !== undefined ? val : '-'}</td>`;
        });
        html += '</tr>';

        // Operating Profit row
        html += '<tr><td>Operating Profit</td>';
        quarters.forEach(q => {
            const key = `Operating_Profit_${q}`;
            const fallbackKey = `EBIDT_${q}`;
            const val = (company[key] !== undefined && company[key] !== null) ? company[key] : company[fallbackKey];
            html += `<td>${val !== null && val !== undefined ? formatNumber(val) : '-'}</td>`;
        });
        html += '</tr>';

        html += '</tbody></table>';
        container.innerHTML = html;
    }

    function renderScreenerCashFlowTable(company) {
        const table = document.getElementById('cash-flow-table');
        if (!table) return;

        const cfKeys = Object.keys(company).filter(k => k.startsWith('Annual_CF_Operating_'));
        const years = cfKeys.map(k => k.replace('Annual_CF_Operating_', '')).sort();

        if (years.length === 0) {
            table.innerHTML = '<tbody><tr><td>No cash flow data available</td></tr></tbody>';
            return;
        }

        let html = '<thead><tr><th></th>';
        years.forEach(y => html += `<th>${y.replace('_', ' ')}</th>`);
        html += '</tr></thead><tbody>';

        const rows = [
            { label: 'Cash from Operating Activity', prefix: 'Annual_CF_Operating' },
            { label: 'Cash from Investing Activity', prefix: 'Annual_CF_Investing' },
            { label: 'Cash from Financing Activity', prefix: 'Annual_CF_Financing' },
            { label: 'Net Cash Flow', prefix: 'Annual_CF_Net', highlight: true }
        ];

        rows.forEach(row => {
            html += `<tr class="${row.highlight ? 'highlight-row' : ''}"><td>${row.label}</td>`;
            years.forEach(y => {
                const val = company[`${row.prefix}_${y}`];
                html += `<td>${val !== null && val !== undefined ? formatNumber(val) : '-'}</td>`;
            });
            html += '</tr>';
        });

        html += '</tbody>';
        table.innerHTML = html;
    }

    function renderScreenerRatiosTable(company) {
        const table = document.getElementById('ratios-table');
        if (!table) return;

        // Detect available ratios and years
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

        const years = Array.from(yearsSet).sort();
        if (years.length === 0) {
            table.innerHTML = '<tbody><tr><td>No ratio data available</td></tr></tbody>';
            return;
        }

        let html = '<thead><tr><th></th>';
        years.forEach(y => html += `<th>${y.replace('_', ' ')}</th>`);
        html += '</tr></thead><tbody>';

        Array.from(ratioPrefixes).sort().forEach(prefix => {
            const label = prefix.replace('Ratio_', '').replace(/_/g, ' ').replace('Pct', '%');
            html += `<tr><td>${label}</td>`;
            years.forEach(y => {
                const val = company[`${prefix}_${y}`];
                html += `<td>${val !== null && val !== undefined ? formatNumber(val) : '-'}</td>`;
            });
            html += '</tr>';
        });

        html += '</tbody>';
        table.innerHTML = html;
    }

    function renderScreenerShareholdingTable(company) {
        const table = document.getElementById('shareholding-table');
        if (!table) return;

        // Detect available categories and quarters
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

        const quarters = Array.from(quartersSet).sort();
        if (quarters.length === 0) {
            table.innerHTML = '<tbody><tr><td>No shareholding data available</td></tr></tbody>';
            return;
        }

        let html = '<thead><tr><th></th>';
        quarters.forEach(q => html += `<th>${q.replace('_', ' ')}</th>`);
        html += '</tr></thead><tbody>';

        // Order categories logically if possible
        const categories = Array.from(shPrefixes).sort();

        categories.forEach(prefix => {
            const label = prefix.replace('SH_', '').replace(/_/g, ' ').replace('Pct', '%');
            html += `<tr><td>${label}</td>`;
            quarters.forEach(q => {
                const val = company[`${prefix}_${q}`];
                html += `<td>${val !== null && val !== undefined ? val + '%' : '-'}</td>`;
            });
            html += '</tr>';
        });

        html += '</tbody>';
        table.innerHTML = html;
    }

    init();
});
