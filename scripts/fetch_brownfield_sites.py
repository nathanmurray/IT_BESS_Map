#!/usr/bin/env python3
"""
Cross-reference Italian brownfield sites (coal, gas, thermal, industrial) with BESS assets.

This script extends the original fetch_coal_plants.py to cover all brownfield types:
- Coal plants (italy_coal_plants.json)
- Thermal/gas plants (italy_thermal_plants.json)
- Enel conversion sites (enel_conversion_sites.json)

This script:
1. Loads all brownfield site databases
2. Loads BESS assets from bess.json
3. Cross-references by proximity and name matching
4. Identifies unlinked sites (potential BESS locations)
5. Auto-tags matched BESS as brownfield with appropriate type
6. Infers BESS projects at closing plants without announcements (--infer-missing)

Usage:
    python3 scripts/fetch_brownfield_sites.py              # Run cross-reference
    python3 scripts/fetch_brownfield_sites.py --report     # Show detailed unlinked report
    python3 scripts/fetch_brownfield_sites.py --auto-tag   # Auto-tag BESS assets
    python3 scripts/fetch_brownfield_sites.py --verbose    # Detailed output
    python3 scripts/fetch_brownfield_sites.py --type coal  # Filter by brownfield type
    python3 scripts/fetch_brownfield_sites.py --infer-missing            # Infer BESS at unlinked closing plants
    python3 scripts/fetch_brownfield_sites.py --infer-missing --dry-run  # Preview inferred projects
    python3 scripts/fetch_brownfield_sites.py --infer-missing --add-to-bess  # Add inferred to bess.json
"""

import json
import os
import sys
import argparse
import math
from datetime import datetime
from pathlib import Path

# Path configuration
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.join(SCRIPT_DIR, '..')
RAW_DATA_DIR = os.path.join(PROJECT_ROOT, 'raw_data')
PROCESSED_DATA_DIR = os.path.join(PROJECT_ROOT, 'processed_data')

# Constants
PROXIMITY_THRESHOLD_KM = 5.0  # Match BESS within 5km of brownfield site
PROXIMITY_TIGHT_KM = 2.0  # Tight match for high confidence

# Brownfield types with their source files
BROWNFIELD_SOURCES = {
    'coal': {
        'file': 'italy_coal_plants.json',
        'key': 'plants',
        'type_field': None,  # All entries are coal
        'default_type': 'coal'
    },
    'thermal': {
        'file': 'italy_thermal_plants.json',
        'key': 'plants',
        'type_field': 'type',  # Field containing type (CCGT, thermal, industrial)
        'default_type': 'gas'
    },
    'enel': {
        'file': 'enel_conversion_sites.json',
        'key': 'coalSites',  # Primary key - coal sites
        'additional_keys': ['gasPlants', 'futurESites'],
        'type_field': 'type',
        'default_type': 'coal'
    }
}


