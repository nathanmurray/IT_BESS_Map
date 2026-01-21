/**
 * Search functionality for the Italy BESS Market Tracker
 */
(function(global) {
    'use strict';

    const { AppState, MapPlanned } = global;

    const Search = {
        /**
         * Setup search functionality
         */
        setupSearch: function() {
            const searchInput = document.getElementById('search-input');
            const suggestionsDiv = document.getElementById('suggestions');

            searchInput.addEventListener('input', function(e) {
                const query = e.target.value.toLowerCase().trim();

                if (query.length < 2) {
                    suggestionsDiv.style.display = 'none';
                    return;
                }

                // Search substations
                const substationMatches = AppState.substationsData.filter(function(station) {
                    return station.name.toLowerCase().includes(query);
                }).slice(0, 5).map(function(station) {
                    return {
                        name: station.name,
                        lat: station.lat,
                        lng: station.lng,
                        type: 'substation',
                        displayType: station.type || 'Substation',
                        voltage: station.voltage,
                        operator: station.operator
                    };
                });

                // Search BESS assets
                const bessMatches = AppState.bessData.filter(function(asset) {
                    return asset.name.toLowerCase().includes(query) ||
                        (asset.developer && asset.developer.toLowerCase().includes(query));
                }).slice(0, 4).map(function(asset) {
                    return {
                        name: asset.name,
                        lat: asset.lat,
                        lng: asset.lng,
                        type: 'bess',
                        displayType: 'BESS',
                        capacity: asset.capacity,
                        statusFull: asset.statusFull || asset.status,
                        developer: asset.developer
                    };
                });

                // Search planned substations
                const plannedMatches = AppState.plannedData.substations.filter(function(station) {
                    return station.name.toLowerCase().includes(query) ||
                        (station.project && station.project.toLowerCase().includes(query));
                }).slice(0, 3).map(function(station) {
                    return {
                        name: station.name,
                        lat: station.lat,
                        lng: station.lng,
                        type: 'planned',
                        displayType: 'Planned Substation',
                        voltage: station.voltage,
                        status: station.status,
                        project: station.project
                    };
                });

                const matches = bessMatches.concat(substationMatches).concat(plannedMatches).slice(0, 10);

                if (matches.length > 0) {
                    suggestionsDiv.innerHTML = matches.map(function(item) {
                        const isBess = item.type === 'bess';
                        const isPlanned = item.type === 'planned';
                        let details, badge;

                        if (isBess) {
                            details = item.capacity + ' MW | ' + item.statusFull + ' | ' + (item.developer || 'Unknown');
                            badge = '<span style="background: #00bcd4; color: white; padding: 2px 6px; border-radius: 4px; font-size: 0.75rem; margin-left: 8px;">BESS</span>';
                        } else if (isPlanned) {
                            details = item.voltage + ' | ' + item.status + ' | ' + item.project;
                            badge = '<span style="background: #9c27b0; color: white; padding: 2px 6px; border-radius: 4px; font-size: 0.75rem; margin-left: 8px;">Planned</span>';
                        } else {
                            details = item.voltage + ' | ' + item.displayType + ' | ' + (item.operator || 'TERNA');
                            badge = '<span style="background: #009246; color: white; padding: 2px 6px; border-radius: 4px; font-size: 0.75rem; margin-left: 8px;">Substation</span>';
                        }

                        return '<div class="suggestion-item" data-lat="' + item.lat + '" data-lng="' + item.lng + '" data-type="' + item.type + '" data-name="' + item.name.replace(/"/g, '&quot;') + '">' +
                            '<div class="asset-name">' + item.name + badge + '</div>' +
                            '<div class="asset-details">' + details + '</div>' +
                        '</div>';
                    }).join('');
                    suggestionsDiv.style.display = 'block';

                    // Add click handlers to suggestions
                    document.querySelectorAll('.suggestion-item').forEach(function(item) {
                        item.addEventListener('click', function() {
                            const lat = parseFloat(item.dataset.lat);
                            const lng = parseFloat(item.dataset.lng);
                            const itemType = item.dataset.type;
                            const itemName = item.dataset.name;
                            AppState.map.setView([lat, lng], 12);

                            if (itemType === 'bess') {
                                AppState.bessMarkers.forEach(function(marker) {
                                    if (marker.bessData && marker.bessData.name === itemName) {
                                        marker.openPopup();
                                    }
                                });
                            } else if (itemType === 'planned') {
                                // Enable planned layer if not already
                                const plannedToggle = document.getElementById('toggle-planned');
                                if (!plannedToggle.checked) {
                                    plannedToggle.checked = true;
                                    MapPlanned.togglePlannedInfrastructure(true);
                                }
                                // Wait for markers to render, then open popup
                                setTimeout(function() {
                                    AppState.plannedSubstationMarkers.forEach(function(marker) {
                                        if (marker.stationData && marker.stationData.name === itemName) {
                                            marker.openPopup();
                                        }
                                    });
                                }, 200);
                            } else {
                                AppState.markers.forEach(function(marker) {
                                    if (marker.stationData && marker.stationData.name === itemName) {
                                        marker.openPopup();
                                    }
                                });
                            }

                            suggestionsDiv.style.display = 'none';
                            searchInput.value = item.querySelector('.asset-name').textContent.replace(/BESS|Substation|Planned/g, '').trim();
                        });
                    });
                } else {
                    suggestionsDiv.innerHTML = '<div class="suggestion-item">No results found</div>';
                    suggestionsDiv.style.display = 'block';
                }
            });

            // Close suggestions when clicking outside
            document.addEventListener('click', function(e) {
                if (!searchInput.contains(e.target) && !suggestionsDiv.contains(e.target)) {
                    suggestionsDiv.style.display = 'none';
                }
            });
        }
    };

    // Export to global namespace
    global.Search = Search;

    // Expose to window
    window.setupSearch = Search.setupSearch;

})(window);
