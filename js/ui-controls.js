/**
 * UI controls and event handlers for the Italy BESS Market Tracker
 */
(function(global) {
    'use strict';

    const { AppState, MapSubstations, MapLines, MapBess, MapZones, MapPlanned, Filters } = global;

    const UIControls = {
        /**
         * Setup all UI event handlers
         */
        setupEventHandlers: function() {
            // Toggle transmission lines
            document.getElementById('toggle-lines').addEventListener('change', function() {
                MapLines.toggleLines(this.checked);
            });

            // Toggle market zones
            document.getElementById('toggle-zones').addEventListener('change', function() {
                var checkbox = this;
                var zoneInfoPanel = document.getElementById('zone-info');

                if (checkbox.checked) {
                    if (AppState.zoneLayer) {
                        AppState.zoneLayer.addTo(AppState.map);
                        AppState.zoneLayer.bringToBack();
                    } else {
                        checkbox.disabled = true;
                        checkbox.parentElement.style.opacity = '0.6';

                        MapZones.loadZoneBoundaries()
                            .then(function(layer) {
                                layer.addTo(AppState.map);
                                layer.bringToBack();
                                checkbox.disabled = false;
                                checkbox.parentElement.style.opacity = '1';
                            })
                            .catch(function() {
                                checkbox.checked = false;
                                checkbox.disabled = false;
                                checkbox.parentElement.style.opacity = '1';
                            });
                    }
                } else {
                    if (AppState.zoneLayer) {
                        AppState.map.removeLayer(AppState.zoneLayer);
                    }
                    zoneInfoPanel.style.display = 'none';
                }
            });

            // Substation filter functionality
            document.querySelectorAll('.filter-btn:not(.bess-filter):not(.cap-filter)').forEach(function(btn) {
                btn.addEventListener('click', function() {
                    document.querySelectorAll('.filter-btn:not(.bess-filter):not(.cap-filter)').forEach(function(b) {
                        b.classList.remove('active');
                    });
                    btn.classList.add('active');

                    var filter = btn.dataset.filter;

                    if (filter === 'all') {
                        MapSubstations.displaySubstations(AppState.substationsData);
                    } else {
                        var filtered = AppState.substationsData.filter(function(station) {
                            return station.voltage === filter;
                        });
                        MapSubstations.displaySubstations(filtered);
                    }
                });
            });

            // Toggle BESS visibility
            document.getElementById('toggle-bess').addEventListener('change', function() {
                if (this.checked) {
                    MapBess.displayBess(AppState.bessData);
                } else {
                    AppState.bessMarkers.forEach(function(marker) {
                        AppState.map.removeLayer(marker);
                    });
                    AppState.bessMarkers = [];
                }
            });

            // BESS status filter functionality (multi-select)
            document.querySelectorAll('.bess-filter').forEach(function(btn) {
                btn.addEventListener('click', function() {
                    var filter = btn.dataset.bessFilter;
                    var allBtn = document.querySelector('.bess-filter[data-bess-filter="all"]');

                    if (filter === 'all') {
                        // "All" clears other selections
                        document.querySelectorAll('.bess-filter').forEach(function(b) {
                            b.classList.remove('active');
                        });
                        allBtn.classList.add('active');
                    } else {
                        // Toggle this filter button
                        btn.classList.toggle('active');
                        allBtn.classList.remove('active');

                        // If nothing selected, reactivate "All"
                        var anyActive = document.querySelector('.bess-filter.active:not([data-bess-filter="all"])');
                        if (!anyActive) {
                            allBtn.classList.add('active');
                        }
                    }

                    // Refresh display (filter reads button states directly)
                    if (document.getElementById('toggle-bess').checked) {
                        MapBess.displayBess(AppState.bessData);
                    }
                    Filters.updateMarketStats();
                });
            });

            // Capacity filter functionality
            document.querySelectorAll('.cap-filter').forEach(function(btn) {
                btn.addEventListener('click', function() {
                    document.querySelectorAll('.cap-filter').forEach(function(b) {
                        b.classList.remove('active');
                    });
                    btn.classList.add('active');
                    AppState.currentCapFilter = btn.dataset.capFilter;
                    if (document.getElementById('toggle-bess').checked) {
                        MapBess.displayBess(AppState.bessData);
                    }
                });
            });

            // Contract filters
            document.getElementById('toggle-macse-only').addEventListener('change', function() {
                AppState.macseOnlyFilter = this.checked;
                if (document.getElementById('toggle-bess').checked) {
                    MapBess.displayBess(AppState.bessData);
                }
            });

            document.getElementById('toggle-cm-only').addEventListener('change', function() {
                AppState.cmOnlyFilter = this.checked;
                if (document.getElementById('toggle-bess').checked) {
                    MapBess.displayBess(AppState.bessData);
                }
            });

            document.getElementById('toggle-toll-only').addEventListener('change', function() {
                AppState.tollOnlyFilter = this.checked;
                if (document.getElementById('toggle-bess').checked) {
                    MapBess.displayBess(AppState.bessData);
                }
            });

            document.getElementById('toggle-brownfield-only').addEventListener('change', function() {
                AppState.brownfieldOnlyFilter = this.checked;
                if (document.getElementById('toggle-bess').checked) {
                    MapBess.displayBess(AppState.bessData);
                }
            });

            // Revenue estimates toggle
            document.getElementById('toggle-revenue').addEventListener('change', function() {
                AppState.showRevenueEstimates = this.checked;
                if (document.getElementById('toggle-bess').checked) {
                    MapBess.displayBess(AppState.bessData);
                }
            });

            // Planned infrastructure toggle
            document.getElementById('toggle-planned').addEventListener('change', function() {
                MapPlanned.togglePlannedInfrastructure(this.checked);
            });

            // Toggle substations visibility
            document.getElementById('toggle-substations').addEventListener('change', function() {
                if (this.checked) {
                    var activeBtn = document.querySelector('.filter-btn:not(.bess-filter):not(.cap-filter).active');
                    var filter = activeBtn ? activeBtn.dataset.filter : 'all';
                    if (filter === 'all') {
                        MapSubstations.displaySubstations(AppState.substationsData);
                    } else {
                        var filtered = AppState.substationsData.filter(function(station) {
                            return station.voltage === filter;
                        });
                        MapSubstations.displaySubstations(filtered);
                    }
                } else {
                    AppState.markers.forEach(function(marker) {
                        AppState.map.removeLayer(marker);
                    });
                    AppState.markers = [];
                }
            });

            // Options dropdown toggle
            document.addEventListener('click', function(e) {
                if (!e.target.closest('.options-dropdown')) {
                    document.getElementById('options-panel').classList.remove('open');
                }
            });

            // Hide zone info when mouse leaves map
            document.getElementById('map').addEventListener('mouseleave', function() {
                document.getElementById('zone-info').style.display = 'none';
            });
        },

        /**
         * Toggle options dropdown
         * @param {Event} event - Click event
         */
        toggleOptions: function(event) {
            event.stopPropagation();
            document.getElementById('options-panel').classList.toggle('open');
        }
    };

    // Export to global namespace
    global.UIControls = UIControls;

    // Expose to window
    window.toggleOptions = UIControls.toggleOptions;

})(window);
