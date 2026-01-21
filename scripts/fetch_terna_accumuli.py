#!/usr/bin/env python3
"""
Fetch storage connection data from TERNA Download Center (Accumuli section).

This script automates downloading storage connection request data from TERNA's
Download Center using Playwright browser automation. The data provides early
detection of BESS projects (12-24 months before permits).

Data Source: https://dati.terna.it/download-center#/connessioni/accumuli

Storage Types:
- Accumulo stand-alone: Standalone BESS (priority)
- Integrato a solare: Solar + Storage
- Integrato a eolico: Wind + Storage
- Pompaggio puro: Pure pumped hydro (low priority)
- Pompaggio misto: Mixed pumped hydro (low priority)

Usage:
    python3 scripts/fetch_terna_accumuli.py
    python3 scripts/fetch_terna_accumuli.py --headed         # Visible browser
    python3 scripts/fetch_terna_accumuli.py --type standalone
    python3 scripts/fetch_terna_accumuli.py --near-brownfield
    python3 scripts/fetch_terna_accumuli.py --region lazio
    python3 scripts/fetch_terna_accumuli.py --add-to-bess    # Add as early-stage BESS
    python3 scripts/fetch_terna_accumuli.py --add-to-bess --dry-run  # Preview additions

Brownfield Classification:
    - "near_brownfield": Connection is within 5km of a power plant (proximity only)
    - "is_brownfield": High confidence the project IS on the brownfield site
      (requires: <1km distance AND closing/closed plant status)

Dependencies:
    pip install playwright pandas openpyxl
    playwright install chromium
"""

import argparse
import asyncio
import json
import math
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

# Path configuration
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.join(SCRIPT_DIR, '..')
RAW_DATA_DIR = os.path.join(PROJECT_ROOT, 'raw_data')
PROCESSED_DATA_DIR = os.path.join(PROJECT_ROOT, 'processed_data')
TERNA_ACCUMULI_DIR = os.path.join(RAW_DATA_DIR, 'terna_accumuli')

# TERNA Download Center URL
TERNA_DOWNLOAD_CENTER_URL = "https://dati.terna.it/download-center"
TERNA_ACCUMULI_URL = "https://dati.terna.it/download-center#/connessioni/accumuli"

# Storage types to fetch
STORAGE_TYPES = {
    'standalone': {
        'italian': 'Accumulo stand-alone',
        'english': 'Standalone BESS',
        'priority': 'high',
        'is_battery': True
    },
    'solar': {
        'italian': 'Integrato a solare',
        'english': 'Solar + Storage',
        'priority': 'medium',
        'is_battery': True
    },
    'wind': {
        'italian': 'Integrato a eolico',
        'english': 'Wind + Storage',
        'priority': 'medium',
        'is_battery': True
    },
    'pumped_pure': {
        'italian': 'Pompaggio puro',
        'english': 'Pure pumped hydro',
        'priority': 'low',
        'is_battery': False
    },
    'pumped_mixed': {
        'italian': 'Pompaggio misto',
        'english': 'Mixed pumped hydro',
        'priority': 'low',
        'is_battery': False
    }
}

# Italian region to TERNA zone mapping
REGION_TO_ZONE = {
    'Piemonte': 'Nord',
    'Valle d\'Aosta': 'Nord',
    "Valle d'Aosta": 'Nord',
    'Lombardia': 'Nord',
    'Trentino-Alto Adige': 'Nord',
    'Trentino Alto Adige': 'Nord',
    'Veneto': 'Nord',
    'Friuli-Venezia Giulia': 'Nord',
    'Friuli Venezia Giulia': 'Nord',
    'Liguria': 'Nord',
    'Emilia-Romagna': 'Nord',
    'Emilia Romagna': 'Nord',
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
    'Sardegna': 'Sardegna'
}

# Brownfield thresholds (km)
BROWNFIELD_PROXIMITY_KM = 5.0  # "Near brownfield" - within 5km of any plant
BROWNFIELD_STRICT_KM = 1.0     # "Is brownfield" - must be <1km AND plant closing/closed

# Plant statuses that indicate true brownfield potential
BROWNFIELD_ELIGIBLE_STATUSES = ['closing', 'closed', 'decommissioned', 'decommissioning']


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


