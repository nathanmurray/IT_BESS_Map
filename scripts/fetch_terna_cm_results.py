#!/usr/bin/env python3
"""
Fetch and parse official TERNA Capacity Market (CM) auction results PDFs.

This script:
1. Downloads official TERNA CM auction results PDFs (Rendiconto Esiti Asta Madre)
2. Uses OCR (Tesseract) to extract text from image-based PDF slides
3. Parses "Elenco Unità Nuove Autorizzate" tables for new capacity awards
4. Filters for BESS technology (accumulo, battery, storage, etc.)
5. Merges with existing manually verified contracts in cm_contracts.json

Dependencies:
    pip install pdf2image pytesseract Pillow requests
    brew install poppler tesseract tesseract-lang  # macOS

Usage:
    python3 scripts/fetch_terna_cm_results.py                    # Parse all years
    python3 scripts/fetch_terna_cm_results.py --delivery-year 2027  # Parse specific year
    python3 scripts/fetch_terna_cm_results.py --dry-run          # Preview without saving
    python3 scripts/fetch_terna_cm_results.py --run-mapping      # Also run build_cm_mapping.py
    python3 scripts/fetch_terna_cm_results.py --verbose          # Show detailed output
"""

import json
import re
import argparse
import subprocess
import sys
import tempfile
from pathlib import Path
from datetime import datetime
from collections import defaultdict

# Paths
SCRIPT_DIR = Path(__file__).parent
PROJECT_ROOT = SCRIPT_DIR.parent
RAW_DATA_DIR = PROJECT_ROOT / 'raw_data'
CM_CONTRACTS_PATH = RAW_DATA_DIR / 'cm_contracts.json'

# TERNA CM PDF URLs by delivery year
CM_PDF_URLS = {
    2027: "https://download.terna.it/terna/Rendiconto-Esiti-Asta-Madre_2027_8dd97982c75d724.pdf",
    2026: "https://download.terna.it/terna/Rendiconto_Esiti_Asta_Madre_2026_8dd4c48aa98baa4.pdf",
    2025: "https://download.terna.it/terna/Rendiconto_Esiti_Asta_Madre_2025_8dcf4ef84018b81.pdf",
    2024: "https://download.terna.it/terna/Mercato_Capacit%C3%A0_Rendiconto_esiti_Asta_madre_2024_8da140f8874afcd.pdf",
    2023: "https://download.terna.it/terna/Rendiconto%20EsitiAsta%202023_8d78adbacbbe508.pdf",
}

# Clearing prices by delivery year (EUR/MW/year)
CM_CLEARING_PRICES = {
    2027: 47000,
    2026: 56200,
    2025: 67500,
    2024: 75000,
    2023: 33000,
}

# Zone name mapping from Italian to standard names
ZONE_MAPPING = {
    'SUD E CALABRIA': 'Sud',
    'SUD': 'Sud',
    'CENTRO SUD': 'Centro-Sud',
    'CENTRO-SUD': 'Centro-Sud',
    'CENTRO NORD': 'Centro-Nord',
    'CENTRO-NORD': 'Centro-Nord',
    'SICILIA': 'Sicilia',
    'SARDEGNA': 'Sardegna',
    'NORD': 'Nord',
}

# BESS technology keywords (case-insensitive)
BESS_KEYWORDS = [
    'accumulo',
    'accumuli',
    'storage',
    'battery',
    'batteria',
    'batterie',
    'bess',
    'ess',
    'elettrochimico',
    'litio',
    'li-ion',
    'energy storage',
    'smart storage',
    'atlas storage',
]

# Known BESS project names that may not have obvious keywords
KNOWN_BESS_PROJECTS = [
    'rondissone',
    'rondisonne',
    'aer soleir',
    'aer soléir',
    'altea green',
    'fiume santo',
    'ferrara bess',
    'tavazzano',
    'acl spv',  # ACL SPV projects are BESS
    'as storage',  # AS Storage (Aer Soléir Rondissone)
]

# Exclusion keywords - definitely NOT BESS
NON_BESS_KEYWORDS = [
    'ccgt',
    'turbogas',
    'gas',
    'idroelettrico',
    'idroelettrici',
    'pompaggio',
    'eolico',
    'fotovoltaico',
    'solare',
    'termico',
    'termoelettrico',
    'carbone',
    'nucleare',
    'geotermico',
    'biomassa',
]

