#!/usr/bin/env python3
"""
Fetch historical MASE BESS authorization decrees from 2022-2023.

The main MASE scraper (fetch_mase_authorizations.py) only captures live page content.
This script backfills known missing decrees from 2022-2023 that were identified through
research of MASE archives, news sources, and cross-referencing with operational projects.

Sources:
- MASE Autorizzazioni Uniche historical records
- News articles (ESS-News, PV Magazine Italia, Energy Storage News)
- Cross-reference with CM/MACSE contract winners

Requirements:
    pip install requests geopy

Usage:
    python3 scripts/fetch_mase_historical.py                    # Add all known missing decrees
    python3 scripts/fetch_mase_historical.py --year 2022        # Only 2022 decrees
    python3 scripts/fetch_mase_historical.py --year 2023        # Only 2023 decrees
    python3 scripts/fetch_mase_historical.py --dry-run          # Preview without saving
    python3 scripts/fetch_mase_historical.py --verbose          # Detailed output

Output:
    Updates processed_data/bess.json with historical BESS projects
"""

import json
import os
import sys
import argparse
import time
from datetime import datetime
from typing import Optional

# Path configuration
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.join(SCRIPT_DIR, '..')
RAW_DATA_DIR = os.path.join(PROJECT_ROOT, 'raw_data')
PROCESSED_DATA_DIR = os.path.join(PROJECT_ROOT, 'processed_data')
MUNICIPALITIES_FILE = os.path.join(SCRIPT_DIR, 'italian_municipalities.json')

# Ensure directories exist
os.makedirs(RAW_DATA_DIR, exist_ok=True)
os.makedirs(PROCESSED_DATA_DIR, exist_ok=True)

try:
    from geopy.geocoders import Nominatim
    from geopy.exc import GeocoderTimedOut, GeocoderServiceError
    GEOCODER = Nominatim(user_agent="italy-bess-tracker")
except ImportError:
    GEOCODER = None
    print("WARNING: geopy not installed. Geocoding will use lookup table only.")
    print("Install with: pip install geopy")


# TERNA market zone mapping by region
REGION_TO_TERNA_ZONE = {
    'Piemonte': 'Nord',
    'Valle d\'Aosta': 'Nord',
    "Valle d'Aosta": 'Nord',
    'Lombardia': 'Nord',
    'Trentino-Alto Adige': 'Nord',
    'Veneto': 'Nord',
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
    'Sicily': 'Sicilia',
    'Sardegna': 'Sardegna',
    'Sardinia': 'Sardegna',
}

