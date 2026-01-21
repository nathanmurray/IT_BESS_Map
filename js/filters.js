/**
 * Filtering functions for the Italy BESS Market Tracker
 */
(function(global) {
    'use strict';

    const { AppState } = global;

    const Filters = {
        /**
         * Get filtered BESS assets based on current filter settings
         * @returns {Array} Filtered BESS assets
         */
        getFilteredBess: function() {
            let filtered = AppState.bessData;

            // Status filter - read directly from button states (always in sync)
            var allBtn = document.querySelector('.bess-filter[data-bess-filter="all"]');
            var isAllActive = allBtn && allBtn.classList.contains('active');

            if (!isAllActive) {
                // Get active status buttons
                var activeStatuses = [];
                document.querySelectorAll('.bess-filter:not([data-bess-filter="all"])').forEach(function(btn) {
                    if (btn.classList.contains('active')) {
                        activeStatuses.push(btn.dataset.bessFilter);
                    }
                });

                // Filter to only show active statuses
                if (activeStatuses.length > 0) {
                    filtered = filtered.filter(function(a) {
                        return activeStatuses.indexOf(a.status) !== -1;
                    });
                }
            }

            // Capacity filter
            if (AppState.currentCapFilter !== 'all') {
                if (AppState.currentCapFilter === '50-100') {
                    filtered = filtered.filter(function(a) {
                        return a.capacity >= 50 && a.capacity < 100;
                    });
                } else if (AppState.currentCapFilter === '100-200') {
                    filtered = filtered.filter(function(a) {
                        return a.capacity >= 100 && a.capacity < 200;
                    });
                } else if (AppState.currentCapFilter === '200+') {
                    filtered = filtered.filter(function(a) {
                        return a.capacity >= 200;
                    });
                }
            }

            // Contract filters
            if (AppState.macseOnlyFilter) {
                filtered = filtered.filter(function(a) {
                    return a.hasMacse;
                });
            }
            if (AppState.cmOnlyFilter) {
                filtered = filtered.filter(function(a) {
                    return a.hasCm;
                });
            }
            if (AppState.tollOnlyFilter) {
                filtered = filtered.filter(function(a) {
                    return a.hasToll;
                });
            }
            if (AppState.brownfieldOnlyFilter) {
                filtered = filtered.filter(function(a) {
                    return a.isBrownfield;
                });
            }

            return filtered;
        },

        /**
         * Toggle BESS status filter (multi-select)
         * @param {string} status - Status to toggle ('all' clears selection)
         */
        filterBess: function(status) {
            if (status === 'all') {
                // Clear all selections (show all)
                AppState.currentBessFilters.clear();
            } else {
                // Toggle the status in the set
                if (AppState.currentBessFilters.has(status)) {
                    AppState.currentBessFilters.delete(status);
                } else {
                    AppState.currentBessFilters.add(status);
                }
            }
            if (document.getElementById('toggle-bess').checked) {
                global.MapBess.displayBess(AppState.bessData);
            }
        },

        /**
         * Update market statistics panel
         */
        updateMarketStats: function() {
            const visibleBess = Filters.getFilteredBess();

            const totalCapacity = visibleBess.reduce(function(sum, a) {
                return sum + (a.capacity || 0);
            }, 0);

            const operationalCapacity = visibleBess.filter(function(a) {
                return a.status === 'operational';
            }).reduce(function(sum, a) {
                return sum + (a.capacity || 0);
            }, 0);

            const macseCapacity = visibleBess.filter(function(a) {
                return a.hasMacse;
            }).reduce(function(sum, a) {
                return sum + (a.capacity || 0);
            }, 0);

            const cmCapacity = visibleBess.filter(function(a) {
                return a.hasCm;
            }).reduce(function(sum, a) {
                return sum + (a.capacity || 0);
            }, 0);

            document.getElementById('stat-total-capacity').textContent = Math.round(totalCapacity) + ' MW';
            document.getElementById('stat-operational').textContent = Math.round(operationalCapacity) + ' MW';
            document.getElementById('stat-macse').textContent = Math.round(macseCapacity) + ' MW';
            document.getElementById('stat-cm').textContent = Math.round(cmCapacity) + ' MW';
        }
    };

    // Export to global namespace
    global.Filters = Filters;

    // Expose key functions to window
    window.getFilteredBess = Filters.getFilteredBess;
    window.filterBess = Filters.filterBess;
    window.updateMarketStats = Filters.updateMarketStats;

})(window);