# Known company name corrections (OCR often mangles these)
COMPANY_CORRECTIONS = {
    'AER SOLEIR': 'AER SOLEIR',
    'AER SOLER': 'AER SOLEIR',
    'AERSOLER': 'AER SOLEIR',
    'AERSOLEIR': 'AER SOLEIR',
    'EP PRODUZIONE': 'EP PRODUZIONE',
    'EPPRODUZIONE': 'EP PRODUZIONE',
    'E.P. PRODUZIONE': 'EP PRODUZIONE',
    'MYTILINEOS': 'MYTILINEOS',
    'METLEN': 'METLEN',
    'MYT ENERGY': 'MYT ENERGY',
    'MYTENEREGY': 'MYT ENERGY',
    'ENEL': 'ENEL',
    'ENELX': 'ENEL X',
    'ENEL X': 'ENEL X',
    'EDPR': 'EDPR',
    'GREENVOLT': 'GREENVOLT',
    'V-RIDIUM': 'V-RIDIUM',
    'VRIDIUM': 'V-RIDIUM',
    'STATKRAFT': 'STATKRAFT',
    'RWE': 'RWE',
    'ZELESTRA': 'ZELESTRA',
    # OCR corrections for garbled text
    'ORGENIA': 'SORGENIA',
    'GENIA SPA': 'SORGENIA',
    'SORGENIA SPA': 'SORGENIA',
}

# Developer match patterns for BESS database matching
DEVELOPER_PATTERNS = {
    'AER SOLEIR': ['aer soleir', 'aer soléir', 'altea green', 'rondissone', 'as storage'],
    'AS STORAGE': ['as storage', 'aer soleir', 'rondissone'],  # AS Storage = Aer Soléir Rondissone
    'EP PRODUZIONE': ['ep produzione', 'ep new energies', 'eph', 'fiume santo', 'ferrara', 'tavazzano'],
    'MYTILINEOS': ['mytilineos', 'metlen', 'myt energy', 'apulia', 'san severo'],
    'MYT ENERGY': ['myt energy', 'mytilineos', 'metlen', 'apulia', 'san severo'],
    'METLEN': ['metlen', 'mytilineos', 'myt energy', 'apulia', 'san severo'],
    'MYT APULIA': ['myt apulia', 'apulia storage', 'san severo', 'mytilineos'],
    'ENEL': ['enel', 'enel produzione', 'enel green power'],
    'ENEL X': ['enel x', 'enelx'],
    'EDPR': ['edpr', 'edp renewables', 'edp renovaveis'],
    'GREENVOLT': ['greenvolt', 'v-ridium', 'vridium'],
    'V-RIDIUM': ['v-ridium', 'vridium', 'greenvolt'],
    'STATKRAFT': ['statkraft'],
    'RWE': ['rwe', 'rwe renewables'],
    'ZELESTRA': ['zelestra', 'bkw'],
}


def download_pdf(url, output_path, verbose=False):
    """Download PDF from URL with retry logic."""
    import requests

    if verbose:
        print(f"Downloading PDF from: {url}")

    headers = {
        'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36'
    }

    max_retries = 3
    for attempt in range(max_retries):
        try:
            response = requests.get(url, headers=headers, timeout=60)
            response.raise_for_status()

            with open(output_path, 'wb') as f:
                f.write(response.content)

            if verbose:
                print(f"Downloaded {len(response.content)} bytes")
            return True

        except Exception as e:
            print(f"Download attempt {attempt + 1} failed: {e}")
            if attempt == max_retries - 1:
                return False

    return False


def pdf_to_images(pdf_path, verbose=False):
    """Convert PDF pages to images for OCR."""
    try:
        from pdf2image import convert_from_path
    except ImportError:
        print("ERROR: pdf2image not installed. Run: pip install pdf2image")
        return None

    if verbose:
        print("Converting PDF to images...")

    try:
        images = convert_from_path(pdf_path, dpi=300)
        if verbose:
            print(f"Converted {len(images)} pages")
        return images
    except Exception as e:
        print(f"ERROR converting PDF: {e}")
        return None


def ocr_image(image, lang='ita', verbose=False):
    """Apply OCR to an image using Tesseract."""
    try:
        import pytesseract
    except ImportError:
        print("ERROR: pytesseract not installed. Run: pip install pytesseract")
        return None

    try:
        text = pytesseract.image_to_string(image, lang=lang)
        return text
    except Exception as e:
        print(f"ERROR running OCR: {e}")
        return None


def correct_company_name(name):
    """Apply known corrections to OCR-mangled company names."""
    name_upper = name.upper().strip()

    # Remove common suffixes
    for suffix in [' S.R.L.', ' SRL', ' S.P.A.', ' SPA', ' S.R.L', ' S.P.A']:
        name_upper = name_upper.replace(suffix, '')

    name_upper = name_upper.strip()

    for wrong, correct in COMPANY_CORRECTIONS.items():
        if wrong in name_upper:
            return correct

    return name_upper


def is_bess_unit(technology_text, unit_name=''):
    """Check if a unit is BESS based on technology description."""
    text_lower = (technology_text + ' ' + unit_name).lower()

    # Check for exclusions first
    for keyword in NON_BESS_KEYWORDS:
        if keyword in text_lower:
            return False

    # Check for BESS keywords
    for keyword in BESS_KEYWORDS:
        if keyword in text_lower:
            return True

    # Check for known BESS project names
    for project in KNOWN_BESS_PROJECTS:
        if project in text_lower:
            return True

    return False


