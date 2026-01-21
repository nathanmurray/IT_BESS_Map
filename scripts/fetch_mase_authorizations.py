#!/usr/bin/env python3
"""
Fetch BESS authorization data from MASE (Ministero dell'Ambiente e della Sicurezza Energetica).

This script scrapes the MASE Autorizzazioni Uniche page to find BESS project approvals,
extracts project details from decree PDFs, geocodes locations, and merges with existing data.

Sources:
- MASE Autorizzazioni Uniche: https://www.mase.gov.it/energia/energia-elettrica/autorizzazioni-uniche
- Individual decree PDFs (Decreti Direttoriali)

Note: Several regions have SEPARATE regional permitting processes:
      - Sicily: Dipartimento Energia (use --include-sicily)
      - Sardegna: Regional VIA (use --include-sardegna)
      - Lazio/Liguria/Lombardia: Brownfield SCIA permits (use --include-lazio, etc.)

Requirements:
    pip install requests beautifulsoup4 pdfplumber geopy

Usage:
    python scripts/fetch_mase_authorizations.py
    python scripts/fetch_mase_authorizations.py --dry-run  # Don't update files
    python scripts/fetch_mase_authorizations.py --include-sicily  # Also run Sicily fetcher
    python scripts/fetch_mase_authorizations.py --include-lazio --include-liguria --include-lombardia  # Brownfield regions

Output:
    Updates processed_data/bess.json with new BESS projects
"""

import json
import os
import re
import sys
import time
import argparse
from datetime import datetime
from pathlib import Path
from typing import Optional

# Configuration defaults
DEFAULT_MIN_CAPACITY_MW = 25  # Lowered from 50 MW to capture more projects
MAX_PDF_PAGES = 10  # Extended from 5 to capture complete data
PDF_DOWNLOAD_RETRIES = 3  # Number of retry attempts for failed downloads
PDF_RETRY_DELAY = 5  # Seconds between retry attempts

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
    print("ERROR: beautifulsoup4 package required. Install with: pip install beautifulsoup4")
    sys.exit(1)

try:
    import pdfplumber
except ImportError:
    pdfplumber = None
    print("WARNING: pdfplumber not installed. PDF parsing will be limited.")
    print("Install with: pip install pdfplumber")

try:
    from geopy.geocoders import Nominatim
    from geopy.exc import GeocoderTimedOut, GeocoderServiceError
    GEOCODER = Nominatim(user_agent="italy-bess-tracker")
except ImportError:
    GEOCODER = None
    print("WARNING: geopy not installed. Geocoding will use lookup table only.")
    print("Install with: pip install geopy")


# MASE website URLs
MASE_BASE_URL = "https://www.mase.gov.it"
MASE_AUTHORIZATIONS_URL = "https://www.mase.gov.it/energia/energia-elettrica/autorizzazioni-uniche"

# Keywords for identifying BESS projects
BESS_KEYWORDS = [
    'accumulo', 'bess', 'battery', 'batterie', 'storage',
    'stoccaggio energia', 'sistema di accumulo'
]

# Keywords for brownfield site detection in PDFs
BROWNFIELD_KEYWORDS = {
    'site_indicators': [
        'ex centrale', 'ex impianto', 'ex stabilimento',
        'riconversione', 'riqualificazione', 'dismissione',
        'sito industriale', 'area industriale', 'polo energetico',
        'centrale dismessa', 'impianto dismesso',
        'brownfield', 'conversion'
    ],
    'coal': [
        'centrale a carbone', 'carbone', 'coal',
        'federico ii', 'cerano', 'torrevaldaliga'
    ],
    'gas': [
        'ccgt', 'ciclo combinato', 'turbogas', 'metano',
        'centrale a gas', 'gas naturale'
    ],
    'thermal': [
        'termoelettrica', 'termica', 'olio combustibile',
        'fuel oil', 'centrale termica'
    ],
    'industrial': [
        'petrolchimico', 'raffineria', 'acciaieria',
        'siderurgico', 'industriale', 'porto industriale'
    ]
}

# SCIA indicators (fast-track brownfield permits)
SCIA_KEYWORDS = [
    'scia', 'segnalazione certificata', 'inizio attività',
    'comunicazione inizio lavori', 'procedura semplificata'
]