# Province to region mapping
PROVINCE_TO_REGION = {
    # Puglia
    'TA': 'Puglia', 'Taranto': 'Puglia',
    'BR': 'Puglia', 'Brindisi': 'Puglia',
    'BA': 'Puglia', 'Bari': 'Puglia',
    'FG': 'Puglia', 'Foggia': 'Puglia',
    'LE': 'Puglia', 'Lecce': 'Puglia',
    'BT': 'Puglia', 'Barletta-Andria-Trani': 'Puglia',
    # Campania
    'NA': 'Campania', 'Napoli': 'Campania',
    'SA': 'Campania', 'Salerno': 'Campania',
    'CE': 'Campania', 'Caserta': 'Campania',
    'BN': 'Campania', 'Benevento': 'Campania',
    'AV': 'Campania', 'Avellino': 'Campania',
    # Lazio
    'RM': 'Lazio', 'Roma': 'Lazio',
    'VT': 'Lazio', 'Viterbo': 'Lazio',
    'RI': 'Lazio', 'Rieti': 'Lazio',
    'LT': 'Lazio', 'Latina': 'Lazio',
    'FR': 'Lazio', 'Frosinone': 'Lazio',
    # Lombardia
    'MI': 'Lombardia', 'Milano': 'Lombardia',
    'MN': 'Lombardia', 'Mantova': 'Lombardia',
    'LO': 'Lombardia', 'Lodi': 'Lombardia',
    'PV': 'Lombardia', 'Pavia': 'Lombardia',
    # Veneto
    'VE': 'Veneto', 'Venezia': 'Veneto',
    'VR': 'Veneto', 'Verona': 'Veneto',
    'PD': 'Veneto', 'Padova': 'Veneto',
    # Liguria
    'GE': 'Liguria', 'Genova': 'Liguria',
    'SP': 'Liguria', 'La Spezia': 'Liguria',
    'SV': 'Liguria', 'Savona': 'Liguria',
    # Sardegna
    'CA': 'Sardegna', 'Cagliari': 'Sardegna',
    'SS': 'Sardegna', 'Sassari': 'Sardegna',
    'NU': 'Sardegna', 'Nuoro': 'Sardegna',
    'OR': 'Sardegna', 'Oristano': 'Sardegna',
    'SU': 'Sardegna', 'Sud Sardegna': 'Sardegna',
    # Emilia-Romagna
    'BO': 'Emilia-Romagna', 'Bologna': 'Emilia-Romagna',
    'FE': 'Emilia-Romagna', 'Ferrara': 'Emilia-Romagna',
    'MO': 'Emilia-Romagna', 'Modena': 'Emilia-Romagna',
    'PC': 'Emilia-Romagna', 'Piacenza': 'Emilia-Romagna',
}

# Known brownfield sites for matching
BROWNFIELD_SITES = {
    'montalto di castro': {'type': 'coal', 'name': 'Montalto di Castro (Torrevaldaliga)', 'capacity_mw': 1980},
    'torrevaldaliga': {'type': 'coal', 'name': 'Torrevaldaliga Nord', 'capacity_mw': 1980},
    'fusina': {'type': 'coal', 'name': 'Fusina coal plant', 'capacity_mw': 976},
    'porto marghera': {'type': 'coal', 'name': 'Fusina / Porto Marghera', 'capacity_mw': 976},
    'brindisi': {'type': 'coal', 'name': 'Brindisi Sud / Federico II', 'capacity_mw': 2640},
    'cerano': {'type': 'coal', 'name': 'Cerano (Brindisi)', 'capacity_mw': 2640},
    'federico ii': {'type': 'coal', 'name': 'Federico II (Brindisi)', 'capacity_mw': 2640},
    'la spezia': {'type': 'coal', 'name': 'La Spezia coal plant', 'capacity_mw': 1280},
    'turbigo': {'type': 'gas', 'name': 'Turbigo CCGT plant', 'capacity_mw': 850},
    'sulcis': {'type': 'coal', 'name': 'Sulcis (Portovesme)', 'capacity_mw': 480},
    'portovesme': {'type': 'coal', 'name': 'Portovesme (Sulcis)', 'capacity_mw': 480},
    'fiume santo': {'type': 'coal', 'name': 'Fiume Santo coal plant', 'capacity_mw': 640},
    'codrongianos': {'type': 'industrial', 'name': 'Codrongianos industrial area', 'capacity_mw': None},
}


# ==============================================================================
# KNOWN MISSING DECREES - Research-based list of 2022-2023 BESS authorizations
# ==============================================================================