def find_new_units_section(ocr_text, verbose=False):
    """Find the 'Elenco Unità Nuove Autorizzate' section in OCR text."""
    # Pattern variations for section header (OCR may vary)
    section_patterns = [
        r'ELENCO\s+UNIT[AÀ]\s+NUOVE\s+AUTORIZZATE',
        r'UNIT[AÀ]\s+NUOVE\s+AUTORIZZATE',
        r'NUOVE\s+UNIT[AÀ]\s+AUTORIZZATE',
        r'ELENCO.*?NUOV[EI].*?UNIT[AÀ]',
        r'NEW\s+AUTHORIZED\s+UNITS',
    ]

    for pattern in section_patterns:
        match = re.search(pattern, ocr_text, re.IGNORECASE)
        if match:
            if verbose:
                print(f"Found section header at position {match.start()}")
            return match.start()

    return None


def clean_unit_name(name):
    """Clean up unit name from OCR artifacts."""
    # Remove trailing numbers that are likely capacity/duration
    name = re.sub(r'\s+\d+(?:[.,]\d+)?\s*$', '', name)
    name = re.sub(r'\s+\d+\s+\d+\s*$', '', name)
    # Remove S.R.L./SRL suffixes for cleaner names
    name = re.sub(r'\s+S\.?R\.?L\.?\s*$', '', name, flags=re.IGNORECASE)
    name = re.sub(r'\s+S\.?P\.?A\.?\s*$', '', name, flags=re.IGNORECASE)
    # Apply company corrections
    name_upper = name.upper()
    for wrong, correct in COMPANY_CORRECTIONS.items():
        if wrong in name_upper:
            name = name_upper.replace(wrong, correct)
            break
    # Clean up zone prefixes that got included (e.g., "NORD LODI" -> "LODI")
    name = re.sub(r'^(NORD|SUD|SICILIA|SARDEGNA|CENTRO[- ]?NORD|CENTRO[- ]?SUD)\s+', '', name, flags=re.IGNORECASE)
    return name.strip()


def deduplicate_units(units, verbose=False):
    """Remove duplicate units based on name similarity, capacity, and zone."""
    if not units:
        return []

    # Sort by capacity descending to prefer larger values
    sorted_units = sorted(units, key=lambda x: -x['capacityMW'])
    unique = []
    seen_signatures = []  # List of (name, capacity, zone) tuples

    for unit in sorted_units:
        # Create signature from cleaned name, capacity, and zone
        name_clean = clean_unit_name(unit['unitName']).lower()
        name_clean = re.sub(r'[^a-z0-9]', '', name_clean)
        capacity = unit['capacityMW']
        zone = unit.get('zone', 'Unknown')

        # Check for similar existing entries
        is_duplicate = False
        for sig_name, sig_cap, sig_zone in seen_signatures:
            # Same name base (one contains the other, or first 8 chars match)
            names_similar = (
                sig_name in name_clean or
                name_clean in sig_name or
                (len(sig_name) >= 8 and len(name_clean) >= 8 and sig_name[:8] == name_clean[:8])
            )
            if names_similar:
                # Must also be same zone (or one is Unknown) to be duplicate
                zones_match = (zone == sig_zone or zone == 'Unknown' or sig_zone == 'Unknown')

                if zones_match:
                    # Similar capacity (within 25%) or exact match
                    if sig_cap > 0 and abs(sig_cap - capacity) / max(sig_cap, capacity) < 0.25:
                        is_duplicate = True
                        if verbose:
                            print(f"    Dedup: {unit['unitName']} ({capacity} MW, {zone}) - similar to existing")
                        break
                    # Or small capacity difference on same base name
                    if abs(sig_cap - capacity) <= 3:
                        is_duplicate = True
                        if verbose:
                            print(f"    Dedup: {unit['unitName']} ({capacity} MW, {zone}) - same name base")
                        break

        if not is_duplicate:
            unique.append(unit)
            seen_signatures.append((name_clean, capacity, zone))

    return unique


