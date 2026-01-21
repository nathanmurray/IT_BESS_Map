/**
 * CSV export functionality for the Italy BESS Market Tracker
 */
(function(global) {
    'use strict';

    const { Filters, Economics } = global;

    const Export = {
        /**
         * Export filtered BESS data to CSV
         */
        exportBessCSV: function() {
            const filtered = Filters.getFilteredBess();
            if (filtered.length === 0) {
                alert('No BESS assets to export with current filters.');
                return;
            }

            const headers = [
                'Name', 'Capacity (MW)', 'Duration (h)', 'Energy (MWh)', 'Status', 'Developer',
                'Region', 'TERNA Zone', 'Has CM', 'Has MACSE', 'Has Toll', 'Toll Counterparty',
                'Toll Duration (yrs)', 'Target COD', 'CM Revenue (EUR)', 'MACSE Revenue (EUR)',
                'Toll Revenue (EUR)', 'MSD Revenue (EUR)', 'Arbitrage Revenue (EUR)',
                'Contracted Revenue (EUR)', 'Merchant Revenue (EUR)', 'Total Revenue (EUR)',
                'Contracted %', 'Zone Multiplier', 'Est CAPEX (EUR)', 'CAPEX/MW (EUR)',
                'Annual OPEX (EUR)', 'Net Cash Flow Y1 (EUR)', 'Payback (years)', 'Lat', 'Lng'
            ];

            const rows = filtered.map(function(asset) {
                const rev = Economics.calculateRevenueEstimate(asset);
                const metrics = Economics.calculateInvestmentMetrics(asset);
                return [
                    asset.name,
                    asset.capacity,
                    asset.duration || '',
                    asset.energyMWh || '',
                    asset.statusFull || asset.status,
                    asset.developer || '',
                    asset.region || '',
                    asset.ternaZone || '',
                    asset.hasCm ? 'Yes' : 'No',
                    asset.hasMacse ? 'Yes' : 'No',
                    asset.hasToll ? 'Yes' : 'No',
                    asset.tollCounterparty || '',
                    asset.tollDurationYears || '',
                    asset.commissioningDate || '',
                    Math.round(rev.cm),
                    Math.round(rev.macse),
                    Math.round(rev.toll),
                    Math.round(rev.msd),
                    Math.round(rev.arbitrage),
                    Math.round(rev.contracted),
                    Math.round(rev.merchant),
                    Math.round(rev.total),
                    rev.contractedPct.toFixed(1),
                    rev.zoneMultiplier.toFixed(2),
                    Math.round(metrics.capex),
                    Math.round(metrics.capexPerMW),
                    Math.round(metrics.opex),
                    Math.round(metrics.netCashFlow),
                    metrics.paybackYears ? metrics.paybackYears.toFixed(1) : '',
                    asset.lat,
                    asset.lng
                ].map(function(v) {
                    return '"' + String(v).replace(/"/g, '""') + '"';
                }).join(',');
            });

            const csv = [headers.join(',')].concat(rows).join('\n');
            const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = 'italy-bess-pipeline-' + new Date().toISOString().split('T')[0] + '.csv';
            a.click();
            URL.revokeObjectURL(url);
        }
    };

    // Export to global namespace
    global.Export = Export;

    // Expose to window
    window.exportBessCSV = Export.exportBessCSV;

})(window);
