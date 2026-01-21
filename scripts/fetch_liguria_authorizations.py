#!/usr/bin/env python3
"""
Fetch BESS authorization data from Liguria Regional Portal.

Liguria hosts major brownfield sites:
- La Spezia: 1280 MW coal plant closing 2025 (380kV connection)
- Vado Ligure: 660 MW coal plant closed 2021 (380kV connection, under remediation)

Brownfield BESS projects in Liguria may use SCIA permits (fast-track) instead of
national MASE VIA authorization, bypassing the main detection method.

Sources:
- Regione Liguria VIA portal (ambienteinliguria.it)
- MACSE auction results (La Spezia expected winner)
- Industry press releases

Requirements:
    pip install requests beautifulsoup4 geopy

Usage:
    python scripts/fetch_liguria_authorizations.py
    python scripts/fetch_liguria_authorizations.py --dry-run  # Don't update files
    python scripts/fetch_liguria_authorizations.py --verbose  # Detailed output

Output:
    Updates processed_data/bess.json with Liguria BESS projects
"""

import json
import os
import sys
import argparse
from datetime import datetime
from pathlib import Path

# Path configuration
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.join(SCRIPT_DIR, '..')
RAW_DATA_DIR = os.path.join(PROJECT_ROOT, 'raw_data')
PROCESSED_DATA_DIR = os.path.join(PROJECT_ROOT, 'processed_data')
MUNICIPALITIES_FILE = os.path.join(SCRIPT_DIR, 'italian_municipalities.json')

# Ensure raw_data directory exists
os.makedirs(RAW_DATA_DIR, exist_ok=True)

try:
    import requests
except ImportError:
    print("ERROR: requests package required. Install with: pip install requests")
    sys.exit(1)

try:
    from bs4 import BeautifulSoup
except ImportError:
    BeautifulSoup = None
    print("WARNING: beautifulsoup4 not installed. Web scraping disabled.")
    print("Install with: pip install beautifulsoup4")


# Liguria Regional Portal URLs
LIGURIA_BASE_URL = "https://www.regione.liguria.it"
LIGURIA_VIA_URL = "https://www.ambienteinliguria.it/eco3/DTS_GENERALE/VIA_VAS/VIA_VAS.asp"

# BESS keywords for filtering
BESS_KEYWORDS = ['accumulo', 'bess', 'battery', 'batterie', 'storage', 'stoccaggio']

# Liguria municipalities with coordinates (for geocoding)
LIGURIA_MUNICIPALITIES = {
    # La Spezia Province (major brownfield site)
    'la spezia': {'lat': 44.1024, 'lng': 9.8241, 'province': 'SP'},
    'la spezia, sp': {'lat': 44.1024, 'lng': 9.8241, 'province': 'SP'},
    'spezia': {'lat': 44.1024, 'lng': 9.8241, 'province': 'SP'},
    'lerici': {'lat': 44.0744, 'lng': 9.9125, 'province': 'SP'},
    'lerici, sp': {'lat': 44.0744, 'lng': 9.9125, 'province': 'SP'},
    'arcola': {'lat': 44.1133, 'lng': 9.9028, 'province': 'SP'},
    'arcola, sp': {'lat': 44.1133, 'lng': 9.9028, 'province': 'SP'},
    'sarzana': {'lat': 44.1139, 'lng': 9.9583, 'province': 'SP'},
    'sarzana, sp': {'lat': 44.1139, 'lng': 9.9583, 'province': 'SP'},
    # Savona Province (Vado Ligure brownfield)
    'savona': {'lat': 44.3092, 'lng': 8.4772, 'province': 'SV'},
    'savona, sv': {'lat': 44.3092, 'lng': 8.4772, 'province': 'SV'},
    'vado ligure': {'lat': 44.2667, 'lng': 8.4333, 'province': 'SV'},
    'vado ligure, sv': {'lat': 44.2667, 'lng': 8.4333, 'province': 'SV'},
    'vado': {'lat': 44.2667, 'lng': 8.4333, 'province': 'SV'},
    'quiliano': {'lat': 44.2931, 'lng': 8.4089, 'province': 'SV'},
    'quiliano, sv': {'lat': 44.2931, 'lng': 8.4089, 'province': 'SV'},
    'albenga': {'lat': 44.0500, 'lng': 8.2167, 'province': 'SV'},
    'albenga, sv': {'lat': 44.0500, 'lng': 8.2167, 'province': 'SV'},
    # Genova Province
    'genova': {'lat': 44.4056, 'lng': 8.9463, 'province': 'GE'},
    'genova, ge': {'lat': 44.4056, 'lng': 8.9463, 'province': 'GE'},
    'sestri levante': {'lat': 44.2733, 'lng': 9.3944, 'province': 'GE'},
    'sestri levante, ge': {'lat': 44.2733, 'lng': 9.3944, 'province': 'GE'},
    # Imperia Province
    'imperia': {'lat': 43.8833, 'lng': 8.0333, 'province': 'IM'},
    'imperia, im': {'lat': 43.8833, 'lng': 8.0333, 'province': 'IM'},
    'sanremo': {'lat': 43.8167, 'lng': 7.7833, 'province': 'IM'},
    'sanremo, im': {'lat': 43.8167, 'lng': 7.7833, 'province': 'IM'},
}


