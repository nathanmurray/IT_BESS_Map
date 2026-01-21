#!/usr/bin/env python3
"""
Fetch substation data from OpenStreetMap Overpass API.

Retrieves high-voltage (132kV+) substations in Italy with accurate
coordinates from community-maintained OSM data.

Usage:
    python3 scripts/fetch_osm_substations.py

Output:
    processed_data/substations.json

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

# Overpass API endpoints (use mirrors to avoid overloading main server)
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
MIN_VOLTAGE = 132000

# Region to TERNA zone mapping
REGION_TO_ZONE = {
    'Piemonte': 'Nord',
    'Valle d\'Aosta': 'Nord',
    "Valle d'Aosta": 'Nord',
    'Lombardia': 'Nord',
    'Trentino-Alto Adige': 'Nord',
    'Trentino-Alto Adige/Südtirol': 'Nord',
    'Veneto': 'Nord',
    'Friuli-Venezia Giulia': 'Nord',
    'Friuli Venezia Giulia': 'Nord',
    'Liguria': 'Nord',
    'Emilia-Romagna': 'Nord',
    'Toscana': 'Centro-Nord',
    'Umbria': 'Centro-Nord',
    'Marche': 'Centro-Nord',
    'Lazio': 'Centro-Sud',
    'Abruzzo': 'Centro-Sud',
    'Molise': 'Centro-Sud',
    'Campania': 'Sud',
    'Puglia': 'Sud',
    'Basilicata': 'Sud',
    'Calabria': 'Sud',
    'Sicilia': 'Sicilia',
    'Sardegna': 'Sardegna',
}


def build_overpass_query():
    """
    Build Overpass QL query for Italian high-voltage substations.

    Fetches substations with voltage >= 132kV within Italy.
    Uses the Italy area boundary to get only Italian substations.
    """
    query = """
[out:json][timeout:300];
// Get Italy boundary area
area["ISO3166-1"="IT"]->.italy;

(
  // High-voltage substations (nodes, ways, and relations)
  node["power"="substation"]["voltage"~"[0-9]{5,}"](area.italy);
  way["power"="substation"]["voltage"~"[0-9]{5,}"](area.italy);
  relation["power"="substation"]["voltage"~"[0-9]{5,}"](area.italy);
);
out center;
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
    Parse voltage string and return highest value in kV.

    OSM uses voltage in Volts (e.g., "380000" for 380kV).
    Some entries may have multiple voltages separated by semicolons.
    Returns the highest voltage for substations with multiple voltage levels.
    """
    if not voltage_str:
        return None, None

    voltages = []
    for v in voltage_str.split(';'):
        v = v.strip()
        try:
            voltage_v = int(v)
            voltages.append(voltage_v // 1000)  # Convert to kV
        except ValueError:
            continue

    if not voltages:
        return None, None

    # Return max voltage and formatted string
    max_voltage = max(voltages)
    if len(voltages) > 1:
        voltage_str = '/'.join(f"{v}kV" for v in sorted(voltages, reverse=True))
    else:
        voltage_str = f"{max_voltage}kV"

    return max_voltage, voltage_str


def is_in_italy(lat, lon):
    """Check if a coordinate is within Italy's approximate bounds."""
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


