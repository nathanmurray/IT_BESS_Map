/**
 * Icon creation functions for the Italy BESS Market Tracker
 */
(function(global) {
    'use strict';

    const { AppState, Utils } = global;

    const Icons = {
        /**
         * Create diamond icon for BESS markers
         * @param {string} color - Fill color for the diamond
         * @param {number|null} size - Icon size (optional, calculated from zoom if null)
         * @param {Object} asset - BESS asset data for determining glow effect
         * @returns {L.DivIcon} Leaflet div icon
         */
        createDiamondIcon: function(color, size, asset) {
            size = size || Utils.getBessMarkerSize(AppState.map.getZoom());
            const borderWidth = size > 12 ? 2 : 1;

            // Add glow for contracted assets
            let glowStyle = 'box-shadow: 0 1px 3px rgba(0,0,0,0.3);';
            if (asset && asset.hasMacse) {
                glowStyle = 'box-shadow: 0 0 8px 3px rgba(21, 101, 192, 0.7), 0 1px 3px rgba(0,0,0,0.3);';
            } else if (asset && asset.hasCm) {
                glowStyle = 'box-shadow: 0 0 8px 3px rgba(230, 81, 0, 0.7), 0 1px 3px rgba(0,0,0,0.3);';
            }

            return L.divIcon({
                className: 'bess-marker',
                html: '<div style="' +
                    'width: ' + size + 'px;' +
                    'height: ' + size + 'px;' +
                    'background: ' + color + ';' +
                    'border: ' + borderWidth + 'px solid #333;' +
                    'transform: rotate(45deg);' +
                    glowStyle +
                '"></div>',
                iconSize: [size, size],
                iconAnchor: [size/2, size/2],
                popupAnchor: [0, -size/2]
            });
        }
    };

    // Export to global namespace
    global.Icons = Icons;

    // Also expose createDiamondIcon directly for convenience
    global.createDiamondIcon = Icons.createDiamondIcon;

})(window);