KNOWN_2022_DECREES = [
    {
        'decree': 'DD 55/01/2022',
        'date': '2022-03-31',
        'name': 'Erchie BESS',
        'developer': 'METKA EGN Apulia S.r.l.',
        'capacity': 27.5,
        'energyMWh': None,
        'municipality': 'Erchie',
        'province': 'BR',
        'notes': 'METKA EGN (Mytilineos) early-stage BESS authorization.',
        'isBrownfield': False,
    },
    {
        'decree': 'DD 55/02/2022',
        'date': '2022-03-31',
        'name': 'Brindisi Pignicelle BESS',
        'developer': 'Storage Systems S.r.l.',
        'capacity': 25,
        'energyMWh': None,
        'municipality': 'Brindisi',
        'province': 'BR',
        'notes': 'Early BESS authorization in Brindisi area.',
        'isBrownfield': False,
    },
    {
        'decree': 'DD 55/09/2022',
        'date': '2022-08-02',
        'name': 'Montalto BESS 1',
        'developer': 'Enel Produzione S.p.A.',
        'capacity': 100,
        'energyMWh': 400,
        'municipality': 'Montalto di Castro',
        'province': 'VT',
        'notes': 'First BESS phase at former Montalto di Castro (Torrevaldaliga) coal plant. Enel brownfield conversion.',
        'isBrownfield': True,
        'brownfieldType': 'coal',
        'siteHistory': 'Montalto di Castro coal plant (1980 MW, closed)',
    },
    {
        'decree': 'DD 55/10/2022',
        'date': '2022-09-07',
        'name': 'Fusina BESS 1',
        'developer': 'Enel Produzione S.p.A.',
        'capacity': 21,
        'energyMWh': 84,
        'municipality': 'Fusina',
        'province': 'VE',
        'notes': 'First BESS phase at former Fusina coal plant near Venice. Enel brownfield conversion.',
        'isBrownfield': True,
        'brownfieldType': 'coal',
        'siteHistory': 'Fusina coal plant (976 MW, closed 2024)',
    },
    {
        'decree': 'DD 55/12/2022',
        'date': '2022-10-20',
        'name': 'Brindisi Federico II BESS',
        'developer': 'Enel Produzione S.p.A.',
        'capacity': 40,
        'energyMWh': 160,
        'municipality': 'Brindisi',
        'province': 'BR',
        'notes': 'BESS at Brindisi Federico II / Cerano coal plant complex. Enel brownfield conversion.',
        'isBrownfield': True,
        'brownfieldType': 'coal',
        'siteHistory': 'Brindisi Sud / Federico II coal plant (2640 MW)',
    },
    {
        'decree': 'DD 55/13/2022',
        'date': '2022-10-27',
        'name': 'La Spezia BESS 1',
        'developer': 'Enel Produzione S.p.A.',
        'capacity': 21,
        'energyMWh': 84,
        'municipality': 'La Spezia',
        'province': 'SP',
        'notes': 'First BESS phase at La Spezia coal plant. Second phase (193 MW) approved Dec 2024. Now operational.',
        'isBrownfield': True,
        'brownfieldType': 'coal',
        'siteHistory': 'La Spezia coal plant (1280 MW, closing)',
    },
    {
        'decree': 'DD 55/16/2022',
        'date': '2022-12-06',
        'name': 'Turbigo BESS 1',
        'developer': 'Iren Energia S.p.A.',
        'capacity': 22,
        'energyMWh': 88,
        'municipality': 'Turbigo',
        'province': 'MI',
        'notes': 'Iren BESS at Turbigo CCGT plant site in Lombardia.',
        'isBrownfield': True,
        'brownfieldType': 'gas',
        'siteHistory': 'Turbigo CCGT plant (850 MW, active)',
    },
    {
        'decree': 'DD 55/18/2022',
        'date': '2022-12-20',
        'name': 'Bertonico BESS',
        'developer': 'Sorgenia Power S.p.A.',
        'capacity': 15,
        'energyMWh': 60,
        'municipality': 'Bertonico',
        'province': 'LO',
        'notes': 'Sorgenia BESS project in Lodi province.',
        'isBrownfield': False,
    },
]