# Known brownfield plant names for pattern matching
KNOWN_BROWNFIELD_SITES = {
    'brindisi': {'type': 'coal', 'name': 'Brindisi Sud / Federico II'},
    'cerano': {'type': 'coal', 'name': 'Cerano (Brindisi)'},
    'federico ii': {'type': 'coal', 'name': 'Federico II (Brindisi)'},
    'civitavecchia': {'type': 'coal', 'name': 'Civitavecchia / Torrevaldaliga'},
    'torrevaldaliga': {'type': 'coal', 'name': 'Torrevaldaliga Nord'},
    'la spezia': {'type': 'coal', 'name': 'La Spezia'},
    'fusina': {'type': 'coal', 'name': 'Fusina'},
    'monfalcone': {'type': 'coal', 'name': 'Monfalcone'},
    'sulcis': {'type': 'coal', 'name': 'Sulcis (Portovesme)'},
    'portovesme': {'type': 'coal', 'name': 'Portovesme'},
    'fiume santo': {'type': 'coal', 'name': 'Fiume Santo'},
    'vado ligure': {'type': 'coal', 'name': 'Vado Ligure'},
    'tavazzano': {'type': 'thermal', 'name': 'Tavazzano e Montanaso'},
    'montanaso': {'type': 'thermal', 'name': 'Tavazzano e Montanaso'},
    'la casella': {'type': 'gas', 'name': 'La Casella'},
    'ferrara': {'type': 'industrial', 'name': 'Ferrara Energy Center'},
    'ottana': {'type': 'petrochemical', 'name': 'Ottana'},
    'turbigo': {'type': 'gas', 'name': 'Turbigo'},
    'ostiglia': {'type': 'gas', 'name': 'Ostiglia'},
    'porto corsini': {'type': 'gas', 'name': 'Porto Corsini (Ravenna)'},
}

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

# Province to region mapping (common provinces)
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
    # Basilicata
    'PZ': 'Basilicata', 'Potenza': 'Basilicata',
    'MT': 'Basilicata', 'Matera': 'Basilicata',
    # Calabria
    'CS': 'Calabria', 'Cosenza': 'Calabria',
    'CZ': 'Calabria', 'Catanzaro': 'Calabria',
    'RC': 'Calabria', 'Reggio Calabria': 'Calabria',
    'KR': 'Calabria', 'Crotone': 'Calabria',
    'VV': 'Calabria', 'Vibo Valentia': 'Calabria',
    # Sicilia
    'PA': 'Sicilia', 'Palermo': 'Sicilia',
    'CT': 'Sicilia', 'Catania': 'Sicilia',
    'ME': 'Sicilia', 'Messina': 'Sicilia',
    'SR': 'Sicilia', 'Siracusa': 'Sicilia',
    'RG': 'Sicilia', 'Ragusa': 'Sicilia',
    'AG': 'Sicilia', 'Agrigento': 'Sicilia',
    'CL': 'Sicilia', 'Caltanissetta': 'Sicilia',
    'EN': 'Sicilia', 'Enna': 'Sicilia',
    'TP': 'Sicilia', 'Trapani': 'Sicilia',
    # Sardegna
    'CA': 'Sardegna', 'Cagliari': 'Sardegna',
    'SS': 'Sardegna', 'Sassari': 'Sardegna',
    'NU': 'Sardegna', 'Nuoro': 'Sardegna',
    'OR': 'Sardegna', 'Oristano': 'Sardegna',
    'SU': 'Sardegna', 'Sud Sardegna': 'Sardegna',
    # Lazio
    'RM': 'Lazio', 'Roma': 'Lazio',
    'VT': 'Lazio', 'Viterbo': 'Lazio',
    'RI': 'Lazio', 'Rieti': 'Lazio',
    'LT': 'Lazio', 'Latina': 'Lazio',
    'FR': 'Lazio', 'Frosinone': 'Lazio',
    # Lombardia
    'MI': 'Lombardia', 'Milano': 'Lombardia',
    'MN': 'Lombardia', 'Mantova': 'Lombardia',
    # Toscana
    'PI': 'Toscana', 'Pisa': 'Toscana',
    'FI': 'Toscana', 'Firenze': 'Toscana',
    'LI': 'Toscana', 'Livorno': 'Toscana',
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


def extract_capacity_from_text(text: str) -> Optional[float]:
    """Extract MW capacity from text using regex patterns."""
    # Patterns to match capacity
    patterns = [
        r'(\d+(?:[.,]\d+)?)\s*MW(?:p)?(?:\s|$|,|\))',  # 78 MW, 78MW, 78 MWp
        r'potenza\s+(?:di\s+)?(\d+(?:[.,]\d+)?)\s*MW',  # potenza di 78 MW
        r'capacit[aà]\s+(?:di\s+)?(\d+(?:[.,]\d+)?)\s*MW',  # capacità di 78 MW
    ]

    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            capacity_str = match.group(1).replace(',', '.')
            try:
                return float(capacity_str)
            except ValueError:
                continue

    return None


