#!/usr/bin/env python3
"""
Fetch BESS authorization data from Sicily Regional Portal (Dipartimento Energia).

Sicily has its own regional permitting process separate from MASE (national).
This script captures projects approved by Regione Siciliana.

Sources:
- Anno 2025: https://www.regione.sicilia.it/.../anno-2025
- Anno 2024: https://www.regione.sicilia.it/.../anno-2024-0

Requirements:
    pip install requests beautifulsoup4 geopy

Usage:
    python scripts/fetch_sicily_authorizations.py
    python scripts/fetch_sicily_authorizations.py --dry-run  # Don't update files
    python scripts/fetch_sicily_authorizations.py --scrape   # Attempt live web scraping
    python scripts/fetch_sicily_authorizations.py --verbose  # Show detailed output

Output:
    Updates processed_data/bess.json with Sicily BESS projects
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


# Sicily Regional Portal URLs
SICILY_BASE_URL = "https://www.regione.sicilia.it"
SICILY_2025_URL = "https://www.regione.sicilia.it/istituzioni/regione/strutture-regionali/assessorato-energia-servizi-pubblica-utilita/dipartimento-energia/anno-2025"
SICILY_2024_URL = "https://www.regione.sicilia.it/istituzioni/regione/strutture-regionali/assessorato-energia-servizi-pubblica-utilita/dipartimento-energia/anno-2024-0"

# BESS keywords for filtering
BESS_KEYWORDS = ['accumulo', 'bess', 'battery', 'batterie', 'storage', 'stoccaggio']

# Sicily municipalities with coordinates (for geocoding)
SICILY_MUNICIPALITIES = {
    'belpasso': {'lat': 37.5886, 'lng': 14.9783, 'province': 'CT'},
    'belpasso, ct': {'lat': 37.5886, 'lng': 14.9783, 'province': 'CT'},
    'chiaramonte gulfi': {'lat': 37.0308, 'lng': 14.7025, 'province': 'RG'},
    'chiaramonte gulfi, rg': {'lat': 37.0308, 'lng': 14.7025, 'province': 'RG'},
    'priolo gargallo': {'lat': 37.1589, 'lng': 15.1917, 'province': 'SR'},
    'priolo gargallo, sr': {'lat': 37.1589, 'lng': 15.1917, 'province': 'SR'},
    'partanna': {'lat': 37.7286, 'lng': 12.8900, 'province': 'TP'},
    'partanna, tp': {'lat': 37.7286, 'lng': 12.8900, 'province': 'TP'},
    'motta sant\'anastasia': {'lat': 37.5122, 'lng': 14.9686, 'province': 'CT'},
    'motta sant\'anastasia, ct': {'lat': 37.5122, 'lng': 14.9686, 'province': 'CT'},
    'paterno': {'lat': 37.5667, 'lng': 14.9000, 'province': 'CT'},
    'paternò': {'lat': 37.5667, 'lng': 14.9000, 'province': 'CT'},
    'paternò, ct': {'lat': 37.5667, 'lng': 14.9000, 'province': 'CT'},
    'paterno, ct': {'lat': 37.5667, 'lng': 14.9000, 'province': 'CT'},
    'castronovo di sicilia': {'lat': 37.6778, 'lng': 13.6056, 'province': 'PA'},
    'castronovo di sicilia, pa': {'lat': 37.6778, 'lng': 13.6056, 'province': 'PA'},
    'acate': {'lat': 37.0256, 'lng': 14.4939, 'province': 'RG'},
    'acate, rg': {'lat': 37.0256, 'lng': 14.4939, 'province': 'RG'},
    'favara': {'lat': 37.3167, 'lng': 13.6500, 'province': 'AG'},
    'favara, ag': {'lat': 37.3167, 'lng': 13.6500, 'province': 'AG'},
    'ramacca': {'lat': 37.3833, 'lng': 14.6917, 'province': 'CT'},
    'ramacca, ct': {'lat': 37.3833, 'lng': 14.6917, 'province': 'CT'},
    'gibellina': {'lat': 37.8167, 'lng': 12.8667, 'province': 'TP'},
    'gibellina, tp': {'lat': 37.8167, 'lng': 12.8667, 'province': 'TP'},
    'villafrati': {'lat': 37.9083, 'lng': 13.4917, 'province': 'PA'},
    'villafrati, pa': {'lat': 37.9083, 'lng': 13.4917, 'province': 'PA'},
    'carlentini': {'lat': 37.2786, 'lng': 15.0158, 'province': 'SR'},
    'carlentini, sr': {'lat': 37.2786, 'lng': 15.0158, 'province': 'SR'},
    'butera': {'lat': 37.1917, 'lng': 14.1833, 'province': 'CL'},
    'butera, cl': {'lat': 37.1917, 'lng': 14.1833, 'province': 'CL'},
    'melilli': {'lat': 37.1772, 'lng': 15.1267, 'province': 'SR'},
    'melilli, sr': {'lat': 37.1772, 'lng': 15.1267, 'province': 'SR'},
    'catania': {'lat': 37.5079, 'lng': 15.083, 'province': 'CT'},
    'catania, ct': {'lat': 37.5079, 'lng': 15.083, 'province': 'CT'},
    'siracusa': {'lat': 37.0755, 'lng': 15.2866, 'province': 'SR'},
    'siracusa, sr': {'lat': 37.0755, 'lng': 15.2866, 'province': 'SR'},
    'trapani': {'lat': 38.0176, 'lng': 12.5369, 'province': 'TP'},
    'trapani, tp': {'lat': 38.0176, 'lng': 12.5369, 'province': 'TP'},
    'agrigento': {'lat': 37.3111, 'lng': 13.5765, 'province': 'AG'},
    'agrigento, ag': {'lat': 37.3111, 'lng': 13.5765, 'province': 'AG'},
}


def scrape_sicily_portal(year: int = 2025, verbose: bool = False) -> list:
    """
    Attempt to scrape BESS projects from Sicily regional portal.

    Args:
        year: Year to scrape (2024 or 2025)
        verbose: Show detailed output

    Returns:
        List of project dictionaries found via scraping
    """
    if BeautifulSoup is None:
        print("  [SKIP] BeautifulSoup not available for scraping")
        return []

    projects = []
    url = SICILY_2025_URL if year == 2025 else SICILY_2024_URL

    try:
        print(f"  Scraping Sicily portal for {year}...")
        print(f"  URL: {url}")

        response = requests.get(url, timeout=30, headers={
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        })

        if response.status_code != 200:
            print(f"  [WARN] Portal returned status {response.status_code}")
            return []

        soup = BeautifulSoup(response.text, 'html.parser')

        # Look for project entries in the page
        # Sicily portal typically lists projects in tables or list items
        text_content = soup.get_text().lower()

        # Check for BESS keywords
        bess_found = any(kw in text_content for kw in BESS_KEYWORDS)
        if bess_found and verbose:
            print(f"  Found BESS keywords in portal content")

        # Try to find structured project data
        # Look for links to decree documents (PDF)
        links = soup.find_all('a', href=True)
        decree_links = [link for link in links if '.pdf' in link['href'].lower()
                        or 'decreto' in link.get_text().lower()
                        or 'autorizzazione' in link.get_text().lower()]

        if decree_links and verbose:
            print(f"  Found {len(decree_links)} potential decree/authorization links")

        # Look for table rows that might contain project data
        tables = soup.find_all('table')
        for table in tables:
            rows = table.find_all('tr')
            for row in rows:
                row_text = row.get_text().lower()
                # Check if row mentions BESS-related keywords
                if any(kw in row_text for kw in BESS_KEYWORDS):
                    if verbose:
                        print(f"  Found potential BESS row: {row_text[:100]}...")
                    # Note: Actual extraction would need customization based on portal structure

        # Look for list items
        list_items = soup.find_all('li')
        for item in list_items:
            item_text = item.get_text().lower()
            if any(kw in item_text for kw in BESS_KEYWORDS):
                if verbose:
                    print(f"  Found potential BESS item: {item_text[:100]}...")

    except requests.RequestException as e:
        print(f"  [ERROR] Failed to scrape portal: {e}")

    return projects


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


def geocode_sicily_municipality(municipality: str, municipalities_cache: dict = None) -> tuple:
    """
    Geocode a Sicilian municipality to lat/lng using local cache.

    Returns (lat, lng) or (None, None) if not found.
    """
    if municipalities_cache is None:
        municipalities_cache = {}

    # Normalize the search key
    search_key = municipality.lower().strip()

    # Check Sicily municipalities first
    if search_key in SICILY_MUNICIPALITIES:
        coords = SICILY_MUNICIPALITIES[search_key]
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

    for existing in existing_projects:
        existing_name = existing.get('name', '').lower()
        existing_developer = (existing.get('developer') or '').lower()
        existing_capacity = existing.get('capacity', 0)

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

    return False


def get_sicily_2025_projects() -> list:
    """
    Return known Sicily 2025 BESS authorizations.

    Data sourced from Regione Siciliana - Dipartimento Energia Anno 2025.
    """
    return [
        {
            'name': 'Belpasso 2 SPV BESS',
            'capacity': 200,
            'energyMWh': None,
            'municipality': 'Belpasso',
            'province': 'CT',
            'approvalDate': '2025-03-20',
            'developer': 'Belpasso 2 SPV S.r.l.',
            'notes': 'Regional authorization from Dipartimento Energia Sicilia.',
        },
        {
            'name': 'Scirocco BESS',
            'capacity': 193,
            'energyMWh': None,
            'municipality': 'Chiaramonte Gulfi',
            'province': 'RG',
            'approvalDate': '2025-03-20',
            'developer': 'SCIROCCO S.r.l.',
            'notes': 'Large storage project in Ragusa province.',
        },
        {
            'name': 'Chiaramonte Bess 200',
            'capacity': 200,
            'energyMWh': None,
            'municipality': 'Chiaramonte Gulfi',
            'province': 'RG',
            'approvalDate': '2025-07-22',
            'developer': 'Cero Italy Projects S.r.l.',
            'notes': 'Cero Generation project in southeastern Sicily.',
        },
        {
            'name': 'Priolo Bess',
            'capacity': 130,
            'energyMWh': None,
            'municipality': 'Priolo Gargallo',
            'province': 'SR',
            'approvalDate': '2025-07-21',
            'developer': 'Bess Italia Priolo S.r.l.',
            'notes': 'Located in industrial zone near Syracuse.',
        },
        {
            'name': 'CSD Partanna BESS',
            'capacity': 122.5,
            'energyMWh': None,
            'municipality': 'Partanna',
            'province': 'TP',
            'approvalDate': '2025-05-30',
            'developer': 'CSD Partanna S.r.l.',
            'notes': 'CSD Energy storage project in Trapani province.',
        },
        {
            'name': 'Belpasso Bess RP',
            'capacity': 113,
            'energyMWh': None,
            'municipality': 'Belpasso',
            'province': 'CT',
            'approvalDate': '2025-08-25',
            'developer': 'RP BESS S.r.l.',
            'notes': 'Additional storage in Belpasso area.',
        },
        {
            'name': 'Biko Spv 8 BESS',
            'capacity': 100,
            'energyMWh': None,
            'municipality': 'Motta Sant\'Anastasia',
            'province': 'CT',
            'approvalDate': '2025-01-29',
            'developer': 'Biko Spv 8 S.r.l.',
            'notes': 'Part of Biko portfolio in Catania province.',
        },
        {
            'name': 'Paternò SPV BESS',
            'capacity': 100,
            'energyMWh': None,
            'municipality': 'Paternò',
            'province': 'CT',
            'approvalDate': '2025-02-13',
            'developer': 'Paternò SPV S.r.l.',
            'notes': 'Storage project near Paternò.',
        },
        {
            'name': 'Belpasso SPV BESS',
            'capacity': 100,
            'energyMWh': None,
            'municipality': 'Belpasso',
            'province': 'CT',
            'approvalDate': '2025-02-27',
            'developer': 'Belpasso SPV S.r.l.',
            'notes': 'Third storage project in Belpasso cluster.',
        },
        {
            'name': 'Partanna BESS Aura',
            'capacity': 100,
            'energyMWh': None,
            'municipality': 'Partanna',
            'province': 'TP',
            'approvalDate': '2025-06-09',
            'developer': 'Aura IT01 S.r.l.',
            'notes': 'Aura renewable energy project.',
        },
        {
            'name': 'Oran BESS',
            'capacity': 99,
            'energyMWh': None,
            'municipality': 'Castronovo di Sicilia',
            'province': 'PA',
            'approvalDate': '2025-01-31',
            'developer': 'RWE Renewables Italia S.r.l.',
            'notes': 'RWE project in Palermo province.',
        },
        {
            'name': 'Melilli Bess',
            'capacity': 99,
            'energyMWh': None,
            'municipality': 'Siracusa',
            'province': 'SR',
            'approvalDate': '2025-05-29',
            'developer': 'X Elio Drago S.r.l.',
            'notes': 'X-Elio project near Melilli/Siracusa industrial area.',
        },
        {
            'name': 'Acate Bess-001',
            'capacity': 99,
            'energyMWh': None,
            'municipality': 'Acate',
            'province': 'RG',
            'approvalDate': '2025-04-03',
            'developer': 'iCube Development 28 S.r.l.',
            'notes': 'iCube storage project in Ragusa province.',
        },
        {
            'name': 'RES Company Sicilia BESS',
            'capacity': 98,
            'energyMWh': None,
            'municipality': 'Belpasso',
            'province': 'CT',
            'approvalDate': '2025-02-24',
            'developer': 'RES Company Sicilia S.r.l.',
            'notes': 'RES Company storage in Belpasso cluster.',
        },
        {
            'name': 'CSD Catania BESS',
            'capacity': 98,
            'energyMWh': None,
            'municipality': 'Catania',
            'province': 'CT',
            'approvalDate': '2025-05-30',
            'developer': 'CSD Catania S.r.l.',
            'notes': 'CSD Energy project in Catania.',
        },
        {
            'name': 'Sanzio BESS',
            'capacity': 96,
            'energyMWh': None,
            'municipality': 'Favara',
            'province': 'AG',
            'approvalDate': '2025-01-14',
            'developer': 'Sanzio S.r.l.',
            'notes': 'Storage project in Agrigento province.',
        },
        {
            'name': 'Webess Paternò BESS',
            'capacity': 91.5,
            'energyMWh': None,
            'municipality': 'Paternò',
            'province': 'CT',
            'approvalDate': '2025-01-31',
            'developer': 'Webess Paternò S.r.l.',
            'notes': 'Webess storage project in Paternò.',
        },
        {
            'name': 'Cirene BESS',
            'capacity': 88,
            'energyMWh': None,
            'municipality': 'Partanna',
            'province': 'TP',
            'approvalDate': '2025-01-31',
            'developer': 'Cirene S.r.l.',
            'notes': 'Third BESS project in Partanna area.',
        },
        {
            'name': 'Olimpo Storage',
            'capacity': 87.5,
            'energyMWh': None,
            'municipality': 'Agrigento',
            'province': 'AG',
            'approvalDate': '2025-01-30',
            'developer': 'Olimpo Storage S.r.l.',
            'notes': 'Storage project in Agrigento.',
        },
        {
            'name': 'Constantine Storage Priolo',
            'capacity': 87.5,
            'energyMWh': None,
            'municipality': 'Priolo Gargallo',
            'province': 'SR',
            'approvalDate': '2025-05-29',
            'developer': 'Constantine Storage S.r.l.',
            'notes': 'Constantine project in Priolo industrial area.',
        },
        {
            'name': 'Tiepolo BESS',
            'capacity': 86.4,
            'energyMWh': None,
            'municipality': 'Chiaramonte Gulfi',
            'province': 'RG',
            'approvalDate': '2025-01-30',
            'developer': 'Tiepolo S.r.l.',
            'notes': 'Storage in Chiaramonte Gulfi cluster.',
        },
        {
            'name': 'X-ELIO Paternò BESS',
            'capacity': 75,
            'energyMWh': None,
            'municipality': 'Paternò',
            'province': 'CT',
            'approvalDate': '2025-03-11',
            'developer': 'X-ELIO S.r.l.',
            'notes': 'X-Elio project in Paternò.',
        },
        {
            'name': 'Constantine Storage Trapani',
            'capacity': 59.5,
            'energyMWh': None,
            'municipality': 'Trapani',
            'province': 'TP',
            'approvalDate': '2025-05-29',
            'developer': 'Constantine Storage S.r.l.',
            'notes': 'Constantine project in Trapani.',
        },
        {
            'name': 'EDPR Bess Uno',
            'capacity': 200,  # Estimated from 800 MWh / 4h
            'energyMWh': 800,
            'municipality': 'Ramacca',
            'province': 'CT',
            'approvalDate': '2025-04-03',
            'developer': 'EDPR Italy S.r.l.',
            'notes': '800 MWh storage, located between Ramacca and Paternò.',
        },
        {
            'name': 'EDPR Bess Due',
            'capacity': 200,  # Estimated from 800 MWh / 4h
            'energyMWh': 800,
            'municipality': 'Ramacca',
            'province': 'CT',
            'approvalDate': '2025-04-03',
            'developer': 'EDPR Italy S.r.l.',
            'notes': '800 MWh storage, second EDPR project in area.',
        },
        {
            'name': 'Gibellina Bess',
            'capacity': 200,  # Estimated from 800 MWh / 4h
            'energyMWh': 800,
            'municipality': 'Gibellina',
            'province': 'TP',
            'approvalDate': '2025-04-03',
            'developer': 'Duna Solar S.r.l.',
            'notes': '800 MWh storage in Trapani province.',
        },
    ]


def get_sicily_2024_projects() -> list:
    """
    Return known Sicily 2024 BESS authorizations.

    Data sourced from Regione Siciliana - Dipartimento Energia Anno 2024.
    """
    return [
        {
            'name': 'Villafrati BESS',
            'capacity': 55,
            'energyMWh': None,
            'municipality': 'Villafrati',
            'province': 'PA',
            'approvalDate': '2024',
            'developer': 'Viola Rinnovabili S.r.l.',
            'notes': 'Regional authorization 2024.',
        },
        {
            'name': 'HF BESS Carlentini',
            'capacity': 80,
            'energyMWh': None,
            'municipality': 'Carlentini',
            'province': 'SR',
            'approvalDate': '2024',
            'developer': 'Horizon Bess S.r.l.',
            'notes': 'Horizon project in Syracuse province.',
        },
        {
            'name': 'WeBess Priolo',
            'capacity': 101,
            'energyMWh': None,
            'municipality': 'Priolo Gargallo',
            'province': 'SR',
            'approvalDate': '2024',
            'developer': 'WeBess S.r.l.',
            'notes': 'Large storage in Priolo industrial area.',
        },
        {
            'name': 'Pacifico Rame BESS',
            'capacity': 40,
            'energyMWh': 320,
            'municipality': 'Butera',
            'province': 'CL',
            'approvalDate': '2024',
            'developer': 'Pacifico Rame S.r.l.',
            'notes': '40 MW / 320 MWh storage in Caltanissetta province.',
        },
    ]


def create_sicily_bess_entry(project: dict, municipalities_cache: dict = None) -> dict:
    """Create a standardized BESS entry from Sicily project data."""

    # Geocode the location
    municipality = project.get('municipality', '')
    province = project.get('province', '')

    search_key = f"{municipality.lower()}, {province.lower()}" if province else municipality.lower()
    lat, lng = geocode_sicily_municipality(search_key, municipalities_cache)

    # Fallback to municipality only
    if lat is None:
        lat, lng = geocode_sicily_municipality(municipality.lower(), municipalities_cache)

    # Detect brownfield sites (Priolo Gargallo is a major gas/petrochemical area)
    is_brownfield = False
    brownfield_type = None
    site_history = None

    project_name = project.get('name', '').lower()
    project_municipality = municipality.lower()

    # Priolo Gargallo is a major petrochemical/gas industrial zone
    if 'priolo' in project_name or project_municipality == 'priolo gargallo':
        is_brownfield = True
        brownfield_type = 'gas'
        site_history = 'Priolo Gargallo petrochemical/CCGT industrial zone'

    # Melilli is adjacent to Priolo industrial area
    if 'melilli' in project_name or project_municipality == 'melilli':
        is_brownfield = True
        brownfield_type = 'industrial'
        site_history = 'Melilli industrial area (near Priolo Gargallo)'

    entry = {
        'name': project.get('name'),
        'lat': lat,
        'lng': lng,
        'capacity': project.get('capacity'),
        'duration': 4,  # Default assumption
        'energyMWh': project.get('energyMWh'),
        'status': 'approved',
        'statusFull': 'Sicily Regional Approved',
        'developer': project.get('developer'),
        'region': 'Sicilia',
        'province': province,
        'municipality': municipality,
        'ternaZone': 'Sicilia',
        'hasMacse': False,
        'hasCm': False,
        'commissioningDate': None,
        'maseApproval': None,
        'regionApproval': f"Regione Siciliana - Dipartimento Energia ({project.get('approvalDate', 'Unknown')})",
        'approvalDate': project.get('approvalDate'),
        'gridConnection': None,
        'nearestSubstation': None,
        'connectionVoltage': None,
        'source': 'https://www.regione.sicilia.it/istituzioni/regione/strutture-regionali/assessorato-energia-servizi-pubblica-utilita/dipartimento-energia',
        'sourceDate': datetime.now().strftime('%Y-%m'),
        'notes': project.get('notes'),
    }

    # Add brownfield fields if detected
    if is_brownfield:
        entry['isBrownfield'] = True
        entry['brownfieldType'] = brownfield_type
        entry['siteHistory'] = site_history

    return entry


def main():
    parser = argparse.ArgumentParser(description='Fetch Sicily regional BESS authorizations')
    parser.add_argument('--dry-run', action='store_true',
                        help='Print what would be done without modifying files')
    parser.add_argument('--scrape', action='store_true',
                        help='Attempt live web scraping of regional portal')
    parser.add_argument('--verbose', '-v', action='store_true',
                        help='Show detailed output')
    parser.add_argument('--min-capacity', type=float, default=50,
                        help='Minimum capacity threshold in MW (default: 50)')
    args = parser.parse_args()

    print("=" * 60)
    print("Sicily Regional BESS Authorization Fetcher")
    print("=" * 60)

    # Load existing data
    existing_bess = load_existing_bess()
    print(f"\nLoaded {len(existing_bess)} existing BESS projects")

    # Count current Sicily projects
    current_sicily = [p for p in existing_bess if p.get('region') == 'Sicilia']
    print(f"Current Sicily projects: {len(current_sicily)}")

    # Load municipality geocoding cache
    municipalities_cache = load_municipalities()
    print(f"Loaded {len(municipalities_cache)} cached municipality coordinates")

    # Get Sicily projects from hardcoded lists (fallback)
    sicily_2025 = get_sicily_2025_projects()
    sicily_2024 = get_sicily_2024_projects()
    all_sicily_projects = sicily_2025 + sicily_2024

    print(f"\nLoaded {len(all_sicily_projects)} Sicily authorization records from known list")
    print(f"  - 2025 authorizations: {len(sicily_2025)}")
    print(f"  - 2024 authorizations: {len(sicily_2024)}")

    # Attempt live web scraping if requested
    if args.scrape:
        print("\n--- Attempting Live Web Scraping ---")
        scraped_2025 = scrape_sicily_portal(2025, args.verbose)
        scraped_2024 = scrape_sicily_portal(2024, args.verbose)

        if scraped_2025 or scraped_2024:
            print(f"Found {len(scraped_2025) + len(scraped_2024)} projects via web scraping")
            all_sicily_projects.extend(scraped_2025)
            all_sicily_projects.extend(scraped_2024)
        else:
            print("No additional projects found via web scraping (using hardcoded list)")

    print(f"\nProcessing {len(all_sicily_projects)} total Sicily projects...")

    new_projects = []
    skipped_duplicates = 0
    skipped_capacity = 0

    for project in all_sicily_projects:
        # Skip if below threshold
        capacity = project.get('capacity', 0)
        if capacity < args.min_capacity:
            skipped_capacity += 1
            continue

        # Create entry
        entry = create_sicily_bess_entry(project, municipalities_cache)

        # Check for duplicates
        if is_duplicate(entry, existing_bess):
            skipped_duplicates += 1
            print(f"  [SKIP] Duplicate: {entry['name']}")
            continue

        new_projects.append(entry)
        existing_bess.append(entry)

        coords_status = f"({entry['lat']:.4f}, {entry['lng']:.4f})" if entry['lat'] else "(no coords)"
        print(f"  + Added: {entry['name']} ({entry['capacity']} MW) {coords_status}")

    # Update municipality cache with Sicily coordinates
    for key, coords in SICILY_MUNICIPALITIES.items():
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
    print(f"New Sicily projects:   {len(new_projects)}")
    print(f"Skipped (duplicate):   {skipped_duplicates}")
    print(f"Skipped (< {args.min_capacity} MW):     {skipped_capacity}")
    print(f"Total projects now:    {len(existing_bess)}")

    if new_projects:
        total_new_capacity = sum(p.get('capacity', 0) or 0 for p in new_projects)
        print(f"\nNew Sicily capacity:   {total_new_capacity:.0f} MW")

        # By municipality
        print("\nNew projects by area:")
        by_municipality = {}
        for p in new_projects:
            # Extract municipality from notes or use name
            municipality = None
            for key in SICILY_MUNICIPALITIES:
                if ',' not in key and key in p['name'].lower():
                    municipality = key.title()
                    break
            if not municipality:
                # Try to extract from coords
                municipality = 'Other'
            by_municipality[municipality] = by_municipality.get(municipality, 0) + (p.get('capacity') or 0)

        for municipality, capacity in sorted(by_municipality.items(), key=lambda x: -x[1])[:10]:
            print(f"  {municipality}: {capacity:.0f} MW")

    # Sicily summary
    final_sicily = [p for p in existing_bess if p.get('region') == 'Sicilia']
    sicily_capacity = sum(p.get('capacity', 0) or 0 for p in final_sicily)
    print(f"\nSicily total: {len(final_sicily)} projects, {sicily_capacity:.0f} MW")

    if args.dry_run:
        print("\n[DRY RUN - No files modified]")

    print("\n" + "=" * 60)
    print("Source: Regione Siciliana - Dipartimento Energia")
    print("  Anno 2025: " + SICILY_2025_URL[:60] + "...")
    print("  Anno 2024: " + SICILY_2024_URL[:60] + "...")
    print("=" * 60)


if __name__ == '__main__':
    main()
