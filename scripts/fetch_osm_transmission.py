#!/usr/bin/env python3
"""
Fetch transmission line data from OpenStreetMap Overpass API.

Retrieves high-voltage (220kV+) transmission lines in Italy with full
coordinate detail from community-maintained OSM data.

Usage:
    python3 scripts/fetch_osm_transmission.py

Output:
    processed_data/transmission-lines.geojson

Data source: OpenStreetMap contributors (ODbL license)
Attribution required: "© OpenStreetMap contributors"
"""

import json
import time
from datetime import datetime
from pathlib import Path

try:
    import requests
except ImportError:
    print("requests not installed. Install with: pip install requests")
    exit(1)


# Script paths
SCRIPT_DIR = Path(__file__).parent
PROJECT_ROOT = SCRIPT_DIR.parent
OUTPUT_DIR = PROJECT_ROOT / 'processed_data'

# Overpass API endpoint (use public mirrors to avoid overloading main server)
OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]

# Italy bounding box (with small buffer)
ITALY_BBOX = {
    'south': 35.5,
    'west': 6.5,
    'north': 47.5,
    'east': 18.5
}

# Minimum voltage to fetch (in volts)
MIN_VOLTAGE = 220000


def build_overpass_query():
    """
    Build Overpass QL query for Italian high-voltage transmission lines.

    Fetches power lines and cables with voltage >= 220kV within Italy.
    Uses the Italy area boundary to get only Italian lines.
    """
    query = """
[out:json][timeout:300];
// Get Italy boundary area
area["ISO3166-1"="IT"]->.italy;

(
  // Power lines within Italy with voltage tag
  way["power"="line"]["voltage"~"[0-9]{5,}"](area.italy);

  // Power cables (underground/submarine) within Italy
  way["power"="cable"]["voltage"~"[0-9]{5,}"](area.italy);
);
out geom;
"""
    return query


def fetch_from_overpass(query, endpoint_index=0):
    """
    Execute Overpass query with retry logic across multiple endpoints.
    """
    if endpoint_index >= len(OVERPASS_ENDPOINTS):
        raise Exception("All Overpass endpoints failed")

    endpoint = OVERPASS_ENDPOINTS[endpoint_index]
    print(f"  Querying {endpoint}...")

    try:
        response = requests.post(
            endpoint,
            data={'data': query},
            headers={'Content-Type': 'application/x-www-form-urlencoded'},
            timeout=360  # 6 minute timeout for large queries
        )

        if response.status_code == 429:
            print(f"  Rate limited, waiting 60s...")
            time.sleep(60)
            return fetch_from_overpass(query, endpoint_index)

        if response.status_code == 504:
            print(f"  Timeout, trying next endpoint...")
            return fetch_from_overpass(query, endpoint_index + 1)

        response.raise_for_status()
        return response.json()

    except requests.exceptions.Timeout:
        print(f"  Request timeout, trying next endpoint...")
        return fetch_from_overpass(query, endpoint_index + 1)
    except requests.exceptions.RequestException as e:
        print(f"  Request failed: {e}")
        if endpoint_index + 1 < len(OVERPASS_ENDPOINTS):
            print(f"  Trying next endpoint...")
            time.sleep(5)
            return fetch_from_overpass(query, endpoint_index + 1)
        raise


def parse_voltage(voltage_str):
    """
    Parse voltage string and return value in kV.

    OSM uses voltage in Volts (e.g., "380000" for 380kV).
    Some entries may have multiple voltages separated by semicolons.
    """
    if not voltage_str:
        return None

    # Take first voltage if multiple are listed
    voltage_str = voltage_str.split(';')[0].strip()

    try:
        voltage_v = int(voltage_str)
        return voltage_v // 1000  # Convert to kV
    except ValueError:
        return None


def is_hvdc(properties):
    """Check if a line is HVDC based on OSM tags."""
    if properties.get('cables') == '1':
        return True
    if 'hvdc' in str(properties.get('name', '')).lower():
        return True
    if 'sapei' in str(properties.get('name', '')).lower():
        return True
    if 'sacoi' in str(properties.get('name', '')).lower():
        return True
    return False


