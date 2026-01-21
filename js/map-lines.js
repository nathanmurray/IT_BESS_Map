/**
 * Transmission line display functions for the Italy BESS Market Tracker
 */
(function(global) {
    'use strict';

    const { AppConfig, AppState } = global;

    const MapLines = {
        /**
         * Load and optionally display transmission lines
         * @param {boolean} display - Whether to display lines on map (default: true)
         */
        loadTransmissionLines: function(display) {
            if (display === undefined) display = true;
            return fetch('processed_data/transmission-lines.geojson')
                .then(function(response) {
                    return response.json();
                })
                .then(function(data) {
                    AppState.transmissionLayer = L.geoJSON(data, {
                        style: function(feature) {
                            const voltage = feature.properties.voltage || '380';
                            const color = AppConfig.lineColors[voltage] || '#dc3545';
                            return {
                                color: color,
                                weight: 2,
                                opacity: 0.8
                            };
                        },
                        onEachFeature: function(feature, layer) {
                            const props = feature.properties;
                            const voltage = props.voltage || 'Unknown';
                            const name = props.name || 'Transmission Line';

                            const popupContent =
                                '<div class="popup-title">' + name + '</div>' +
                                '<div class="popup-detail"><strong>Operator:</strong> ' + (props.operator || 'TERNA') + '</div>' +
                                '<div class="popup-voltage">' + voltage + 'kV Transmission Line</div>';
                            layer.bindPopup(popupContent);
                        }
                    });
                    // Only add to map if display is true
                    if (display) {
                        AppState.transmissionLayer.addTo(AppState.map);
                    }
                    console.log('Loaded transmission lines:', data.features.length);
                    return AppState.transmissionLayer;
                })
                .catch(function(error) {
                    console.log('Transmission lines not loaded:', error.message);
                    return null;
                });
        },

        /**
         * Toggle transmission line visibility
         * @param {boolean} show - Whether to show lines
         */
        toggleLines: function(show) {
            if (AppState.transmissionLayer) {
                if (show) {
                    AppState.transmissionLayer.addTo(AppState.map);
                } else {
                    AppState.map.removeLayer(AppState.transmissionLayer);
                }
            }
        }
    };

    // Export to global namespace
    global.MapLines = MapLines;

})(window);