def parse_new_units_table(ocr_text, delivery_year, verbose=False):
    """Parse the new authorized units table from OCR text."""
    units = []

    # Find section start
    section_start = find_new_units_section(ocr_text, verbose)
    if section_start is None:
        if verbose:
            print("WARNING: Could not find 'Elenco Unità Nuove Autorizzate' section")
        # Try to parse entire document
        section_text = ocr_text
    else:
        section_text = ocr_text[section_start:]

    lines = section_text.split('\n')

    # Track current zone context from section headers
    current_zone = 'Unknown'

    # Table row patterns - TERNA CM PDFs typically have:
    # Unit Name | Zone | Technology | Capacity (MW) | Duration (hours)
    # Or variations thereof

    # Pattern 1: Basic row with numbers
    # Example: "ACL SPV 1 NORD BESS 73"
    # Example: "AS STORAGE S.R.L. NORD RONDISSONE 250"
    # Example: "VERDE 15 NORD BRONI BESS ELETTROCHIMICO 7 4"
    # Example: "EPP4 S.R.L. SICILIA TRAPANI BESS 1 ELETTROCHIMICO 44 4"
    row_patterns = [
        # Name Zone ProjectName BESS Technology Capacity Duration
        # e.g., "VERDE 15 NORD BRONI BESS ELETTROCHIMICO 7 4"
        r'^(.+?)\s+(NORD|SUD|SICILIA|SARDEGNA|CENTRO[- ]?NORD|CENTRO[- ]?SUD)\s+(.+?BESS.*?)\s+(\d+(?:[.,]\d+)?)\s+(\d+(?:[.,]\d+)?)\s*$',
        # Name Zone Technology Capacity Duration (full format)
        r'^(.+?)\s+(NORD|SUD|SICILIA|SARDEGNA|CENTRO[- ]?NORD|CENTRO[- ]?SUD|SUD\s+E\s+CALABRIA)\s+(.+?)\s+(\d+(?:[.,]\d+)?)\s+(\d+(?:[.,]\d+)?)\s*$',
        # Name Zone Technology/Project Capacity (e.g., "ACL SPV 1 NORD BESS 73")
        r'^(.+?)\s+(NORD|SUD|SICILIA|SARDEGNA|CENTRO[- ]?NORD|CENTRO[- ]?SUD|SUD\s+E\s+CALABRIA)\s+(\w+)\s+(\d+(?:[.,]\d+)?)\s*$',
        # Name Zone Technology Capacity (longer tech description)
        r'^(.+?)\s+(NORD|SUD|SICILIA|SARDEGNA|CENTRO[- ]?NORD|CENTRO[- ]?SUD|SUD\s+E\s+CALABRIA)\s+(.+?)\s+(\d+(?:[.,]\d+)?)\s*$',
        # Just name and capacity with BESS/STORAGE/ACL keyword
        r'^(.*(?:BESS|ACCUMULO|STORAGE|BATTERY|ACL\s*SPV).*?)\s+(\d+(?:[.,]\d+)?)\s*(?:MW)?\s*$',
    ]

    # Zone header patterns in OCR text
    zone_header_pattern = r'(?:ZONA|AREA|MERCATO)\s*:?\s*(NORD|SUD|SICILIA|SARDEGNA|CENTRO[- ]?NORD|CENTRO[- ]?SUD)'

    for line in lines:
        line = line.strip()
        if not line or len(line) < 5:
            continue

        # Check for zone header to update context
        zone_match = re.search(zone_header_pattern, line, re.IGNORECASE)
        if zone_match:
            zone_raw = zone_match.group(1).upper().strip()
            current_zone = ZONE_MAPPING.get(zone_raw, zone_raw)
            continue

        # Skip obvious header lines
        if any(h in line.upper() for h in ['UNITÀ', 'ZONA', 'TECNOLOGIA', 'POTENZA', 'CAPACITÀ', 'HEADER', 'TABELLA']):
            continue

        for pattern in row_patterns:
            match = re.match(pattern, line, re.IGNORECASE)
            if match:
                groups = match.groups()

                if len(groups) >= 4:
                    unit_name = groups[0].strip()
                    zone_raw = groups[1].upper().strip()
                    technology = groups[2].strip() if len(groups) > 2 else ''
                    capacity_str = groups[3].replace(',', '.')
                    duration_str = groups[4].replace(',', '.') if len(groups) > 4 else '2'
                elif len(groups) >= 2:
                    unit_name = groups[0].strip()
                    zone_raw = 'UNKNOWN'
                    technology = unit_name  # Use name for BESS detection
                    capacity_str = groups[1].replace(',', '.')
                    duration_str = '2'
                else:
                    continue

                # Parse capacity
                try:
                    capacity_mw = float(capacity_str)
                    if capacity_mw < 5 or capacity_mw > 1000:
                        continue  # Skip unrealistic values for BESS (5-1000 MW)
                except ValueError:
                    continue

                # Parse duration
                try:
                    duration = float(duration_str)
                    if duration < 0.5 or duration > 12:
                        duration = 2  # Default to 2 hours
                except ValueError:
                    duration = 2

                # Map zone - use detected zone or fall back to current context
                zone = ZONE_MAPPING.get(zone_raw, zone_raw)
                if zone == 'UNKNOWN' and current_zone != 'Unknown':
                    zone = current_zone

                # Check if this is BESS
                if is_bess_unit(technology, unit_name):
                    # Clean the unit name
                    cleaned_name = clean_unit_name(unit_name)
                    unit = {
                        'unitName': cleaned_name,
                        'zone': zone,
                        'technology': technology,
                        'capacityMW': round(capacity_mw, 1),
                        'durationHours': round(duration, 1),
                        'deliveryYear': delivery_year,
                    }
                    units.append(unit)

                    if verbose:
                        print(f"  Found BESS: {cleaned_name} | {zone} | {capacity_mw} MW | {duration}h")

                break  # Found a match, move to next line

    # Deduplicate similar entries
    if verbose and len(units) > 0:
        print(f"\n  Deduplicating {len(units)} raw entries...")
    unique_units = deduplicate_units(units, verbose)
    if verbose and len(units) != len(unique_units):
        print(f"  After dedup: {len(unique_units)} unique BESS units")

    return unique_units