def osm_to_geojson(osm_data):
    """
    Convert OSM Overpass response to GeoJSON FeatureCollection.
    """
    features = []
    seen_ways = set()  # Avoid duplicates

    for element in osm_data.get('elements', []):
        if element['type'] != 'way':
            continue

        way_id = element['id']
        if way_id in seen_ways:
            continue
        seen_ways.add(way_id)

        # Extract geometry
        geometry = element.get('geometry', [])
        if len(geometry) < 2:
            continue

        coordinates = [[pt['lon'], pt['lat']] for pt in geometry]

        # Extract properties
        tags = element.get('tags', {})
        voltage_kv = parse_voltage(tags.get('voltage'))

        # Skip lines below minimum voltage
        # For HVDC, accept if voltage >= 200kV (some HVDC like SACOI are 200kV)
        min_kv = MIN_VOLTAGE // 1000
        if voltage_kv is None:
            continue
        if voltage_kv < min_kv:
            # Allow slightly lower for known HVDC links
            if not (is_hvdc(tags) and voltage_kv >= 200):
                continue

        # Build feature properties
        properties = {
            'osmId': way_id,
            'name': tags.get('name', ''),
            'ref': tags.get('ref', ''),
            'voltage': str(voltage_kv) if voltage_kv else '',
            'cables': tags.get('cables', ''),
            'circuits': tags.get('circuits', ''),
            'operator': tags.get('operator', 'TERNA'),  # Default to TERNA for Italy
        }

        # Mark HVDC lines
        if is_hvdc(tags) or voltage_kv and voltage_kv >= 400:
            if 'sapei' in properties['name'].lower():
                properties['name'] = properties['name'] or 'SAPEI HVDC'
                properties['type'] = 'HVDC'
            elif 'sacoi' in properties['name'].lower():
                properties['name'] = properties['name'] or 'SACOI HVDC'
                properties['type'] = 'HVDC'
            elif tags.get('cables') == '1':
                properties['type'] = 'HVDC'

        # Determine line type from power tag
        power_type = tags.get('power', 'line')
        if power_type == 'cable':
            properties['isUnderground'] = tags.get('location') == 'underground'
            properties['isSubmarine'] = tags.get('location') == 'underwater' or tags.get('submarine') == 'yes'

        # Clean up empty properties
        properties = {k: v for k, v in properties.items() if v}

        feature = {
            'type': 'Feature',
            'properties': properties,
            'geometry': {
                'type': 'LineString',
                'coordinates': coordinates
            }
        }

        features.append(feature)

    return {
        'type': 'FeatureCollection',
        'features': features
    }


def is_in_italy(lat, lon):
    """Check if a coordinate is within Italy's approximate bounds."""
    # Italy bounds including all territories
    # Mainland: 36.6-47.1°N, 6.6-18.6°E (includes Otranto at ~18.5°E)
    # Sicily: 36.6-38.3°N, 12.4-15.7°E
    # Sardinia: 38.8-41.3°N, 8.1-9.8°E

    # Mainland Italy (including Puglia heel to Otranto)
    if 36.6 <= lat <= 47.1 and 6.6 <= lon <= 18.6:
        return True
    # Sicily
    if 36.6 <= lat <= 38.3 and 12.4 <= lon <= 15.7:
        return True
    # Sardinia
    if 38.8 <= lat <= 41.3 and 8.1 <= lon <= 9.8:
        return True
    return False