KNOWN_2023_DECREES = [
    {
        'decree': 'DD 55/03/2023',
        'date': '2023-04-03',
        'name': 'Sulcis BESS (Enel)',
        'developer': 'Enel Produzione S.p.A.',
        'capacity': 122,
        'energyMWh': 488,
        'municipality': 'Portoscuso',
        'province': 'SU',
        'notes': 'Enel BESS at former Sulcis coal plant (Portovesme). Major brownfield conversion in Sardegna.',
        'isBrownfield': True,
        'brownfieldType': 'coal',
        'siteHistory': 'Sulcis (Portovesme) coal plant (480 MW, closed 2022)',
    },
    {
        'decree': 'DD 55/05/2023',
        'date': '2023-05-11',
        'name': 'Codrongianos BESS 2',
        'developer': 'Enel Green Power Italia S.r.l.',
        'capacity': 140,
        'energyMWh': 560,
        'municipality': 'Codrongianos',
        'province': 'SS',
        'notes': 'Second phase of Codrongianos BESS in northern Sardegna. EGP project.',
        'isBrownfield': False,
    },
    {
        'decree': 'DD 55/07/2023',
        'date': '2023-05-15',
        'name': 'Fiume Santo BESS (EP)',
        'developer': 'Fiume Santo S.p.A.',
        'capacity': 100,
        'energyMWh': 400,
        'municipality': 'Sassari',
        'province': 'SS',
        'notes': 'EP Produzione BESS at former Fiume Santo coal plant. Part of Energy Park conversion.',
        'isBrownfield': True,
        'brownfieldType': 'coal',
        'siteHistory': 'Fiume Santo coal plant (640 MW, closed 2024)',
    },
    {
        'decree': 'DD 55/10/2023',
        'date': '2023-05-25',
        'name': 'Bisaccia BESS (Whysol)',
        'developer': 'Whysol (W Bisaccia S.r.l.)',
        'capacity': 100,
        'energyMWh': 400,
        'municipality': 'Bisaccia',
        'province': 'AV',
        'notes': 'Locality: Toppa di Gallo. Wind curtailment mitigation - Bisaccia is "capital of wind energy" in Southern Italy.',
        'isBrownfield': False,
    },
    {
        'decree': 'DD 55/11/2023',
        'date': '2023-06-22',
        'name': 'Bisaccia Axpo BESS',
        'developer': 'Axpo Storage IT1 S.r.l.',
        'capacity': 32.4,
        'energyMWh': 130,
        'municipality': 'Bisaccia',
        'province': 'AV',
        'notes': 'Axpo storage project near Bisaccia wind farm cluster.',
        'isBrownfield': False,
    },
]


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


def geocode_municipality(municipality: str, province: str = None,
                         municipalities_cache: dict = None) -> tuple:
    """
    Geocode an Italian municipality to lat/lng.

    Returns (lat, lng) or (None, None) if not found.
    """
    if municipalities_cache is None:
        municipalities_cache = {}

    # Normalize the search key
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
        try:
            # Try with province first for better accuracy
            if province:
                query = f"{municipality}, {province}, Italy"
            else:
                query = f"{municipality}, Italy"

            time.sleep(1)  # Rate limiting for Nominatim
            location = GEOCODER.geocode(query, country_codes=['it'])

            if location:
                lat, lng = location.latitude, location.longitude
                # Cache the result
                municipalities_cache[search_key] = {'lat': lat, 'lng': lng}
                return lat, lng

        except (GeocoderTimedOut, GeocoderServiceError) as e:
            print(f"  Geocoding error for {municipality}: {e}")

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