def search_known_projects(ocr_text, delivery_year, verbose=False):
    """Search for known BESS projects by name in OCR text."""
    units = []

    # Known projects to search for with expected capacity
    known_projects = [
        ('rondissone', 250, 'Nord', 'AER SOLEIR'),
        ('aer soleir', 250, 'Nord', 'AER SOLEIR'),
        ('altea green', 250, 'Nord', 'AER SOLEIR'),
    ]

    text_lower = ocr_text.lower()

    for keyword, expected_capacity, zone, developer in known_projects:
        if keyword in text_lower:
            if verbose:
                print(f"  Found known project keyword: {keyword}")
            # Look for capacity near the keyword
            idx = text_lower.find(keyword)
            context = ocr_text[max(0, idx-50):min(len(ocr_text), idx+100)]
            # Extract capacity from context
            cap_match = re.search(r'(\d+(?:[.,]\d+)?)\s*(?:MW)?', context)
            capacity = expected_capacity
            if cap_match:
                try:
                    found_cap = float(cap_match.group(1).replace(',', '.'))
                    if 100 < found_cap < 500:  # Sanity check
                        capacity = found_cap
                except ValueError:
                    pass

            units.append({
                'unitName': f"{developer} ({keyword.title()})",
                'zone': zone,
                'technology': 'Accumulo elettrochimico',
                'capacityMW': capacity,
                'durationHours': 4,  # Rondissone is 4h
                'deliveryYear': delivery_year,
            })
            if verbose:
                print(f"  Added known project: {developer} | {zone} | {capacity} MW")
            break  # Only add once

    return units


def extract_bess_from_text(ocr_text, delivery_year, verbose=False):
    """Alternative extraction using keyword search when table parsing fails."""
    units = []

    # First, search for known projects
    known_units = search_known_projects(ocr_text, delivery_year, verbose)
    units.extend(known_units)

    # Parse lines containing "BESS" - extract zone and numbers from garbled OCR
    # Examples:
    # 'SL CENTRO SUD) LA VIOLA BESS |L, ACOGHIMICO 6 2,2'
    # 'VERDE 15 NORD BRONI BESS El ETTROCHIMICO 7 4'
    # 'EPP4 S.R.L. SICILIA. | TRAPANI BESS 1 |_, A O GTIMICO 44 4'
    for line in ocr_text.split('\n'):
        if 'BESS' not in line.upper():
            continue

        # Skip if contains exclusion keywords
        line_lower = line.lower()
        if any(kw in line_lower for kw in ['idroelettrico', 'pompaggio', 'eolico', 'fotovoltaico', 'turbogas', 'ccgt']):
            continue

        # Extract zone
        zone = 'Unknown'
        zone_patterns = [
            (r'CENTRO\s*SUD', 'Centro-Sud'),
            (r'CENTRO\s*NORD', 'Centro-Nord'),
            (r'\bNORD\b', 'Nord'),
            (r'\bSUD\b', 'Sud'),
            (r'SICILIA', 'Sicilia'),
            (r'SARDEGNA', 'Sardegna'),
        ]
        for pattern, zone_name in zone_patterns:
            if re.search(pattern, line, re.IGNORECASE):
                zone = zone_name
                break

        # Extract project name (word before BESS or containing BESS)
        name_match = re.search(r'([A-Z][A-Z\s\-0-9]{2,20})\s*BESS', line, re.IGNORECASE)
        if name_match:
            name = name_match.group(1).strip() + ' BESS'
        else:
            # Try to extract from line start
            name = 'Unknown BESS'

        # Extract numbers from line (typically: capacity, duration at end)
        numbers = re.findall(r'(\d+(?:[.,]\d+)?)', line)
        if len(numbers) >= 2:
            # Last two numbers are usually capacity and duration
            try:
                # Sometimes capacity is second-to-last, duration is last
                capacity = float(numbers[-2].replace(',', '.'))
                duration = float(numbers[-1].replace(',', '.'))

                # Sanity check - if capacity seems like duration, swap
                if capacity <= 12 and duration > 12:
                    capacity, duration = duration, capacity

                # Skip if capacity too small or too large
                if capacity < 3 or capacity > 500:
                    continue
                if duration < 0.5 or duration > 12:
                    duration = 2  # Default

                unit = {
                    'unitName': clean_unit_name(name),
                    'zone': zone,
                    'technology': 'Accumulo elettrochimico',
                    'capacityMW': round(capacity, 1),
                    'durationHours': round(duration, 1),
                    'deliveryYear': delivery_year,
                }
                units.append(unit)

                if verbose:
                    print(f"  Found BESS (line): {name} | {zone} | {capacity} MW | {duration}h")
            except (ValueError, IndexError):
                continue

    # Look for BESS projects mentioned anywhere with capacity
    bess_patterns = [
        # "BESS PROJECT NAME 250 MW"
        r'((?:BESS|ACCUMULO|STORAGE)[\s\w\-]+?)\s+(\d+(?:[.,]\d+)?)\s*MW',
        # "PROJECT BESS 250MW"
        r'([\w\s\-]+(?:BESS|ACCUMULO|STORAGE))\s+(\d+(?:[.,]\d+)?)\s*MW',
        # Look for "accumulo elettrochimico" with capacity
        r'([\w\s\-]+?)\s+ACCUMULO\s+(?:ELETTROCHIMICO|CHIMICO)\s+(\d+(?:[.,]\d+)?)',
    ]

    found_names = set()

    for pattern in bess_patterns:
        for match in re.finditer(pattern, ocr_text, re.IGNORECASE):
            name = match.group(1).strip()
            capacity_str = match.group(2).replace(',', '.')

            # Clean up name
            name = re.sub(r'\s+', ' ', name).strip()
            name = correct_company_name(name)

            # Skip if already found
            name_key = name.lower()
            if name_key in found_names:
                continue

            try:
                capacity_mw = float(capacity_str)
                if capacity_mw < 5 or capacity_mw > 1000:
                    continue
            except ValueError:
                continue

            # Try to find zone near this match
            zone = 'Unknown'
            context_start = max(0, match.start() - 100)
            context_end = min(len(ocr_text), match.end() + 100)
            context = ocr_text[context_start:context_end].upper()

            for zone_name, std_zone in ZONE_MAPPING.items():
                if zone_name in context:
                    zone = std_zone
                    break

            unit = {
                'unitName': clean_unit_name(name),
                'zone': zone,
                'technology': 'Accumulo elettrochimico',
                'capacityMW': round(capacity_mw, 1),
                'durationHours': 2,  # Default assumption
                'deliveryYear': delivery_year,
            }
            units.append(unit)
            found_names.add(name_key)

            if verbose:
                print(f"  Found BESS (alt): {name} | {zone} | {capacity_mw} MW")

    # Deduplicate
    return deduplicate_units(units, verbose)


