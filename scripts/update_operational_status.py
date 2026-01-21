#!/usr/bin/env python3
"""
Update BESS operational status from news-confirmed sources.

This script:
1. Loads news-confirmed operational assets from raw_data/operational_bess.json
2. Attempts to match against existing bess.json entries (fuzzy name/location matching)
3. For matches: updates status to "operational"
4. For non-matches: adds as new entries to bess.json (requires geocoding)
5. Adds commissionedDate and operationalSourceUrl fields

Usage:
    python3 scripts/update_operational_status.py
    python3 scripts/update_operational_status.py --dry-run    # Preview changes
    python3 scripts/update_operational_status.py --verbose    # Show match details
"""

import json
import os
import re
import sys
import time
import argparse
from pathlib import Path
from datetime import datetime

# Directory setup
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)
RAW_DATA_DIR = os.path.join(PROJECT_ROOT, 'raw_data')
PROCESSED_DATA_DIR = os.path.join(PROJECT_ROOT, 'processed_data')
MUNICIPALITIES_FILE = os.path.join(SCRIPT_DIR, 'italian_municipalities.json')

# Paths
OPERATIONAL_BESS_PATH = os.path.join(RAW_DATA_DIR, 'operational_bess.json')
BESS_PATH = os.path.join(PROCESSED_DATA_DIR, 'bess.json')

