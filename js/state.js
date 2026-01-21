/**
 * Global application state for the Italy BESS Market Tracker
 */
(function(global) {
    'use strict';

    const AppState = {
        // Leaflet map instance
        map: null,

        // Data stores
        substationsData: [],
        bessData: [],
        marketData: {},
        plannedData: { substations: [], transmissionLines: [] },

        // Marker arrays
        markers: [],
        bessMarkers: [],
        plannedSubstationMarkers: [],

        // Layer references
        transmissionLayer: null,
        zoneLayer: null,
        plannedLineLayer: null,

        // Zone state
        zoneDataLoaded: false,
        zoneClickTimeout: null,

        // Filter state
        currentBessFilters: new Set(),  // Synced from button states in UIControls.syncBessFilterState()
        currentCapFilter: 'all',
        macseOnlyFilter: false,
        cmOnlyFilter: false,
        tollOnlyFilter: false,
        brownfieldOnlyFilter: false,
        showRevenueEstimates: false,

        // Comparison selection state
        selectedForComparison: new Set()
    };

    // Export to global namespace
    global.AppState = AppState;

    // Also expose selectedForComparison to window for popup onclick handlers
    window.selectedForComparison = AppState.selectedForComparison;

})(window);