def build_contract_entry(unit, delivery_year, verbose=False):
    """Build a CM contract entry from parsed unit data."""
    name = unit['unitName']
    company = correct_company_name(name)
    zone = unit['zone']
    capacity = unit['capacityMW']
    duration = unit.get('durationHours', 2)

    # Get clearing price for delivery year
    price = CM_CLEARING_PRICES.get(delivery_year, 47000)

    # Get match patterns - use word boundary matching to avoid false positives
    # e.g., "AS STORAGE" should not match "ATLAS STORAGE"
    patterns = []
    for key, pats in DEVELOPER_PATTERNS.items():
        # Use word boundary regex to avoid substring false positives
        pattern = r'(?:^|[\s\-])' + re.escape(key.upper()) + r'(?:[\s\-]|$)'
        if re.search(pattern, company.upper()):
            patterns = pats.copy()
            break

    if not patterns:
        # Generate from unit name
        patterns = [name.lower().replace(' ', ''), name.lower()]
        # Add common variations
        name_parts = name.lower().split()
        if len(name_parts) > 1:
            patterns.append(name_parts[0])
            patterns.append(' '.join(name_parts[:2]))

    # Build project name
    project_name = name
    if 'BESS' not in name.upper() and 'STORAGE' not in name.upper():
        project_name = f"{name} BESS"

    entry = {
        'projectName': project_name,
        'matchPatterns': list(set(patterns)),  # Deduplicate
        'cmCapacityMW': capacity,
        'cmContractPrice': price,
        'cmDeliveryYear': delivery_year,
        'cmContractDuration': 15,  # New capacity typically gets 15-year contracts
        'cmAuctionDate': f"{delivery_year - 2}-{12 if delivery_year > 2025 else '07'}",  # Approximate
        'zone': zone,
        'source': CM_PDF_URLS.get(delivery_year, ''),
        'sourceConfidence': 'ocr_extracted',
        'extractedFrom': 'terna_cm_pdf',
        'unitName': name,  # Keep original for reference
    }

    if duration != 2:
        entry['durationHours'] = duration

    return entry


