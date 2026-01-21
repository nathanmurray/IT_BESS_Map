/**
 * Economic and financial calculation functions for the Italy BESS Market Tracker
 */
(function(global) {
    'use strict';

    const { AppConfig } = global;

    const Economics = {
        /**
         * Calculate revenue estimate for a BESS asset
         * @param {Object} asset - BESS asset data
         * @returns {Object} Revenue breakdown
         */
        calculateRevenueEstimate: function(asset) {
            const capacity = asset.capacity || 0;
            const duration = asset.duration || 4; // Default 4-hour duration
            const energyCapacity = capacity * duration;
            const zone = asset.ternaZone || 'Centro-Sud';
            const multiplier = AppConfig.zoneMultipliers[zone] || 1.0;
            const assumptions = AppConfig.revenueAssumptions;

            // Contracted revenue (fixed)
            const cmRevenue = asset.hasCm ? capacity * assumptions.cmPrice : 0;
            const macseRevenue = asset.hasMacse ? energyCapacity * assumptions.macsePrice : 0;

            // Private toll revenue (if applicable)
            let tollRevenue = 0;
            if (asset.hasToll) {
                // Estimate toll at 80% of MACSE equivalent value
                tollRevenue = energyCapacity * assumptions.macsePrice * 0.8;
            }

            // Merchant revenue (zone-adjusted)
            const msdRevenue = capacity * assumptions.msdUpside * 0.5 * multiplier;
            const arbitrageRevenue = capacity * assumptions.arbitrageUpside * 0.35 * multiplier;

            // Sum contracted vs merchant
            const contracted = cmRevenue + macseRevenue + tollRevenue;
            const merchant = msdRevenue + arbitrageRevenue;
            const total = contracted + merchant;

            return {
                cm: cmRevenue,
                macse: macseRevenue,
                toll: tollRevenue,
                msd: msdRevenue,
                arbitrage: arbitrageRevenue,
                contracted: contracted,
                merchant: merchant,
                total: total,
                contractedPct: total > 0 ? (contracted / total * 100) : 0,
                zoneMultiplier: multiplier
            };
        },

        /**
         * Calculate CAPEX estimate for a BESS asset
         * @param {Object} asset - BESS asset data
         * @returns {number} Estimated CAPEX in EUR
         */
        calculateCapex: function(asset) {
            const capacity = asset.capacity || 0;
            const duration = asset.duration || 4;

            // Determine CAPEX per MW based on duration
            let capexPerMW;
            if (duration <= 2) {
                capexPerMW = AppConfig.capexByDuration[2];
            } else if (duration <= 4) {
                capexPerMW = AppConfig.capexByDuration[4];
            } else {
                capexPerMW = AppConfig.capexByDuration[6];
            }

            return capacity * capexPerMW;
        },

        /**
         * Calculate investment metrics for a BESS asset
         * @param {Object} asset - BESS asset data
         * @returns {Object} Investment metrics
         */
        calculateInvestmentMetrics: function(asset) {
            const revenue = Economics.calculateRevenueEstimate(asset);
            const capex = Economics.calculateCapex(asset);
            const capacity = asset.capacity || 0;
            const financial = AppConfig.financialAssumptions;
            const opex = capacity * financial.opexPerMW;

            // Net annual cash flow (Year 1, before degradation)
            const netCashFlow = revenue.total - opex;

            // Simple payback (years)
            const paybackYears = capex > 0 && netCashFlow > 0 ? capex / netCashFlow : null;

            // Simple IRR approximation (assuming 20-year project life with degradation)
            // Using average cash flow over project life
            const avgDegradation = Math.pow(1 - financial.degradation, financial.projectLife / 2);
            const avgNetCashFlow = netCashFlow * avgDegradation;
            const totalCashFlows = avgNetCashFlow * financial.projectLife;
            const simpleReturn = capex > 0 ? (totalCashFlows - capex) / capex : 0;

            return {
                capex: capex,
                opex: opex,
                netCashFlow: netCashFlow,
                paybackYears: paybackYears,
                totalReturn: simpleReturn,
                capexPerMW: capex / (capacity || 1)
            };
        },

        /**
         * Format currency value for display
         * @param {number} value - Value in EUR
         * @param {string} unit - 'M' for millions, 'k' for thousands
         * @returns {string} Formatted string
         */
        formatCurrency: function(value, unit) {
            if (unit === 'M') {
                return '€' + (value / 1000000).toFixed(1) + 'M';
            } else if (unit === 'k') {
                return '€' + (value / 1000).toFixed(0) + 'k';
            }
            return '€' + value.toFixed(0);
        }
    };

    // Export to global namespace
    global.Economics = Economics;

    // Expose key functions to window for inline handlers
    window.calculateRevenueEstimate = Economics.calculateRevenueEstimate;
    window.calculateCapex = Economics.calculateCapex;
    window.calculateInvestmentMetrics = Economics.calculateInvestmentMetrics;

})(window);