def extract_energy_from_text(text: str) -> Optional[float]:
    """Extract MWh energy capacity from text."""
    patterns = [
        r'(\d+(?:[.,]\d+)?)\s*MWh',  # 312 MWh
        r'energia\s+(?:di\s+)?(\d+(?:[.,]\d+)?)\s*MWh',
    ]

    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            energy_str = match.group(1).replace(',', '.')
            try:
                return float(energy_str)
            except ValueError:
                continue

    return None


def extract_developer_from_text(text: str) -> Optional[str]:
    """Extract developer/company name from text."""
    # Patterns to match company names
    patterns = [
        r'(?:proponente|richiedente|società)\s*[:\s]+([A-Z][A-Za-z0-9\s\.\-\']+(?:S\.r\.l\.|S\.p\.A\.|S\.R\.L\.|S\.P\.A\.))',
        r'([A-Z][A-Za-z0-9\s]+(?:S\.r\.l\.|S\.p\.A\.|S\.R\.L\.|S\.P\.A\.))',
    ]

    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            developer = match.group(1).strip()
            # Clean up common suffixes
            developer = re.sub(r'\s+', ' ', developer)
            return developer

    return None


def extract_location_from_text(text: str) -> tuple:
    """
    Extract location (municipality, province) from text.

    Returns (municipality, province, region) tuple.
    """
    # Pattern: "Comune di X (YY)" or "comuni di X e Y (ZZ)"
    patterns = [
        r'[Cc]omun[ei]\s+di\s+([A-Za-zÀ-ú\s\-]+)\s*\(([A-Z]{2})\)',
        r'[Ll]ocalit[aà]\s+(?:di\s+)?([A-Za-zÀ-ú\s\-]+)',
        r'[Pp]rovincia\s+di\s+([A-Za-zÀ-ú\s\-]+)',
    ]

    municipality = None
    province = None

    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            if len(match.groups()) >= 2:
                municipality = match.group(1).strip()
                province = match.group(2).strip()
            else:
                municipality = match.group(1).strip()
            break

    # Determine region from province
    region = None
    if province:
        region = PROVINCE_TO_REGION.get(province)

    return municipality, province, region


def detect_brownfield_status(text: str) -> dict:
    """
    Detect brownfield site indicators from PDF text.

    Returns dict with:
    - isBrownfield: bool
    - brownfieldType: str (coal, gas, thermal, industrial, petrochemical, unknown)
    - brownfieldSite: str (matched known site name)
    - hasScia: bool (SCIA fast-track permit indicator)
    - permitType: str (VIA, SCIA, or unknown)
    - brownfieldIndicators: list (matched keywords)
    """
    text_lower = text.lower()

    result = {
        'isBrownfield': False,
        'brownfieldType': None,
        'brownfieldSite': None,
        'hasScia': False,
        'permitType': 'VIA',  # Default to standard VIA process
        'brownfieldIndicators': []
    }

    # Check for SCIA indicators (fast-track brownfield permit)
    for kw in SCIA_KEYWORDS:
        if kw in text_lower:
            result['hasScia'] = True
            result['permitType'] = 'SCIA'
            result['brownfieldIndicators'].append(f'scia:{kw}')
            break

    # Check for general brownfield site indicators
    for indicator in BROWNFIELD_KEYWORDS['site_indicators']:
        if indicator in text_lower:
            result['isBrownfield'] = True
            result['brownfieldIndicators'].append(f'indicator:{indicator}')

    # Determine brownfield type by checking type-specific keywords
    brownfield_type_scores = {}
    for bf_type in ['coal', 'gas', 'thermal', 'industrial']:
        score = 0
        for kw in BROWNFIELD_KEYWORDS.get(bf_type, []):
            if kw in text_lower:
                score += 1
                result['brownfieldIndicators'].append(f'{bf_type}:{kw}')
        if score > 0:
            brownfield_type_scores[bf_type] = score

    # Set brownfield type based on highest score
    if brownfield_type_scores:
        result['isBrownfield'] = True
        result['brownfieldType'] = max(brownfield_type_scores, key=brownfield_type_scores.get)

    # Check for known brownfield site names
    for site_key, site_info in KNOWN_BROWNFIELD_SITES.items():
        if site_key in text_lower:
            result['isBrownfield'] = True
            result['brownfieldType'] = site_info['type']
            result['brownfieldSite'] = site_info['name']
            result['brownfieldIndicators'].append(f'known_site:{site_key}')
            break

    # If brownfield detected but no specific type, mark as unknown
    if result['isBrownfield'] and not result['brownfieldType']:
        result['brownfieldType'] = 'unknown'

    return result