def merge_contracts(existing_contracts, new_contracts, strategy='preserve_manual', verbose=False):
    """Merge new OCR-extracted contracts with existing manually verified ones.

    Strategies:
    - preserve_manual: Keep all existing manual entries, add new ones not already present
    - replace_all: Replace all contracts with new OCR data (dangerous)
    - merge_by_capacity: Merge based on capacity match within zone
    """
    if strategy == 'replace_all':
        if verbose:
            print("Using replace_all strategy - replacing all contracts")
        return new_contracts

    merged = []
    new_added = 0
    existing_kept = 0

    # Keep all existing contracts (manually verified)
    for existing in existing_contracts:
        merged.append(existing)
        existing_kept += 1

    # Check each new contract
    for new_contract in new_contracts:
        is_duplicate = False

        for existing in existing_contracts:
            # Match by exact name
            new_name = new_contract.get('projectName', '').lower()
            exist_name = existing.get('projectName', '').lower()

            if new_name and exist_name:
                # Fuzzy name match
                if new_name in exist_name or exist_name in new_name:
                    is_duplicate = True
                    if verbose:
                        print(f"  Skip duplicate (name): {new_contract['projectName']}")
                    break

            # Match by zone + delivery year + capacity (within 10%)
            if (existing.get('zone') == new_contract.get('zone') and
                existing.get('cmDeliveryYear') == new_contract.get('cmDeliveryYear')):

                exist_cap = existing.get('cmCapacityMW', 0)
                new_cap = new_contract.get('cmCapacityMW', 0)

                if exist_cap > 0 and abs(exist_cap - new_cap) / exist_cap < 0.10:
                    is_duplicate = True
                    if verbose:
                        print(f"  Skip duplicate (capacity match): {new_contract['projectName']}")
                    break

            # Check match patterns overlap
            exist_patterns = set(p.lower() for p in existing.get('matchPatterns', []))
            new_patterns = set(p.lower() for p in new_contract.get('matchPatterns', []))

            if exist_patterns & new_patterns:
                is_duplicate = True
                if verbose:
                    print(f"  Skip duplicate (pattern match): {new_contract['projectName']}")
                break

        if not is_duplicate:
            merged.append(new_contract)
            new_added += 1
            if verbose:
                print(f"  Added new: {new_contract['projectName']} ({new_contract['cmCapacityMW']} MW)")

    if verbose:
        print(f"\nMerge summary: {existing_kept} existing kept, {new_added} new added")

    return merged


def run_ocr_pipeline(delivery_year, verbose=False):
    """Run the full OCR pipeline on a TERNA CM PDF."""

    pdf_url = CM_PDF_URLS.get(delivery_year)
    if not pdf_url:
        print(f"ERROR: No PDF URL configured for delivery year {delivery_year}")
        return []

    with tempfile.TemporaryDirectory() as tmpdir:
        pdf_path = Path(tmpdir) / f'cm_results_{delivery_year}.pdf'

        # Download PDF
        if not download_pdf(pdf_url, pdf_path, verbose):
            print(f"Failed to download PDF for {delivery_year}")
            return []

        # Convert to images
        images = pdf_to_images(pdf_path, verbose)
        if not images:
            print("Failed to convert PDF to images")
            return []

        # OCR each page
        all_text = []
        for i, image in enumerate(images):
            if verbose:
                print(f"Running OCR on page {i + 1}/{len(images)}...")
            text = ocr_image(image, lang='ita', verbose=verbose)
            if text:
                all_text.append(text)

        if not all_text:
            print("OCR returned no text")
            return []

        combined_text = '\n'.join(all_text)

        # Try table parsing first
        if verbose:
            print("\nParsing new units table...")
        units = parse_new_units_table(combined_text, delivery_year, verbose)

        # Also run alternative extraction to catch BESS entries missed by table parsing
        if verbose:
            print("\nRunning line-based BESS extraction...")
        alt_units = extract_bess_from_text(combined_text, delivery_year, verbose)

        # Combine results and deduplicate
        all_units = units + alt_units
        if all_units:
            all_units = deduplicate_units(all_units, verbose)

        return all_units


def load_existing_contracts():
    """Load existing CM contracts from JSON file."""
    if not CM_CONTRACTS_PATH.exists():
        return {
            'lastUpdated': datetime.now().strftime('%Y-%m-%d'),
            'description': 'Italian Capacity Market (CM) contract winners for BESS projects.',
            'contracts': [],
        }

    with open(CM_CONTRACTS_PATH, 'r', encoding='utf-8') as f:
        return json.load(f)