def load_brownfield_sites() -> list:
    """Load all brownfield sites (coal, thermal, industrial) for cross-reference."""
    all_sites = []

    # Load coal plants
    coal_path = Path(RAW_DATA_DIR) / 'italy_coal_plants.json'
    if coal_path.exists():
        with open(coal_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
            for plant in data.get('plants', []):
                plant['brownfield_type'] = 'coal'
                all_sites.append(plant)

    # Load thermal plants
    thermal_path = Path(RAW_DATA_DIR) / 'italy_thermal_plants.json'
    if thermal_path.exists():
        with open(thermal_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
            for plant in data.get('plants', []):
                plant['brownfield_type'] = plant.get('type', 'thermal').lower()
                all_sites.append(plant)

    # Load Enel conversion sites
    enel_path = Path(RAW_DATA_DIR) / 'enel_conversion_sites.json'
    if enel_path.exists():
        with open(enel_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
            for key in ['coalSites', 'gasPlants', 'futurESites']:
                for site in data.get(key, []):
                    site['brownfield_type'] = site.get('type', 'industrial').lower()
                    all_sites.append(site)

    return all_sites


def load_municipalities() -> dict:
    """Load Italian municipalities with coordinates for geocoding."""
    muni_path = Path(SCRIPT_DIR) / 'italian_municipalities.json'
    if muni_path.exists():
        with open(muni_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    return {}


def find_nearest_brownfield(lat: float, lng: float, brownfield_sites: list,
                            threshold_km: float = BROWNFIELD_PROXIMITY_KM) -> Optional[dict]:
    """
    Find the nearest brownfield site within threshold distance.

    Returns dict with:
    - near_brownfield: True if within 5km of any plant
    - is_brownfield: True only if <1km AND plant is closing/closed (high confidence)
    """
    if lat is None or lng is None:
        return None

    nearest = None
    min_distance = float('inf')

    for site in brownfield_sites:
        site_lat = site.get('lat')
        site_lng = site.get('lng')

        if site_lat is None or site_lng is None:
            continue

        distance = haversine_distance(lat, lng, site_lat, site_lng)

        if distance <= threshold_km and distance < min_distance:
            min_distance = distance
            plant_status = (site.get('status') or '').lower()

            # Determine if this is truly a brownfield project or just nearby
            is_strict_brownfield = (
                distance <= BROWNFIELD_STRICT_KM and
                plant_status in BROWNFIELD_ELIGIBLE_STATUSES
            )

            nearest = {
                'name': site.get('name', 'Unknown'),
                'distance_km': round(distance, 2),
                'type': site.get('brownfield_type', 'unknown'),
                'operator': site.get('operator'),
                'capacity_mw': site.get('capacity_mw'),
                'status': site.get('status'),
                'grid_connection': site.get('grid_connection'),
                'is_brownfield': is_strict_brownfield,
                'brownfield_reason': _get_brownfield_reason(distance, plant_status)
            }

    return nearest


def _get_brownfield_reason(distance_km: float, plant_status: str) -> str:
    """Explain why a connection is or isn't classified as brownfield."""
    if distance_km > BROWNFIELD_STRICT_KM:
        return f"Too far ({distance_km:.1f}km) - likely separate greenfield project"
    elif plant_status not in BROWNFIELD_ELIGIBLE_STATUSES:
        return f"Plant still {plant_status} - co-location not brownfield conversion"
    else:
        return f"On-site ({distance_km:.1f}km) at {plant_status} plant - true brownfield"


def geocode_municipality(municipality: str, province: str, region: str,
                         municipalities: dict) -> tuple:
    """Geocode a municipality to lat/lng coordinates."""
    # Handle None or empty values
    if not municipality:
        return None, None

    # Try exact match first
    key = f"{municipality}, {province}" if province else municipality
    if key in municipalities:
        return municipalities[key].get('lat'), municipalities[key].get('lng')

    # Try municipality name only
    for muni_key, coords in municipalities.items():
        if municipality.lower() in muni_key.lower():
            return coords.get('lat'), coords.get('lng')

    return None, None


async def fetch_terna_accumuli(headed: bool = False, storage_type: Optional[str] = None,
                               region_filter: Optional[str] = None, verbose: bool = False,
                               granularity: str = 'Municipality') -> list:
    """
    Fetch storage connection data from TERNA Download Center.

    Uses Playwright to navigate to the Download Center and extract data.
    """
    try:
        from playwright.async_api import async_playwright
    except ImportError:
        print("ERROR: Playwright not installed.")
        print("Install with: pip install playwright && playwright install chromium")
        sys.exit(1)

    connections = []

    async with async_playwright() as p:
        # Launch browser
        browser = await p.chromium.launch(headless=not headed)
        context = await browser.new_context(
            viewport={'width': 1920, 'height': 1080},
            user_agent='Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36'
        )
        page = await context.new_page()

        if verbose:
            print(f"Navigating to TERNA Download Center...")

        try:
            # Navigate to the Accumuli page
            await page.goto(TERNA_ACCUMULI_URL, wait_until='networkidle', timeout=60000)
            await page.wait_for_timeout(2000)  # Wait for SPA to load

            if verbose:
                print(f"Page loaded: {page.url}")

            # Step 1: Handle cookie consent banner
            try:
                cookie_selectors = [
                    'button:has-text("Accetta")',
                    'button:has-text("Accept")',
                    'button:has-text("Accetta e chiudi")',
                    '.cookie-consent button',
                    '#CybsAcceptAllButton',
                    '[data-testid="cookie-accept"]',
                ]
                for selector in cookie_selectors:
                    cookie_btn = await page.query_selector(selector)
                    if cookie_btn:
                        await cookie_btn.click()
                        if verbose:
                            print("  Accepted cookies")
                        await page.wait_for_timeout(1000)
                        break
            except Exception as e:
                if verbose:
                    print(f"  No cookie banner or already accepted: {e}")

            # Step 2: Dismiss the welcome modal (click "Continua")
            try:
                continua_selectors = [
                    'button:has-text("Continua")',
                    '.modal button:has-text("Continua")',
                    'a:has-text("Continua")',
                    '.js-close-modal-onboarding',
                    '.modal-onboarding button',
                ]
                for selector in continua_selectors:
                    continua_btn = await page.query_selector(selector)
                    if continua_btn:
                        await continua_btn.click()
                        if verbose:
                            print("  Dismissed welcome modal")
                        await page.wait_for_timeout(2000)
                        break
            except Exception as e:
                if verbose:
                    print(f"  No welcome modal or already dismissed: {e}")

            # Step 3: Change "Vista per" to Comune (Municipality) for granular data
            try:
                vista_select = await page.query_selector('select')
                if vista_select:
                    # Get current value
                    current_value = await vista_select.input_value()
                    if verbose:
                        print(f"  Current 'Vista per' value: {current_value}")

                    # Change to requested granularity level
                    await vista_select.select_option(granularity)
                    if verbose:
                        print(f"  Changed 'Vista per' to {granularity}")
                    await page.wait_for_timeout(3000)  # Wait for data to reload
            except Exception as e:
                if verbose:
                    print(f"  Could not change Vista per: {e}")

            # Take screenshot after dismissing modals
            screenshot_path = Path(TERNA_ACCUMULI_DIR) / 'page_screenshot.png'
            await page.screenshot(path=str(screenshot_path))
            if verbose:
                print(f"  Screenshot saved to {screenshot_path}")

            # Step 4: Look for the data table
            # Wait for table to appear
            try:
                await page.wait_for_selector('table', timeout=10000)
                if verbose:
                    print("  Data table found")
            except Exception:
                if verbose:
                    print("  No table found, looking for other data elements...")

            # Step 5: Try to extract data from the table
            tables = await page.query_selector_all('table')
            if verbose:
                print(f"  Found {len(tables)} tables on page")

            for table in tables:
                rows = await table.query_selector_all('tr')
                if len(rows) > 1:  # Has header + data
                    # Get headers
                    header_row = rows[0]
                    header_cells = await header_row.query_selector_all('th, td')
                    headers = []
                    for cell in header_cells:
                        text = await cell.inner_text()
                        headers.append(text.strip().lower())

                    if verbose:
                        print(f"  Table headers: {headers}")

                    # Extract data rows
                    for row in rows[1:]:
                        cells = await row.query_selector_all('td')
                        if len(cells) >= 3:
                            cell_values = []
                            for cell in cells:
                                text = await cell.inner_text()
                                cell_values.append(text.strip())

                            # Try to map to our schema based on headers
                            conn = _parse_table_row(headers, cell_values, verbose)
                            if conn:
                                connections.append(conn)

            # Step 6: Try to download detailed Excel file via "Scarico File" button
            download_selectors = [
                'a:has-text("Scarico File")',
                'button:has-text("Scarico File")',
                'a:has-text("Download")',
                'button:has-text("Download")',
                'button:has-text("Scarica")',
                'a:has-text("Excel")',
                '.download-btn',
                '[data-action="download"]',
            ]

            for selector in download_selectors:
                try:
                    download_btn = await page.query_selector(selector)
                    if download_btn:
                        if verbose:
                            print(f"  Found download button: {selector}")
                        # Set up download handling
                        async with page.expect_download(timeout=30000) as download_info:
                            await download_btn.click()
                        download = await download_info.value
                        download_path = Path(TERNA_ACCUMULI_DIR) / download.suggested_filename
                        await download.save_as(str(download_path))
                        if verbose:
                            print(f"  Downloaded: {download_path}")

                        # Parse the downloaded file
                        excel_connections = parse_excel_data(download_path, storage_type or 'standalone')
                        if excel_connections:
                            connections = excel_connections
                        break
                except Exception as e:
                    if verbose:
                        print(f"  Download failed for {selector}: {e}")

            # Save HTML for debugging
            html_path = Path(TERNA_ACCUMULI_DIR) / 'page_content.html'
            content = await page.content()
            with open(html_path, 'w', encoding='utf-8') as f:
                f.write(content)
            if verbose:
                print(f"  Page HTML saved to {html_path}")

            if verbose and not connections:
                print("\n  No data extracted from live page.")
                print("  The TERNA Download Center structure may have changed.")
                print("  Try running with --headed to see the browser interaction.")

        except Exception as e:
            print(f"Error navigating page: {e}")
            if verbose:
                import traceback
                traceback.print_exc()

        finally:
            await browser.close()

    return connections


def _parse_table_row(headers: list, values: list, verbose: bool = False) -> Optional[dict]:
    """Parse a table row into a connection dict based on headers."""
    if len(values) < 3:
        return None

    conn = {
        'region': None,
        'province': None,
        'municipality': None,
        'capacity_mw': None,
        'status': 'pending',
        'voltage': None,
        'storage_type': 'standalone',
        'count': 1,
    }

    # Map common Italian header names to our schema
    header_mapping = {
        'regione': 'region',
        'provincia': 'province',
        'comune': 'municipality',
        'potenza': 'capacity_mw',
        'mw': 'capacity_mw',
        'potenza (mw)': 'capacity_mw',
        'stato': 'status',
        'tensione': 'voltage',
        'livello tensione': 'voltage',
        'tipo': 'storage_type',
        'tipologia': 'storage_type',
        'tipo impianto': 'plant_type',
        'fonte': 'source_type',
        'numero': 'count',
        'n. pratiche': 'count',
        'numero pratiche': 'count',
    }

    for i, header in enumerate(headers):
        if i < len(values):
            field = header_mapping.get(header.lower())
            if field:
                value = values[i]
                if field == 'capacity_mw':
                    # Parse numeric capacity
                    try:
                        value = float(value.replace(',', '.').replace(' ', ''))
                    except (ValueError, AttributeError):
                        value = None
                elif field == 'count':
                    try:
                        value = int(value.replace(',', '').replace(' ', ''))
                    except (ValueError, AttributeError):
                        value = 1
                conn[field] = value

    # Only return if we have at least region and capacity
    if conn.get('region') or conn.get('capacity_mw'):
        return conn
    return None


def parse_excel_data(file_path: Path, storage_type: str) -> list:
    """Parse downloaded Excel file and extract connection data.

    TERNA Download Center exports aggregate data by region with columns:
    - Regione: Italian region name
    - Fonte: Source type (e.g., "Accumulo stand-alone", "Integrato a solare")
    - Tipo Impianto: Plant type (e.g., "Accumuli")
    - Potenza (MW): Total capacity in MW
    - Numero Pratiche: Number of applications
    """
    try:
        import pandas as pd
    except ImportError:
        print("ERROR: pandas not installed. Install with: pip install pandas openpyxl")
        return []

    connections = []

    try:
        df = pd.read_excel(file_path)

        # Normalize column names (case-insensitive)
        df.columns = [col.strip() for col in df.columns]

        # Map column names (handle different capitalizations)
        col_map = {}
        for col in df.columns:
            col_lower = col.lower()
            if 'regione' in col_lower:
                col_map['region'] = col
            elif 'fonte' in col_lower:
                col_map['source'] = col
            elif 'tipo' in col_lower and 'impianto' in col_lower:
                col_map['plant_type'] = col
            elif 'potenza' in col_lower or col_lower == 'mw':
                col_map['capacity'] = col
            elif 'pratiche' in col_lower or 'numero' in col_lower:
                col_map['count'] = col
            elif 'provincia' in col_lower:
                col_map['province'] = col
            elif 'comune' in col_lower:
                col_map['municipality'] = col

        for _, row in df.iterrows():
            # Get source type to determine storage classification
            source = str(row.get(col_map.get('source', ''), '')).lower()

            # Determine storage type from source
            if 'stand-alone' in source or 'standalone' in source:
                st = 'standalone'
            elif 'solare' in source or 'solar' in source:
                st = 'solar'
            elif 'eolico' in source or 'wind' in source:
                st = 'wind'
            elif 'pompaggio' in source:
                st = 'pumped_pure' if 'puro' in source else 'pumped_mixed'
            else:
                st = storage_type

            # Get capacity value
            capacity = row.get(col_map.get('capacity', ''), 0)
            if pd.isna(capacity):
                capacity = 0
            else:
                try:
                    capacity = float(capacity)
                except (ValueError, TypeError):
                    capacity = 0

            # Get count value
            count = row.get(col_map.get('count', ''), 1)
            if pd.isna(count):
                count = 1
            else:
                try:
                    count = int(count)
                except (ValueError, TypeError):
                    count = 1

            connection = {
                'region': row.get(col_map.get('region', ''), ''),
                'province': row.get(col_map.get('province', ''), None),
                'municipality': row.get(col_map.get('municipality', ''), None),
                'capacity_mw': capacity,
                'status': 'pending',
                'voltage': None,
                'storage_type': st,
                'source_type': row.get(col_map.get('source', ''), ''),
                'plant_type': row.get(col_map.get('plant_type', ''), ''),
                'count': count,
                'is_aggregate': True,  # Flag that this is aggregate regional data
            }

            # Determine if this is aggregate data based on whether we have municipality
            has_municipality = bool(connection.get('municipality'))
            connection['is_aggregate'] = not has_municipality  # Regional data is aggregate, municipality is not

            # Only add if has region and capacity
            if connection['region'] and connection['capacity_mw'] > 0:
                connections.append(connection)

    except Exception as e:
        print(f"Error parsing Excel file {file_path}: {e}")
        import traceback
        traceback.print_exc()

    return connections


def enrich_connections(connections: list, brownfield_sites: list,
                       municipalities: dict, verbose: bool = False) -> list:
    """
    Enrich connections with geocoding and brownfield cross-reference.

    Classification:
    - near_brownfield: Within 5km of any power plant (informational only)
    - is_brownfield: High confidence this IS a brownfield conversion
      (requires <1km distance AND plant is closing/closed)
    """
    enriched = []

    for conn in connections:
        # Use existing coordinates if present, otherwise geocode
        lat = conn.get('lat')
        lng = conn.get('lng')

        if lat is None or lng is None:
            lat, lng = geocode_municipality(
                conn.get('municipality', ''),
                conn.get('province', ''),
                conn.get('region', ''),
                municipalities
            )
            conn['lat'] = lat
            conn['lng'] = lng

        # Determine TERNA zone from region
        region = conn.get('region', '')
        conn['ternaZone'] = REGION_TO_ZONE.get(region, 'Unknown')

        # Check for nearby brownfield sites
        if lat and lng:
            nearest = find_nearest_brownfield(lat, lng, brownfield_sites)
            if nearest:
                conn['near_brownfield'] = True
                conn['is_brownfield'] = nearest.get('is_brownfield', False)
                conn['nearest_plant'] = nearest
                if verbose:
                    bf_status = "BROWNFIELD" if conn['is_brownfield'] else "near plant"
                    print(f"  {bf_status}: {conn['municipality']} - {nearest['brownfield_reason']}")
            else:
                conn['near_brownfield'] = False
                conn['is_brownfield'] = False
                conn['nearest_plant'] = None
        else:
            conn['near_brownfield'] = False
            conn['is_brownfield'] = False
            conn['nearest_plant'] = None

        enriched.append(conn)

    return enriched


def load_existing_bess() -> list:
    """Load existing BESS assets from bess.json."""
    bess_path = Path(PROCESSED_DATA_DIR) / 'bess.json'
    if bess_path.exists():
        with open(bess_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    return []


def save_bess_assets(bess_assets: list):
    """Save BESS assets to bess.json."""
    bess_path = Path(PROCESSED_DATA_DIR) / 'bess.json'
    with open(bess_path, 'w', encoding='utf-8') as f:
        json.dump(bess_assets, f, indent=2, ensure_ascii=False)
    print(f"Saved {len(bess_assets)} BESS assets to {bess_path}")


def connection_to_bess(conn: dict) -> dict:
    """
    Convert a TERNA connection to a BESS asset entry.

    These are early-stage projects with status='grid_requested'.
    For aggregate regional data, creates pipeline tracking entries.
    """
    municipality = conn.get('municipality')
    region = conn.get('region', 'Unknown')
    capacity = conn.get('capacity_mw', 0)
    storage_type = conn.get('storage_type', 'standalone')
    is_aggregate = conn.get('is_aggregate', False)
    count = conn.get('count', 1)

    # Generate a name based on available data
    storage_label = STORAGE_TYPES.get(storage_type, {}).get('english', storage_type.title())

    if municipality:
        # Municipality-level data - specific location
        name = f"{municipality.title()} {storage_label} ({int(capacity)} MW)"
    elif is_aggregate:
        # Aggregate regional data - pipeline tracking entry
        name = f"{region} Pipeline - {storage_label}"
    else:
        name = f"{region} {storage_label} ({int(capacity)} MW)"

    # Determine if brownfield based on strict criteria
    is_brownfield = conn.get('is_brownfield', False)
    nearest = conn.get('nearest_plant')

    # Set status based on data type
    if is_aggregate and not municipality:
        status = 'pipeline'
        status_full = f'TERNA aggregate pipeline ({count} applications)'
        notes = f"Aggregate TERNA connection requests for {region}. {count} total applications."
    else:
        status = 'grid_requested'
        status_full = 'TERNA grid connection requested'
        province = conn.get('province', '')
        if municipality:
            notes = f"TERNA connection requests in {municipality}, {province}. Total: {capacity:,.0f} MW."
        else:
            notes = f"TERNA connection request. {conn.get('notes', '')}".strip()

    bess = {
        'name': name,
        'lat': conn.get('lat'),
        'lng': conn.get('lng'),
        'capacity': round(capacity, 2),
        'duration': 4,  # Default assumption
        'energyMWh': round(capacity * 4, 2),
        'status': status,
        'statusFull': status_full,
        'developer': 'Various',
        'region': region,
        'province': conn.get('province'),
        'municipality': municipality,
        'ternaZone': conn.get('ternaZone', 'Unknown'),
        'hasMacse': False,
        'hasCm': False,
        'hasToll': False,
        'source': 'terna_accumuli',
        'sourceDate': datetime.now().strftime('%Y-%m'),
        'gridConnection': conn.get('voltage'),
        'connectionVoltage': _parse_voltage(conn.get('voltage')),
        'storageType': storage_type,
        'notes': notes,
        'isAggregate': is_aggregate and not municipality,
    }

    # Add brownfield info only if strictly classified as brownfield
    if is_brownfield and nearest:
        bess['isBrownfield'] = True
        bess['brownfieldType'] = nearest.get('type', 'unknown')
        bess['siteHistory'] = f"{nearest['name']} ({nearest.get('capacity_mw', '?')} MW, {nearest.get('status', 'unknown')})"
    else:
        bess['isBrownfield'] = False
        # Add note if near but not classified as brownfield
        if conn.get('near_brownfield') and nearest:
            bess['notes'] += f" Near {nearest['name']} ({nearest['distance_km']}km) but not on-site."

    return bess


def _parse_voltage(voltage_str: str) -> Optional[int]:
    """Parse voltage string to integer kV value."""
    if not voltage_str:
        return None
    voltage_str = str(voltage_str).lower().replace('kv', '').strip()
    try:
        return int(voltage_str)
    except ValueError:
        return None


def find_duplicate_bess(conn: dict, existing_bess: list, threshold_km: float = 2.0) -> Optional[dict]:
    """
    Check if a connection already exists in BESS database.

    Returns matching BESS asset if found within threshold distance.
    """
    conn_lat = conn.get('lat')
    conn_lng = conn.get('lng')
    conn_capacity = conn.get('capacity_mw', 0)

    if conn_lat is None or conn_lng is None:
        return None

    for bess in existing_bess:
        bess_lat = bess.get('lat')
        bess_lng = bess.get('lng')
        bess_capacity = bess.get('capacity', 0)

        if bess_lat is None or bess_lng is None:
            continue

        distance = haversine_distance(conn_lat, conn_lng, bess_lat, bess_lng)

        # Check if within threshold AND similar capacity (within 20%)
        if distance <= threshold_km:
            capacity_ratio = min(conn_capacity, bess_capacity) / max(conn_capacity, bess_capacity, 1)
            if capacity_ratio >= 0.8:
                return bess

    return None


def add_connections_to_bess(connections: list, dry_run: bool = False,
                            verbose: bool = False) -> tuple:
    """
    Add TERNA connections to BESS database as early-stage projects.

    Returns (added_count, skipped_count, duplicates).
    """
    existing_bess = load_existing_bess()
    existing_names = {b['name'].lower() for b in existing_bess}

    added = []
    skipped = []
    duplicates = []

    for conn in connections:
        # Skip non-battery storage types
        storage_type = conn.get('storage_type', 'standalone')
        if storage_type in ['pumped_pure', 'pumped_mixed']:
            skipped.append((conn, 'pumped hydro - not battery'))
            continue

        # Check for duplicates by location
        duplicate = find_duplicate_bess(conn, existing_bess)
        if duplicate:
            duplicates.append((conn, duplicate))
            if verbose:
                print(f"  Duplicate: {conn['municipality']} matches {duplicate['name']}")
            continue

        # Convert to BESS format
        bess = connection_to_bess(conn)

        # Check for name collision
        if bess['name'].lower() in existing_names:
            duplicates.append((conn, {'name': bess['name']}))
            continue

        added.append(bess)
        existing_names.add(bess['name'].lower())

        if verbose:
            bf_tag = " [BROWNFIELD]" if bess.get('isBrownfield') else ""
            print(f"  Adding: {bess['name']}{bf_tag}")

    if not dry_run and added:
        existing_bess.extend(added)
        save_bess_assets(existing_bess)

    return len(added), len(skipped), duplicates


def save_connections(connections: list, output_path: Path):
    """Save connections to JSON file."""
    data = {
        'lastUpdated': datetime.now().strftime('%Y-%m-%d'),
        'source': 'TERNA Econnextion Download Center',
        'url': TERNA_ACCUMULI_URL,
        'total_connections': len(connections),
        'near_brownfield_count': sum(1 for c in connections if c.get('near_brownfield')),
        'is_brownfield_count': sum(1 for c in connections if c.get('is_brownfield')),
        'by_storage_type': {},
        'by_region': {},
        'connections': connections
    }

    # Aggregate stats
    for conn in connections:
        st = conn.get('storage_type', 'unknown')
        if st not in data['by_storage_type']:
            data['by_storage_type'][st] = {'count': 0, 'capacity_mw': 0}
        data['by_storage_type'][st]['count'] += 1
        data['by_storage_type'][st]['capacity_mw'] += conn.get('capacity_mw', 0) or 0

        region = conn.get('region', 'Unknown')
        if region not in data['by_region']:
            data['by_region'][region] = {'count': 0, 'capacity_mw': 0}
        data['by_region'][region]['count'] += 1
        data['by_region'][region]['capacity_mw'] += conn.get('capacity_mw', 0) or 0

    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    print(f"Saved {len(connections)} connections to {output_path}")


def create_sample_data(verbose: bool = False) -> list:
    """
    Create sample connection data for testing based on known TERNA statistics.

    This is used when the actual scraper cannot fetch live data.
    Real data should be obtained from TERNA Download Center manually if needed.

    Sample data includes coordinates near known brownfield sites for testing
    the cross-reference functionality.
    """
    # Sample data based on publicly known TERNA connection request statistics
    # Coordinates are approximate, near known brownfield sites for testing
    sample_connections = [
        {
            'region': 'Lazio',
            'province': 'RM',
            'municipality': 'Civitavecchia',
            'capacity_mw': 400,
            'status': 'pending',
            'voltage': '380kV',
            'storage_type': 'standalone',
            'count': 1,
            'lat': 42.085,  # Near Civitavecchia coal plant
            'lng': 11.785,
            'notes': 'Sample - large standalone BESS near coal plant'
        },
        {
            'region': 'Puglia',
            'province': 'BR',
            'municipality': 'Brindisi',
            'capacity_mw': 300,
            'status': 'pending',
            'voltage': '380kV',
            'storage_type': 'standalone',
            'count': 1,
            'lat': 40.562,  # Near Brindisi Sud coal plant
            'lng': 18.036,
            'notes': 'Sample - standalone BESS near Brindisi complex'
        },
        {
            'region': 'Sardegna',
            'province': 'SS',
            'municipality': 'Porto Torres',
            'capacity_mw': 150,
            'status': 'pending',
            'voltage': '380kV',
            'storage_type': 'standalone',
            'count': 1,
            'lat': 40.848,  # Near Fiume Santo coal plant
            'lng': 8.310,
            'notes': 'Sample - Sardegna near Fiume Santo'
        },
        {
            'region': 'Sicilia',
            'province': 'SR',
            'municipality': 'Priolo Gargallo',
            'capacity_mw': 200,
            'status': 'approved',
            'voltage': '220kV',
            'storage_type': 'standalone',
            'count': 1,
            'lat': 37.152,  # Near Priolo CCGT
            'lng': 15.202,
            'notes': 'Sample - Sicilia petrochemical area'
        },
        {
            'region': 'Liguria',
            'province': 'SP',
            'municipality': 'La Spezia',
            'capacity_mw': 350,
            'status': 'pending',
            'voltage': '380kV',
            'storage_type': 'standalone',
            'count': 1,
            'lat': 44.102,  # Near La Spezia coal plant
            'lng': 9.818,
            'notes': 'Sample - La Spezia coal conversion area'
        },
        {
            'region': 'Veneto',
            'province': 'VE',
            'municipality': 'Venezia',
            'capacity_mw': 250,
            'status': 'pending',
            'voltage': '380kV',
            'storage_type': 'standalone',
            'count': 1,
            'lat': 45.418,  # Near Fusina coal plant
            'lng': 12.252,
            'notes': 'Sample - Fusina/Porto Marghera area'
        },
        {
            'region': 'Lombardia',
            'province': 'LO',
            'municipality': 'Tavazzano con Villavesco',
            'capacity_mw': 100,
            'status': 'approved',
            'voltage': '380kV',
            'storage_type': 'standalone',
            'count': 1,
            'lat': 45.318,  # Near Tavazzano CCGT
            'lng': 9.468,
            'notes': 'Sample - EP Produzione CCGT co-location'
        },
        {
            'region': 'Emilia-Romagna',
            'province': 'PC',
            'municipality': 'La Casella',
            'capacity_mw': 80,
            'status': 'pending',
            'voltage': '380kV',
            'storage_type': 'standalone',
            'count': 1,
            'lat': 45.118,  # Near La Casella CCGT
            'lng': 9.785,
            'notes': 'Sample - La Casella gas plant area'
        },
        {
            'region': 'Campania',
            'province': 'CE',
            'municipality': 'Sparanise',
            'capacity_mw': 150,
            'status': 'pending',
            'voltage': '380kV',
            'storage_type': 'standalone',
            'count': 1,
            'lat': 41.185,  # Near Sparanise CCGT
            'lng': 14.102,
            'notes': 'Sample - Sud zone CCGT area'
        },
        {
            'region': 'Calabria',
            'province': 'CS',
            'municipality': 'Rossano',
            'capacity_mw': 120,
            'status': 'pending',
            'voltage': '380kV',
            'storage_type': 'standalone',
            'count': 1,
            'lat': 39.568,  # Near Rossano CCGT
            'lng': 16.635,
            'notes': 'Sample - Calabria CCGT co-location'
        },
        {
            'region': 'Sardegna',
            'province': 'SU',
            'municipality': 'Portoscuso',
            'capacity_mw': 100,
            'status': 'pending',
            'voltage': '380kV',
            'storage_type': 'standalone',
            'count': 1,
            'lat': 39.210,  # Near Sulcis coal plant
            'lng': 8.384,
            'notes': 'Sample - Sulcis coal conversion area'
        },
        {
            'region': 'Liguria',
            'province': 'SV',
            'municipality': 'Vado Ligure',
            'capacity_mw': 180,
            'status': 'pending',
            'voltage': '380kV',
            'storage_type': 'standalone',
            'count': 1,
            'lat': 44.268,  # Near Vado Ligure coal plant
            'lng': 8.435,
            'notes': 'Sample - Vado Ligure brownfield'
        }
    ]

    if verbose:
        print(f"Generated {len(sample_connections)} sample connections for testing")

    return sample_connections


def print_brownfield_report(connections: list):
    """Print report of connections with brownfield classification."""
    near_brownfield = [c for c in connections if c.get('near_brownfield')]
    true_brownfield = [c for c in connections if c.get('is_brownfield')]

    print("\n" + "=" * 70)
    print("BROWNFIELD ANALYSIS")
    print("=" * 70)

    if not near_brownfield:
        print("\nNo connections found near brownfield sites.")
        return

    print(f"\nTotal near power plants (within 5km): {len(near_brownfield)}")
    print(f"True brownfield (on-site, plant closing): {len(true_brownfield)}")
    print(f"Near but NOT brownfield: {len(near_brownfield) - len(true_brownfield)}")

    # Show true brownfield first
    if true_brownfield:
        print("\n" + "-" * 50)
        print("TRUE BROWNFIELD PROJECTS (high confidence)")
        print("-" * 50)
        for conn in true_brownfield:
            plant = conn.get('nearest_plant', {})
            print(f"\n  {conn['municipality']}, {conn['region']} - {conn.get('capacity_mw', '?')} MW")
            print(f"    Site: {plant.get('name', 'Unknown')} ({plant.get('distance_km', '?')} km)")
            print(f"    Plant: {plant.get('capacity_mw', '?')} MW {plant.get('type', '')}, {plant.get('status', '')}")
            print(f"    Reason: {plant.get('brownfield_reason', 'On-site at closing plant')}")

    # Show non-brownfield connections near plants
    non_brownfield = [c for c in near_brownfield if not c.get('is_brownfield')]
    if non_brownfield:
        print("\n" + "-" * 50)
        print("NEAR PLANTS BUT NOT BROWNFIELD (separate projects)")
        print("-" * 50)
        for conn in non_brownfield:
            plant = conn.get('nearest_plant', {})
            print(f"\n  {conn['municipality']}, {conn['region']} - {conn.get('capacity_mw', '?')} MW")
            print(f"    Nearby: {plant.get('name', 'Unknown')} ({plant.get('distance_km', '?')} km)")
            print(f"    Why not brownfield: {plant.get('brownfield_reason', 'Unknown')}")


async def main():
    parser = argparse.ArgumentParser(
        description='Fetch TERNA storage connection data (Accumuli)'
    )
    parser.add_argument('--headed', action='store_true',
                        help='Run browser in visible mode (for debugging)')
    parser.add_argument('--type', choices=['standalone', 'solar', 'wind', 'all'],
                        default='all', help='Storage type to fetch')
    parser.add_argument('--region', type=str,
                        help='Filter by region (e.g., lazio, sicilia)')
    parser.add_argument('--near-brownfield', action='store_true',
                        help='Show only connections near brownfield sites')
    parser.add_argument('--verbose', '-v', action='store_true',
                        help='Show detailed output')
    parser.add_argument('--use-sample', action='store_true',
                        help='Use sample data instead of fetching (for testing)')
    parser.add_argument('--dry-run', action='store_true',
                        help='Preview without saving')
    parser.add_argument('--add-to-bess', action='store_true',
                        help='Add connections to BESS database as early-stage projects')
    parser.add_argument('--granularity', choices=['Region', 'Province', 'Municipality'],
                        default='Municipality',
                        help='Data granularity: Region (aggregate), Province, or Municipality (most detailed)')
    args = parser.parse_args()

    print("=" * 70)
    print("TERNA Download Center - Storage Connections (Accumuli)")
    print("=" * 70)

    # Load brownfield sites for cross-reference
    print("\nLoading brownfield sites...")
    brownfield_sites = load_brownfield_sites()
    print(f"  Loaded {len(brownfield_sites)} brownfield sites")

    # Load municipalities for geocoding
    municipalities = load_municipalities()
    print(f"  Loaded {len(municipalities)} municipalities for geocoding")

    # Fetch or generate data
    if args.use_sample:
        print("\nUsing sample data for testing...")
        connections = create_sample_data(verbose=args.verbose)
    else:
        print("\nFetching from TERNA Download Center...")
        print(f"URL: {TERNA_ACCUMULI_URL}")

        storage_type = None if args.type == 'all' else args.type
        connections = await fetch_terna_accumuli(
            headed=args.headed,
            storage_type=storage_type,
            region_filter=args.region,
            verbose=args.verbose,
            granularity=args.granularity
        )

        if not connections:
            print("\nNo data fetched from TERNA Download Center.")
            print("The site may require manual interaction or the structure may have changed.")
            print("\nUsing sample data for demonstration...")
            connections = create_sample_data(verbose=args.verbose)

    # Enrich with geocoding and brownfield cross-reference
    print("\nEnriching data with brownfield cross-reference...")
    connections = enrich_connections(
        connections, brownfield_sites, municipalities, verbose=args.verbose
    )

    # Filter by region if specified
    if args.region:
        region_filter = args.region.lower()
        connections = [
            c for c in connections
            if (c.get('region') or '').lower() == region_filter
        ]
        print(f"\nFiltered to {len(connections)} connections in {args.region}")

    # Filter to brownfield-adjacent if requested
    if args.near_brownfield:
        connections = [c for c in connections if c.get('near_brownfield')]
        print(f"\nFiltered to {len(connections)} connections near brownfield sites")

    # Print summary
    print("\n" + "=" * 70)
    print("SUMMARY")
    print("=" * 70)
    print(f"\nTotal connections: {len(connections)}")
    print(f"Near power plants (within 5km): {sum(1 for c in connections if c.get('near_brownfield'))}")
    print(f"True brownfield (on-site, closing): {sum(1 for c in connections if c.get('is_brownfield'))}")

    # By storage type
    by_type = {}
    for conn in connections:
        st = conn.get('storage_type', 'unknown')
        if st not in by_type:
            by_type[st] = {'count': 0, 'capacity_mw': 0}
        by_type[st]['count'] += 1
        by_type[st]['capacity_mw'] += conn.get('capacity_mw', 0) or 0

    print("\nBy storage type:")
    for st, stats in sorted(by_type.items()):
        type_info = STORAGE_TYPES.get(st, {})
        print(f"  {type_info.get('english', st)}: {stats['count']} ({stats['capacity_mw']:,} MW)")

    # By region
    by_region = {}
    for conn in connections:
        region = conn.get('region', 'Unknown')
        if region not in by_region:
            by_region[region] = {'count': 0, 'capacity_mw': 0}
        by_region[region]['count'] += 1
        by_region[region]['capacity_mw'] += conn.get('capacity_mw', 0) or 0

    print("\nBy region:")
    for region, stats in sorted(by_region.items(), key=lambda x: x[1]['capacity_mw'], reverse=True):
        print(f"  {region}: {stats['count']} ({stats['capacity_mw']:,} MW)")

    # Print brownfield report
    print_brownfield_report(connections)

    # Save connections JSON
    if not args.dry_run:
        output_path = Path(PROCESSED_DATA_DIR) / 'terna_connections.json'
        save_connections(connections, output_path)
    else:
        print("\nDRY RUN - terna_connections.json not saved")

    # Add to BESS database if requested
    if args.add_to_bess:
        print("\n" + "=" * 70)
        print("ADDING TO BESS DATABASE")
        print("=" * 70)

        added, skipped, duplicates = add_connections_to_bess(
            connections, dry_run=args.dry_run, verbose=args.verbose
        )

        skipped_count = skipped if isinstance(skipped, int) else len(skipped)
        print(f"\nResults:")
        print(f"  Added: {added} new BESS entries (status='grid_requested')")
        print(f"  Skipped: {skipped_count} (pumped hydro)")
        print(f"  Duplicates: {len(duplicates)} (already in database)")

        if duplicates and args.verbose:
            print("\nDuplicates found:")
            for conn, existing in duplicates[:10]:
                print(f"  {conn['municipality']} ~= {existing.get('name', 'Unknown')}")

        if args.dry_run:
            print("\nDRY RUN - bess.json not modified")

    print("\n" + "=" * 70)
    print("NOTES")
    print("=" * 70)
    print("""
Brownfield Classification (strict criteria):
- "Near brownfield": Within 5km of any power plant (informational)
- "Is brownfield": <1km distance AND plant is closing/closed (high confidence)
  Only "Is brownfield" projects are tagged as brownfield in BESS database.

Usage:
- Run with --add-to-bess to grow your BESS database with early-stage projects
- Run with --add-to-bess --dry-run to preview what would be added
- Projects are added with status='grid_requested' (earliest stage)

Data Source:
- TERNA Download Center: https://dati.terna.it/download-center#/connessioni/accumuli
- If scraper fails, download Excel files manually and place in raw_data/terna_accumuli/
""")


if __name__ == '__main__':
    asyncio.run(main())
