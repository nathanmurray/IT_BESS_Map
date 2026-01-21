/**
 * Map initialization for the Italy BESS Market Tracker
 */
(function(global) {
    'use strict';

    const { AppConfig, AppState, Utils, Icons } = global;

    const MapInit = {
        /**
         * Initialize the Leaflet map
         */
        init: function() {
            // Initialize the map centered on Italy
            AppState.map = L.map('map').setView(AppConfig.mapDefaults.center, AppConfig.mapDefaults.zoom);

            // Define base map layers
            const osmDetailed = L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
                attribution: '&copy; OpenStreetMap contributors',
                maxZoom: 18
            });

            const cartoLight = L.tileLayer('https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png', {
                attribution: '&copy; OpenStreetMap contributors, &copy; CARTO',
                maxZoom: 19
            });

            const cartoVoyager = L.tileLayer('https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png', {
                attribution: '&copy; OpenStreetMap contributors, &copy; CARTO',
                maxZoom: 19
            });

            const esriSatellite = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {
                attribution: '&copy; Esri, Maxar, Earthstar Geographics',
                maxZoom: 18
            });

            // Add default layer
            cartoLight.addTo(AppState.map);

            // Layer control
            const baseMaps = {
                "Simple": cartoLight,
                "Detailed (OSM)": osmDetailed,
                "Voyager": cartoVoyager,
                "Satellite": esriSatellite
            };

            L.control.layers(baseMaps, null, { position: 'topright' }).addTo(AppState.map);

            // Setup zoom change handler
            AppState.map.on('zoomend', MapInit.updateMarkerSizes);

            // Also expose map to window for inline onclick handlers
            window.map = AppState.map;
        },

        /**
         * Update all marker sizes when zoom changes
         */
        updateMarkerSizes: function() {
            const zoom = AppState.map.getZoom();
            const radius = Utils.getMarkerRadius(zoom);
            const bessSize = Utils.getBessMarkerSize(zoom);
            const weight = radius > 5 ? 2 : 1;

            // Update substation markers
            AppState.markers.forEach(function(marker) {
                marker.setRadius(radius);
                marker.setStyle({ weight: weight });
            });

            // Update BESS markers
            AppState.bessMarkers.forEach(function(marker) {
                if (marker.bessData) {
                    const color = AppConfig.bessStatusColors[marker.bessData.status] || AppConfig.bessStatusColors['other'];
                    marker.setIcon(Icons.createDiamondIcon(color, bessSize, marker.bessData));
                }
            });

            // Update planned substation marker sizes
            AppState.plannedSubstationMarkers.forEach(function(marker) {
                marker.setRadius(radius);
            });
        }
    };

    // Export to global namespace
    global.MapInit = MapInit;

})(window);