def main():
    parser = argparse.ArgumentParser(
        description='Fetch and parse TERNA Capacity Market auction results'
    )
    parser.add_argument('--delivery-year', '-y', type=int,
                        help='Parse specific delivery year (default: all available)')
    parser.add_argument('--verbose', '-v', action='store_true',
                        help='Show detailed output')
    parser.add_argument('--dry-run', action='store_true',
                        help='Preview without saving')
    parser.add_argument('--run-mapping', action='store_true',
                        help='Run build_cm_mapping.py after updating contracts')
    parser.add_argument('--merge-strategy', choices=['preserve_manual', 'replace_all'],
                        default='preserve_manual',
                        help='How to merge with existing contracts (default: preserve_manual)')
    args = parser.parse_args()

    print("=" * 60)
    print("TERNA Capacity Market Auction Results Parser")
    print("=" * 60)

    # Determine which years to process
    if args.delivery_year:
        years = [args.delivery_year]
    else:
        years = sorted(CM_PDF_URLS.keys(), reverse=True)  # Most recent first

    # Process each year
    all_units = []
    for year in years:
        print(f"\n{'=' * 60}")
        print(f"Processing delivery year {year}")
        print(f"{'=' * 60}")
        print(f"URL: {CM_PDF_URLS.get(year, 'N/A')}")

        units = run_ocr_pipeline(year, args.verbose)
        if units:
            all_units.extend(units)
            print(f"Found {len(units)} BESS units for {year}")
        else:
            print(f"No BESS units extracted for {year}")

    if not all_units:
        print("\nNo BESS units found in any PDF")
        return 1

    # Build contract entries
    new_contracts = []
    for unit in all_units:
        entry = build_contract_entry(unit, unit['deliveryYear'], args.verbose)
        new_contracts.append(entry)

    print(f"\n{'=' * 60}")
    print("EXTRACTED CONTRACTS")
    print(f"{'=' * 60}")

    # Group by delivery year
    by_year = defaultdict(list)
    for c in new_contracts:
        by_year[c['cmDeliveryYear']].append(c)

    for year in sorted(by_year.keys()):
        contracts = by_year[year]
        total_cap = sum(c['cmCapacityMW'] for c in contracts)
        print(f"\n{year} Delivery ({len(contracts)} contracts, {total_cap:.1f} MW total):")
        for c in contracts:
            print(f"  - {c['projectName']} ({c['cmCapacityMW']} MW) - {c['zone']}")

    # Load and merge with existing
    existing_data = load_existing_contracts()
    existing_contracts = existing_data.get('contracts', [])

    print(f"\n{'=' * 60}")
    print("MERGING WITH EXISTING DATA")
    print(f"{'=' * 60}")
    print(f"Existing contracts: {len(existing_contracts)}")
    print(f"New contracts extracted: {len(new_contracts)}")
    print(f"Merge strategy: {args.merge_strategy}")

    merged_contracts = merge_contracts(
        existing_contracts,
        new_contracts,
        strategy=args.merge_strategy,
        verbose=args.verbose
    )

    # Update auction summary with new data
    auction_summary = existing_data.get('auctionSummary', {})
    for year in by_year.keys():
        year_key = f"{year}_delivery"
        if year_key not in auction_summary:
            contracts = by_year[year]
            total_cap = sum(c['cmCapacityMW'] for c in contracts)
            auction_summary[year_key] = {
                'auctionDate': f"{year - 2}",
                'deliveryYear': year,
                'clearingPrice': CM_CLEARING_PRICES.get(year),
                'bessCapacityMW': round(total_cap, 1),
                'bessContracts': len(contracts),
                'note': f"OCR extracted from TERNA PDF"
            }

    # Build output
    output = {
        'lastUpdated': datetime.now().strftime('%Y-%m-%d'),
        'description': existing_data.get('description', 'Italian Capacity Market (CM) contract winners for BESS projects.'),
        'sources': list(set(existing_data.get('sources', []) + list(CM_PDF_URLS.values()))),
        'notes': existing_data.get('notes', []),
        'discoveryGuidance': existing_data.get('discoveryGuidance', {}),
        'auctionSummary': auction_summary,
        'contracts': merged_contracts,
        'potentialUnconfirmed': existing_data.get('potentialUnconfirmed', []),
    }

    # Results summary
    print(f"\n{'=' * 60}")
    print("FINAL RESULTS")
    print(f"{'=' * 60}")
    print(f"Total contracts: {len(merged_contracts)}")
    total_capacity = sum(c.get('cmCapacityMW', 0) for c in merged_contracts)
    print(f"Total BESS capacity: {total_capacity:.1f} MW")

    # Save
    if not args.dry_run:
        with open(CM_CONTRACTS_PATH, 'w', encoding='utf-8') as f:
            json.dump(output, f, indent=2, ensure_ascii=False)
        print(f"\nSaved: {CM_CONTRACTS_PATH}")
    else:
        print(f"\n[DRY RUN - No files modified]")

    # Run mapping if requested
    if args.run_mapping and not args.dry_run:
        print(f"\n{'=' * 60}")
        print("Running CM mapping...")
        print(f"{'=' * 60}")
        mapping_script = SCRIPT_DIR / 'build_cm_mapping.py'
        if mapping_script.exists():
            result = subprocess.run(
                [sys.executable, str(mapping_script), '--verbose'],
                cwd=PROJECT_ROOT
            )
        else:
            print(f"WARNING: {mapping_script} not found")

    print("\nDone.")
    return 0


if __name__ == '__main__':
    sys.exit(main())
