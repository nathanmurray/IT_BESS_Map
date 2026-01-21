/**
 * Planned infrastructure display functions for the Italy BESS Market Tracker
 */
(function(global) {
    'use strict';

    const { AppConfig, AppState, Utils } = global;

    const MapPlanned = {
        /**
         * Display planned substations on map
         * @param {Array} stations - Array of planned substation data
         */
        displayPlannedSubstations: function(stations) {
            // Remove existing planned markers
            AppState.plannedSubstationMarkers.forEach(function(marker) {
                AppState.map.removeLayer(marker);
            });
            AppState.plannedSubstationMarkers = [];

            const radius = Utils.getMarkerRadius(AppState.map.getZoom());

            stations.forEach(function(station) {
                const color = AppConfig.voltageColors[station.voltage] || '#6c757d';

                // Create dashed circle marker for planned substations
                const marker = L.circleMarker([station.lat, station.lng], {
                    radius: radius,
                    fillColor: 'transparent',
                    color: color,
                    weight: 2,
                    opacity: 1,
                    fillOpacity: 0,
                    dashArray: '5, 5'
                });

                // Status badge for popup
                const statusClass = station.status || 'planned';
                const statusLabel = station.status ? station.status.charAt(0).toUpperCase() + station.status.slice(1) : 'Planned';

                const popupContent =
                    '<div class="popup-title">' + station.name + ' <span class="status-badge ' + statusClass + '">' + statusLabel + '</span></div>' +
                    '<div class="popup-detail"><strong>Type:</strong> Planned Substation</div>' +
                    '<div class="popup-detail"><strong>Project:</strong> ' + (station.project || 'N/A') + '</div>' +
                    '<div class="popup-detail"><strong>Expected Completion:</strong> ' + (station.expectedCompletion || 'TBD') + '</div>' +
                    (station.has36kV ? '<div class="popup-detail"><strong>36kV Section:</strong> Yes (BESS/FER connections)</div>' : '') +
                    (station.notes ? '<div class="popup-detail"><strong>Notes:</strong> ' + station.notes + '</div>' : '') +
                    '<div class="popup-voltage" style="border: 2px dashed ' + color + '; background: transparent; color: ' + color + ';">' + station.voltage + ' (Planned)</div>';

                marker.bindPopup(popupContent);
                marker.addTo(AppState.map);
                AppState.plannedSubstationMarkers.push(marker);
                marker.stationData = station;
            });
        },

        /**
         * Display planned transmission lines on map
         * @param {Array} lines - Array of planned line data
         */
        displayPlannedLines: function(lines) {
            // Remove existing planned line layer
            if (AppState.plannedLineLayer) {
                AppState.map.removeLayer(AppState.plannedLineLayer);
                AppState.plannedLineLayer = null;
            }

            const features = lines.map(function(line) {
                // Convert [lat, lng] to [lng, lat] for GeoJSON
                const coordinates = line.coordinates.map(function(coord) {
                    return [coord[1], coord[0]];
                });

                return {
                    type: 'Feature',
                    properties: {
                        name: line.name,
                        type: line.type,
                        voltage: line.voltage,
                        capacity: line.capacity,
                        length: line.length,
                        status: line.status,
                        expectedCompletion: line.expectedCompletion,
                        project: line.project,
                        investment: line.investment,
                        notes: line.notes
                    },
                    geometry: {
                        type: 'LineString',
                        coordinates: coordinates
                    }
                };
            });

            const geojson = {
                type: 'FeatureCollection',
                features: features
            };

            AppState.plannedLineLayer = L.geoJSON(geojson, {
                style: function(feature) {
                    const props = feature.properties;
                    let color = '#666';

                    // Use different colors for HVDC vs AC
                    if (props.type === 'HVDC') {
                        color = '#9c27b0'; // Purple for HVDC
                    } else {
                        // AC lines use voltage-based colors
                        const voltage = props.voltage.replace('kV', '');
                        color = AppConfig.lineColors[voltage] || '#666';
                    }

                    return {
                        color: color,
                        weight: props.type === 'HVDC' ? 4 : 3,
                        opacity: 0.8,
                        dashArray: '10, 5'
                    };
                },
                onEachFeature: function(feature, layer) {
                    const props = feature.properties;

                    // Status badge
                    const statusClass = props.status || 'planned';
                    const statusLabel = props.status ? props.status.charAt(0).toUpperCase() + props.status.slice(1) : 'Planned';
                    const lineColor = props.type === 'HVDC' ? '#9c27b0' : '#666';

                    const popupContent =
                        '<div class="popup-title">' + props.name + ' <span class="status-badge ' + statusClass + '">' + statusLabel + '</span></div>' +
                        '<div class="popup-detail"><strong>Type:</strong> ' + props.type + ' Transmission Line</div>' +
                        '<div class="popup-detail"><strong>Voltage:</strong> ' + props.voltage + '</div>' +
                        (props.capacity ? '<div class="popup-detail"><strong>Capacity:</strong> ' + props.capacity + '</div>' : '') +
                        (props.length ? '<div class="popup-detail"><strong>Length:</strong> ' + props.length + '</div>' : '') +
                        '<div class="popup-detail"><strong>Project:</strong> ' + (props.project || 'N/A') + '</div>' +
                        '<div class="popup-detail"><strong>Expected Completion:</strong> ' + (props.expectedCompletion || 'TBD') + '</div>' +
                        (props.investment ? '<div class="popup-detail"><strong>Investment:</strong> ' + props.investment + '</div>' : '') +
                        (props.notes ? '<div class="popup-detail"><strong>Notes:</strong> ' + props.notes + '</div>' : '') +
                        '<div class="popup-voltage" style="border: 2px dashed ' + lineColor + '; background: transparent; color: ' + lineColor + ';">' + props.voltage + ' (Planned)</div>';

                    layer.bindPopup(popupContent);
                }
            }).addTo(AppState.map);
        },

        /**
         * Load planned infrastructure data
         * @returns {Promise} Promise resolving to planned data
         */
        loadPlannedInfrastructure: function() {
            return fetch('processed_data/planned-infrastructure.json')
                .then(function(response) {
                    return response.json();
                })
                .then(function(data) {
                    AppState.plannedData = data;
                    console.log('Loaded planned infrastructure:', data.substations.length, 'substations,', data.transmissionLines.length, 'lines');
                    return data;
                })
                .catch(function(error) {
                    console.log('Planned infrastructure not loaded:', error.message);
                    return { substations: [], transmissionLines: [] };
                });
        },

        /**
         * Toggle planned infrastructure visibility
         * @param {boolean} show - Whether to show planned infrastructure
         */
        togglePlannedInfrastructure: function(show) {
            if (show) {
                if (AppState.plannedData.substations.length === 0 && AppState.plannedData.transmissionLines.length === 0) {
                    // Load data first
                    MapPlanned.loadPlannedInfrastructure().then(function(data) {
                        MapPlanned.displayPlannedSubstations(data.substations);
                        MapPlanned.displayPlannedLines(data.transmissionLines);
                    });
                } else {
                    MapPlanned.displayPlannedSubstations(AppState.plannedData.substations);
                    MapPlanned.displayPlannedLines(AppState.plannedData.transmissionLines);
                }
                document.getElementById('legend-planned').style.display = 'flex';
            } else {
                // Hide planned infrastructure
                AppState.plannedSubstationMarkers.forEach(function(marker) {
                    AppState.map.removeLayer(marker);
                });
                AppState.plannedSubstationMarkers = [];
                if (AppState.plannedLineLayer) {
                    AppState.map.removeLayer(AppState.plannedLineLayer);
                    AppState.plannedLineLayer = null;
                }
                document.getElementById('legend-planned').style.display = 'none';
            }
        }
    };

    // Export to global namespace
    global.MapPlanned = MapPlanned;

    // Expose to window
    window.togglePlannedInfrastructure = MapPlanned.togglePlannedInfrastructure;

})(window);