def haversine_distance(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Calculate the great-circle distance between two points in kilometers."""
    R = 6371  # Earth's radius in km

    lat1_rad = math.radians(lat1)
    lat2_rad = math.radians(lat2)
    delta_lat = math.radians(lat2 - lat1)
    delta_lng = math.radians(lng2 - lng1)

    a = math.sin(delta_lat / 2) ** 2 + \
        math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(delta_lng / 2) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

    return R * c


def normalize_brownfield_type(type_str: str) -> str:
    """Normalize brownfield type to standard categories."""
    if not type_str:
        return 'unknown'

    type_lower = type_str.lower()

    if type_lower in ['coal', 'carbone']:
        return 'coal'
    elif type_lower in ['gas', 'ccgt', 'combined cycle']:
        return 'gas'
    elif type_lower in ['thermal', 'termoelettrica', 'oil']:
        return 'thermal'
    elif type_lower in ['industrial', 'industriale', 'petrochemical']:
        return 'industrial'
    else:
        return type_lower


def load_brownfield_sites(filter_type: str = None, verbose: bool = False) -> list:
    """
    Load all brownfield site databases and merge into unified list.

    Returns list of site dicts with normalized fields.
    """
    all_sites = []

    for source_name, config in BROWNFIELD_SOURCES.items():
        file_path = Path(RAW_DATA_DIR) / config['file']

        if not file_path.exists():
            if verbose:
                print(f"  Warning: {config['file']} not found, skipping")
            continue

        with open(file_path, 'r', encoding='utf-8') as f:
            data = json.load(f)

        # Get main list of sites
        sites = data.get(config['key'], [])

        # Add additional keys if specified (for enel_conversion_sites.json)
        if 'additional_keys' in config:
            for key in config['additional_keys']:
                additional = data.get(key, [])
                sites.extend(additional)

        if verbose:
            print(f"  Loaded {len(sites)} sites from {config['file']}")

        # Normalize each site
        for site in sites:
            # Determine brownfield type
            if config['type_field'] and site.get(config['type_field']):
                bf_type = normalize_brownfield_type(site[config['type_field']])
            else:
                bf_type = config['default_type']

            # Apply filter if specified
            if filter_type and bf_type != filter_type:
                continue

            # Create normalized site entry
            normalized = {
                'name': site.get('name', 'Unknown'),
                'operator': site.get('operator'),
                'region': site.get('region'),
                'ternaZone': site.get('ternaZone'),
                'capacity_mw': site.get('capacity_mw') or site.get('originalCapacityMW') or site.get('capacityMW'),
                'brownfield_type': bf_type,
                'status': site.get('status', 'unknown'),
                'closure_date': site.get('closure_date') or site.get('closureDate'),
                'lat': site.get('lat'),
                'lng': site.get('lng'),
                'grid_connection': site.get('grid_connection') or site.get('gridConnection'),
                'substation': site.get('substation'),
                'linked_bess': site.get('linked_bess') or site.get('linkedBess'),
                'conversion_potential_mw': site.get('conversion_potential_mw') or site.get('bessCapacityMW') or site.get('storageCoLocationMW'),
                'notes': site.get('notes'),
                'source': source_name,
            }

            all_sites.append(normalized)

    # Deduplicate by name (some sites appear in multiple files)
    seen_names = set()
    unique_sites = []
    for site in all_sites:
        name_key = site['name'].lower()
        if name_key not in seen_names:
            seen_names.add(name_key)
            unique_sites.append(site)

    return unique_sites


def load_bess_assets() -> list:
    """Load BESS assets from processed_data."""
    bess_path = Path(PROCESSED_DATA_DIR) / 'bess.json'

    if not bess_path.exists():
        print(f"ERROR: BESS data not found at {bess_path}")
        sys.exit(1)

    with open(bess_path, 'r', encoding='utf-8') as f:
        return json.load(f)


def save_bess_assets(bess_assets: list):
    """Save BESS assets to processed_data."""
    bess_path = Path(PROCESSED_DATA_DIR) / 'bess.json'

    with open(bess_path, 'w', encoding='utf-8') as f:
        json.dump(bess_assets, f, indent=2, ensure_ascii=False)

    print(f"Saved BESS assets to {bess_path}")


def find_nearby_bess(site: dict, bess_assets: list, threshold_km: float = PROXIMITY_THRESHOLD_KM) -> list:
    """
    Find BESS assets within threshold distance of a brownfield site.

    Returns list of (bess_asset, distance_km) tuples.
    """
    matches = []

    site_lat = site.get('lat')
    site_lng = site.get('lng')

    if site_lat is None or site_lng is None:
        return matches

    for bess in bess_assets:
        bess_lat = bess.get('lat')
        bess_lng = bess.get('lng')

        if bess_lat is None or bess_lng is None:
            continue

        distance = haversine_distance(site_lat, site_lng, bess_lat, bess_lng)

        if distance <= threshold_km:
            matches.append((bess, distance))

    matches.sort(key=lambda x: x[1])
    return matches


def find_name_matches(site: dict, bess_assets: list) -> list:
    """
    Find BESS assets matching brownfield site by name keywords.

    Returns list of matching BESS assets.
    """
    matches = []

    site_name = site.get('name', '').lower()
    site_operator = site.get('operator', '').lower() if site.get('operator') else ''
    site_substation = site.get('substation', '').lower() if site.get('substation') else ''

    # Extract keywords from site name
    keywords = []
    for word in site_name.split():
        if len(word) > 3:
            keywords.append(word.lower())

    # Add substation as keyword
    if site_substation:
        keywords.append(site_substation)

    for bess in bess_assets:
        bess_name = bess.get('name', '').lower()
        bess_notes = (bess.get('notes') or '').lower()
        bess_grid = (bess.get('gridConnection') or '').lower()
        bess_site_history = (bess.get('siteHistory') or '').lower()

        search_text = f"{bess_name} {bess_notes} {bess_grid} {bess_site_history}"

        for kw in keywords:
            if kw in search_text:
                matches.append(bess)
                break

    return matches


def cross_reference(sites: list, bess_assets: list, verbose: bool = False) -> dict:
    """
    Cross-reference brownfield sites with BESS assets.

    Returns dict with linked, unlinked, and match details.
    """
    results = {
        'linked': [],
        'unlinked': [],
        'proximity_matches': [],
        'name_matches': [],
        'by_type': {}
    }

    for site in sites:
        site_name = site.get('name', 'Unknown')
        bf_type = site.get('brownfield_type', 'unknown')

        # Initialize type stats
        if bf_type not in results['by_type']:
            results['by_type'][bf_type] = {'total': 0, 'linked': 0, 'unlinked': 0}
        results['by_type'][bf_type]['total'] += 1

        if verbose:
            print(f"\nAnalyzing: {site_name} ({bf_type})")

        # Check if already linked in source data
        if site.get('linked_bess'):
            results['linked'].append({
                'site': site,
                'bess_name': site['linked_bess'],
                'match_type': 'manual'
            })
            results['by_type'][bf_type]['linked'] += 1
            if verbose:
                print(f"  Already linked to: {site['linked_bess']}")
            continue

        # Search by proximity
        nearby = find_nearby_bess(site, bess_assets)
        if nearby:
            for bess, distance in nearby:
                results['proximity_matches'].append({
                    'site': site,
                    'bess': bess,
                    'distance_km': round(distance, 2),
                    'match_type': 'proximity',
                    'confidence': 'high' if distance <= PROXIMITY_TIGHT_KM else 'medium'
                })
                if verbose:
                    print(f"  Proximity match: {bess['name']} ({distance:.2f} km)")

        # Search by name
        name_matches = find_name_matches(site, bess_assets)
        for bess in name_matches:
            already_found = any(
                m['bess']['name'] == bess['name']
                for m in results['proximity_matches']
                if m['site']['name'] == site_name
            )
            if not already_found:
                results['name_matches'].append({
                    'site': site,
                    'bess': bess,
                    'match_type': 'name'
                })
                if verbose:
                    print(f"  Name match: {bess['name']}")

        # Check if unlinked
        has_matches = (
            any(m['site']['name'] == site_name for m in results['proximity_matches']) or
            any(m['site']['name'] == site_name for m in results['name_matches'])
        )

        if not has_matches:
            results['unlinked'].append(site)
            results['by_type'][bf_type]['unlinked'] += 1
            if verbose:
                print(f"  No BESS found - potential brownfield site")
        else:
            results['by_type'][bf_type]['linked'] += 1

    return results


def auto_tag_bess(bess_assets: list, matches: list, verbose: bool = False) -> int:
    """
    Auto-tag BESS assets as brownfield based on matches.

    Returns count of newly tagged assets.
    """
    tagged_count = 0

    for match in matches:
        bess = match['bess']
        site = match['site']

        # Skip if already tagged
        if bess.get('isBrownfield'):
            if verbose:
                print(f"  {bess['name']}: Already tagged as brownfield")
            continue

        # Find the asset in the list and update it
        for i, asset in enumerate(bess_assets):
            if asset['name'] == bess['name']:
                bf_type = site.get('brownfield_type', 'unknown')
                capacity = site.get('capacity_mw', '?')
                status = site.get('status', 'unknown')
                closure = site.get('closure_date', '')

                bess_assets[i]['isBrownfield'] = True
                bess_assets[i]['brownfieldType'] = bf_type
                bess_assets[i]['siteHistory'] = f"{site['name']} {bf_type} plant ({capacity} MW, {status} {closure})"
                tagged_count += 1

                if verbose:
                    print(f"  Tagged: {bess['name']} as brownfield ({bf_type})")
                break

    return tagged_count


def infer_bess_capacity(site: dict) -> tuple:
    """
    Infer potential BESS capacity for a brownfield site.

    Returns (capacity_mw, energy_mwh, confidence) tuple.

    Inference rules:
    - Coal plants closing 2024-2026: 20-30% of original capacity
    - 380kV connection: Higher capacity potential
    - Enel-operated: Higher confidence (Futur-E program)
    - Gas/CCGT plants: Lower conversion factor (10-20%)
    """
    original_capacity = site.get('capacity_mw') or 0
    bf_type = site.get('brownfield_type', 'unknown')
    operator = (site.get('operator') or '').lower()
    grid = (site.get('grid_connection') or '').lower()
    closure_date = site.get('closure_date') or ''
    status = (site.get('status') or '').lower()
    conversion_potential = site.get('conversion_potential_mw')

    # Use explicit conversion potential if available
    if conversion_potential and conversion_potential > 0:
        capacity_mw = conversion_potential
        confidence = 'medium'
    # Coal plants: higher conversion factor
    elif bf_type == 'coal':
        if '380kv' in grid or '380' in grid:
            # Large 380kV coal plants: ~25% conversion
            capacity_mw = int(original_capacity * 0.25)
        else:
            # Smaller coal plants: ~20% conversion
            capacity_mw = int(original_capacity * 0.20)
        confidence = 'medium'
    # Gas/CCGT plants: lower conversion factor (still active)
    elif bf_type in ('gas', 'ccgt'):
        capacity_mw = int(original_capacity * 0.15)
        confidence = 'low'
    # Thermal/other: moderate conversion
    else:
        capacity_mw = int(original_capacity * 0.18)
        confidence = 'low'

    # Adjust confidence based on operator
    if 'enel' in operator:
        # Enel has explicit Futur-E brownfield conversion program
        confidence = 'high' if confidence == 'medium' else 'medium'

    # Adjust confidence based on closure timing
    if closure_date in ['2024', '2025'] or status in ['closed', 'closing', 'decommissioned', 'decommissioning']:
        confidence = 'high' if confidence == 'medium' else confidence

    # Cap at reasonable limits
    capacity_mw = min(capacity_mw, 600)  # MACSE max is ~600 MW
    capacity_mw = max(capacity_mw, 50)   # Minimum viable utility-scale

    # Assume 4-hour duration for standard BESS
    energy_mwh = capacity_mw * 4

    return (capacity_mw, energy_mwh, confidence)


def create_inferred_bess(site: dict) -> dict:
    """
    Create an inferred BESS asset from a brownfield site.

    Returns a BESS asset dict with sourceConfidence: 'inferred'.
    """
    capacity_mw, energy_mwh, confidence = infer_bess_capacity(site)

    # Generate name
    site_name = site.get('name', 'Unknown')
    # Clean up name for BESS naming
    name_parts = site_name.split('(')[0].strip()
    bess_name = f"{name_parts} BESS (Inferred)"

    # Determine region-specific settings
    terna_zone = site.get('ternaZone')
    region = site.get('region')

    # Build BESS asset
    inferred = {
        'name': bess_name,
        'lat': site.get('lat'),
        'lng': site.get('lng'),
        'capacity': capacity_mw,
        'duration': 4,  # Standard 4-hour assumption
        'energyMWh': energy_mwh,
        'status': 'inferred',
        'statusFull': f'Inferred from {site.get("brownfield_type", "brownfield")} plant closure ({confidence} confidence)',
        'developer': site.get('operator', 'Unknown'),
        'region': region,
        'ternaZone': terna_zone,
        'hasMacse': False,
        'hasCm': False,
        'commissioningDate': '2027-2028',  # Typical brownfield timeline
        'maseApproval': None,
        'regionApproval': None,
        'approvalDate': None,
        'gridConnection': site.get('grid_connection') or site.get('substation'),
        'nearestSubstation': site.get('substation'),
        'connectionVoltage': int(site.get('grid_connection', '0').replace('kV', '').replace('kv', '').strip()) if site.get('grid_connection') else None,
        'source': 'inferred',
        'sourceDate': datetime.now().strftime('%Y-%m'),
        'notes': f"Inferred from {site_name} ({site.get('capacity_mw', '?')} MW {site.get('brownfield_type', 'brownfield')}, {site.get('status', 'unknown')} {site.get('closure_date', '')}). No official BESS announcement yet.",
        'isBrownfield': True,
        'brownfieldType': site.get('brownfield_type', 'unknown'),
        'siteHistory': f"{site_name} ({site.get('capacity_mw', '?')} MW, {site.get('status', 'unknown')} {site.get('closure_date', '')})",
        'locationAccuracy': 'precise' if site.get('lat') and site.get('lng') else 'unknown',
        'locationSource': 'brownfield',
        # Inference tracking fields
        'sourceConfidence': 'inferred',
        'inferenceConfidence': confidence,
        'inferredFromPlant': site_name,
        'inferredDate': datetime.now().strftime('%Y-%m-%d'),
        'inferenceRationale': f"Brownfield site ({site.get('brownfield_type')}) with {site.get('grid_connection', 'grid')} connection. Capacity estimated at {int((capacity_mw / site.get('capacity_mw', capacity_mw)) * 100)}% of original plant capacity.",
    }

    # Parse voltage from grid_connection if possible
    if inferred['connectionVoltage'] is None and site.get('grid_connection'):
        grid = site.get('grid_connection', '')
        if '380' in grid:
            inferred['connectionVoltage'] = 380
        elif '220' in grid:
            inferred['connectionVoltage'] = 220
        elif '150' in grid:
            inferred['connectionVoltage'] = 150

    return inferred


def load_inferred_bess() -> list:
    """Load existing inferred BESS from raw_data."""
    inferred_path = Path(RAW_DATA_DIR) / 'inferred_bess.json'

    if not inferred_path.exists():
        return []

    with open(inferred_path, 'r', encoding='utf-8') as f:
        data = json.load(f)
        return data.get('inferred', [])


def save_inferred_bess(inferred_assets: list):
    """Save inferred BESS to raw_data."""
    inferred_path = Path(RAW_DATA_DIR) / 'inferred_bess.json'

    data = {
        'lastUpdated': datetime.now().strftime('%Y-%m-%d'),
        'description': 'Auto-inferred BESS projects at brownfield sites without official announcements',
        'methodology': {
            'coal_conversion_factor': '20-25% of original capacity',
            'gas_conversion_factor': '15% of original capacity',
            'default_duration': '4 hours',
            'confidence_factors': [
                'Enel operator increases confidence (Futur-E program)',
                '380kV connection increases capacity estimate',
                '2024-2025 closure increases confidence'
            ]
        },
        'total_inferred': len(inferred_assets),
        'total_capacity_mw': sum(a.get('capacity', 0) for a in inferred_assets),
        'inferred': inferred_assets
    }

    with open(inferred_path, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    print(f"Saved {len(inferred_assets)} inferred BESS assets to {inferred_path}")


def infer_missing_bess(sites: list, bess_assets: list, verbose: bool = False) -> list:
    """
    Infer BESS projects at brownfield sites without linked BESS.

    Prioritizes:
    - Coal plants closing 2024-2026
    - Sites with 380kV connections
    - Enel-operated sites (Futur-E program)

    Returns list of inferred BESS assets.
    """
    inferred = []

    # Filter to sites that are:
    # 1. Not linked to existing BESS
    # 2. Have coordinates
    # 3. Are closing or recently closed
    eligible_statuses = ['closing', 'closed', 'decommissioned', 'decommissioning']
    priority_closure_years = ['2024', '2025', '2026', '2027']

    for site in sites:
        site_name = site.get('name', 'Unknown')
        status = (site.get('status') or '').lower()
        closure_date = str(site.get('closure_date') or '')
        bf_type = site.get('brownfield_type', 'unknown')

        # Skip if already linked
        if site.get('linked_bess'):
            if verbose:
                print(f"  {site_name}: Already linked to {site['linked_bess']}, skipping")
            continue

        # Skip if no coordinates
        if not site.get('lat') or not site.get('lng'):
            if verbose:
                print(f"  {site_name}: No coordinates, skipping")
            continue

        # Check if already covered by existing BESS (proximity check)
        nearby = find_nearby_bess(site, bess_assets, threshold_km=PROXIMITY_TIGHT_KM)
        if nearby:
            if verbose:
                print(f"  {site_name}: Nearby BESS found ({nearby[0][0]['name']}), skipping")
            continue

        # Prioritize closing plants
        is_closing = status in eligible_statuses
        is_priority_year = closure_date in priority_closure_years

        # For coal plants, always infer if closing
        # For gas/thermal, require explicit decommissioning
        if bf_type == 'coal' and (is_closing or is_priority_year):
            pass  # Eligible
        elif bf_type in ('gas', 'ccgt', 'thermal') and status in ('decommissioned', 'decommissioning', 'closed'):
            pass  # Eligible
        elif bf_type == 'industrial' and status in ('decommissioned', 'closed'):
            pass  # Eligible
        else:
            if verbose:
                print(f"  {site_name}: Not closing ({status}, {closure_date}), skipping")
            continue

        # Create inferred BESS
        inferred_bess = create_inferred_bess(site)
        inferred.append(inferred_bess)

        if verbose:
            print(f"  Inferred: {inferred_bess['name']} ({inferred_bess['capacity']} MW, {inferred_bess['inferenceConfidence']} confidence)")

    return inferred


def print_report(results: dict, sites: list):
    """Print a detailed report of cross-reference results."""
    print("\n" + "=" * 70)
    print("BROWNFIELD SITE - BESS CROSS-REFERENCE REPORT")
    print("=" * 70)

    print(f"\nTotal brownfield sites analyzed: {len(sites)}")
    print(f"Sites with linked BESS: {len(results['linked'])}")
    print(f"Proximity matches found: {len(results['proximity_matches'])}")
    print(f"Name matches found: {len(results['name_matches'])}")
    print(f"Unlinked sites: {len(results['unlinked'])}")

    # Stats by type
    print("\n--- BY BROWNFIELD TYPE ---")
    for bf_type, stats in sorted(results['by_type'].items()):
        print(f"  {bf_type.upper()}: {stats['total']} total, {stats['linked']} linked, {stats['unlinked']} unlinked")

    # Show unlinked sites (potential BESS locations)
    if results['unlinked']:
        print("\n" + "=" * 70)
        print("UNLINKED BROWNFIELD SITES (Potential BESS Locations)")
        print("=" * 70)

        # Group by type
        by_type = {}
        for site in results['unlinked']:
            bf_type = site.get('brownfield_type', 'unknown')
            if bf_type not in by_type:
                by_type[bf_type] = []
            by_type[bf_type].append(site)

        for bf_type, type_sites in sorted(by_type.items()):
            print(f"\n--- {bf_type.upper()} SITES ({len(type_sites)}) ---")

            for site in type_sites:
                potential = site.get('conversion_potential_mw')
                print(f"\n  {site['name']} ({site.get('capacity_mw', '?')} MW)")
                print(f"    Operator: {site.get('operator', 'Unknown')}")
                print(f"    Region: {site.get('region', 'Unknown')} ({site.get('ternaZone', '?')})")
                print(f"    Status: {site.get('status', 'unknown')}")
                if site.get('closure_date'):
                    print(f"    Closure: {site['closure_date']}")
                print(f"    Grid: {site.get('grid_connection', 'Unknown')}")
                if potential:
                    print(f"    BESS Potential: {potential} MW")
                if site.get('lat') and site.get('lng'):
                    print(f"    Coordinates: {site['lat']}, {site['lng']}")
                if site.get('notes'):
                    print(f"    Notes: {site['notes']}")

    # Show proximity matches (verify these)
    if results['proximity_matches']:
        print("\n" + "=" * 70)
        print("PROXIMITY MATCHES (Verify These Links)")
        print("=" * 70)

        for match in results['proximity_matches'][:15]:
            site = match['site']
            bess = match['bess']
            print(f"\n  {site['name']} ({site.get('brownfield_type')}) <-> {bess['name']}")
            print(f"    Distance: {match['distance_km']} km ({match.get('confidence', 'medium')} confidence)")
            print(f"    BESS capacity: {bess.get('capacity', '?')} MW")
            print(f"    BESS status: {bess.get('status', 'unknown')}")

    # Summary statistics
    print("\n" + "=" * 70)
    print("SUMMARY STATISTICS")
    print("=" * 70)

    total_unlinked_capacity = sum(s.get('capacity_mw', 0) or 0 for s in results['unlinked'])
    total_conversion_potential = sum(s.get('conversion_potential_mw', 0) or 0 for s in results['unlinked'])

    print(f"\nUnlinked site original capacity: {total_unlinked_capacity:,} MW")
    print(f"Estimated BESS conversion potential: {total_conversion_potential:,} MW")
    print("\nThese sites have existing grid connections suitable for BESS development.")

    print("\nRecommended actions:")
    print("  1. Monitor news for BESS announcements at unlinked sites")
    print("  2. Verify proximity matches and update source databases")
    print("  3. Check MACSE/CM auctions for brownfield project awards")
    print("  4. Track Enel coal closure announcements (Civitavecchia, La Spezia)")


def main():
    parser = argparse.ArgumentParser(description='Cross-reference brownfield sites with BESS assets')
    parser.add_argument('--report', action='store_true',
                        help='Show detailed report of unlinked sites')
    parser.add_argument('--auto-tag', action='store_true',
                        help='Auto-tag matched BESS assets as brownfield')
    parser.add_argument('--verbose', '-v', action='store_true',
                        help='Show detailed analysis output')
    parser.add_argument('--type', choices=['coal', 'gas', 'thermal', 'industrial'],
                        help='Filter by brownfield type')
    parser.add_argument('--infer-missing', action='store_true',
                        help='Infer BESS at unlinked closing brownfield plants')
    parser.add_argument('--dry-run', action='store_true',
                        help='Preview inferred projects without saving')
    parser.add_argument('--add-to-bess', action='store_true',
                        help='Add inferred projects to bess.json (with --infer-missing)')
    args = parser.parse_args()

    print("=" * 70)
    print("Italian Brownfield Site - BESS Cross-Reference")
    print("=" * 70)

    # Load data
    print("\nLoading data...")
    sites = load_brownfield_sites(filter_type=args.type, verbose=args.verbose)
    bess_assets = load_bess_assets()

    print(f"  Brownfield sites: {len(sites)}")
    print(f"  BESS assets: {len(bess_assets)}")

    if args.type:
        print(f"  Filtered to type: {args.type}")

    # Cross-reference
    print("\nCross-referencing...")
    results = cross_reference(sites, bess_assets, verbose=args.verbose)

    # Print report if requested
    if args.report or args.verbose:
        print_report(results, sites)

    # Auto-tag if requested
    if args.auto_tag:
        print("\n" + "=" * 70)
        print("AUTO-TAGGING BROWNFIELD BESS")
        print("=" * 70)

        all_matches = results['proximity_matches'] + results['name_matches']
        if all_matches:
            tagged = auto_tag_bess(bess_assets, all_matches, verbose=True)

            if tagged > 0:
                save_bess_assets(bess_assets)
                print(f"\nTagged {tagged} new BESS assets as brownfield")
            else:
                print("\nNo new BESS assets to tag")
        else:
            print("\nNo untagged matches found")

    # Infer missing BESS at unlinked closing brownfield plants
    if args.infer_missing:
        print("\n" + "=" * 70)
        print("INFERRING BESS AT UNLINKED BROWNFIELD SITES")
        print("=" * 70)

        print("\nAnalyzing brownfield sites without linked BESS...")
        inferred = infer_missing_bess(sites, bess_assets, verbose=args.verbose)

        if inferred:
            print(f"\n--- INFERRED BESS PROJECTS ({len(inferred)}) ---")
            total_capacity = sum(b['capacity'] for b in inferred)

            # Group by confidence
            high_conf = [b for b in inferred if b.get('inferenceConfidence') == 'high']
            med_conf = [b for b in inferred if b.get('inferenceConfidence') == 'medium']
            low_conf = [b for b in inferred if b.get('inferenceConfidence') == 'low']

            print(f"\nTotal inferred capacity: {total_capacity:,} MW")
            print(f"  High confidence: {len(high_conf)} projects ({sum(b['capacity'] for b in high_conf):,} MW)")
            print(f"  Medium confidence: {len(med_conf)} projects ({sum(b['capacity'] for b in med_conf):,} MW)")
            print(f"  Low confidence: {len(low_conf)} projects ({sum(b['capacity'] for b in low_conf):,} MW)")

            # Show details
            print("\n--- INFERRED PROJECT DETAILS ---")
            for b in sorted(inferred, key=lambda x: x['capacity'], reverse=True):
                print(f"\n  {b['name']}")
                print(f"    Capacity: {b['capacity']} MW / {b['energyMWh']} MWh")
                print(f"    Developer: {b['developer']}")
                print(f"    Region: {b['region']} ({b['ternaZone']})")
                print(f"    Grid: {b.get('gridConnection', 'Unknown')}")
                print(f"    Confidence: {b.get('inferenceConfidence', 'unknown')}")
                print(f"    Source: {b.get('inferredFromPlant', 'Unknown')}")

            if args.dry_run:
                print("\n" + "-" * 50)
                print("DRY RUN - No changes saved")
                print("Use --infer-missing without --dry-run to save to inferred_bess.json")
                print("Use --infer-missing --add-to-bess to add to bess.json")
            else:
                # Save to inferred_bess.json
                save_inferred_bess(inferred)

                # Optionally add to bess.json
                if args.add_to_bess:
                    print("\n" + "-" * 50)
                    print("ADDING INFERRED BESS TO bess.json")

                    # Check for duplicates by name
                    existing_names = {b['name'].lower() for b in bess_assets}
                    added = 0

                    for inf in inferred:
                        # Check if already in bess.json
                        if inf['name'].lower() not in existing_names:
                            bess_assets.append(inf)
                            existing_names.add(inf['name'].lower())
                            added += 1
                            print(f"  Added: {inf['name']}")
                        else:
                            print(f"  Skipped (exists): {inf['name']}")

                    if added > 0:
                        save_bess_assets(bess_assets)
                        print(f"\nAdded {added} inferred BESS to bess.json")
                    else:
                        print("\nNo new inferred BESS to add")
        else:
            print("\nNo sites found eligible for BESS inference")
            print("(All closing plants already have linked or nearby BESS)")

    # Quick summary
    print("\n" + "=" * 70)
    print("QUICK SUMMARY")
    print("=" * 70)
    print(f"Brownfield sites with BESS: {len(results['linked'])}/{len(sites)}")
    print(f"Unlinked (potential sites): {len(results['unlinked'])}")

    # Type breakdown
    for bf_type, stats in sorted(results['by_type'].items()):
        print(f"  {bf_type}: {stats['linked']}/{stats['total']} linked")

    if results['unlinked'][:5]:
        unlinked_names = [s['name'] for s in results['unlinked'][:5]]
        print(f"\nTop unlinked: {', '.join(unlinked_names)}")

    print("\nUse --report for detailed analysis")
    print("Use --auto-tag to tag matched BESS as brownfield")
    print("Use --type coal|gas|thermal|industrial to filter")
    print("Use --infer-missing to infer BESS at closing plants")
    print("Use --infer-missing --dry-run to preview inferred projects")
    print("Use --infer-missing --add-to-bess to add inferred to bess.json")


if __name__ == '__main__':
    main()
