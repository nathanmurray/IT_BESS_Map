/**
 * Configuration constants for the Italy BESS Market Tracker
 */
(function(global) {
    'use strict';

    const AppConfig = {
        // Italian voltage colors for substations
        voltageColors: {
            '380kV': '#dc3545',
            '220kV': '#fd7e14',
            '150kV': '#ffc107',
            '132kV': '#28a745'
        },

        // Transmission line colors by voltage (kV)
        lineColors: {
            '500': '#9c27b0',  // Purple for HVDC/UHV
            '400': '#dc3545',  // Red for 400kV (same as 380kV)
            '380': '#dc3545',  // Red for 380kV
            '320': '#dc3545',  // Red for 320kV HVDC
            '225': '#fd7e14',  // Orange for 225kV (French standard)
            '220': '#fd7e14',  // Orange for 220kV
            '200': '#fd7e14',  // Orange for 200kV HVDC
            '150': '#ffc107',
            '132': '#28a745'
        },

        // BESS status colors
        bessStatusColors: {
            'operational': '#00bcd4',     // Cyan for operating
            'construction': '#ff9800',    // Orange for under construction
            'approved': '#4caf50',        // Green for MASE approved
            'grid_requested': '#7c4dff',  // Purple for TERNA applications
            'inferred': '#795548',        // Brown for news-inferred
            'other': '#9e9e9e'
        },

        // TERNA market zones with approximate boundaries
        ternaZones: {
            'Nord': { color: '#2196F3', label: 'Northern Italy' },
            'Centro-Nord': { color: '#3F51B5', label: 'Central-North' },
            'Centro-Sud': { color: '#673AB7', label: 'Central-South' },
            'Sud': { color: '#9C27B0', label: 'Southern Italy' },
            'Sicilia': { color: '#E91E63', label: 'Sicily' },
            'Sardegna': { color: '#F44336', label: 'Sardinia' }
        },

        // Revenue assumptions (EUR/MW/year or EUR/MWh/year)
        revenueAssumptions: {
            cmPrice: 47000,          // EUR/MW/year Capacity Market
            macsePrice: 13000,       // EUR/MWh/year MACSE (avg auction price)
            msdUpside: 15000,        // EUR/MW/year MSD ancillary services estimate
            arbitrageUpside: 8000    // EUR/MW/year day-ahead arbitrage estimate
        },

        // Zone revenue multipliers (based on congestion, spreads, competition)
        zoneMultipliers: {
            'Nord': 0.92,        // Competitive, lower spreads
            'Centro-Nord': 0.95, // Moderate competition
            'Centro-Sud': 1.00,  // Baseline
            'Sud': 1.05,         // Higher prices
            'Sicilia': 1.15,     // Island premium, congestion
            'Sardegna': 1.12     // Island premium
        },

        // CAPEX estimates by duration (EUR/MW)
        capexByDuration: {
            2: 400000,   // €400k/MW for 2h
            4: 560000,   // €560k/MW for 4h
            6: 720000    // €720k/MW for 6h+
        },

        // Financial assumptions for investment metrics
        financialAssumptions: {
            opexPerMW: 8000,     // EUR/MW/year operating costs
            degradation: 0.025,  // 2.5%/year
            discountRate: 0.08,  // 8% discount rate
            projectLife: 20      // 20 years
        },

        // Map defaults
        mapDefaults: {
            center: [42.5, 12.5],
            zoom: 6
        }
    };

    // Export to global namespace
    global.AppConfig = AppConfig;

})(window);