def parse_decree_pdf(pdf_path: str) -> dict:
    """
    Parse a MASE decree PDF to extract project details.

    Returns dict with extracted fields including brownfield detection.
    """
    if pdfplumber is None:
        return {}

    extracted = {
        'name': None,
        'developer': None,
        'capacity': None,
        'energyMWh': None,
        'municipality': None,
        'province': None,
        'region': None,
        # Brownfield fields
        'isBrownfield': False,
        'brownfieldType': None,
        'brownfieldSite': None,
        'hasScia': False,
        'permitType': 'VIA',
    }

    try:
        with pdfplumber.open(pdf_path) as pdf:
            full_text = ""
            for page in pdf.pages[:MAX_PDF_PAGES]:  # Extended to capture more data
                text = page.extract_text()
                if text:
                    full_text += text + "\n"

            # Check if it's a BESS project
            text_lower = full_text.lower()
            is_bess = any(kw in text_lower for kw in BESS_KEYWORDS)
            if not is_bess:
                return {}

            # Extract fields
            extracted['capacity'] = extract_capacity_from_text(full_text)
            extracted['energyMWh'] = extract_energy_from_text(full_text)
            extracted['developer'] = extract_developer_from_text(full_text)

            municipality, province, region = extract_location_from_text(full_text)
            extracted['municipality'] = municipality
            extracted['province'] = province
            extracted['region'] = region

            # Detect brownfield status
            brownfield_info = detect_brownfield_status(full_text)
            extracted['isBrownfield'] = brownfield_info['isBrownfield']
            extracted['brownfieldType'] = brownfield_info['brownfieldType']
            extracted['brownfieldSite'] = brownfield_info['brownfieldSite']
            extracted['hasScia'] = brownfield_info['hasScia']
            extracted['permitType'] = brownfield_info['permitType']

            # Log brownfield detection if found
            if brownfield_info['isBrownfield']:
                print(f"    Brownfield detected: {brownfield_info['brownfieldType']} "
                      f"(indicators: {len(brownfield_info['brownfieldIndicators'])})")

    except Exception as e:
        print(f"  Error parsing PDF {pdf_path}: {e}")

    return extracted


def fetch_mase_authorization_list() -> list:
    """
    Fetch the list of BESS authorization decrees from MASE website.

    Returns list of dicts with decree info.
    """
    print(f"Fetching authorization list from {MASE_AUTHORIZATIONS_URL}...")

    decrees = []

    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (compatible; Italy-BESS-Tracker/1.0)'
        }
        response = requests.get(MASE_AUTHORIZATIONS_URL, headers=headers, timeout=30)
        response.raise_for_status()

        soup = BeautifulSoup(response.text, 'html.parser')

        # Find links to PDF decrees
        for link in soup.find_all('a', href=True):
            href = link['href']
            text = link.get_text().lower()

            # Look for decree PDFs
            if '.pdf' in href.lower():
                # Check if it might be BESS-related
                if any(kw in text for kw in BESS_KEYWORDS) or 'decreto' in text:
                    full_url = href if href.startswith('http') else MASE_BASE_URL + href
                    decrees.append({
                        'url': full_url,
                        'title': link.get_text().strip(),
                    })

        print(f"  Found {len(decrees)} potential decree PDFs")

    except requests.exceptions.RequestException as e:
        print(f"  Error fetching MASE page: {e}")

    return decrees


def download_pdf(url: str, output_dir: str, retries: int = PDF_DOWNLOAD_RETRIES) -> Optional[str]:
    """Download a PDF file with retry logic and return local path."""
    filename = os.path.basename(url.split('?')[0])
    if not filename.endswith('.pdf'):
        filename += '.pdf'

    local_path = os.path.join(output_dir, filename)

    # Skip if already downloaded
    if os.path.exists(local_path):
        return local_path

    headers = {
        'User-Agent': 'Mozilla/5.0 (compatible; Italy-BESS-Tracker/1.0)'
    }

    last_error = None
    for attempt in range(retries):
        try:
            response = requests.get(url, headers=headers, timeout=60)
            response.raise_for_status()

            with open(local_path, 'wb') as f:
                f.write(response.content)

            return local_path

        except requests.exceptions.RequestException as e:
            last_error = e
            if attempt < retries - 1:
                print(f"  Retry {attempt + 1}/{retries} for {filename}: {e}")
                time.sleep(PDF_RETRY_DELAY)
            else:
                print(f"  Failed after {retries} attempts: {url}")
                print(f"    Last error: {e}")

    return None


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
            # Check for similar names (handles slight variations)
            if new_name in existing_name or existing_name in new_name:
                return True

        # Match by developer + similar capacity (within 10%)
        if new_developer and existing_developer:
            if new_developer == existing_developer:
                if abs(new_capacity - existing_capacity) / max(new_capacity, existing_capacity, 1) < 0.1:
                    return True

    return False


