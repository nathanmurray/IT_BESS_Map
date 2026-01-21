/**
 * Utility functions for the Italy BESS Market Tracker
 */
(function(global) {
    'use strict';

    const { AppState } = global;

    const Utils = {
        /**
         * Calculate marker radius based on zoom level
         * @param {number} zoom - Current map zoom level
         * @returns {number} Marker radius in pixels
         */
        getMarkerRadius: function(zoom) {
            if (zoom <= 5) return 3;
            if (zoom >= 12) return 10;
            return 3 + (zoom - 5) * 1;
        },

        /**
         * Calculate BESS marker size based on zoom level
         * @param {number} zoom - Current map zoom level
         * @returns {number} Marker size in pixels
         */
        getBessMarkerSize: function(zoom) {
            if (zoom <= 5) return 8;
            if (zoom >= 12) return 18;
            return 8 + (zoom - 5) * 1.4;
        },

        /**
         * Calculate distance between two coordinates in km (Haversine formula)
         * @param {number} lat1 - Latitude of first point
         * @param {number} lng1 - Longitude of first point
         * @param {number} lat2 - Latitude of second point
         * @param {number} lng2 - Longitude of second point
         * @returns {number} Distance in kilometers
         */
        calculateDistance: function(lat1, lng1, lat2, lng2) {
            const R = 6371; // Earth's radius in km
            const dLat = (lat2 - lat1) * Math.PI / 180;
            const dLng = (lng2 - lng1) * Math.PI / 180;
            const a = Math.sin(dLat/2) * Math.sin(dLat/2) +
                      Math.cos(lat1 * Math.PI / 180) * Math.cos(lat2 * Math.PI / 180) *
                      Math.sin(dLng/2) * Math.sin(dLng/2);
            const c = 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1-a));
            return R * c;
        },

        /**
         * Find nearest 380kV substation to a given location
         * @param {number} lat - Latitude
         * @param {number} lng - Longitude
         * @returns {Object|null} Nearest substation info or null
         */
        findNearest380kVSubstation: function(lat, lng) {
            if (!AppState.substationsData || AppState.substationsData.length === 0) return null;

            // Filter for 380kV substations only
            const hv380Substations = AppState.substationsData.filter(function(sub) {
                const voltage = sub.voltage || '';
                return voltage.includes('380');
            });

            if (hv380Substations.length === 0) return null;

            let nearest = null;
            let minDistance = Infinity;

            hv380Substations.forEach(function(sub) {
                const distance = Utils.calculateDistance(lat, lng, sub.lat, sub.lng);
                if (distance < minDistance) {
                    minDistance = distance;
                    nearest = sub;
                }
            });

            return nearest ? {
                name: nearest.name,
                distance: minDistance,
                voltage: nearest.voltage,
                operator: nearest.operator,
                lat: nearest.lat,
                lng: nearest.lng
            } : null;
        }
    };

    // Export to global namespace
    global.Utils = Utils;

})(window);
