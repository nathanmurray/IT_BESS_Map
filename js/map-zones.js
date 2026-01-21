/**
 * Market zone display functions for the Italy BESS Market Tracker
 */
(function(global) {
    'use strict';

    const { AppConfig, AppState, Economics } = global;

    const MapZones = {
        /**
         * Get zone style
         * @param {Object} feature - GeoJSON feature
         * @returns {Object} Leaflet style object
         */
        getZoneStyle: function(feature) {
            const zoneName = feature.properties.name;
            const color = feature.properties.color || (AppConfig.ternaZones[zoneName] ? AppConfig.ternaZones[zoneName].color : '#3388ff');
            return {
                fillColor: color,
                weight: 2,
                opacity: 0.8,
                color: '#333',
                fillOpacity: 0.25
            };
        },

        /**
         * Get zone highlight style
         * @param {Object} feature - GeoJSON feature
         * @returns {Object} Leaflet style object
         */
        getZoneHighlightStyle: function(feature) {
            const zoneName = feature.properties.name;
            const color = feature.properties.color || (AppConfig.ternaZones[zoneName] ? AppConfig.ternaZones[zoneName].color : '#3388ff');
            return {
                fillColor: color,
                weight: 3,
                opacity: 1,
                color: '#000',
                fillOpacity: 0.4
            };
        },

        /**
         * Load zone boundaries from GeoJSON
         * @returns {Promise} Promise resolving to zone layer
         */
        loadZoneBoundaries: function() {
            if (AppState.zoneDataLoaded) return Promise.resolve(AppState.zoneLayer);

            return fetch('processed_data/zones.geojson')
                .then(function(response) {
                    return response.json();
                })
                .then(function(data) {
                    const zoneInfoPanel = document.getElementById('zone-info');
                    const zoneNameElement = zoneInfoPanel.querySelector('.zone-name');
                    const zonePriceElement = zoneInfoPanel.querySelector('.zone-price');

                    AppState.zoneLayer = L.geoJSON(data, {
                        style: MapZones.getZoneStyle,
                        onEachFeature: function(feature, layer) {
                            layer.on({
                                mouseover: function(e) {
                                    const targetLayer = e.target;
                                    targetLayer.setStyle(MapZones.getZoneHighlightStyle(feature));
                                    targetLayer.bringToFront();

                                    const zoneName = feature.properties.name || 'Unknown';
                                    const zonePrice = AppState.marketData.zonePrices ? AppState.marketData.zonePrices[zoneName] : null;

                                    zoneNameElement.textContent = zoneName;
                                    zonePriceElement.textContent = zonePrice ? 'Avg Price: €' + zonePrice + '/MWh' : '';

                                    if (document.getElementById('toggle-zones').checked) {
                                        zoneInfoPanel.style.display = 'block';
                                    }
                                },
                                mouseout: function(e) {
                                    AppState.zoneLayer.resetStyle(e.target);
                                    zoneNameElement.textContent = 'Hover over a zone';
                                    zonePriceElement.textContent = '';
                                },
                                click: function(e) {
                                    const zoneName = feature.properties.name || 'Unknown';
                                    if (AppState.zoneClickTimeout) {
                                        clearTimeout(AppState.zoneClickTimeout);
                                        AppState.zoneClickTimeout = null;
                                        return;
                                    }
                                    AppState.zoneClickTimeout = setTimeout(function() {
                                        AppState.zoneClickTimeout = null;
                                        MapZones.showZoneBessWindow(zoneName);
                                    }, 300);
                                },
                                dblclick: function(e) {
                                    if (AppState.zoneClickTimeout) {
                                        clearTimeout(AppState.zoneClickTimeout);
                                        AppState.zoneClickTimeout = null;
                                    }
                                }
                            });
                        }
                    });

                    AppState.zoneDataLoaded = true;
                    console.log('Loaded zone boundaries:', data.features.length);
                    return AppState.zoneLayer;
                })
                .catch(function(error) {
                    console.log('Zone boundaries not loaded:', error.message);
                    throw error;
                });
        },

        /**
         * Show BESS assets for a TERNA zone in a new window
         * @param {string} zoneName - Name of the zone
         */
        showZoneBessWindow: function(zoneName) {
            const zoneBess = AppState.bessData.filter(function(asset) {
                return asset.ternaZone && asset.ternaZone === zoneName;
            });

            zoneBess.sort(function(a, b) {
                return (b.capacity || 0) - (a.capacity || 0);
            });

            const totalCapacity = zoneBess.reduce(function(sum, a) { return sum + (a.capacity || 0); }, 0);
            const operationalCapacity = zoneBess.filter(function(a) { return a.status === 'operational'; })
                .reduce(function(sum, a) { return sum + (a.capacity || 0); }, 0);
            const macseCount = zoneBess.filter(function(a) { return a.hasMacse; }).length;
            const cmCount = zoneBess.filter(function(a) { return a.hasCm; }).length;
            const tollCount = zoneBess.filter(function(a) { return a.hasToll; }).length;

            // Get regions in this zone
            const regionsSet = {};
            zoneBess.forEach(function(a) { if (a.region) regionsSet[a.region] = true; });
            const regionsInZone = Object.keys(regionsSet).sort();

            // Get zone market data
            const zoneData = AppState.marketData.zoneDetails ? AppState.marketData.zoneDetails[zoneName] : null;
            const zonePrice = AppState.marketData.zonePrices ? AppState.marketData.zonePrices[zoneName] : null;
            const multiplier = AppConfig.zoneMultipliers[zoneName] || 1.0;

            // Calculate zone totals
            const zoneRevenueTotal = zoneBess.reduce(function(sum, a) { return sum + Economics.calculateRevenueEstimate(a).total; }, 0);
            const zoneCapexTotal = zoneBess.reduce(function(sum, a) { return sum + Economics.calculateCapex(a); }, 0);

            // Prepare assets data with revenues for the window
            const assetsWithRevenue = zoneBess.map(function(asset) {
                const revenue = Economics.calculateRevenueEstimate(asset);
                const metrics = Economics.calculateInvestmentMetrics(asset);
                return Object.assign({}, asset, { revenue: revenue, metrics: metrics });
            });

            const html = MapZones.generateZoneWindowHtml(
                zoneName, zoneBess, assetsWithRevenue, regionsInZone,
                totalCapacity, operationalCapacity, macseCount, cmCount, tollCount,
                zoneData, zonePrice, multiplier, zoneRevenueTotal, zoneCapexTotal
            );

            const newWindow = window.open('', '_blank', 'width=1400,height=900');
            newWindow.document.write(html);
            newWindow.document.close();
        },

        /**
         * Generate HTML for zone window
         */
        generateZoneWindowHtml: function(zoneName, zoneBess, assetsWithRevenue, regionsInZone,
            totalCapacity, operationalCapacity, macseCount, cmCount, tollCount,
            zoneData, zonePrice, multiplier, zoneRevenueTotal, zoneCapexTotal) {

            // Generate asset rows
            let assetRows = '';
            assetsWithRevenue.forEach(function(asset) {
                const badges = (asset.hasMacse ? '<span class="contract-badge macse">MACSE</span>' : '') +
                              (asset.hasCm ? '<span class="contract-badge cm">CM</span>' : '') +
                              (asset.hasToll ? '<span class="contract-badge toll">TOLL</span>' : '');
                assetRows +=
                    '<tr data-name="' + (asset.name || '').replace(/"/g, '&quot;') + '"' +
                    ' data-region="' + (asset.region || '') + '"' +
                    ' data-capacity="' + (asset.capacity || 0) + '"' +
                    ' data-duration="' + (asset.duration || 0) + '"' +
                    ' data-status="' + (asset.statusFull || asset.status || '') + '"' +
                    ' data-developer="' + (asset.developer || '').replace(/"/g, '&quot;') + '"' +
                    ' data-cod="' + (asset.commissioningDate || '') + '"' +
                    ' data-revenue="' + (asset.revenue.total || 0) + '"' +
                    ' data-contracted="' + (asset.revenue.contractedPct || 0) + '">' +
                    '<td><input type="checkbox" class="compare-checkbox" onchange="toggleCompare(this, \'' + (asset.name || '').replace(/'/g, "\\'") + '\')"></td>' +
                    '<td>' + asset.name + '</td>' +
                    '<td>' + (asset.region || '-') + '</td>' +
                    '<td class="capacity">' + (asset.capacity || '-') + ' MW</td>' +
                    '<td>' + (asset.duration ? asset.duration + 'h' : '-') + '</td>' +
                    '<td class="status-' + asset.status + '">' + (asset.statusFull || asset.status) + '</td>' +
                    '<td>' + (asset.developer || '<span class="no-data">-</span>') + '</td>' +
                    '<td>' + (badges || '<span class="no-data">-</span>') + '</td>' +
                    '<td>' + (asset.commissioningDate || '<span class="no-data">-</span>') + '</td>' +
                    '<td>€' + (asset.revenue.total/1000000).toFixed(1) + 'M/yr</td>' +
                    '<td><span class="contracted-pct">' + asset.revenue.contractedPct.toFixed(0) + '%</span></td>' +
                    '</tr>';
            });

            return '<!DOCTYPE html>' +
'<html lang="en">' +
'<head>' +
'    <meta charset="UTF-8">' +
'    <meta name="viewport" content="width=device-width, initial-scale=1.0">' +
'    <title>BESS Assets in ' + zoneName + ' Zone</title>' +
'    <style>' +
'        * { margin: 0; padding: 0; box-sizing: border-box; }' +
'        body { font-family: -apple-system, BlinkMacSystemFont, \'Segoe UI\', Roboto, sans-serif; padding: 20px; background: #f8f9fa; }' +
'        h1 { color: #212529; margin-bottom: 10px; }' +
'        .zone-economics { background: linear-gradient(135deg, #e8f5e9 0%, #e3f2fd 100%); padding: 15px; border-radius: 8px; margin-bottom: 20px; border: 1px solid #c8e6c9; }' +
'        .zone-economics h3 { color: #2e7d32; margin-bottom: 12px; font-size: 1.1rem; }' +
'        .econ-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; }' +
'        .econ-item { background: white; padding: 10px 12px; border-radius: 6px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }' +
'        .econ-label { display: block; font-size: 0.75rem; color: #6c757d; text-transform: uppercase; letter-spacing: 0.5px; }' +
'        .econ-value { display: block; font-size: 1.1rem; font-weight: 600; color: #212529; margin-top: 2px; }' +
'        .econ-value.highlight { color: #2e7d32; }' +
'        .summary { background: white; padding: 15px; border-radius: 8px; margin-bottom: 20px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); }' +
'        .summary p { margin: 5px 0; color: #495057; }' +
'        .summary strong { color: #212529; }' +
'        .action-bar { display: flex; gap: 10px; margin-bottom: 15px; }' +
'        .action-btn { padding: 8px 16px; border: 2px solid #dee2e6; background: white; border-radius: 6px; cursor: pointer; font-size: 0.9rem; transition: all 0.2s; }' +
'        .action-btn:hover { border-color: #009246; background: #f8f9fa; }' +
'        .action-btn.primary { background: #7b1fa2; color: white; border-color: #7b1fa2; }' +
'        .action-btn.primary:hover { background: #6a1b9a; }' +
'        .action-btn:disabled { opacity: 0.5; cursor: not-allowed; }' +
'        table { width: 100%; border-collapse: collapse; background: white; border-radius: 8px; overflow: hidden; box-shadow: 0 2px 4px rgba(0,0,0,0.1); }' +
'        th, td { padding: 12px 10px; text-align: left; border-bottom: 1px solid #dee2e6; font-size: 0.9rem; }' +
'        th { background: linear-gradient(135deg, #009246 0%, #ce2b37 100%); color: white; font-weight: 600; position: sticky; top: 0; }' +
'        th.sortable { cursor: pointer; user-select: none; }' +
'        th.sortable:hover { background: linear-gradient(135deg, #007a3a 0%, #b02530 100%); }' +
'        th.sort-asc::after { content: \' ▲\'; font-size: 0.8em; }' +
'        th.sort-desc::after { content: \' ▼\'; font-size: 0.8em; }' +
'        tr:hover { background: #f8f9fa; }' +
'        tr.selected { background: #f3e5f5; }' +
'        .status-operational { color: #00bcd4; font-weight: 600; }' +
'        .status-construction { color: #ff9800; font-weight: 600; }' +
'        .status-approved { color: #4caf50; font-weight: 600; }' +
'        .status-permitting { color: #9e9e9e; font-weight: 600; }' +
'        .capacity { font-weight: 600; color: #009246; }' +
'        .contract-badge { display: inline-block; padding: 2px 6px; border-radius: 4px; font-size: 0.7rem; font-weight: 600; margin: 1px; }' +
'        .contract-badge.macse { background: #e3f2fd; color: #1565c0; }' +
'        .contract-badge.cm { background: #fff3e0; color: #e65100; }' +
'        .contract-badge.toll { background: #f3e5f5; color: #7b1fa2; }' +
'        .no-data { color: #adb5bd; font-style: italic; }' +
'        .source { margin-top: 20px; font-size: 0.85rem; color: #6c757d; }' +
'        .contracted-pct { font-size: 0.75rem; color: #6c757d; }' +
'        .compare-checkbox { width: 18px; height: 18px; cursor: pointer; }' +
'    </style>' +
'    <script>' +
'        window.currentSort = { column: \'capacity\', direction: \'desc\' };' +
'        window.selectedAssets = new Set();' +
'        window.assetsData = ' + JSON.stringify(assetsWithRevenue) + ';' +
'' +
'        function sortTable(column, type) {' +
'            var table = document.getElementById(\'bess-table\');' +
'            if (!table) return;' +
'            var tbody = table.querySelector(\'tbody\');' +
'            var rows = Array.from(tbody.querySelectorAll(\'tr\'));' +
'' +
'            if (window.currentSort.column === column) {' +
'                window.currentSort.direction = window.currentSort.direction === \'asc\' ? \'desc\' : \'asc\';' +
'            } else {' +
'                window.currentSort.column = column;' +
'                window.currentSort.direction = column === \'capacity\' ? \'desc\' : \'asc\';' +
'            }' +
'' +
'            rows.sort(function(a, b) {' +
'                var aVal = a.dataset[column] || \'\';' +
'                var bVal = b.dataset[column] || \'\';' +
'' +
'                if (type === \'numeric\') {' +
'                    aVal = parseFloat(aVal) || 0;' +
'                    bVal = parseFloat(bVal) || 0;' +
'                } else {' +
'                    aVal = aVal.toLowerCase();' +
'                    bVal = bVal.toLowerCase();' +
'                }' +
'' +
'                var result = aVal > bVal ? 1 : aVal < bVal ? -1 : 0;' +
'                return window.currentSort.direction === \'desc\' ? -result : result;' +
'            });' +
'' +
'            rows.forEach(function(row) { tbody.appendChild(row); });' +
'' +
'            document.querySelectorAll(\'th.sortable\').forEach(function(th) {' +
'                th.classList.remove(\'sort-asc\', \'sort-desc\');' +
'            });' +
'            var activeHeader = document.querySelector(\'th[data-column="\' + column + \'"]\');' +
'            if (activeHeader) {' +
'                activeHeader.classList.add(\'sort-\' + window.currentSort.direction);' +
'            }' +
'        }' +
'' +
'        function toggleCompare(checkbox, assetName) {' +
'            if (checkbox.checked) {' +
'                window.selectedAssets.add(assetName);' +
'                checkbox.closest(\'tr\').classList.add(\'selected\');' +
'            } else {' +
'                window.selectedAssets.delete(assetName);' +
'                checkbox.closest(\'tr\').classList.remove(\'selected\');' +
'            }' +
'            updateCompareButton();' +
'        }' +
'' +
'        function updateCompareButton() {' +
'            var btn = document.getElementById(\'compare-btn\');' +
'            var count = window.selectedAssets.size;' +
'            btn.textContent = \'Compare Selected (\' + count + \')\';' +
'            btn.disabled = count < 2;' +
'        }' +
'' +
'        function openComparison() {' +
'            var selected = Array.from(window.selectedAssets);' +
'            var assets = window.assetsData.filter(function(a) { return selected.indexOf(a.name) >= 0; });' +
'            if (assets.length < 2) return;' +
'' +
'            var compHtml = generateComparisonHtml(assets);' +
'            var compWindow = window.open(\'\', \'_blank\', \'width=1200,height=700\');' +
'            compWindow.document.write(compHtml);' +
'            compWindow.document.close();' +
'        }' +
'' +
'        function generateComparisonHtml(assets) {' +
'            var metrics = [' +
'                { key: \'capacity\', label: \'Capacity (MW)\', format: function(v) { return v + \' MW\'; } },' +
'                { key: \'duration\', label: \'Duration\', format: function(v) { return v ? v + \'h\' : \'-\'; } },' +
'                { key: \'energyMWh\', label: \'Energy (MWh)\', format: function(v) { return v ? v + \' MWh\' : \'-\'; } },' +
'                { key: \'status\', label: \'Status\', format: function(v) { return v || \'-\'; } },' +
'                { key: \'developer\', label: \'Developer\', format: function(v) { return v || \'-\'; } },' +
'                { key: \'region\', label: \'Region\', format: function(v) { return v || \'-\'; } },' +
'                { key: \'ternaZone\', label: \'TERNA Zone\', format: function(v) { return v || \'-\'; } },' +
'                { key: \'hasCm\', label: \'CM Contract\', format: function(v) { return v ? \'Yes\' : \'No\'; } },' +
'                { key: \'hasMacse\', label: \'MACSE Contract\', format: function(v) { return v ? \'Yes\' : \'No\'; } },' +
'                { key: \'hasToll\', label: \'Toll Agreement\', format: function(v) { return v ? \'Yes\' : \'No\'; } },' +
'                { key: \'tollCounterparty\', label: \'Toll Counterparty\', format: function(v) { return v || \'-\'; } },' +
'                { key: \'commissioningDate\', label: \'Target COD\', format: function(v) { return v || \'-\'; } },' +
'                { key: \'revenue.contracted\', label: \'Contracted Revenue\', format: function(v) { return \'€\' + (v/1000000).toFixed(2) + \'M/yr\'; } },' +
'                { key: \'revenue.merchant\', label: \'Merchant Revenue\', format: function(v) { return \'€\' + (v/1000000).toFixed(2) + \'M/yr\'; } },' +
'                { key: \'revenue.total\', label: \'Total Revenue\', format: function(v) { return \'€\' + (v/1000000).toFixed(2) + \'M/yr\'; }, highlight: true },' +
'                { key: \'revenue.contractedPct\', label: \'Contracted %\', format: function(v) { return v.toFixed(0) + \'%\'; } },' +
'                { key: \'metrics.capex\', label: \'Est. CAPEX\', format: function(v) { return \'€\' + (v/1000000).toFixed(1) + \'M\'; } },' +
'                { key: \'metrics.paybackYears\', label: \'Payback (years)\', format: function(v) { return v ? v.toFixed(1) : \'-\'; } }' +
'            ];' +
'' +
'            function getValue(asset, key) {' +
'                var parts = key.split(\'.\');' +
'                var val = asset;' +
'                for (var i = 0; i < parts.length; i++) { val = val ? val[parts[i]] : undefined; }' +
'                return val;' +
'            }' +
'' +
'            var html = \'<!DOCTYPE html><html><head>\' +' +
'                \'<meta charset="UTF-8"><title>BESS Comparison</title>\' +' +
'                \'<style>* { margin: 0; padding: 0; box-sizing: border-box; } body { font-family: -apple-system, BlinkMacSystemFont, sans-serif; padding: 20px; background: #f8f9fa; } h1 { color: #212529; margin-bottom: 20px; } table { width: 100%; border-collapse: collapse; background: white; border-radius: 8px; overflow: hidden; box-shadow: 0 2px 4px rgba(0,0,0,0.1); } th, td { padding: 12px; text-align: left; border-bottom: 1px solid #dee2e6; } th { background: #7b1fa2; color: white; font-weight: 600; } th.metric-col { background: linear-gradient(135deg, #009246, #ce2b37); } tr:hover { background: #f8f9fa; } tr.highlight { background: #e8f5e9; font-weight: 600; } .asset-header { font-weight: 600; color: #212529; }</style>\' +' +
'                \'</head><body><h1>BESS Asset Comparison</h1><table><thead><tr><th class="metric-col">Metric</th>\';' +
'' +
'            assets.forEach(function(a) { html += \'<th class="asset-header">\' + a.name + \'</th>\'; });' +
'            html += \'</tr></thead><tbody>\';' +
'' +
'            metrics.forEach(function(m) {' +
'                html += \'<tr class="\' + (m.highlight ? \'highlight\' : \'\') + \'"><td><strong>\' + m.label + \'</strong></td>\';' +
'                assets.forEach(function(a) { html += \'<td>\' + m.format(getValue(a, m.key)) + \'</td>\'; });' +
'                html += \'</tr>\';' +
'            });' +
'' +
'            html += \'</tbody></table></body></html>\';' +
'            return html;' +
'        }' +
'' +
'        function exportZoneCSV() {' +
'            var headers = [\'Name\',\'Capacity (MW)\',\'Duration (h)\',\'Energy (MWh)\',\'Status\',\'Developer\',\'Region\',\'Zone\',\'Has CM\',\'Has MACSE\',\'Has Toll\',\'Toll Counterparty\',\'Target COD\',\'Contracted Rev (EUR)\',\'Merchant Rev (EUR)\',\'Total Rev (EUR)\',\'Contracted %\',\'Est CAPEX (EUR)\'];' +
'            var rows = window.assetsData.map(function(a) {' +
'                return [' +
'                    a.name, a.capacity, a.duration || \'\', a.energyMWh || \'\', a.statusFull || a.status, a.developer || \'\',' +
'                    a.region, a.ternaZone, a.hasCm ? \'Yes\' : \'No\', a.hasMacse ? \'Yes\' : \'No\', a.hasToll ? \'Yes\' : \'No\',' +
'                    a.tollCounterparty || \'\', a.commissioningDate || \'\',' +
'                    Math.round(a.revenue.contracted), Math.round(a.revenue.merchant), Math.round(a.revenue.total),' +
'                    a.revenue.contractedPct.toFixed(0), Math.round(a.metrics.capex)' +
'                ].map(function(v) { return \'"\' + String(v).replace(/"/g, \'""\')+\'"\'; }).join(\',\');' +
'            });' +
'' +
'            var csv = [headers.join(\',\')].concat(rows).join(\'\\n\');' +
'            var blob = new Blob([csv], { type: \'text/csv\' });' +
'            var url = URL.createObjectURL(blob);' +
'            var link = document.createElement(\'a\');' +
'            link.href = url;' +
'            link.download = \'bess-' + zoneName.toLowerCase().replace(/[^a-z]/g, '-') + '-\' + new Date().toISOString().split(\'T\')[0] + \'.csv\';' +
'            link.click();' +
'        }' +
'    <\/script>' +
'</head>' +
'<body>' +
'    <h1>BESS Assets in ' + zoneName + ' Zone</h1>' +
'' +
'    <div class="zone-economics">' +
'        <h3>Zone Economics</h3>' +
'        <div class="econ-grid">' +
'            <div class="econ-item">' +
'                <span class="econ-label">Avg Day-Ahead Price</span>' +
'                <span class="econ-value">' + (zoneData && zoneData.dayAhead && zoneData.dayAhead.avg ? '€' + zoneData.dayAhead.avg + '/MWh' : (zonePrice ? '€' + zonePrice + '/MWh' : 'N/A')) + '</span>' +
'            </div>' +
'            <div class="econ-item">' +
'                <span class="econ-label">Peak/Offpeak Spread</span>' +
'                <span class="econ-value">' + (zoneData && zoneData.dayAhead && zoneData.dayAhead.spread ? '€' + zoneData.dayAhead.spread + '/MWh' : 'N/A') + '</span>' +
'            </div>' +
'            <div class="econ-item">' +
'                <span class="econ-label">Revenue Multiplier</span>' +
'                <span class="econ-value highlight">' + multiplier.toFixed(2) + 'x</span>' +
'            </div>' +
'            <div class="econ-item">' +
'                <span class="econ-label">Pipeline Capacity</span>' +
'                <span class="econ-value">' + totalCapacity.toFixed(0) + ' MW</span>' +
'            </div>' +
'            <div class="econ-item">' +
'                <span class="econ-label">Est. Zone Revenue</span>' +
'                <span class="econ-value highlight">€' + (zoneRevenueTotal/1000000).toFixed(1) + 'M/yr</span>' +
'            </div>' +
'            <div class="econ-item">' +
'                <span class="econ-label">Est. Zone CAPEX</span>' +
'                <span class="econ-value">€' + (zoneCapexTotal/1000000).toFixed(0) + 'M</span>' +
'            </div>' +
'        </div>' +
'    </div>' +
'' +
'    <div class="summary">' +
'        <p><strong>Regions:</strong> ' + (regionsInZone.join(', ') || 'N/A') + '</p>' +
'        <p><strong>Total Assets:</strong> ' + zoneBess.length + '</p>' +
'        <p><strong>Operational:</strong> ' + operationalCapacity.toFixed(1) + ' MW</p>' +
'        <p><strong>MACSE Contracted:</strong> ' + macseCount + ' | <strong>CM Contracted:</strong> ' + cmCount + ' | <strong>Toll Contracted:</strong> ' + tollCount + '</p>' +
'    </div>' +
'' +
'    <div class="action-bar">' +
'        <button id="compare-btn" class="action-btn primary" onclick="openComparison()" disabled>Compare Selected (0)</button>' +
'        <button class="action-btn" onclick="exportZoneCSV()">Export Zone CSV</button>' +
'    </div>' +
'' +
(zoneBess.length > 0 ?
'    <table id="bess-table">' +
'        <thead>' +
'            <tr>' +
'                <th style="width: 40px;"></th>' +
'                <th class="sortable" data-column="name" onclick="sortTable(\'name\', \'string\')">Name</th>' +
'                <th class="sortable" data-column="region" onclick="sortTable(\'region\', \'string\')">Region</th>' +
'                <th class="sortable sort-desc" data-column="capacity" onclick="sortTable(\'capacity\', \'numeric\')">Capacity</th>' +
'                <th class="sortable" data-column="duration" onclick="sortTable(\'duration\', \'numeric\')">Duration</th>' +
'                <th class="sortable" data-column="status" onclick="sortTable(\'status\', \'string\')">Status</th>' +
'                <th class="sortable" data-column="developer" onclick="sortTable(\'developer\', \'string\')">Developer</th>' +
'                <th>Contracts</th>' +
'                <th class="sortable" data-column="cod" onclick="sortTable(\'cod\', \'string\')">COD</th>' +
'                <th class="sortable" data-column="revenue" onclick="sortTable(\'revenue\', \'numeric\')">Revenue</th>' +
'                <th class="sortable" data-column="contracted" onclick="sortTable(\'contracted\', \'numeric\')">Contracted</th>' +
'            </tr>' +
'        </thead>' +
'        <tbody>' + assetRows + '</tbody>' +
'    </table>'
: '<p style="color: #6c757d; padding: 20px;">No BESS assets found in this zone.</p>') +
'' +
'    <div class="source">' +
'        Data sources: MASE approvals, Capacity Market results, MACSE auction results, developer announcements' +
'    </div>' +
'</body>' +
'</html>';
        }
    };

    // Export to global namespace
    global.MapZones = MapZones;

    // Expose to window
    window.loadZoneBoundaries = MapZones.loadZoneBoundaries;
    window.showZoneBessWindow = MapZones.showZoneBessWindow;

})(window);
