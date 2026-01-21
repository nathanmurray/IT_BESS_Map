/**
 * BESS marker display functions for the Italy BESS Market Tracker
 */
(function(global) {
    'use strict';

    const { AppConfig, AppState, Utils, Icons, Economics, Filters } = global;

    const MapBess = {
        /**
         * Display BESS assets on map
         * @param {Array} assets - Array of BESS asset data
         */
        displayBess: function(assets) {
            // Remove existing BESS markers
            AppState.bessMarkers.forEach(function(marker) {
                AppState.map.removeLayer(marker);
            });
            AppState.bessMarkers = [];

            const filteredAssets = Filters.getFilteredBess();

            filteredAssets.forEach(function(asset) {
                const color = AppConfig.bessStatusColors[asset.status] || AppConfig.bessStatusColors['other'];

                let zOffset = 0;
                if (asset.hasMacse) zOffset += 1000;
                if (asset.hasCm) zOffset += 500;

                // Use display coordinates if available (improved accuracy), fallback to original
                const markerLat = asset.displayLat || asset.lat;
                const markerLng = asset.displayLng || asset.lng;

                const marker = L.marker([markerLat, markerLng], {
                    icon: Icons.createDiamondIcon(color, null, asset),
                    zIndexOffset: zOffset
                });

                // Build popup content as a function (lazy evaluation for nearest 380kV lookup)
                const buildPopupContent = function() {
                    return MapBess.buildPopupContent(asset, color);
                };

                marker.bindPopup(buildPopupContent);
                marker.addTo(AppState.map);
                AppState.bessMarkers.push(marker);
                marker.bessData = asset;
            });

            Filters.updateMarketStats();
        },

        /**
         * Build popup content for a BESS asset
         * @param {Object} asset - BESS asset data
         * @param {string} color - Status color
         * @returns {string} HTML content for popup
         */
        buildPopupContent: function(asset, color) {
            let contractBadges = '';
            if (asset.hasMacse) {
                contractBadges += '<span class="contract-badge macse">MACSE</span>';
            }
            if (asset.hasCm) {
                contractBadges += '<span class="contract-badge cm">CM</span>';
            }
            if (asset.hasToll) {
                contractBadges += '<span class="contract-badge toll">TOLL</span>';
            }

            // CM contract details section
            let cmSection = '';
            if (asset.hasCm && asset.cmDeliveryYear) {
                cmSection =
                    '<div class="popup-section">' +
                        '<div class="popup-section-title">Capacity Market Contract</div>' +
                        '<div class="popup-detail"><strong>Delivery Year:</strong> ' + asset.cmDeliveryYear + '</div>' +
                        (asset.cmCapacityMW ? '<div class="popup-detail"><strong>Contracted Capacity:</strong> ' + asset.cmCapacityMW + ' MW</div>' : '') +
                        (asset.cmContractPrice ? '<div class="popup-detail"><strong>Contract Price:</strong> €' + (asset.cmContractPrice/1000).toFixed(0) + 'k/MW/year</div>' : '') +
                        (asset.cmContractDuration ? '<div class="popup-detail"><strong>Duration:</strong> ' + asset.cmContractDuration + ' year' + (asset.cmContractDuration > 1 ? 's' : '') + '</div>' : '') +
                        (asset.cmAuctionDate ? '<div class="popup-detail"><strong>Awarded:</strong> ' + asset.cmAuctionDate + '</div>' : '') +
                    '</div>';
            }

            // Toll contract details section
            let tollSection = '';
            if (asset.hasToll) {
                tollSection =
                    '<div class="popup-section">' +
                        '<div class="popup-section-title">Toll Agreement</div>' +
                        '<div class="popup-detail"><strong>Counterparty:</strong> ' + (asset.tollCounterparty || 'TBD') + '</div>' +
                        (asset.tollDurationYears ? '<div class="popup-detail"><strong>Duration:</strong> ' + asset.tollDurationYears + ' years</div>' : '<div class="popup-detail"><strong>Duration:</strong> Long-term (TBD)</div>') +
                        (asset.tollSource ? '<div class="popup-detail"><a href="' + asset.tollSource + '" target="_blank" style="color: #7b1fa2; font-size: 0.8rem;">View toll announcement</a></div>' : '') +
                    '</div>';
            }

            // Revenue estimate section
            let revenueSection = '';
            if (AppState.showRevenueEstimates) {
                const revenue = Economics.calculateRevenueEstimate(asset);
                revenueSection =
                    '<div class="popup-section">' +
                        '<div class="popup-section-title">Revenue Estimate (Annual)</div>' +
                        (asset.hasCm ? '<div class="popup-detail"><strong>Capacity Market:</strong> €' + (revenue.cm/1000000).toFixed(1) + 'M</div>' : '') +
                        (asset.hasMacse ? '<div class="popup-detail"><strong>MACSE:</strong> €' + (revenue.macse/1000000).toFixed(1) + 'M</div>' : '') +
                        '<div class="popup-detail"><strong>MSD (est.):</strong> €' + (revenue.msd/1000000).toFixed(1) + 'M</div>' +
                        '<div class="popup-detail"><strong>Arbitrage (est.):</strong> €' + (revenue.arbitrage/1000000).toFixed(1) + 'M</div>' +
                        '<div class="revenue-highlight">' +
                            '<div class="popup-detail"><strong>Total Potential:</strong></div>' +
                            '<div class="revenue-total">€' + (revenue.total/1000000).toFixed(1) + 'M/year</div>' +
                        '</div>' +
                    '</div>';
            }

            // Grid connection section with dynamic 380kV substation lookup
            let gridSection = '';
            const searchLat = asset.displayLat || asset.lat;
            const searchLng = asset.displayLng || asset.lng;
            const nearest380kV = Utils.findNearest380kVSubstation(searchLat, searchLng);
            if (asset.gridConnection || nearest380kV) {
                gridSection =
                    '<div class="popup-section">' +
                        '<div class="popup-section-title">Grid Connection</div>' +
                        (asset.gridConnection ? '<div class="popup-detail"><strong>Connection Point:</strong> ' + asset.gridConnection + '</div>' : '') +
                        (nearest380kV ? '<div class="popup-detail"><strong>Nearest 380kV:</strong> <a href="#" onclick="map.setView([' + nearest380kV.lat + ', ' + nearest380kV.lng + '], 12); return false;" style="color: #1565c0;">' + nearest380kV.name + '</a> (~' + nearest380kV.distance.toFixed(1) + ' km)</div>' : '') +
                        (asset.connectionVoltage ? '<div class="popup-detail"><strong>Voltage:</strong> ' + asset.connectionVoltage + 'kV</div>' : '') +
                    '</div>';
            }

            // Approval/permitting section
            let permitSection = '';
            if (asset.maseApproval || asset.regionApproval) {
                permitSection =
                    '<div class="popup-section">' +
                        '<div class="popup-section-title">Permitting</div>' +
                        (asset.maseApproval ? '<div class="popup-detail"><strong>MASE Approval:</strong> ' + asset.maseApproval + '</div>' : '') +
                        (asset.regionApproval ? '<div class="popup-detail"><strong>Regional Auth:</strong> ' + asset.regionApproval + '</div>' : '') +
                        (asset.approvalDate ? '<div class="popup-detail"><strong>Approval Date:</strong> ' + asset.approvalDate + '</div>' : '') +
                    '</div>';
            }

            // Source section
            let sourceSection = '';
            if (asset.source) {
                let sourceDomain = '';
                try {
                    sourceDomain = new URL(asset.source).hostname.replace('www.', '');
                } catch (e) {
                    sourceDomain = asset.source;
                }
                sourceSection =
                    '<div class="popup-section">' +
                        '<div class="popup-section-title">Data Source</div>' +
                        '<div class="popup-detail"><a href="' + asset.source + '" target="_blank" style="color: #1565c0;">' + sourceDomain + '</a> (' + (asset.sourceDate || 'N/A') + ')</div>' +
                        (asset.notes ? '<div class="popup-detail" style="font-size: 0.8rem; color: #666; margin-top: 4px;">' + asset.notes + '</div>' : '') +
                    '</div>';
            }

            // Escape asset name for onclick handler
            const escapedName = (asset.name || '').replace(/'/g, "\\'").replace(/"/g, '&quot;');

            return '<div class="popup-title">' + asset.name + ' ' + contractBadges + '</div>' +
                '<div class="popup-detail"><strong>Capacity:</strong> ' + asset.capacity + ' MW' + (asset.duration ? ' / ' + (asset.energyMWh || asset.capacity * asset.duration) + ' MWh (' + asset.duration + 'h)' : '') + '</div>' +
                '<div class="popup-detail"><strong>Status:</strong> ' + (asset.statusFull || asset.status) + '</div>' +
                '<div class="popup-detail"><strong>Developer:</strong> ' + (asset.developer || 'Unknown') + '</div>' +
                '<div class="popup-detail"><strong>Region:</strong> ' + (asset.region || 'N/A') + '</div>' +
                '<div class="popup-detail"><strong>TERNA Zone:</strong> ' + (asset.ternaZone || 'N/A') + '</div>' +
                (asset.commissioningDate ? '<div class="popup-detail"><strong>Target COD:</strong> ' + asset.commissioningDate + '</div>' : '') +
                (asset.locationAccuracy ? '<div class="popup-detail" style="font-size: 0.75rem; color: #666;"><strong>Location:</strong> ' + (asset.locationAccuracy === 'precise' ? 'Precise (brownfield site)' : asset.locationAccuracy === 'substation' ? 'Near ' + (asset.matchedSubstation || 'substation') : 'Municipality centroid') + '</div>' : '') +
                permitSection +
                cmSection +
                tollSection +
                gridSection +
                revenueSection +
                sourceSection +
                '<div style="margin-top: 10px; display: flex; gap: 8px; align-items: center;">' +
                    '<div class="popup-voltage" style="background: ' + color + '; margin: 0;">BESS</div>' +
                    '<button onclick="toggleAssetForComparison(\'' + escapedName + '\'); this.textContent = selectedForComparison.has(\'' + escapedName + '\') ? \'Remove from Compare\' : \'Add to Compare\';" ' +
                        'style="padding: 4px 10px; font-size: 0.75rem; border: 1px solid #7b1fa2; background: white; color: #7b1fa2; border-radius: 4px; cursor: pointer;">' +
                        'Add to Compare' +
                    '</button>' +
                '</div>';
        }
    };

    // Export to global namespace
    global.MapBess = MapBess;

    // Expose to window
    window.displayBess = MapBess.displayBess;

})(window);
