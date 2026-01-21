/**
 * Asset comparison functionality for the Italy BESS Market Tracker
 */
(function(global) {
    'use strict';

    const { AppState, Economics } = global;

    const Comparison = {
        /**
         * Toggle asset for comparison
         * @param {string} assetName - Name of the asset to toggle
         */
        toggleAssetForComparison: function(assetName) {
            if (AppState.selectedForComparison.has(assetName)) {
                AppState.selectedForComparison.delete(assetName);
            } else {
                AppState.selectedForComparison.add(assetName);
            }
            Comparison.updateCompareButtonState();
        },

        /**
         * Update compare button visibility and count
         */
        updateCompareButtonState: function() {
            const btn = document.getElementById('compare-btn');
            const countSpan = document.getElementById('compare-count');
            const count = AppState.selectedForComparison.size;

            countSpan.textContent = count;

            if (count >= 2) {
                btn.style.display = 'inline-block';
            } else {
                btn.style.display = 'none';
            }
        },

        /**
         * Clear comparison selection
         */
        clearComparisonSelection: function() {
            AppState.selectedForComparison.clear();
            Comparison.updateCompareButtonState();
        },

        /**
         * Open comparison window
         */
        openComparisonWindow: function() {
            const assets = AppState.bessData.filter(function(a) {
                return AppState.selectedForComparison.has(a.name);
            });
            if (assets.length < 2) return;

            // Prepare assets with revenue and metrics
            const assetsWithData = assets.map(function(asset) {
                const revenue = Economics.calculateRevenueEstimate(asset);
                const metrics = Economics.calculateInvestmentMetrics(asset);
                return Object.assign({}, asset, { revenue: revenue, metrics: metrics });
            });

            const html = Comparison.generateComparisonWindowHtml(assetsWithData);
            const newWindow = window.open('', '_blank', 'width=1200,height=800');
            newWindow.document.write(html);
            newWindow.document.close();
        },

        /**
         * Generate comparison window HTML
         * @param {Array} assets - Assets with revenue and metrics data
         * @returns {string} HTML content
         */
        generateComparisonWindowHtml: function(assets) {
            const metrics = [
                { key: 'capacity', label: 'Capacity (MW)', format: function(v) { return v + ' MW'; } },
                { key: 'duration', label: 'Duration', format: function(v) { return v ? v + 'h' : '-'; } },
                { key: 'energyMWh', label: 'Energy (MWh)', format: function(v) { return v ? v + ' MWh' : '-'; } },
                { key: 'status', label: 'Status', format: function(v) { return v || '-'; } },
                { key: 'developer', label: 'Developer', format: function(v) { return v || '-'; } },
                { key: 'region', label: 'Region', format: function(v) { return v || '-'; } },
                { key: 'ternaZone', label: 'TERNA Zone', format: function(v) { return v || '-'; } },
                { key: 'hasCm', label: 'CM Contract', format: function(v) { return v ? 'Yes' : 'No'; } },
                { key: 'hasMacse', label: 'MACSE Contract', format: function(v) { return v ? 'Yes' : 'No'; } },
                { key: 'hasToll', label: 'Toll Agreement', format: function(v) { return v ? 'Yes' : 'No'; } },
                { key: 'tollCounterparty', label: 'Toll Counterparty', format: function(v) { return v || '-'; } },
                { key: 'commissioningDate', label: 'Target COD', format: function(v) { return v || '-'; } },
                { key: 'revenue.cm', label: 'CM Revenue', format: function(v) { return '€' + (v/1000000).toFixed(2) + 'M/yr'; } },
                { key: 'revenue.macse', label: 'MACSE Revenue', format: function(v) { return '€' + (v/1000000).toFixed(2) + 'M/yr'; } },
                { key: 'revenue.toll', label: 'Toll Revenue', format: function(v) { return '€' + (v/1000000).toFixed(2) + 'M/yr'; } },
                { key: 'revenue.msd', label: 'MSD Revenue (est.)', format: function(v) { return '€' + (v/1000000).toFixed(2) + 'M/yr'; } },
                { key: 'revenue.arbitrage', label: 'Arbitrage (est.)', format: function(v) { return '€' + (v/1000000).toFixed(2) + 'M/yr'; } },
                { key: 'revenue.contracted', label: 'Total Contracted', format: function(v) { return '€' + (v/1000000).toFixed(2) + 'M/yr'; }, highlight: true },
                { key: 'revenue.merchant', label: 'Total Merchant', format: function(v) { return '€' + (v/1000000).toFixed(2) + 'M/yr'; } },
                { key: 'revenue.total', label: 'Total Revenue', format: function(v) { return '€' + (v/1000000).toFixed(2) + 'M/yr'; }, highlight: true },
                { key: 'revenue.contractedPct', label: 'Contracted %', format: function(v) { return v.toFixed(0) + '%'; } },
                { key: 'revenue.zoneMultiplier', label: 'Zone Multiplier', format: function(v) { return v.toFixed(2) + 'x'; } },
                { key: 'metrics.capex', label: 'Est. CAPEX', format: function(v) { return '€' + (v/1000000).toFixed(1) + 'M'; }, highlight: true },
                { key: 'metrics.capexPerMW', label: 'CAPEX/MW', format: function(v) { return '€' + (v/1000).toFixed(0) + 'k'; } },
                { key: 'metrics.opex', label: 'Annual OPEX', format: function(v) { return '€' + (v/1000).toFixed(0) + 'k'; } },
                { key: 'metrics.netCashFlow', label: 'Net Cash Flow (Yr 1)', format: function(v) { return '€' + (v/1000000).toFixed(2) + 'M'; } },
                { key: 'metrics.paybackYears', label: 'Payback (years)', format: function(v) { return v ? v.toFixed(1) : '-'; }, highlight: true }
            ];

            function getValue(asset, key) {
                var parts = key.split('.');
                var val = asset;
                for (var i = 0; i < parts.length; i++) {
                    val = val ? val[parts[i]] : undefined;
                }
                return val;
            }

            var assetHeaders = assets.map(function(a) {
                return '<th class="asset-header">' + a.name + '</th>';
            }).join('');

            var rows = metrics.map(function(m) {
                var cells = assets.map(function(a) {
                    return '<td>' + m.format(getValue(a, m.key)) + '</td>';
                }).join('');
                return '<tr class="' + (m.highlight ? 'highlight' : '') + '"><td><strong>' + m.label + '</strong></td>' + cells + '</tr>';
            }).join('');

            return '<!DOCTYPE html>' +
'<html><head>' +
'    <meta charset="UTF-8">' +
'    <title>BESS Asset Comparison</title>' +
'    <style>' +
'        * { margin: 0; padding: 0; box-sizing: border-box; }' +
'        body { font-family: -apple-system, BlinkMacSystemFont, \'Segoe UI\', sans-serif; padding: 20px; background: #f8f9fa; }' +
'        h1 { color: #212529; margin-bottom: 20px; }' +
'        .export-btn { padding: 8px 16px; background: #1565c0; color: white; border: none; border-radius: 6px; cursor: pointer; margin-bottom: 15px; }' +
'        .export-btn:hover { background: #0d47a1; }' +
'        table { width: 100%; border-collapse: collapse; background: white; border-radius: 8px; overflow: hidden; box-shadow: 0 2px 4px rgba(0,0,0,0.1); }' +
'        th, td { padding: 12px; text-align: left; border-bottom: 1px solid #dee2e6; }' +
'        th { background: #7b1fa2; color: white; font-weight: 600; }' +
'        th.metric-col { background: linear-gradient(135deg, #009246, #ce2b37); }' +
'        th.asset-header { text-align: center; }' +
'        tr:hover { background: #f8f9fa; }' +
'        tr.highlight { background: #e8f5e9; }' +
'        tr.highlight td { font-weight: 600; }' +
'        td:not(:first-child) { text-align: center; }' +
'    </style>' +
'</head><body>' +
'    <h1>BESS Asset Comparison</h1>' +
'    <button class="export-btn" onclick="exportComparison()">Export Comparison CSV</button>' +
'    <table>' +
'        <thead><tr>' +
'            <th class="metric-col">Metric</th>' +
             assetHeaders +
'        </tr></thead>' +
'        <tbody>' +
             rows +
'        </tbody>' +
'    </table>' +
'    <script>' +
'        var compData = ' + JSON.stringify(assets) + ';' +
'        function exportComparison() {' +
'            var names = compData.map(function(a) { return a.name; });' +
'            var headers = [\'Metric\'].concat(names);' +
'            var rows = [' +
'                [\'Capacity (MW)\'].concat(compData.map(function(a) { return a.capacity; })),' +
'                [\'Duration (h)\'].concat(compData.map(function(a) { return a.duration || \'\'; })),' +
'                [\'Energy (MWh)\'].concat(compData.map(function(a) { return a.energyMWh || \'\'; })),' +
'                [\'Status\'].concat(compData.map(function(a) { return a.status; })),' +
'                [\'Developer\'].concat(compData.map(function(a) { return a.developer || \'\'; })),' +
'                [\'Region\'].concat(compData.map(function(a) { return a.region || \'\'; })),' +
'                [\'TERNA Zone\'].concat(compData.map(function(a) { return a.ternaZone || \'\'; })),' +
'                [\'Has CM\'].concat(compData.map(function(a) { return a.hasCm ? \'Yes\' : \'No\'; })),' +
'                [\'Has MACSE\'].concat(compData.map(function(a) { return a.hasMacse ? \'Yes\' : \'No\'; })),' +
'                [\'Has Toll\'].concat(compData.map(function(a) { return a.hasToll ? \'Yes\' : \'No\'; })),' +
'                [\'Toll Counterparty\'].concat(compData.map(function(a) { return a.tollCounterparty || \'\'; })),' +
'                [\'Target COD\'].concat(compData.map(function(a) { return a.commissioningDate || \'\'; })),' +
'                [\'Contracted Revenue (EUR)\'].concat(compData.map(function(a) { return Math.round(a.revenue.contracted); })),' +
'                [\'Merchant Revenue (EUR)\'].concat(compData.map(function(a) { return Math.round(a.revenue.merchant); })),' +
'                [\'Total Revenue (EUR)\'].concat(compData.map(function(a) { return Math.round(a.revenue.total); })),' +
'                [\'Contracted %\'].concat(compData.map(function(a) { return a.revenue.contractedPct.toFixed(0); })),' +
'                [\'Est. CAPEX (EUR)\'].concat(compData.map(function(a) { return Math.round(a.metrics.capex); })),' +
'                [\'Payback (years)\'].concat(compData.map(function(a) { return a.metrics.paybackYears ? a.metrics.paybackYears.toFixed(1) : \'\'; }))' +
'            ];' +
'            var csv = [headers.join(\',\')].concat(rows.map(function(r) { return r.map(function(v) { return \'"\' + String(v).replace(/"/g, \'""\') + \'"\'; }).join(\',\'); })).join(\'\\n\');' +
'            var blob = new Blob([csv], { type: \'text/csv\' });' +
'            var url = URL.createObjectURL(blob);' +
'            var link = document.createElement(\'a\');' +
'            link.href = url;' +
'            link.download = \'bess-comparison-\' + new Date().toISOString().split(\'T\')[0] + \'.csv\';' +
'            link.click();' +
'        }' +
'    <\/script>' +
'</body></html>';
        }
    };

    // Export to global namespace
    global.Comparison = Comparison;

    // Expose to window for inline onclick handlers
    window.toggleAssetForComparison = Comparison.toggleAssetForComparison;
    window.openComparisonWindow = Comparison.openComparisonWindow;
    window.clearComparisonSelection = Comparison.clearComparisonSelection;

})(window);