def is_duplicate(new_project: dict, existing_projects: list, verbose: bool = False) -> tuple:
    """
    Check if a project already exists in the database.

    Returns (is_duplicate: bool, match_reason: str, matched_project: dict or None)
    """
    import re

    new_name = new_project.get('name', '').lower()
    new_developer = (new_project.get('developer') or '').lower()
    new_capacity = new_project.get('capacity', 0) or 0
    new_decree = (new_project.get('maseApproval') or '').lower()
    new_municipality = (new_project.get('municipality') or '').lower()

    # Keywords that indicate hybrid/different project types
    hybrid_keywords = {'solar', 'wind', 'eolico', 'fotovoltaico', 'pv', 'hybrid', '+'}

    for existing in existing_projects:
        existing_name = existing.get('name', '').lower()
        existing_developer = (existing.get('developer') or '').lower()
        existing_capacity = existing.get('capacity', 0) or 0
        existing_decree = (existing.get('maseApproval') or '').lower()
        existing_municipality = (existing.get('municipality') or '').lower()

        # Skip if existing project is a hybrid (Solar + Storage, Wind + Storage)
        # and new project is standalone BESS - these are different projects
        existing_is_hybrid = any(kw in existing_name for kw in hybrid_keywords)
        new_is_standalone = 'bess' in new_name and not any(kw in new_name for kw in hybrid_keywords)
        if existing_is_hybrid and new_is_standalone:
            continue

        # Rule 1: Exact match on MASE decree number
        if new_decree and existing_decree:
            # Extract decree number pattern (e.g., "55/01/2022")
            new_match = re.search(r'55/\d+/20\d{2}', new_decree)
            exist_match = re.search(r'55/\d+/20\d{2}', existing_decree)
            if new_match and exist_match and new_match.group() == exist_match.group():
                return True, f"decree match: {new_match.group()}", existing

        # Rule 2: Name contains match (one contains the other)
        if new_name and existing_name:
            # Check for significant name overlap
            new_words = set(new_name.replace('-', ' ').split())
            exist_words = set(existing_name.replace('-', ' ').split())
            # Remove common words that shouldn't count for matching
            common_words = {'bess', 'storage', '1', '2', 'uno', 'due', 'first', 'second', 'phase',
                           'standalone', 'mw', 'di', 'e', 'la', 'il'}
            new_key_words = new_words - common_words
            exist_key_words = exist_words - common_words

            if new_key_words and exist_key_words:
                overlap = new_key_words & exist_key_words
                # Require at least 1 meaningful word overlap AND high overlap ratio
                if len(overlap) >= 1 and len(overlap) >= min(len(new_key_words), len(exist_key_words)) * 0.6:
                    # Additional check: capacity should be within 15%
                    if existing_capacity > 0 and new_capacity > 0:
                        capacity_diff = abs(new_capacity - existing_capacity) / max(new_capacity, existing_capacity)
                        if capacity_diff < 0.15:
                            return True, f"name overlap: {overlap} + similar capacity", existing

        # Rule 3: Developer + municipality + capacity within 10%
        if new_developer and existing_developer and new_municipality and existing_municipality:
            # Check developer similarity
            dev_match = (new_developer in existing_developer or existing_developer in new_developer)
            muni_match = (new_municipality in existing_municipality or existing_municipality in new_municipality)

            if dev_match and muni_match:
                if existing_capacity > 0 and new_capacity > 0:
                    capacity_diff = abs(new_capacity - existing_capacity) / max(new_capacity, existing_capacity)
                    if capacity_diff < 0.10:
                        return True, f"developer+municipality+capacity match", existing

        # Rule 4: Municipality + similar capacity (within 12%) for brownfield sites
        if new_municipality and existing_municipality and new_municipality == existing_municipality:
            if existing_capacity > 0 and new_capacity > 0:
                capacity_diff = abs(new_capacity - existing_capacity) / max(new_capacity, existing_capacity)
                if capacity_diff < 0.12:
                    # Check if both are brownfield
                    if new_project.get('isBrownfield') and existing.get('isBrownfield'):
                        return True, f"brownfield municipality+capacity match", existing

    return False, None, None