def create_bess_entry(project_data: dict, decree_ref: str = None,
                      source_url: str = None, municipalities_cache: dict = None) -> dict:
    """Create a standardized BESS entry from extracted data."""

    # Geocode the location
    lat, lng = None, None
    if project_data.get('municipality'):
        lat, lng = geocode_municipality(
            project_data['municipality'],
            project_data.get('province'),
            municipalities_cache
        )

    # Determine region and TERNA zone
    region = project_data.get('region')
    terna_zone = REGION_TO_TERNA_ZONE.get(region) if region else None

    # Determine status based on brownfield/SCIA
    if project_data.get('hasScia'):
        status_full = 'SCIA Fast-Track Approved (Brownfield)'
    elif project_data.get('isBrownfield'):
        status_full = 'MASE Approved (Brownfield Site)'
    else:
        status_full = 'MASE Approved'

    # Build grid connection string with brownfield info
    grid_connection = project_data.get('gridConnection')
    if project_data.get('brownfieldSite') and not grid_connection:
        grid_connection = f"Former {project_data['brownfieldSite']}"

    entry = {
        'name': project_data.get('name', f"BESS {project_data.get('municipality', 'Unknown')}"),
        'lat': lat,
        'lng': lng,
        'capacity': project_data.get('capacity'),
        'duration': 4,  # Default assumption
        'energyMWh': project_data.get('energyMWh'),
        'status': 'approved',
        'statusFull': status_full,
        'developer': project_data.get('developer'),
        'region': region,
        'ternaZone': terna_zone,
        'hasMacse': False,
        'hasCm': False,
        'commissioningDate': None,
        'maseApproval': decree_ref,
        'regionApproval': None,
        'approvalDate': project_data.get('approvalDate'),
        'gridConnection': grid_connection,
        'nearestSubstation': None,
        'connectionVoltage': project_data.get('connectionVoltage'),
        'source': source_url,
        'sourceDate': datetime.now().strftime('%Y-%m'),
        'notes': project_data.get('notes'),
    }

    # Add brownfield fields if detected
    if project_data.get('isBrownfield'):
        entry['isBrownfield'] = True
        entry['brownfieldType'] = project_data.get('brownfieldType')
        if project_data.get('brownfieldSite'):
            entry['siteHistory'] = project_data['brownfieldSite']

    # Add permit type if SCIA
    if project_data.get('hasScia'):
        entry['permitType'] = 'SCIA'
    elif project_data.get('permitType'):
        entry['permitType'] = project_data['permitType']

    return entry


