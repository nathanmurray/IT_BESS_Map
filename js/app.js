/**
 * Main application initialization for the Italy BESS Market Tracker
 */
(function(global) {
    'use strict';

    const { AppState, MapInit, MapLines, MapSubstations, MapBess, Search, UIControls, Filters } = global;

    const App = {
        /**
         * Initialize the application
         */
        init: function() {
            // Initialize map
            MapInit.init();

            // Setup UI event handlers
            UIControls.setupEventHandlers();

            // Load transmission lines data (but don't display - checkbox unchecked by default)
            MapLines.loadTransmissionLines(false);

            // Load substations data (but don't display - checkbox unchecked by default)
            fetch('processed_data/substations.json')
                .then(function(response) {
                    return response.json();
                })
                .then(function(data) {
                    AppState.substationsData = data;
                    // Don't display substations by default (checkbox unchecked)
                    // They will be displayed when user checks the checkbox
                    Search.setupSearch();
                })
                .catch(function(error) {
                    console.error('Error loading substations:', error);
                });

            // Load BESS data and market data
            Promise.all([
                fetch('processed_data/bess.json?v=' + Date.now()).then(function(r) { return r.json(); }).catch(function() { return []; }),
                fetch('processed_data/market-data.json').then(function(r) { return r.json(); }).catch(function() { return {}; })
            ]).then(function(results) {
                var bessJson = results[0];
                var marketJson = results[1];

                AppState.bessData = bessJson;
                AppState.marketData = marketJson;

                if (AppState.bessData.length > 0) {
                    MapBess.displayBess(AppState.bessData);
                    Filters.updateMarketStats();
                    console.log('Loaded BESS assets:', AppState.bessData.length);
                }
            }).catch(function(error) {
                console.log('BESS data not loaded:', error.message);
            });
        }
    };

    // Export to global namespace
    global.App = App;

    // Initialize when DOM is ready
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', App.init);
    } else {
        App.init();
    }

})(window);