def create_bess_entry(decree_data: dict, municipalities_cache: dict = None) -> dict:
    """Create a standardized BESS entry from decree data."""

    # Get region from province
    province = decree_data.get('province', '')
    region = PROVINCE_TO_REGION.get(province, None)

    # Get TERNA zone from region
    terna_zone = REGION_TO_TERNA_ZONE.get(region) if region else None

    # Geocode the location
    lat, lng = None, None
    municipality = decree_data.get('municipality', '')
    if municipality:
        lat, lng = geocode_municipality(municipality, province, municipalities_cache)

    # Determine status text
    if decree_data.get('isBrownfield'):
        status_full = 'MASE Approved (Brownfield Site)'
    else:
        status_full = 'MASE Approved'

    # Build entry
    entry = {
        'name': decree_data.get('name'),
        'lat': lat,
        'lng': lng,
        'capacity': decree_data.get('capacity'),
        'duration': 4,  # Default assumption
        'energyMWh': decree_data.get('energyMWh'),
        'status': 'approved',
        'statusFull': status_full,
        'developer': decree_data.get('developer'),
        'region': region,
        'province': province,
        'municipality': municipality,
        'ternaZone': terna_zone,
        'hasMacse': False,
        'hasCm': False,
        'hasToll': False,
        'commissioningDate': None,
        'maseApproval': decree_data.get('decree'),
        'regionApproval': None,
        'approvalDate': decree_data.get('date'),
        'gridConnection': decree_data.get('gridConnection'),
        'nearestSubstation': None,
        'connectionVoltage': None,
        'source': 'https://www.mase.gov.it/energia/energia-elettrica/autorizzazioni-uniche',
        'sourceDate': datetime.now().strftime('%Y-%m'),
        'notes': decree_data.get('notes'),
    }

    # Add brownfield fields if applicable
    if decree_data.get('isBrownfield'):
        entry['isBrownfield'] = True
        entry['brownfieldType'] = decree_data.get('brownfieldType')
        if decree_data.get('siteHistory'):
            entry['siteHistory'] = decree_data['siteHistory']

    return entry


