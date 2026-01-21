#!/usr/bin/env python3
"""
Merge Italian regional boundaries into TERNA market zones.

Reads regions.geojson (20 regions) and produces zones.geojson (6 zones)
by merging regions that share the same ternaZone using shapely.ops.unary_union.

TERNA Zones:
- Nord: Piemonte, Valle d'Aosta, Lombardia, Trentino-Alto Adige, Veneto,
        Friuli Venezia Giulia, Liguria, Emilia-Romagna
- Centro-Nord: Toscana, Umbria, Marche
- Centro-Sud: Lazio, Abruzzo, Molise
- Sud: Campania, Puglia, Basilicata, Calabria
- Sicilia: Sicilia
- Sardegna: Sardegna
"""

import json
from pathlib import Path
from collections import defaultdict

try:
    from shapely.geometry import shape, mapping
    from shapely.ops import unary_union
except ImportError:
    print("Error: shapely is required. Install with: pip install shapely")
    exit(1)

# Zone colors for map display
ZONE_COLORS = {
    "Nord": "#2196F3",
    "Centro-Nord": "#3F51B5",
    "Centro-Sud": "#673AB7",
    "Sud": "#9C27B0",
    "Sicilia": "#E91E63",
    "Sardegna": "#F44336",
}

# Zone display order (north to south)
ZONE_ORDER = ["Nord", "Centro-Nord", "Centro-Sud", "Sud", "Sicilia", "Sardegna"]


def load_regions(input_path):
    """Load regional GeoJSON file."""
    print(f"Loading regions from {input_path}")
    with open(input_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    print(f"  Loaded {len(data['features'])} regions")
    return data


def group_regions_by_zone(geojson):
    """Group region features by their TERNA zone."""
    zones = defaultdict(list)

    for feature in geojson["features"]:
        zone = feature["properties"].get("ternaZone")
        region_name = feature["properties"].get("name", "Unknown")

        if not zone:
            print(f"  Warning: Region '{region_name}' has no ternaZone, skipping")
            continue

        zones[zone].append(feature)

    return zones


def merge_zone_geometries(zone_features):
    """Merge multiple region geometries into a single zone geometry."""
    # Convert GeoJSON geometries to shapely shapes
    shapes = []
    for feature in zone_features:
        try:
            geom = shape(feature["geometry"])
            if geom.is_valid:
                shapes.append(geom)
            else:
                # Try to fix invalid geometry
                geom = geom.buffer(0)
                if geom.is_valid:
                    shapes.append(geom)
                else:
                    region_name = feature["properties"].get("name", "Unknown")
                    print(f"  Warning: Invalid geometry for '{region_name}', skipping")
        except Exception as e:
            region_name = feature["properties"].get("name", "Unknown")
            print(f"  Error processing geometry for '{region_name}': {e}")

    if not shapes:
        return None

    # Merge all shapes into one
    merged = unary_union(shapes)

    return mapping(merged)


def build_zone_features(zones_grouped):
    """Build GeoJSON features for each TERNA zone."""
    features = []

    for zone_name in ZONE_ORDER:
        if zone_name not in zones_grouped:
            print(f"  Warning: No regions found for zone '{zone_name}'")
            continue

        zone_features = zones_grouped[zone_name]
        region_names = [f["properties"]["name"] for f in zone_features]

        print(f"  Merging {zone_name}: {', '.join(region_names)}")

        # Merge geometries
        merged_geometry = merge_zone_geometries(zone_features)

        if merged_geometry is None:
            print(f"  Error: Could not merge geometries for '{zone_name}'")
            continue

        # Create zone feature
        feature = {
            "type": "Feature",
            "properties": {
                "name": zone_name,
                "color": ZONE_COLORS.get(zone_name, "#999999"),
                "regions": region_names,
            },
            "geometry": merged_geometry,
        }

        features.append(feature)

    return features


def main():
    # Paths
    script_dir = Path(__file__).parent
    project_root = script_dir.parent
    input_path = project_root / "processed_data" / "regions.geojson"
    output_path = project_root / "processed_data" / "zones.geojson"

    # Load regions
    regions_geojson = load_regions(input_path)

    # Group by zone
    print("\nGrouping regions by TERNA zone...")
    zones_grouped = group_regions_by_zone(regions_geojson)

    # Verify all zones are present
    missing_zones = set(ZONE_ORDER) - set(zones_grouped.keys())
    if missing_zones:
        print(f"  Warning: Missing zones: {missing_zones}")

    # Build zone features
    print("\nMerging zone geometries...")
    zone_features = build_zone_features(zones_grouped)

    # Create output GeoJSON
    output = {
        "type": "FeatureCollection",
        "features": zone_features,
    }

    # Write output
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2, ensure_ascii=False)

    print(f"\nWrote {len(zone_features)} zones to {output_path}")

    # Summary
    print("\nZone summary:")
    for feature in zone_features:
        props = feature["properties"]
        print(f"  {props['name']}: {len(props['regions'])} regions")


if __name__ == "__main__":
    main()