def get_region_from_coords(lat, lon):
    """
    Approximate region from coordinates using geographic bounds.
    This is a fallback when OSM doesn't have region data.
    """
    # Sardegna
    if 38.8 <= lat <= 41.3 and 8.0 <= lon <= 9.9:
        return 'Sardegna'
    # Sicilia
    if 36.5 <= lat <= 38.4 and 12.4 <= lon <= 15.7:
        return 'Sicilia'
    # Calabria
    if 37.9 <= lat <= 40.2 and 15.6 <= lon <= 17.2:
        return 'Calabria'
    # Puglia (heel and boot)
    if 39.8 <= lat <= 41.9 and 15.3 <= lon <= 18.6:
        return 'Puglia'
    # Basilicata
    if 39.9 <= lat <= 41.1 and 15.3 <= lon <= 16.9:
        return 'Basilicata'
    # Campania
    if 39.9 <= lat <= 41.5 and 13.8 <= lon <= 15.8:
        return 'Campania'
    # Molise
    if 41.3 <= lat <= 42.1 and 14.1 <= lon <= 15.2:
        return 'Molise'
    # Abruzzo
    if 41.7 <= lat <= 42.9 and 13.0 <= lon <= 14.8:
        return 'Abruzzo'
    # Lazio
    if 41.2 <= lat <= 42.9 and 11.4 <= lon <= 14.0:
        return 'Lazio'
    # Umbria
    if 42.4 <= lat <= 43.4 and 12.0 <= lon <= 13.3:
        return 'Umbria'
    # Marche
    if 42.7 <= lat <= 43.9 and 12.1 <= lon <= 13.9:
        return 'Marche'
    # Toscana
    if 42.2 <= lat <= 44.5 and 9.7 <= lon <= 12.4:
        return 'Toscana'
    # Emilia-Romagna
    if 43.7 <= lat <= 45.2 and 9.2 <= lon <= 12.8:
        return 'Emilia-Romagna'
    # Liguria
    if 43.8 <= lat <= 44.7 and 7.5 <= lon <= 10.1:
        return 'Liguria'
    # Piemonte
    if 44.0 <= lat <= 46.5 and 6.6 <= lon <= 9.2:
        return 'Piemonte'
    # Valle d'Aosta
    if 45.5 <= lat <= 46.0 and 6.8 <= lon <= 7.9:
        return "Valle d'Aosta"
    # Lombardia
    if 44.7 <= lat <= 46.6 and 8.5 <= lon <= 11.5:
        return 'Lombardia'
    # Trentino-Alto Adige
    if 45.7 <= lat <= 47.1 and 10.3 <= lon <= 12.5:
        return 'Trentino-Alto Adige'
    # Veneto
    if 44.8 <= lat <= 46.7 and 10.6 <= lon <= 13.1:
        return 'Veneto'
    # Friuli-Venezia Giulia
    if 45.6 <= lat <= 46.7 and 12.3 <= lon <= 14.0:
        return 'Friuli-Venezia Giulia'

    return 'Unknown'


def determine_type(voltage_kv):
    """Determine substation type based on voltage level."""
    if voltage_kv >= 220:
        return 'Transmission'
    elif voltage_kv >= 150:
        return 'Sub-transmission'
    else:
        return 'Distribution'


def determine_operator(tags, voltage_kv):
    """Determine operator from OSM tags or default based on voltage."""
    operator = tags.get('operator', '')
    if operator:
        # Normalize common operator names
        operator_lower = operator.lower()
        if 'terna' in operator_lower:
            return 'TERNA'
        elif 'e-distribuzione' in operator_lower or 'enel' in operator_lower:
            return 'E-Distribuzione'
        elif 'deval' in operator_lower:
            return 'Deval'
        elif 'acea' in operator_lower:
            return 'ACEA'
        elif 'a2a' in operator_lower:
            return 'A2A'
        elif 'iren' in operator_lower:
            return 'Iren'
        return operator

    # Default based on voltage (TERNA operates transmission grid)
    if voltage_kv >= 220:
        return 'TERNA'
    else:
        return 'E-Distribuzione'


