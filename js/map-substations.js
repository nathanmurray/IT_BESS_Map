/**
 * Substation display functions for the Italy BESS Market Tracker
 */
(function(global) {
    'use strict';

    const { AppConfig, AppState, Utils } = global;

    const MapSubstations = {
        /**
         * Display substations on map
         * @param {Array} substations - Array of substation data
         */
        displaySubstations: function(substations) {
            // Remove existing markers
            AppState.markers.forEach(function(marker) {
                AppState.map.removeLayer(marker);
            });
            AppState.markers = [];

            const radius = Utils.getMarkerRadius(AppState.map.getZoom());

            substations.forEach(function(station) {
                const color = AppConfig.voltageColors[station.voltage] || '#6c757d';

                const marker = L.circleMarker([station.lat, station.lng], {
                    radius: radius,
                    fillColor: color,
                    color: '#333',
                    weight: radius > 5 ? 2 : 1,
                    opacity: 1,
                    fillOpacity: 0.8
                });

                const popupContent =
                    '<div class="popup-title">' + station.name + '</div>' +
                    '<div class="popup-detail"><strong>Type:</strong> ' + (station.type || 'Substation') + '</div>' +
                    '<div class="popup-detail"><strong>Operator:</strong> ' + (station.operator || 'TERNA') + '</div>' +
                    '<div class="popup-detail"><strong>Region:</strong> ' + (station.region || 'N/A') + '</div>' +
                    '<div class="popup-detail"><strong>TERNA Zone:</strong> ' + (station.ternaZone || 'N/A') + '</div>' +
                    '<div class="popup-voltage">' + station.voltage + '</div>';

                marker.bindPopup(popupContent);
                marker.addTo(AppState.map);
                AppState.markers.push(marker);
                marker.stationData = station;
            });
        }
    };

    // Export to global namespace
    global.MapSubstations = MapSubstations;

    // Expose to window
    window.displaySubstations = MapSubstations.displaySubstations;

})(window);