# TERNA market zone mapping by region
REGION_TO_TERNA_ZONE = {
    'Piemonte': 'Nord',
    'Valle d\'Aosta': 'Nord',
    "Valle d'Aosta": 'Nord',
    'Lombardia': 'Nord',
    'Trentino-Alto Adige': 'Nord',
    'Veneto': 'Nord',
    'Friuli Venezia Giulia': 'Nord',
    'Friuli-Venezia Giulia': 'Nord',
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

# Try to import geopy for geocoding
try:
    from geopy.geocoders import Nominatim
    from geopy.exc import GeocoderTimedOut, GeocoderServiceError
    GEOCODER = Nominatim(user_agent="italy-bess-tracker-operational")
except ImportError:
    GEOCODER = None
    print("WARNING: geopy not installed. Geocoding will use lookup table only.")
    print("Install with: pip install geopy")


def normalize_name(name):
    """Normalize project name for matching."""
    if not name:
        return ""
    name = name.lower()
    name = re.sub(r'\s+s\.?r\.?l\.?$', '', name)  # Remove S.r.l.
    name = re.sub(r'\s+s\.?p\.?a\.?$', '', name)  # Remove S.p.A.
    name = re.sub(r'\s+bess$', '', name)  # Remove trailing BESS
    name = re.sub(r'\s+storage$', '', name)  # Remove trailing storage
    name = re.sub(r'\s+', ' ', name)  # Normalize whitespace
    name = name.strip()
    return name


def load_municipalities_cache():
    """Load the municipalities lookup table."""
    if not os.path.exists(MUNICIPALITIES_FILE):
        return {}
    try:
        with open(MUNICIPALITIES_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
            # Convert to lowercase key lookup
            return {k.lower(): v for k, v in data.items()}
    except Exception as e:
        print(f"WARNING: Could not load municipalities: {e}")
        return {}


def geocode_municipality(municipality, province=None, municipalities_cache=None):
    """
    Geocode an Italian municipality to lat/lng.
    Returns (lat, lng) or (None, None) if not found.
    """
    if municipalities_cache is None:
        municipalities_cache = {}

    search_key = municipality.lower().strip()
    if province:
        search_key_with_prov = f"{search_key}, {province.lower()}"
    else:
        search_key_with_prov = search_key

    # Check cache first
    if search_key in municipalities_cache:
        cached = municipalities_cache[search_key]
        return cached.get('lat'), cached.get('lng')
    if search_key_with_prov in municipalities_cache:
        cached = municipalities_cache[search_key_with_prov]
        return cached.get('lat'), cached.get('lng')

    # Try geocoding with geopy
    if GEOCODER:
        queries = [
            f"{municipality}, {province}, Italy" if province else None,
            f"{municipality}, Italy",
        ]
        queries = [q for q in queries if q]

        for query in queries:
            try:
                time.sleep(1)  # Rate limiting for Nominatim
                location = GEOCODER.geocode(query, country_codes=['it'])
                if location:
                    lat, lng = location.latitude, location.longitude
                    municipalities_cache[search_key] = {'lat': lat, 'lng': lng}
                    return lat, lng
            except (GeocoderTimedOut, GeocoderServiceError) as e:
                print(f"  Geocoding error for {municipality}: {e}")

    return None, None


def match_operational_to_existing(op_asset, bess_assets, verbose=False):
    """
    Try to match an operational asset to an existing BESS asset.

    Uses fuzzy matching on:
    - Match patterns
    - Project name
    - Municipality/location
    - Developer + capacity combination

    Returns (matched_asset_index, match_reason) or (None, None).
    """
    op_name = normalize_name(op_asset.get('name', ''))
    op_developer = normalize_name(op_asset.get('developer', ''))
    op_capacity = op_asset.get('capacity', 0)
    op_location = normalize_name(op_asset.get('location', ''))
    op_municipality = normalize_name(op_asset.get('municipality', ''))
    match_patterns = [p.lower() for p in op_asset.get('matchPatterns', [])]

    candidates = []

    for idx, asset in enumerate(bess_assets):
        asset_name = normalize_name(asset.get('name', ''))
        asset_developer = normalize_name(asset.get('developer', ''))
        asset_capacity = asset.get('capacity', 0)
        asset_location = normalize_name(asset.get('gridConnection', '') or '')

        # Strategy 1: Match patterns
        for pattern in match_patterns:
            if pattern in asset_name:
                candidates.append((idx, 100 + len(pattern), f'pattern:{pattern}'))
            elif pattern in asset_location:
                candidates.append((idx, 80 + len(pattern), f'location_pattern:{pattern}'))

        # Strategy 2: Direct name match
        if op_name and op_name in asset_name:
            candidates.append((idx, 90, 'name_contains'))
        elif asset_name and asset_name in op_name:
            candidates.append((idx, 85, 'name_contained'))

        # Strategy 3: Municipality match + capacity
        if op_municipality and op_municipality in asset_name.lower():
            cap_diff = abs(op_capacity - asset_capacity) / max(op_capacity, asset_capacity, 1)
            if cap_diff < 0.15:  # 15% tolerance
                candidates.append((idx, 70, 'municipality_capacity'))

        # Strategy 4: Developer + capacity match
        if op_developer and asset_developer:
            if op_developer.split()[0] in asset_developer:
                cap_diff = abs(op_capacity - asset_capacity) / max(op_capacity, asset_capacity, 1)
                if cap_diff < 0.10:  # 10% tolerance
                    candidates.append((idx, 60, 'developer_capacity'))

    # Return best match
    if candidates:
        candidates.sort(key=lambda x: x[1], reverse=True)
        best = candidates[0]
        if verbose and len(candidates) > 1:
            print(f"    [Debug] {len(candidates)} candidates: " +
                  ", ".join(f"idx={c[0]}({c[1]})" for c in candidates[:3]))
        return best[0], best[2]

    return None, None


def create_bess_entry(op_asset, municipalities_cache):
    """
    Create a new BESS asset entry from an operational asset.
    """
    municipality = op_asset.get('municipality', '')
    province = op_asset.get('province', '')
    region = op_asset.get('region', '')

    # Geocode the location
    lat, lng = geocode_municipality(municipality, province, municipalities_cache)

    if lat is None or lng is None:
        print(f"  WARNING: Could not geocode {municipality}, {province}")
        # Try location string as fallback
        location = op_asset.get('location', '')
        if location:
            parts = location.split(',')
            if parts:
                lat, lng = geocode_municipality(parts[0].strip(), None, municipalities_cache)

    # Determine TERNA zone
    terna_zone = REGION_TO_TERNA_ZONE.get(region)

    # Calculate duration if not provided
    capacity = op_asset.get('capacity', 0)
    energy = op_asset.get('energyMWh')
    duration = op_asset.get('duration')
    if duration is None and energy and capacity:
        duration = energy / capacity

    entry = {
        "name": op_asset.get('name', ''),
        "lat": lat,
        "lng": lng,
        "capacity": capacity,
        "duration": duration,
        "energyMWh": energy,
        "status": "operational",
        "statusFull": "Operational",
        "developer": op_asset.get('developer', 'Unknown'),
        "region": region,
        "ternaZone": terna_zone,
        "hasMacse": False,
        "hasCm": False,
        "hasToll": False,
        "commissionedDate": op_asset.get('operationalDate'),
        "operationalSourceUrl": op_asset.get('source'),
        "maseApproval": None,
        "regionApproval": None,
        "approvalDate": None,
        "gridConnection": op_asset.get('location'),
        "nearestSubstation": None,
        "connectionVoltage": None,
        "source": op_asset.get('source'),
        "sourceDate": op_asset.get('sourceDate'),
        "notes": op_asset.get('notes')
    }

    return entry


def update_existing_entry(asset, op_asset):
    """
    Update an existing BESS asset with operational status.
    """
    asset['status'] = 'operational'
    asset['statusFull'] = 'Operational'
    asset['commissionedDate'] = op_asset.get('operationalDate')
    asset['operationalSourceUrl'] = op_asset.get('source')

    # Update notes if operational notes provide more info
    op_notes = op_asset.get('notes')
    if op_notes:
        existing_notes = asset.get('notes', '')
        if existing_notes:
            asset['notes'] = f"{existing_notes} Operational: {op_notes}"
        else:
            asset['notes'] = op_notes

    return asset


def main():
    parser = argparse.ArgumentParser(
        description='Update BESS operational status from news-confirmed sources'
    )
    parser.add_argument('--dry-run', action='store_true',
                        help='Print changes without saving')
    parser.add_argument('--verbose', '-v', action='store_true',
                        help='Show detailed match information')
    args = parser.parse_args()

    print("Updating BESS operational status from news-confirmed sources...")
    print()

    # Load operational BESS data
    if not os.path.exists(OPERATIONAL_BESS_PATH):
        print(f"ERROR: Operational BESS file not found: {OPERATIONAL_BESS_PATH}")
        sys.exit(1)

    with open(OPERATIONAL_BESS_PATH, 'r', encoding='utf-8') as f:
        op_data = json.load(f)

    op_assets = op_data.get('assets', [])
    print(f"Loaded {len(op_assets)} operational assets from news sources")

    # Load existing BESS data
    if not os.path.exists(BESS_PATH):
        print(f"ERROR: BESS data file not found: {BESS_PATH}")
        sys.exit(1)

    with open(BESS_PATH, 'r', encoding='utf-8') as f:
        bess_assets = json.load(f)

    print(f"Loaded {len(bess_assets)} existing BESS assets")
    print()

    # Load municipalities cache for geocoding
    municipalities_cache = load_municipalities_cache()

    # Track changes
    updated_count = 0
    added_count = 0
    changes = []

    # Process each operational asset
    for op_asset in op_assets:
        op_name = op_asset.get('name', 'Unknown')
        op_capacity = op_asset.get('capacity', 0)

        print(f"Processing: {op_name} ({op_capacity} MW)")

        # Try to match to existing asset
        match_idx, match_reason = match_operational_to_existing(
            op_asset, bess_assets, args.verbose
        )

        if match_idx is not None:
            # Update existing asset
            existing = bess_assets[match_idx]
            print(f"  MATCH: {existing.get('name')} (reason: {match_reason})")

            if existing.get('status') == 'operational':
                print(f"  -> Already operational, skipping")
                continue

            update_existing_entry(existing, op_asset)
            updated_count += 1
            changes.append({
                'action': 'updated',
                'name': existing.get('name'),
                'reason': match_reason,
                'operational_date': op_asset.get('operationalDate')
            })
        else:
            # Add as new asset
            print(f"  NO MATCH: Adding as new entry")
            new_entry = create_bess_entry(op_asset, municipalities_cache)

            if new_entry['lat'] is None:
                print(f"  WARNING: No coordinates - entry will have null lat/lng")

            bess_assets.append(new_entry)
            added_count += 1
            changes.append({
                'action': 'added',
                'name': new_entry.get('name'),
                'location': new_entry.get('gridConnection'),
                'operational_date': op_asset.get('operationalDate')
            })

    # Summary
    print()
    print("=" * 60)
    print("SUMMARY")
    print("=" * 60)
    print(f"Operational assets processed: {len(op_assets)}")
    print(f"Existing assets updated:      {updated_count}")
    print(f"New assets added:             {added_count}")
    print()

    # Count status distribution
    status_counts = {}
    for asset in bess_assets:
        status = asset.get('status', 'unknown')
        status_counts[status] = status_counts.get(status, 0) + 1

    print("Status distribution after update:")
    for status, count in sorted(status_counts.items()):
        print(f"  {status}: {count}")
    print()

    if args.dry_run:
        print("DRY RUN - No changes saved")
        print()
        print("Changes that would be made:")
        for change in changes:
            if change['action'] == 'updated':
                print(f"  UPDATE: {change['name']} -> operational ({change['operational_date']})")
            else:
                print(f"  ADD:    {change['name']} at {change['location']} ({change['operational_date']})")
    else:
        # Sort assets by capacity (largest first)
        bess_assets.sort(key=lambda x: x.get('capacity', 0) or 0, reverse=True)

        # Save updated BESS data
        with open(BESS_PATH, 'w', encoding='utf-8') as f:
            json.dump(bess_assets, f, indent=2, ensure_ascii=False)

        print(f"Saved {len(bess_assets)} assets to {BESS_PATH}")

        # Also update lastUpdated in operational_bess.json
        op_data['lastUpdated'] = datetime.now().strftime('%Y-%m-%d')
        with open(OPERATIONAL_BESS_PATH, 'w', encoding='utf-8') as f:
            json.dump(op_data, f, indent=2, ensure_ascii=False)


if __name__ == '__main__':
    main()