def osm_to_substations(osm_data):
    """
    Convert OSM Overpass response to substation list.
    """
    substations = []
    seen_ids = set()  # Avoid duplicates

    for element in osm_data.get('elements', []):
        element_id = element['id']
        element_type = element['type']

        # Create unique ID combining type and id
        unique_id = f"{element_type}/{element_id}"
        if unique_id in seen_ids:
            continue
        seen_ids.add(unique_id)

        # Get coordinates
        if element_type == 'node':
            lat = element.get('lat')
            lon = element.get('lon')
        else:
            # For ways and relations, use center point
            center = element.get('center', {})
            lat = center.get('lat')
            lon = center.get('lon')

        if lat is None or lon is None:
            continue

        # Check if within Italy bounds
        if not is_in_italy(lat, lon):
            continue

        # Extract tags
        tags = element.get('tags', {})
        voltage_kv, voltage_str = parse_voltage(tags.get('voltage'))

        # Skip substations below minimum voltage
        if voltage_kv is None or voltage_kv < (MIN_VOLTAGE // 1000):
            continue

        # Get name
        name = tags.get('name', '')
        if not name:
            # Try alternative name tags
            name = tags.get('name:it', '') or tags.get('ref', '')
        if not name:
            # Generate name from location
            name = f"Substation {element_id}"

        # Determine region
        region = get_region_from_coords(lat, lon)

        # Determine TERNA zone
        terna_zone = REGION_TO_ZONE.get(region, 'Unknown')

        # Determine type and operator
        sub_type = determine_type(voltage_kv)
        operator = determine_operator(tags, voltage_kv)

        substation = {
            'name': name,
            'lat': round(lat, 6),
            'lng': round(lon, 6),
            'voltage': voltage_str,
            'region': region,
            'ternaZone': terna_zone,
            'operator': operator,
            'type': sub_type,
            'osmId': element_id,
            'osmType': element_type,
        }

        # Add optional fields
        if tags.get('ref'):
            substation['ref'] = tags.get('ref')

        substations.append(substation)

    return substations


def print_statistics(substations):
    """Print summary statistics about the fetched data."""
    # Count by voltage
    voltage_counts = {}
    region_counts = {}
    zone_counts = {}
    operator_counts = {}

    for sub in substations:
        # Extract base voltage for grouping
        voltage = sub['voltage'].split('/')[0]  # Take first voltage if multiple
        voltage_counts[voltage] = voltage_counts.get(voltage, 0) + 1
        region_counts[sub['region']] = region_counts.get(sub['region'], 0) + 1
        zone_counts[sub['ternaZone']] = zone_counts.get(sub['ternaZone'], 0) + 1
        operator_counts[sub['operator']] = operator_counts.get(sub['operator'], 0) + 1

    print(f"\n  Summary:")
    print(f"    Total substations: {len(substations)}")

    print(f"\n  By voltage level:")
    for voltage in sorted(voltage_counts.keys(), key=lambda x: int(x.replace('kV', '')) if x.replace('kV', '').isdigit() else 0, reverse=True):
        print(f"    {voltage}: {voltage_counts[voltage]}")

    print(f"\n  By TERNA zone:")
    for zone in ['Nord', 'Centro-Nord', 'Centro-Sud', 'Sud', 'Sicilia', 'Sardegna', 'Unknown']:
        if zone in zone_counts:
            print(f"    {zone}: {zone_counts[zone]}")

    print(f"\n  By operator (top 5):")
    sorted_operators = sorted(operator_counts.items(), key=lambda x: x[1], reverse=True)[:5]
    for operator, count in sorted_operators:
        print(f"    {operator}: {count}")


def main():
    print("Fetching substations from OpenStreetMap...")

    # Ensure output directory exists
    OUTPUT_DIR.mkdir(exist_ok=True)

    # Build and execute query
    print("\n  Building Overpass query for Italian HV substations (132kV+)...")
    query = build_overpass_query()

    print("  Fetching data (this may take a few minutes)...")
    osm_data = fetch_from_overpass(query)

    element_count = len(osm_data.get('elements', []))
    print(f"  Received {element_count} elements from OSM")

    # Convert to substation list
    print("\n  Processing substations...")
    substations = osm_to_substations(osm_data)

    # Sort by voltage (descending) then name
    substations.sort(key=lambda x: (-int(x['voltage'].split('/')[0].replace('kV', '')), x['name']))

    # Print statistics
    print_statistics(substations)

    # Add metadata as first entry (will be filtered by frontend if needed)
    output_data = substations

    # Save output
    output_path = OUTPUT_DIR / 'substations.json'
    print(f"\n  Saving to {output_path}...")

    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(output_data, f, indent=2, ensure_ascii=False)

    file_size_kb = output_path.stat().st_size / 1024
    print(f"  Saved ({file_size_kb:.1f} KB)")

    # Also save metadata separately
    metadata = {
        'source': 'OpenStreetMap',
        'sourceUrl': 'https://www.openstreetmap.org',
        'license': 'Open Database License (ODbL)',
        'attribution': '© OpenStreetMap contributors',
        'lastUpdated': datetime.now().isoformat(),
        'minVoltageKv': MIN_VOLTAGE // 1000,
        'totalCount': len(substations),
    }
    metadata_path = OUTPUT_DIR / 'substations-metadata.json'
    with open(metadata_path, 'w', encoding='utf-8') as f:
        json.dump(metadata, f, indent=2, ensure_ascii=False)

    print("\n  Done!")
    print("\n  IMPORTANT: OSM attribution required:")
    print('  "© OpenStreetMap contributors"')
    print("  License: Open Database License (ODbL)")
    print(f"\n  Previous: 44 substations (city-level accuracy)")
    print(f"  Current:  {len(substations)} substations (meter-level accuracy)")


if __name__ == '__main__':
    main()