def filter_italian_lines(geojson):
    """
    Filter to keep only lines that are primarily in Italy.

    Keeps:
    - Lines where majority of waypoints are in Italy
    - Cross-border interconnectors where at least one endpoint is in Italy
    - Submarine cables connecting to Italy
    """
    filtered_features = []
    removed_count = 0

    for feature in geojson['features']:
        coords = feature['geometry']['coordinates']
        props = feature['properties']

        # Count waypoints in Italy
        in_italy_count = sum(1 for lon, lat in coords if is_in_italy(lat, lon))
        total_count = len(coords)
        italy_ratio = in_italy_count / total_count if total_count > 0 else 0

        # Check if endpoints are in Italy
        start_lon, start_lat = coords[0]
        end_lon, end_lat = coords[-1]
        start_in_italy = is_in_italy(start_lat, start_lon)
        end_in_italy = is_in_italy(end_lat, end_lon)

        # Keep if:
        # 1. Majority (>50%) of waypoints in Italy, OR
        # 2. At least one endpoint in Italy (cross-border/submarine), OR
        # 3. Is a submarine cable (likely connecting to Italy)
        is_submarine = props.get('isSubmarine', False)

        if italy_ratio > 0.5 or start_in_italy or end_in_italy or is_submarine:
            # For cross-border lines, mark them
            if italy_ratio < 1.0 and (start_in_italy or end_in_italy):
                props['isCrossBorder'] = True
            filtered_features.append(feature)
        else:
            removed_count += 1

    if removed_count > 0:
        print(f"  Filtered out {removed_count} non-Italian lines")

    geojson['features'] = filtered_features
    return geojson


def add_metadata(geojson):
    """Add metadata to the GeoJSON collection."""
    geojson['metadata'] = {
        'source': 'OpenStreetMap',
        'sourceUrl': 'https://www.openstreetmap.org',
        'license': 'Open Database License (ODbL)',
        'attribution': '© OpenStreetMap contributors',
        'lastUpdated': datetime.now().isoformat(),
        'minVoltageKv': MIN_VOLTAGE // 1000,
        'boundingBox': ITALY_BBOX
    }
    return geojson


def print_statistics(geojson):
    """Print summary statistics about the fetched data."""
    features = geojson['features']

    # Count by voltage
    voltage_counts = {}
    total_waypoints = 0
    hvdc_count = 0
    submarine_count = 0

    for f in features:
        props = f['properties']
        voltage = props.get('voltage', 'unknown')
        voltage_counts[voltage] = voltage_counts.get(voltage, 0) + 1

        coords = f['geometry']['coordinates']
        total_waypoints += len(coords)

        if props.get('type') == 'HVDC':
            hvdc_count += 1
        if props.get('isSubmarine'):
            submarine_count += 1

    print(f"\n  Summary:")
    print(f"    Total lines: {len(features)}")
    print(f"    Total waypoints: {total_waypoints}")
    print(f"    Average waypoints per line: {total_waypoints / len(features):.1f}" if features else "    No features")
    print(f"    HVDC links: {hvdc_count}")
    print(f"    Submarine cables: {submarine_count}")
    print(f"\n  By voltage (kV):")
    for voltage in sorted(voltage_counts.keys(), key=lambda x: int(x) if x.isdigit() else 0, reverse=True):
        print(f"    {voltage}kV: {voltage_counts[voltage]} lines")


def main():
    print("Fetching transmission lines from OpenStreetMap...")

    # Ensure output directory exists
    OUTPUT_DIR.mkdir(exist_ok=True)

    # Build and execute query
    print("\n  Building Overpass query for Italian HV lines (220kV+)...")
    query = build_overpass_query()

    print("  Fetching data (this may take a few minutes)...")
    osm_data = fetch_from_overpass(query)

    element_count = len(osm_data.get('elements', []))
    print(f"  Received {element_count} elements from OSM")

    # Convert to GeoJSON
    print("\n  Converting to GeoJSON...")
    geojson = osm_to_geojson(osm_data)

    # Filter for Italian lines only
    print("\n  Filtering for Italian lines...")
    geojson = filter_italian_lines(geojson)

    # Add metadata
    geojson = add_metadata(geojson)

    # Print statistics
    print_statistics(geojson)

    # Save output
    output_path = OUTPUT_DIR / 'transmission-lines.geojson'
    print(f"\n  Saving to {output_path}...")

    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(geojson, f, indent=2, ensure_ascii=False)

    file_size_kb = output_path.stat().st_size / 1024
    print(f"  Saved ({file_size_kb:.1f} KB)")

    print("\n  Done!")
    print("\n  IMPORTANT: Add OSM attribution to your map:")
    print('  "© OpenStreetMap contributors"')
    print("  License: Open Database License (ODbL)")


if __name__ == '__main__':
    main()