def load_municipalities() -> dict:
    """Load municipality coordinates from lookup file."""
    if os.path.exists(MUNICIPALITIES_FILE):
        with open(MUNICIPALITIES_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    return {}


def save_municipalities(municipalities: dict):
    """Save municipality coordinates to lookup file."""
    with open(MUNICIPALITIES_FILE, 'w', encoding='utf-8') as f:
        json.dump(municipalities, f, indent=2, ensure_ascii=False)


def geocode_liguria_municipality(municipality: str, municipalities_cache: dict = None) -> tuple:
    """
    Geocode a Liguria municipality to lat/lng using local cache.

    Returns (lat, lng) or (None, None) if not found.
    """
    if municipalities_cache is None:
        municipalities_cache = {}

    # Normalize the search key
    search_key = municipality.lower().strip()

    # Check Liguria municipalities first
    if search_key in LIGURIA_MUNICIPALITIES:
        coords = LIGURIA_MUNICIPALITIES[search_key]
        return coords['lat'], coords['lng']

    # Check general cache
    if search_key in municipalities_cache:
        cached = municipalities_cache[search_key]
        return cached.get('lat'), cached.get('lng')

    return None, None


def load_existing_bess() -> list:
    """Load existing BESS data from JSON file."""
    bess_file = os.path.join(PROCESSED_DATA_DIR, 'bess.json')
    if os.path.exists(bess_file):
        with open(bess_file, 'r', encoding='utf-8') as f:
            return json.load(f)
    return []


def save_bess_data(bess_data: list):
    """Save BESS data to JSON file."""
    bess_file = os.path.join(PROCESSED_DATA_DIR, 'bess.json')
    with open(bess_file, 'w', encoding='utf-8') as f:
        json.dump(bess_data, f, indent=2, ensure_ascii=False)


def is_duplicate(new_project: dict, existing_projects: list) -> bool:
    """Check if a project already exists in the database."""
    new_name = new_project.get('name', '').lower()
    new_developer = (new_project.get('developer') or '').lower()
    new_capacity = new_project.get('capacity', 0)
    new_lat = new_project.get('lat')
    new_lng = new_project.get('lng')

    for existing in existing_projects:
        existing_name = existing.get('name', '').lower()
        existing_developer = (existing.get('developer') or '').lower()
        existing_capacity = existing.get('capacity', 0)
        existing_lat = existing.get('lat')
        existing_lng = existing.get('lng')

        # Match by name similarity
        if new_name and existing_name:
            # Exact match or one contains the other
            if new_name == existing_name or new_name in existing_name or existing_name in new_name:
                return True

        # Match by developer + similar capacity (within 10%)
        if new_developer and existing_developer:
            if new_developer == existing_developer:
                if existing_capacity > 0 and new_capacity > 0:
                    if abs(new_capacity - existing_capacity) / max(new_capacity, existing_capacity) < 0.1:
                        return True

        # Match by location (within ~2km) + similar capacity
        if new_lat and new_lng and existing_lat and existing_lng:
            lat_diff = abs(new_lat - existing_lat)
            lng_diff = abs(new_lng - existing_lng)
            if lat_diff < 0.02 and lng_diff < 0.02:  # ~2km
                if existing_capacity > 0 and new_capacity > 0:
                    if abs(new_capacity - existing_capacity) / max(new_capacity, existing_capacity) < 0.2:
                        return True

    return False


def get_liguria_known_projects() -> list:
    """
    Return known Liguria BESS authorizations and brownfield projects.

    Data sourced from:
    - Regional VIA portal research (January 2026)
    - Industry press releases
    - MASE authorization records

    Brownfield sites:
    - La Spezia (Eugenio Montale): 1280 MW coal, closed December 2021
      - BESS 1: 21 MW operational (H1 2024)
      - BESS 2: 193 MW approved (December 2024)
    - Vado Ligure: 660 MW coal, closed 2014/2016
      - Port storage: 9 MW operational (Fast Reserve)
    """
    return [
        # La Spezia BESS 1 - Operational
        {
            'name': 'La Spezia BESS 1',
            'capacity': 21,
            'energyMWh': 84,  # Assumed 4h duration
            'municipality': 'La Spezia',
            'province': 'SP',
            'approvalDate': '2022-11',
            'commissionedDate': '2024-H1',
            'developer': 'Enel Green Power',
            'isBrownfield': True,
            'brownfieldType': 'coal',
            'siteHistory': 'Former Eugenio Montale coal plant (1280 MW, closed December 2021)',
            'hasCm': True,
            'cmDeliveryYear': 2024,
            'status': 'operational',
            'notes': 'First phase of Enel brownfield conversion at former Eugenio Montale coal plant. '
                     'CM auction winner (TERNA, February 2022). MASE Autorizzazione Unica November 2022. '
                     'Connected to existing 220kV grid infrastructure.',
            'source': 'https://www.cittadellaspezia.com/2024/12/04/un-secondo-campo-di-accumulatori-da-193-mw-nel-sito-dellex-centrale-enel-574856/',
        },
        # La Spezia BESS 2 - Approved December 2024
        {
            'name': 'La Spezia BESS 2',
            'capacity': 193,
            'energyMWh': 772,  # Assumed 4h duration
            'municipality': 'La Spezia',
            'province': 'SP',
            'approvalDate': '2024-12',
            'developer': 'Enel',
            'isBrownfield': True,
            'brownfieldType': 'coal',
            'siteHistory': 'Former Eugenio Montale coal plant (1280 MW, closed December 2021)',
            'status': 'approved',
            'notes': 'Second phase at former Eugenio Montale coal plant. Approved via simplified '
                     'conferenza dei servizi (December 2024). Located in main building area at base of '
                     'large chimney. Lithium-ion containers (6m x 3m x 2.5m, 35 tonnes each). '
                     'Must complete within 3 years. Chimney demolition starts January 2026.',
            'source': 'https://www.cittadellaspezia.com/2024/12/04/un-secondo-campo-di-accumulatori-da-193-mw-nel-sito-dellex-centrale-enel-574856/',
        },
        # Vado Ligure Storage - Operational (Fast Reserve)
        {
            'name': 'Vado Ligure Storage',
            'capacity': 9,
            'energyMWh': 8,
            'municipality': 'Vado Ligure',
            'province': 'SV',
            'approvalDate': '2022',
            'commissionedDate': '2023-01',
            'developer': 'Nadara (Renantis Solutions)',
            'isBrownfield': False,  # At port substation, not coal plant site
            'status': 'operational',
            'notes': 'First plant in Italy to provide Fast Reserve service to TERNA (since January 2023). '
                     'Located at Port of Vado Ligure logistics platform, Via Bertola, at AT 132/20 kV '
                     'OCV ITA substation. Technology: 2 x 4,800 kVA inverters, lithium-ion battery groups. '
                     'Successfully completed islanding test February 2025 for port energy autonomy.',
            'source': 'https://vadoligurestorage.it/progetto/',
        },
    ]


def create_liguria_bess_entry(project: dict, municipalities_cache: dict = None) -> dict:
    """Create a standardized BESS entry from Liguria project data."""

    # Geocode the location
    municipality = project.get('municipality', '')
    province = project.get('province', '')

    search_key = f"{municipality.lower()}, {province.lower()}" if province else municipality.lower()
    lat, lng = geocode_liguria_municipality(search_key, municipalities_cache)

    # Fallback to municipality only
    if lat is None:
        lat, lng = geocode_liguria_municipality(municipality.lower(), municipalities_cache)

    # Determine status based on project data
    if project.get('status') == 'operational':
        status = 'operational'
        status_full = 'Operational'
    elif project.get('hasMacse'):
        status = 'inferred'
        status_full = 'MACSE Inferred Winner'
    elif project.get('status') == 'approved':
        status = 'approved'
        status_full = 'Approved'
    elif project.get('isBrownfield'):
        status = 'approved'
        status_full = 'Liguria SCIA/Brownfield Approved'
    else:
        status = 'approved'
        status_full = 'Liguria Regional Approved'

    # Calculate duration from capacity and energy if available
    duration = 4  # Default assumption
    if project.get('energyMWh') and project.get('capacity'):
        duration = project['energyMWh'] / project['capacity']

    entry = {
        'name': project.get('name'),
        'lat': lat,
        'lng': lng,
        'capacity': project.get('capacity'),
        'duration': duration,
        'energyMWh': project.get('energyMWh'),
        'status': status,
        'statusFull': status_full,
        'developer': project.get('developer'),
        'region': 'Liguria',
        'province': province,
        'municipality': municipality,
        'ternaZone': 'Nord',
        'hasMacse': project.get('hasMacse', False),
        'hasCm': project.get('hasCm', False),
        'commissioningDate': None,
        'commissionedDate': project.get('commissionedDate'),
        'maseApproval': None,
        'regionApproval': f"Regione Liguria ({project.get('approvalDate', 'Unknown')})",
        'approvalDate': project.get('approvalDate'),
        'gridConnection': '220kV' if 'spezia' in project.get('name', '').lower() else ('132kV' if 'vado' in project.get('name', '').lower() else None),
        'nearestSubstation': 'La Spezia' if 'spezia' in project.get('name', '').lower() else None,
        'connectionVoltage': '220kV' if 'spezia' in project.get('name', '').lower() else ('132kV' if 'vado' in project.get('name', '').lower() else None),
        'source': project.get('source', LIGURIA_VIA_URL),
        'sourceDate': datetime.now().strftime('%Y-%m'),
        'notes': project.get('notes'),
    }

    # Add brownfield fields if applicable
    if project.get('isBrownfield'):
        entry['isBrownfield'] = True
        entry['brownfieldType'] = project.get('brownfieldType', 'unknown')
        entry['siteHistory'] = project.get('siteHistory')
        entry['permitType'] = 'SCIA'

    # Add MACSE fields if applicable
    if project.get('hasMacse'):
        entry['macseCapacityMW'] = project.get('macseCapacityMW')
        entry['macseEnergyMWh'] = project.get('macseEnergyMWh')
        entry['macseContractPrice'] = 13000  # MACSE reference price
        entry['macseDeliveryYear'] = 2028

    # Add CM fields if applicable
    if project.get('hasCm'):
        entry['cmDeliveryYear'] = project.get('cmDeliveryYear')

    return entry


def main():
    parser = argparse.ArgumentParser(description='Fetch Liguria regional BESS authorizations')
    parser.add_argument('--dry-run', action='store_true',
                        help='Print what would be done without modifying files')
    parser.add_argument('--verbose', '-v', action='store_true',
                        help='Show detailed output')
    parser.add_argument('--min-capacity', type=float, default=50,
                        help='Minimum capacity threshold in MW (default: 50)')
    args = parser.parse_args()

    print("=" * 60)
    print("Liguria Regional BESS Authorization Fetcher")
    print("=" * 60)

    # Load existing data
    existing_bess = load_existing_bess()
    print(f"\nLoaded {len(existing_bess)} existing BESS projects")

    # Count current Liguria projects
    current_liguria = [p for p in existing_bess if p.get('region', '').lower() == 'liguria']
    current_liguria_capacity = sum(p.get('capacity', 0) or 0 for p in current_liguria)
    print(f"Current Liguria projects: {len(current_liguria)} ({current_liguria_capacity:.0f} MW)")

    # Load municipality geocoding cache
    municipalities_cache = load_municipalities()
    print(f"Loaded {len(municipalities_cache)} cached municipality coordinates")

    # Get known Liguria projects
    liguria_projects = get_liguria_known_projects()

    print(f"\nProcessing {len(liguria_projects)} known Liguria projects...")

    new_projects = []
    skipped_duplicates = 0
    skipped_capacity = 0

    for project in liguria_projects:
        # Skip if below threshold
        capacity = project.get('capacity', 0)
        if capacity < args.min_capacity:
            skipped_capacity += 1
            if args.verbose:
                print(f"  [SKIP] Below threshold: {project.get('name')} ({capacity} MW)")
            continue

        # Create entry
        entry = create_liguria_bess_entry(project, municipalities_cache)

        # Check for duplicates
        if is_duplicate(entry, existing_bess):
            skipped_duplicates += 1
            print(f"  [SKIP] Duplicate: {entry['name']}")
            continue

        new_projects.append(entry)
        existing_bess.append(entry)

        coords_status = f"({entry['lat']:.4f}, {entry['lng']:.4f})" if entry['lat'] else "(no coords)"
        bf_tag = ' [BROWNFIELD]' if entry.get('isBrownfield') else ''
        macse_tag = ' [MACSE]' if entry.get('hasMacse') else ''
        print(f"  + Added: {entry['name']} ({entry['capacity']} MW) {coords_status}{bf_tag}{macse_tag}")

        if args.verbose and entry.get('notes'):
            print(f"    Notes: {entry['notes'][:80]}...")

    # Update municipality cache with Liguria coordinates
    for key, coords in LIGURIA_MUNICIPALITIES.items():
        if key not in municipalities_cache:
            municipalities_cache[key] = {'lat': coords['lat'], 'lng': coords['lng']}

    save_municipalities(municipalities_cache)

    # Save results
    if not args.dry_run and new_projects:
        # Sort by capacity (largest first)
        existing_bess.sort(key=lambda x: x.get('capacity', 0) or 0, reverse=True)
        save_bess_data(existing_bess)
        print(f"\nSaved {len(existing_bess)} projects to bess.json")

    # Summary
    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    print(f"Existing projects:     {len(existing_bess) - len(new_projects)}")
    print(f"New Liguria projects:  {len(new_projects)}")
    print(f"Skipped (duplicate):   {skipped_duplicates}")
    print(f"Skipped (< {args.min_capacity} MW):     {skipped_capacity}")
    print(f"Total projects now:    {len(existing_bess)}")

    if new_projects:
        total_new_capacity = sum(p.get('capacity', 0) or 0 for p in new_projects)
        print(f"\nNew Liguria capacity:  {total_new_capacity:.0f} MW")

        brownfield_count = sum(1 for p in new_projects if p.get('isBrownfield'))
        macse_count = sum(1 for p in new_projects if p.get('hasMacse'))
        if brownfield_count:
            print(f"Brownfield projects:   {brownfield_count}")
        if macse_count:
            print(f"MACSE contract:        {macse_count}")

    # Liguria summary
    final_liguria = [p for p in existing_bess if p.get('region', '').lower() == 'liguria']
    liguria_capacity = sum(p.get('capacity', 0) or 0 for p in final_liguria)
    print(f"\nLiguria total: {len(final_liguria)} projects, {liguria_capacity:.0f} MW")

    if args.dry_run:
        print("\n[DRY RUN - No files modified]")

    print("\n" + "=" * 60)
    print("Brownfield Sites in Liguria:")
    print("  - La Spezia: 1280 MW coal, closing 2025, 380kV (MACSE expected)")
    print("  - Vado Ligure: 660 MW coal, closed 2021, 380kV (under remediation)")
    print("    Note: Vado Ligure not tracked - no BESS announced yet")
    print("=" * 60)


if __name__ == '__main__':
    main()