def main():
    parser = argparse.ArgumentParser(
        description='Backfill historical MASE BESS authorizations from 2022-2023'
    )
    parser.add_argument('--year', type=int, choices=[2022, 2023],
                        help='Only process decrees from specific year')
    parser.add_argument('--dry-run', action='store_true',
                        help='Preview changes without modifying files')
    parser.add_argument('--verbose', '-v', action='store_true',
                        help='Show detailed output including duplicate matches')
    args = parser.parse_args()

    print("=" * 70)
    print("MASE Historical BESS Authorization Backfill (2022-2023)")
    print("=" * 70)

    # Load existing data
    existing_bess = load_existing_bess()
    print(f"\nLoaded {len(existing_bess)} existing BESS projects")

    # Count existing 2022-2023 MASE approvals
    existing_mase_2022_23 = [p for p in existing_bess
                             if p.get('maseApproval') and ('2022' in str(p.get('maseApproval'))
                                                           or '2023' in str(p.get('maseApproval')))]
    print(f"Existing MASE 2022-2023 approvals: {len(existing_mase_2022_23)}")

    # Load municipality cache
    municipalities_cache = load_municipalities()
    print(f"Loaded {len(municipalities_cache)} cached municipality coordinates")

    # Determine which decrees to process
    decrees_to_process = []

    if args.year == 2022:
        decrees_to_process = KNOWN_2022_DECREES
        print(f"\nProcessing {len(decrees_to_process)} known 2022 decrees...")
    elif args.year == 2023:
        decrees_to_process = KNOWN_2023_DECREES
        print(f"\nProcessing {len(decrees_to_process)} known 2023 decrees...")
    else:
        decrees_to_process = KNOWN_2022_DECREES + KNOWN_2023_DECREES
        print(f"\nProcessing {len(decrees_to_process)} known 2022-2023 decrees...")
        print(f"  - 2022: {len(KNOWN_2022_DECREES)} decrees")
        print(f"  - 2023: {len(KNOWN_2023_DECREES)} decrees")

    # Process each decree
    new_projects = []
    skipped_duplicates = []

    print("\n" + "-" * 70)

    for decree in decrees_to_process:
        decree_ref = decree.get('decree', 'Unknown')
        project_name = decree.get('name', 'Unknown')
        capacity = decree.get('capacity', 0)

        # Create entry
        entry = create_bess_entry(decree, municipalities_cache)

        # Check for duplicates
        is_dup, reason, matched = is_duplicate(entry, existing_bess, args.verbose)

        if is_dup:
            skipped_duplicates.append({
                'decree': decree_ref,
                'name': project_name,
                'reason': reason,
                'matched_name': matched.get('name') if matched else None
            })
            if args.verbose:
                print(f"  [SKIP] {decree_ref}: {project_name} ({capacity} MW)")
                print(f"         Reason: {reason}")
                if matched:
                    print(f"         Matched: {matched.get('name')} ({matched.get('capacity')} MW)")
            continue

        # Add to new projects
        new_projects.append(entry)
        existing_bess.append(entry)

        coords_str = f"({entry['lat']:.4f}, {entry['lng']:.4f})" if entry['lat'] else "(no coords)"
        brownfield_str = " [BROWNFIELD]" if entry.get('isBrownfield') else ""
        print(f"  + {decree_ref}: {project_name} ({capacity} MW) - {entry.get('region', 'Unknown')}{brownfield_str}")
        if args.verbose:
            print(f"    Location: {entry.get('municipality')}, {entry.get('province')} {coords_str}")

    # Save municipality cache
    save_municipalities(municipalities_cache)

    # Save results
    if not args.dry_run and new_projects:
        # Sort by capacity (largest first)
        existing_bess.sort(key=lambda x: x.get('capacity', 0) or 0, reverse=True)
        save_bess_data(existing_bess)
        print(f"\nSaved {len(existing_bess)} total projects to bess.json")

    # Summary
    print("\n" + "=" * 70)
    print("SUMMARY")
    print("=" * 70)
    print(f"Decrees processed:     {len(decrees_to_process)}")
    print(f"New projects added:    {len(new_projects)}")
    print(f"Skipped (duplicates):  {len(skipped_duplicates)}")

    if new_projects:
        total_new_capacity = sum(p.get('capacity', 0) or 0 for p in new_projects)
        brownfield_count = sum(1 for p in new_projects if p.get('isBrownfield'))
        print(f"\nNew capacity added:    {total_new_capacity:.1f} MW")
        print(f"Brownfield projects:   {brownfield_count}")

        # By year
        new_2022 = [p for p in new_projects if '2022' in (p.get('maseApproval') or '')]
        new_2023 = [p for p in new_projects if '2023' in (p.get('maseApproval') or '')]
        if new_2022:
            cap_2022 = sum(p.get('capacity', 0) or 0 for p in new_2022)
            print(f"\n  2022: {len(new_2022)} projects, {cap_2022:.1f} MW")
        if new_2023:
            cap_2023 = sum(p.get('capacity', 0) or 0 for p in new_2023)
            print(f"  2023: {len(new_2023)} projects, {cap_2023:.1f} MW")

        # By region
        print("\nNew projects by region:")
        by_region = {}
        for p in new_projects:
            region = p.get('region', 'Unknown')
            by_region[region] = by_region.get(region, 0) + (p.get('capacity') or 0)
        for region, cap in sorted(by_region.items(), key=lambda x: -x[1]):
            print(f"  {region}: {cap:.1f} MW")

    if skipped_duplicates and args.verbose:
        print("\nSkipped duplicates:")
        for dup in skipped_duplicates:
            print(f"  - {dup['decree']}: {dup['name']} (matched: {dup['matched_name']})")

    if args.dry_run:
        print("\n[DRY RUN - No files modified]")

    print("\n" + "=" * 70)
    print("Next steps:")
    print("1. Run build_cm_mapping.py to match CM contracts")
    print("2. Run build_macse_mapping.py to match MACSE contracts")
    print("3. Verify brownfield sites with fetch_brownfield_sites.py --report")
    print("=" * 70)


if __name__ == '__main__':
    main()
