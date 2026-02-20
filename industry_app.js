document.addEventListener('DOMContentLoaded', () => {
    const industryList = document.getElementById('industry-list');
    const searchInput = document.getElementById('search-input');
    const mcapMinInput = document.getElementById('mcap-min');
    const totalIndustriesElem = document.getElementById('total-industries');
    const drawer = document.getElementById('detail-drawer');
    const drawerTitle = document.getElementById('drawer-title');
    const drawerStats = document.getElementById('industry-stats');
    const drawerTags = document.getElementById('company-tags-container');

    let currentData = typeof industryData !== 'undefined' ? industryData : [];

    // Filter companies to only those present in the main dashboard (stockData)
    const dashboardSymbols = typeof stockData !== 'undefined'
        ? new Set(stockData.map(s => s.Symbol))
        : null;
    if (dashboardSymbols) {
        currentData = currentData.map(ind => {
            const filtered = (ind.companies || []).filter(sym => dashboardSymbols.has(sym));
            return { ...ind, companies: filtered, count: filtered.length };
        });
    }

    let sortColumn = 'market_cap';
    let sortDirection = -1; // Default to descending

    function renderIndustries() {
        const searchTerm = searchInput.value.toLowerCase();
        const minMcap = parseFloat(mcapMinInput.value) || 0;

        let filtered = currentData.filter(ind => {
            const matchesSearch = ind.name.toLowerCase().includes(searchTerm);
            const matchesMcap = (ind.market_cap || 0) >= minMcap;
            return matchesSearch && matchesMcap;
        });

        // Sorting
        filtered.sort((a, b) => {
            let valA = a[sortColumn];
            let valB = b[sortColumn];

            // Handle nulls
            if (valA === null || valA === undefined) return 1;
            if (valB === null || valB === undefined) return -1;

            if (valA < valB) return -1 * sortDirection;
            if (valA > valB) return 1 * sortDirection;
            return 0;
        });

        totalIndustriesElem.textContent = filtered.length;

        // Find max growth for relative bars
        const maxGrowth = Math.max(...filtered.map(ind => Math.abs(ind.avg_sales_growth || 0)), 10);

        industryList.innerHTML = filtered.map(ind => {
            const growthWidth = (Math.abs(ind.avg_sales_growth || 0) / maxGrowth) * 100;
            const growthColor = ind.avg_sales_growth >= 0 ? 'var(--accent-green)' : 'var(--accent-red)';
            const returnClass = ind.median_return_1y >= 0 ? 'positive' : 'negative';

            return `
                <div class="list-item industry-card" data-name="${ind.name.replace(/"/g, '&quot;')}" onclick="openIndustryDetail('${ind.name.replace(/'/g, "\\'")}')">
                    <span class="col-industry">
                        <span class="font-weight-600" style="font-size: 1rem; color: var(--text-primary);">${ind.name}</span>
                        <span class="sub-text">${ind.url.split('/').filter(p => p).pop()}</span>
                    </span>
                    <span class="col-count text-center font-weight-600">${ind.count || '-'}</span>
                    <span class="col-mcap text-right font-weight-600">${formatNumber(ind.market_cap)}</span>
                    <span class="col-pe text-center">${ind.median_pe || '-'}</span>
                    <span class="col-opm text-center ${(ind.avg_opm || 0) >= 15 ? 'positive' : ''}">${ind.avg_opm != null ? ind.avg_opm + '%' : '-'}</span>
                    <span class="col-roce text-center ${(ind.avg_roce || 0) >= 15 ? 'positive' : ''}">${ind.avg_roce != null ? ind.avg_roce + '%' : '-'}</span>
                    <span class="col-growth text-right">
                        <div style="display: flex; align-items: center; justify-content: flex-end;">
                            <span class="${ind.avg_sales_growth >= 0 ? 'positive' : 'negative'}" style="font-weight: 600;">${ind.avg_sales_growth || 0}%</span>
                            <div class="metric-bar-container">
                                <div class="metric-bar" style="width: ${growthWidth}%; background: ${growthColor}; opacity: 0.8;"></div>
                            </div>
                        </div>
                    </span>
                    <span class="col-return text-right ${returnClass}" style="font-weight: 700;">
                        ${ind.median_return_1y > 0 ? '+' : ''}${ind.median_return_1y || 0}%
                    </span>
                </div>
            `;
        }).join('');

        updateSortUI();
    }

    function updateSortUI() {
        document.querySelectorAll('.sortable').forEach(header => {
            header.classList.remove('sort-active');
            const icon = header.querySelector('.sort-icon');
            if (header.dataset.sort === sortColumn) {
                header.classList.add('sort-active');
                icon.textContent = sortDirection === 1 ? '↑' : '↓';
            } else {
                icon.textContent = '⇅';
            }
        });
    }

    window.openIndustryDetail = (name) => {
        const ind = currentData.find(i => i.name === name);
        if (!ind) return;

        drawerTitle.textContent = ind.name;
        drawerStats.innerHTML = `
            <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 0.75rem; margin-bottom: 2rem;">
                <div class="stat-card">
                    <span class="stat-label">Median P/E</span>
                    <span class="stat-value" style="color: var(--text-primary);">${ind.median_pe || '-'}</span>
                </div>
                <div class="stat-card">
                    <span class="stat-label">Co. Count</span>
                    <span class="stat-value" style="color: var(--text-primary);">${ind.count || '-'}</span>
                </div>
                <div class="stat-card">
                    <span class="stat-label">Avg Sales Growth</span>
                    <span class="stat-value ${ind.avg_sales_growth >= 0 ? 'positive' : 'negative'}">${ind.avg_sales_growth || 0}%</span>
                </div>
                <div class="stat-card">
                    <span class="stat-label">1Y Return</span>
                    <span class="stat-value ${ind.median_return_1y >= 0 ? 'positive' : 'negative'}">${ind.median_return_1y || 0}%</span>
                </div>
                <div class="stat-card">
                    <span class="stat-label">Avg OPM %</span>
                    <span class="stat-value ${(ind.avg_opm || 0) >= 15 ? 'positive' : ''}">${ind.avg_opm != null ? ind.avg_opm + '%' : '-'}</span>
                </div>
                <div class="stat-card">
                    <span class="stat-label">Avg ROCE %</span>
                    <span class="stat-value ${(ind.avg_roce || 0) >= 15 ? 'positive' : ''}">${ind.avg_roce != null ? ind.avg_roce + '%' : '-'}</span>
                </div>
                <div class="stat-card" style="grid-column: 1 / -1;">
                    <span class="stat-label">Median M.Cap (Cr)</span>
                    <span class="stat-value" style="color: var(--text-primary);">${ind.median_market_cap != null ? formatNumber(ind.median_market_cap) : '-'}</span>
                </div>
            </div>
            <div style="margin-bottom: 1rem;">
                <a href="${ind.url}" target="_blank" style="color: #3b82f6; font-size: 13px; text-decoration: none; border: 1px solid #3b82f6; padding: 4px 12px; border-radius: 4px; display: inline-block; transition: background 0.2s;" onmouseover="this.style.background='rgba(59,130,246,0.12)'" onmouseout="this.style.background='none'">View on Screener.in ↗</a>
            </div>
        `;

        drawerTags.innerHTML = (ind.companies || []).map(sym => `
            <span class="company-tag" onclick="window.open('company_analysis.html?s=${sym}', '_blank')">${sym}</span>
        `).join('') || '<p class="sub-text">No company data available.</p>';

        drawer.classList.add('open');
    };

    function formatNumber(num) {
        if (num === null || num === undefined) return '-';
        return new Intl.NumberFormat('en-IN').format(num);
    }

    // Event Listeners
    searchInput.addEventListener('input', renderIndustries);
    mcapMinInput.addEventListener('input', renderIndustries);

    document.querySelectorAll('.sortable').forEach(header => {
        header.addEventListener('click', () => {
            const col = header.dataset.sort;
            if (sortColumn === col) {
                sortDirection *= -1;
            } else {
                sortColumn = col;
                sortDirection = -1;
            }
            renderIndustries();
        });
    });

    // Initial render
    renderIndustries();
});