def add_known_missing_projects(existing_bess: list, municipalities_cache: dict) -> list:
    """
    Add known missing projects that may not be in the MASE scrape.

    These are projects identified from news sources that should be in our database.
    """
    known_projects = [
        {
            'name': 'Avetrana-Erchie BESS',
            'developer': 'SWE IT 21 S.r.l.',
            'capacity': 78,
            'energyMWh': None,
            'municipality': 'Avetrana',
            'province': 'TA',
            'region': 'Puglia',
            'approvalDate': '2025-08-22',
            'maseApproval': 'Decreto Direttoriale n. 55/59/2025',
            'gridConnection': '380/36 kV transformer station',
            'connectionVoltage': 380,
            'notes': '192 battery containers. Construction ~30 months. Located between Avetrana (TA) and Erchie (BR).',
            'source': 'https://www.pv-magazine.it/2025/08/25/ad-avetrana-sorgera-un-impianto-bess-da-78-mw/',
        },
        {
            'name': 'Maddaloni BESS',
            'developer': 'Italy Grid Storage One S.r.l.',
            'capacity': 200,
            'energyMWh': 800,
            'municipality': 'Maddaloni',
            'province': 'CE',
            'region': 'Campania',
            'approvalDate': None,
            'maseApproval': 'DD 55/12/2023 (modified)',
            'gridConnection': None,
            'connectionVoltage': None,
            'notes': '200 MW / 800 MWh storage system.',
            'source': 'https://www.mase.gov.it/energia/energia-elettrica/autorizzazioni-uniche',
        },
        {
            'name': 'Ostiglia BESS',
            'developer': None,
            'capacity': 249,
            'energyMWh': None,
            'municipality': 'Ostiglia',
            'province': 'MN',
            'region': 'Lombardia',
            'approvalDate': None,
            'maseApproval': 'DD 55/32/2024',
            'gridConnection': None,
            'connectionVoltage': None,
            'notes': 'Large-scale storage in northern Italy.',
            'source': 'https://www.mase.gov.it/energia/energia-elettrica/autorizzazioni-uniche',
        },
        {
            'name': 'Fauglia BESS',
            'developer': None,
            'capacity': 50,  # Estimated minimum
            'energyMWh': None,
            'municipality': 'Fauglia',
            'province': 'PI',
            'region': 'Toscana',
            'approvalDate': None,
            'maseApproval': 'DD 55/02/2024',
            'gridConnection': None,
            'connectionVoltage': None,
            'notes': 'MASE authorized project in Tuscany.',
            'source': 'https://www.mase.gov.it/energia/energia-elettrica/autorizzazioni-uniche',
        },
        # August 2025 approvals
        {
            'name': 'San Sostene BESS',
            'developer': 'DFD Green S.r.l. (GreenGo)',
            'capacity': 120,
            'energyMWh': 480,
            'municipality': 'San Sostene',
            'province': 'CZ',
            'region': 'Calabria',
            'approvalDate': '2025-08-25',
            'maseApproval': 'DD 55/62/2025',
            'gridConnection': None,
            'connectionVoltage': None,
            'notes': '120 MW / 480 MWh BESS in Calabria.',
            'source': 'https://www.ess-news.com/2025/08/26/italy-approves-another-273-mw-of-batteries-in-the-south/',
        },
        {
            'name': 'Benevento 2 BESS',
            'developer': 'Neoen Renewables Italia S.r.l.',
            'capacity': 102.6,
            'energyMWh': None,
            'municipality': 'Benevento',
            'province': 'BN',
            'region': 'Campania',
            'approvalDate': '2025-08-25',
            'maseApproval': 'DD 55/61/2025',
            'gridConnection': None,
            'connectionVoltage': None,
            'notes': 'Neoen project in Campania.',
            'source': 'https://www.ess-news.com/2025/08/26/italy-approves-another-273-mw-of-batteries-in-the-south/',
        },
        {
            'name': 'Brindisi A2A BESS',
            'developer': 'A2A EnergieFutura S.p.A.',
            'capacity': 50,
            'energyMWh': None,
            'municipality': 'Brindisi',
            'province': 'BR',
            'region': 'Puglia',
            'approvalDate': '2025-08-25',
            'maseApproval': 'DD 55/60/2025',
            'gridConnection': None,
            'connectionVoltage': None,
            'notes': 'A2A EnergieFutura project in Puglia.',
            'source': 'https://www.ess-news.com/2025/08/26/italy-approves-another-273-mw-of-batteries-in-the-south/',
        },
        {
            'name': 'Ceprano BESS',
            'developer': 'Energy Total Capital Bess Benevento 4 S.r.l.',
            'capacity': 120,
            'energyMWh': None,
            'municipality': 'Ceprano',
            'province': 'FR',
            'region': 'Lazio',
            'approvalDate': '2025-08-18',
            'maseApproval': 'DD 55/58/2025',
            'gridConnection': None,
            'connectionVoltage': None,
            'notes': 'Energy Total Capital project in Lazio.',
            'source': 'https://www.ess-news.com/2025/08/20/italy-permits-more-than-1-gw-of-large-scale-batteries-in-august/',
        },
        # March 2025 approvals
        {
            'name': 'Storage for the Future BESS',
            'developer': 'Storage For The Future S.r.l.',
            'capacity': 99,
            'energyMWh': None,
            'municipality': 'Riardo',
            'province': 'CE',
            'region': 'Campania',
            'approvalDate': '2025-03',
            'maseApproval': 'MASE Approved March 2025',
            'gridConnection': None,
            'connectionVoltage': None,
            'notes': 'Storage For The Future project in Campania.',
            'source': 'https://strategicenergy.eu/storage-800-mw/',
        },
        {
            'name': 'Ferrovia BESS',
            'developer': 'Ferrovia S.r.l.',
            'capacity': 90,
            'energyMWh': None,
            'municipality': 'Cancello ed Arnone',
            'province': 'CE',
            'region': 'Campania',
            'approvalDate': '2025-03',
            'maseApproval': 'MASE Approved March 2025',
            'gridConnection': None,
            'connectionVoltage': None,
            'notes': 'Ferrovia project in Campania.',
            'source': 'https://strategicenergy.eu/storage-800-mw/',
        },
        {
            'name': 'Roverella BESS',
            'developer': None,
            'capacity': 160,
            'energyMWh': None,
            'municipality': 'Tuscania',
            'province': 'VT',
            'region': 'Lazio',
            'approvalDate': '2025-08',
            'maseApproval': 'MASE Approved August 2025',
            'gridConnection': None,
            'connectionVoltage': None,
            'notes': 'Large BESS project in Lazio.',
            'source': 'https://www.ess-news.com/2025/08/20/italy-permits-more-than-1-gw-of-large-scale-batteries-in-august/',
        },
    ]

    added = []
    for project in known_projects:
        # Skip if capacity below threshold
        if project.get('capacity', 0) < 50:
            continue

        # Check for duplicates
        temp_entry = create_bess_entry(project,
                                       project.get('maseApproval'),
                                       project.get('source'),
                                       municipalities_cache)
        temp_entry['name'] = project['name']  # Use the specific name

        if not is_duplicate(temp_entry, existing_bess):
            # Geocode the location
            lat, lng = geocode_municipality(
                project['municipality'],
                project.get('province'),
                municipalities_cache
            )

            entry = {
                'name': project['name'],
                'lat': lat,
                'lng': lng,
                'capacity': project['capacity'],
                'duration': 4,
                'energyMWh': project.get('energyMWh'),
                'status': 'approved',
                'statusFull': 'MASE Approved',
                'developer': project.get('developer'),
                'region': project['region'],
                'ternaZone': REGION_TO_TERNA_ZONE.get(project['region']),
                'hasMacse': False,
                'hasCm': False,
                'commissioningDate': None,
                'maseApproval': project.get('maseApproval'),
                'regionApproval': None,
                'approvalDate': project.get('approvalDate'),
                'gridConnection': project.get('gridConnection'),
                'nearestSubstation': None,
                'connectionVoltage': project.get('connectionVoltage'),
                'source': project.get('source'),
                'sourceDate': datetime.now().strftime('%Y-%m'),
                'notes': project.get('notes'),
            }

            added.append(entry)
            existing_bess.append(entry)
            print(f"  + Added: {project['name']} ({project['capacity']} MW)")

    return added


def main():
    parser = argparse.ArgumentParser(description='Fetch MASE BESS authorizations')
    parser.add_argument('--dry-run', action='store_true',
                        help='Print what would be done without modifying files')
    parser.add_argument('--skip-scrape', action='store_true',
                        help='Skip web scraping, only add known missing projects')
    parser.add_argument('--include-sicily', action='store_true',
                        help='Also fetch Sicily regional authorizations (separate process)')
    parser.add_argument('--include-sardegna', action='store_true',
                        help='Also fetch Sardegna regional authorizations')
    parser.add_argument('--include-lazio', action='store_true',
                        help='Also fetch Lazio regional authorizations (brownfield sites)')
    parser.add_argument('--include-liguria', action='store_true',
                        help='Also fetch Liguria regional authorizations (brownfield sites)')
    parser.add_argument('--include-lombardia', action='store_true',
                        help='Also fetch Lombardia regional authorizations (brownfield sites)')
    parser.add_argument('--min-capacity', type=float, default=DEFAULT_MIN_CAPACITY_MW,
                        help=f'Minimum capacity threshold in MW (default: {DEFAULT_MIN_CAPACITY_MW})')
    args = parser.parse_args()

    print("=" * 60)
    print("MASE BESS Authorization Fetcher")
    print("=" * 60)

    # Load existing data
    existing_bess = load_existing_bess()
    print(f"\nLoaded {len(existing_bess)} existing BESS projects")

    # Load municipality geocoding cache
    municipalities_cache = load_municipalities()
    print(f"Loaded {len(municipalities_cache)} cached municipality coordinates")

    new_projects = []

    # Scrape MASE website (if not skipped)
    if not args.skip_scrape:
        decrees = fetch_mase_authorization_list()

        for decree in decrees[:20]:  # Limit to avoid overloading
            print(f"\nProcessing: {decree['title'][:60]}...")

            # Download PDF
            pdf_path = download_pdf(decree['url'], RAW_DATA_DIR)
            if not pdf_path:
                continue

            # Parse PDF
            extracted = parse_decree_pdf(pdf_path)
            if not extracted.get('capacity'):
                continue

            # Skip if below threshold
            if extracted['capacity'] < args.min_capacity:
                print(f"  Skipping: {extracted['capacity']} MW (below {args.min_capacity} MW threshold)")
                continue

            # Create entry
            entry = create_bess_entry(extracted, decree['title'],
                                      decree['url'], municipalities_cache)

            # Check for duplicates
            if is_duplicate(entry, existing_bess):
                print(f"  Skipping duplicate: {entry['name']}")
                continue

            new_projects.append(entry)
            existing_bess.append(entry)
            print(f"  + Found: {entry['name']} ({entry['capacity']} MW) in {entry['region']}")

    # Add known missing projects
    print("\n" + "-" * 60)
    print("Checking known missing projects...")
    print("-" * 60)
    known_added = add_known_missing_projects(existing_bess, municipalities_cache)
    new_projects.extend(known_added)

    # Save updated municipality cache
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
    print(f"Existing projects:  {len(existing_bess) - len(new_projects)}")
    print(f"New projects found: {len(new_projects)}")
    print(f"Total projects:     {len(existing_bess)}")

    if new_projects:
        total_new_capacity = sum(p.get('capacity', 0) or 0 for p in new_projects)
        print(f"New capacity added: {total_new_capacity:.0f} MW")

        print("\nNew projects:")
        for p in new_projects:
            print(f"  - {p['name']}: {p.get('capacity', 'N/A')} MW ({p.get('region', 'Unknown')})")

    if args.dry_run:
        print("\n[DRY RUN - No files modified]")

    # Optionally run Sicily fetcher
    if args.include_sicily:
        print("\n" + "=" * 60)
        print("Running Sicily regional authorization fetcher...")
        print("=" * 60)
        import subprocess
        sicily_script = os.path.join(SCRIPT_DIR, 'fetch_sicily_authorizations.py')
        sicily_args = [sys.executable, sicily_script]
        if args.dry_run:
            sicily_args.append('--dry-run')
        sicily_args.extend(['--min-capacity', str(args.min_capacity)])
        subprocess.run(sicily_args)

    # Optionally run Sardegna fetcher
    if args.include_sardegna:
        print("\n" + "=" * 60)
        print("Running Sardegna regional authorization fetcher...")
        print("=" * 60)
        import subprocess
        sardegna_script = os.path.join(SCRIPT_DIR, 'fetch_sardegna_authorizations.py')
        sardegna_args = [sys.executable, sardegna_script]
        if args.dry_run:
            sardegna_args.append('--dry-run')
        sardegna_args.extend(['--min-capacity', str(args.min_capacity)])
        subprocess.run(sardegna_args)

    # Optionally run Lazio fetcher (brownfield sites)
    if args.include_lazio:
        print("\n" + "=" * 60)
        print("Running Lazio regional authorization fetcher...")
        print("=" * 60)
        import subprocess
        lazio_script = os.path.join(SCRIPT_DIR, 'fetch_lazio_authorizations.py')
        lazio_args = [sys.executable, lazio_script]
        if args.dry_run:
            lazio_args.append('--dry-run')
        lazio_args.extend(['--min-capacity', str(args.min_capacity)])
        subprocess.run(lazio_args)

    # Optionally run Liguria fetcher (brownfield sites)
    if args.include_liguria:
        print("\n" + "=" * 60)
        print("Running Liguria regional authorization fetcher...")
        print("=" * 60)
        import subprocess
        liguria_script = os.path.join(SCRIPT_DIR, 'fetch_liguria_authorizations.py')
        liguria_args = [sys.executable, liguria_script]
        if args.dry_run:
            liguria_args.append('--dry-run')
        liguria_args.extend(['--min-capacity', str(args.min_capacity)])
        subprocess.run(liguria_args)

    # Optionally run Lombardia fetcher (brownfield sites)
    if args.include_lombardia:
        print("\n" + "=" * 60)
        print("Running Lombardia regional authorization fetcher...")
        print("=" * 60)
        import subprocess
        lombardia_script = os.path.join(SCRIPT_DIR, 'fetch_lombardia_authorizations.py')
        lombardia_args = [sys.executable, lombardia_script]
        if args.dry_run:
            lombardia_args.append('--dry-run')
        # Lombardia uses 25 MW threshold by default
        lombardia_args.extend(['--min-capacity', str(min(args.min_capacity, 25))])
        subprocess.run(lombardia_args)

    print("\n" + "=" * 60)
    print("Next steps:")
    print("1. Review new entries in processed_data/bess.json")
    print("2. Fill in missing coordinates manually if geocoding failed")
    print("3. Reload the Italy map to verify new markers appear")
    step_num = 4
    if not args.include_sicily:
        print(f"{step_num}. Run fetch_sicily_authorizations.py for Sicily projects")
        step_num += 1
    if not args.include_sardegna:
        print(f"{step_num}. Run fetch_sardegna_authorizations.py for Sardegna projects")
        step_num += 1
    if not args.include_lazio:
        print(f"{step_num}. Run fetch_lazio_authorizations.py for Lazio brownfield projects")
        step_num += 1
    if not args.include_liguria:
        print(f"{step_num}. Run fetch_liguria_authorizations.py for Liguria brownfield projects")
        step_num += 1
    if not args.include_lombardia:
        print(f"{step_num}. Run fetch_lombardia_authorizations.py for Lombardia brownfield projects")
    print("=" * 60)


if __name__ == '__main__':
    main()
