#!/usr/bin/env python3
"""
Fetch and parse official TERNA MACSE 2028 auction results PDF.

This script:
1. Downloads the official TERNA MACSE results PDF
2. Uses OCR (Tesseract) to extract text from image-based PDF slides
3. Parses table data to extract contract details
4. Outputs macse_contracts.json with official data

Dependencies:
    pip install pdf2image pytesseract Pillow requests
    brew install poppler tesseract tesseract-lang  # macOS

Usage:
    python3 scripts/fetch_terna_macse_results.py                    # Download & parse PDF
    python3 scripts/fetch_terna_macse_results.py --dry-run          # Preview without saving
    python3 scripts/fetch_terna_macse_results.py --run-mapping      # Also run build_macse_mapping.py
    python3 scripts/fetch_terna_macse_results.py --verbose          # Show detailed output
"""

import json
import re
import argparse
import subprocess
import sys
import tempfile
from pathlib import Path
from datetime import datetime

# Paths
SCRIPT_DIR = Path(__file__).parent
PROJECT_ROOT = SCRIPT_DIR.parent
RAW_DATA_DIR = PROJECT_ROOT / 'raw_data'
MACSE_CONTRACTS_PATH = RAW_DATA_DIR / 'macse_contracts.json'

# TERNA PDF URL
TERNA_MACSE_PDF_URL = "https://download.terna.it/terna/Rendiconto_EsitiMacse2028_aggiornati_8de05c1e38635fd.pdf"

# Zone name mapping from Italian to our standard names
ZONE_MAPPING = {
    'SUD E CALABRIA': 'Sud',
    'CENTRO SUD': 'Centro-Sud',
    'SICILIA': 'Sicilia',
    'SARDEGNA': 'Sardegna',
    'NORD': 'Nord',
    'CENTRO NORD': 'Centro-Nord',
}

# Known company name corrections (OCR often mangles these)
COMPANY_CORRECTIONS = {
    'SRIDIUM': 'V-RIDIUM',
    'VRIDIUM': 'V-RIDIUM',
    'V RIDIUM': 'V-RIDIUM',
    'PESTORAGE': 'ENI PLENITUDE STORAGE',
    'PESI PESTORAGE': 'ENI PLENITUDE STORAGE',
    'PV ERE STORAGE': 'ENI PLENITUDE STORAGE',
    'ENI PLENITUDE': 'ENI PLENITUDE STORAGE',
    'ENIPLENITUDE': 'ENI PLENITUDE STORAGE',
}

# Developer match patterns for BESS database matching
DEVELOPER_PATTERNS = {
    'ACL SPV 4': ['acl spv 4', 'acl spv4', 'acl 4', 'melfi'],
    'ACL SPV7': ['acl spv 7', 'acl spv7', 'acl 7', 'cerignola', 'bw ess'],
    'ACL SPV 7': ['acl spv 7', 'acl spv7', 'acl 7', 'cerignola', 'bw ess'],
    'ENEL PRODUZIONE': ['enel', 'civitavecchia', 'la spezia', 'fusina', 'turbigo'],
    'ENI PLENITUDE STORAGE': ['eni plenitude', 'eni storage', 'plenitude'],
    'SCARA ENERGIA': ['scara', 'natpower', 'nat power'],
    'SOLAR CHALLENGE 4': ['solar challenge', 'solarchallenge', 'ze energy', 'sessa aurunca'],
    'V-RIDIUM': ['v-ridium', 'vridium', 'greenvolt calabria', 'greenvolt power calabria', 'greenvolt'],
    'V-RIDIUM SOLAR SICILIA': ['v-ridium', 'vridium', 'greenvolt calabria', 'greenvolt power calabria', 'greenvolt'],
    'W BISACCIA': ['w bisaccia', 'bisaccia', 'whysol'],
    'W SELARGIUS': ['w selargius', 'selargius', 'whysol'],
}

# Brownfield information
BROWNFIELD_INFO = {
    'ENEL PRODUZIONE': {
        'SUD E CALABRIA': {
            3636: {'site': 'Brindisi Sud / Federico II coal plant', 'type': 'coal'},
        }
    }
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
        print(f"Converting PDF to images...")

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

    for wrong, correct in COMPANY_CORRECTIONS.items():
        if wrong in name_upper:
            return correct

    return name_upper


def parse_regional_prices(ocr_text, verbose=False):
    """Parse regional prices from Table 1."""
    prices = {}

    # Look for price patterns like "CENTRO SUD 16.556,224 14.566"
    # The second number is the weighted average price
    patterns = [
        (r'CENTRO\s*SUD[^\d]*[\d.,]+\s+([\d.,]+)', 'Centro-Sud'),
        (r'SARDEGNA[^\d]*[\d.,]+\s+([\d.,]+)', 'Sardegna'),
        (r'SICILIA[^\d]*[\d.,]+\s+([\d.,]+)', 'Sicilia'),
        (r'SUD\s*E\s*CALABRIA[^\d]*[\d.,]+\s+([\d.,]+)', 'Sud'),
    ]

    for pattern, zone in patterns:
        match = re.search(pattern, ocr_text, re.IGNORECASE)
        if match:
            price_str = match.group(1).replace('.', '').replace(',', '.')
            try:
                prices[zone] = int(float(price_str))
                if verbose:
                    print(f"  Price for {zone}: €{prices[zone]}/MWh/yr")
            except ValueError:
                pass

    return prices


def parse_contracts_table(ocr_text, verbose=False):
    """Parse the contracts table (Table 3) from OCR text."""
    contracts = []

    # Find lines that look like table rows
    # Format: # COMPANY AREA MWh MW_min MW_max
    lines = ocr_text.split('\n')

    in_table = False
    for line in lines:
        line = line.strip()
        if not line:
            continue

        # Detect table start
        if 'ASSEGNATARIO' in line.upper() or 'SELEZIONATA' in line.upper():
            in_table = True
            continue

        # Skip header lines
        if 'PROT' in line.upper() or 'AREA' in line.upper():
            continue

        # Try to parse as table row
        # Look for pattern: number followed by company name, area, and numbers
        match = re.match(r'^(\d+)\s+(.+?)\s+(SUD\s*E\s*CALABRIA|CENTRO\s*SUD|SICILIA|SARDEGNA|NORD)\s+([\d.,]+)\s+(-?[\d.,]+)\s+(-?[\d.,]+)', line, re.IGNORECASE)

        if match:
            row_num = int(match.group(1))
            company = correct_company_name(match.group(2))
            area = match.group(3).upper().strip()
            energy_str = match.group(4).replace('.', '').replace(',', '.')
            power_min_str = match.group(5).replace('.', '').replace(',', '.')
            power_max_str = match.group(6).replace('.', '').replace(',', '.')

            try:
                energy_mwh = int(float(energy_str))
                power_min = abs(float(power_min_str))
                power_max = abs(float(power_max_str))
                capacity_mw = max(power_min, power_max)

                zone = ZONE_MAPPING.get(area, area)

                contract = {
                    'row': row_num,
                    'company': company,
                    'area': area,
                    'zone': zone,
                    'macseEnergyMWh': energy_mwh,
                    'macseCapacityMW': round(capacity_mw, 1),
                }

                contracts.append(contract)

                if verbose:
                    print(f"  Row {row_num}: {company} | {zone} | {energy_mwh} MWh | {capacity_mw:.1f} MW")

            except ValueError as e:
                if verbose:
                    print(f"  Failed to parse row: {line} - {e}")

    return contracts


def build_contract_entry(parsed, regional_prices, verbose=False):
    """Build a full contract entry from parsed data."""
    company = parsed['company']
    zone = parsed['zone']
    energy = parsed['macseEnergyMWh']
    capacity = parsed['macseCapacityMW']

    # Calculate duration
    duration = round(energy / capacity, 1) if capacity > 0 else 0

    # Get price for zone
    price = regional_prices.get(zone, 12146)

    # Get match patterns
    patterns = []
    for key, pats in DEVELOPER_PATTERNS.items():
        if key in company:
            patterns = pats.copy()
            break

    if not patterns:
        # Generate from company name
        patterns = [company.lower().replace(' s.r.l.', '').replace(' s.p.a.', '').strip()]

    # Check for brownfield
    is_brownfield = False
    brownfield_type = None
    brownfield_site = None

    if company in BROWNFIELD_INFO:
        zone_info = BROWNFIELD_INFO[company].get(parsed['area'], {})
        if energy in zone_info:
            is_brownfield = True
            brownfield_type = zone_info[energy].get('type')
            brownfield_site = zone_info[energy].get('site')

    # Build project name
    if 'ENEL' in company:
        # For Enel, use energy to differentiate projects
        project_name = f"Enel MACSE {zone} {energy}MWh"
        if energy == 3636:
            project_name = "Brindisi 3"
            patterns = ['brindisi 3', 'brindisi sud', 'cerano', 'federico ii', 'brindisi bess']
    else:
        project_name = company.replace(' SRL', '').replace(' S.R.L.', '').replace(' S.P.A.', '').strip()

    entry = {
        'projectName': project_name,
        'developer': company,
        'matchPatterns': patterns,
        'macseCapacityMW': capacity,
        'macseEnergyMWh': energy,
        'macseDuration': duration,
        'macseContractPrice': price,
        'macseDeliveryYear': 2028,
        'macseContractDuration': 15,
        'macseAuctionDate': '2025-09-30',
        'zone': zone,
        'isBrownfield': is_brownfield,
        'source': TERNA_MACSE_PDF_URL,
        'sourceConfidence': 'official',
    }

    if brownfield_type:
        entry['brownfieldType'] = brownfield_type
    if brownfield_site:
        entry['brownfieldSite'] = brownfield_site

    return entry


def run_ocr_pipeline(verbose=False):
    """Run the full OCR pipeline on the TERNA PDF."""
    import requests

    with tempfile.TemporaryDirectory() as tmpdir:
        pdf_path = Path(tmpdir) / 'macse_results.pdf'

        # Download PDF
        if not download_pdf(TERNA_MACSE_PDF_URL, pdf_path, verbose):
            print("Failed to download PDF")
            return None, None

        # Convert to images
        images = pdf_to_images(pdf_path, verbose)
        if not images:
            print("Failed to convert PDF to images")
            return None, None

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
            return None, None

        combined_text = '\n'.join(all_text)

        # Parse regional prices
        if verbose:
            print("\nParsing regional prices...")
        regional_prices = parse_regional_prices(combined_text, verbose)

        # Parse contracts table
        if verbose:
            print("\nParsing contracts table...")
        contracts = parse_contracts_table(combined_text, verbose)

        return contracts, regional_prices


def main():
    parser = argparse.ArgumentParser(
        description='Fetch and parse TERNA MACSE 2028 auction results'
    )
    parser.add_argument('--verbose', '-v', action='store_true',
                        help='Show detailed output')
    parser.add_argument('--dry-run', action='store_true',
                        help='Preview without saving')
    parser.add_argument('--run-mapping', action='store_true',
                        help='Run build_macse_mapping.py after updating contracts')
    args = parser.parse_args()

    print("=" * 60)
    print("TERNA MACSE 2028 Auction Results Parser")
    print("=" * 60)

    # Run OCR pipeline
    print(f"\nFetching and parsing TERNA PDF...")
    print(f"URL: {TERNA_MACSE_PDF_URL}")

    parsed_contracts, regional_prices = run_ocr_pipeline(args.verbose)

    if not parsed_contracts:
        print("\nERROR: Failed to parse contracts from PDF")
        return 1

    print(f"\nParsed {len(parsed_contracts)} contracts from PDF")

    # Build contract entries
    contracts = []
    for parsed in parsed_contracts:
        entry = build_contract_entry(parsed, regional_prices, args.verbose)
        contracts.append(entry)

    # Calculate totals
    total_capacity = sum(c['macseCapacityMW'] for c in contracts)
    total_energy = sum(c['macseEnergyMWh'] for c in contracts)

    # Build output data
    output = {
        'lastUpdated': datetime.now().strftime('%Y-%m-%d'),
        'description': 'Italian MACSE auction winners from official TERNA results PDF (OCR extracted)',
        'sources': [TERNA_MACSE_PDF_URL],
        'notes': [
            'MACSE is TERNA\'s long-term storage capacity mechanism',
            'First auction (2025): 14 contracts, ~10 GWh awarded',
            'Contract duration: 15 years',
            'Data extracted via OCR from official TERNA PDF',
        ],
        'auctionSummary': {
            '2028_delivery': {
                'auctionDate': '2025-09-30',
                'deliveryPeriod': '2028-2043',
                'totalEnergyMWh': total_energy,
                'totalCapacityMW': round(total_capacity, 1),
                'contractCount': len(contracts),
            }
        },
        'regionalPrices': regional_prices,
        'contracts': contracts,
    }

    # Results
    print(f"\n{'=' * 60}")
    print("RESULTS")
    print(f"{'=' * 60}")
    print(f"Total contracts: {len(contracts)}")
    print(f"Total capacity: {total_capacity:.1f} MW")
    print(f"Total energy: {total_energy} MWh")

    print(f"\nRegional prices:")
    for zone, price in regional_prices.items():
        print(f"  {zone}: €{price}/MWh/yr")

    print(f"\nContracts:")
    for c in contracts:
        print(f"  - {c['projectName']} ({c['macseCapacityMW']} MW / {c['macseEnergyMWh']} MWh) - {c['zone']}")

    # Save
    if not args.dry_run:
        with open(MACSE_CONTRACTS_PATH, 'w', encoding='utf-8') as f:
            json.dump(output, f, indent=2, ensure_ascii=False)
        print(f"\nSaved: {MACSE_CONTRACTS_PATH}")
    else:
        print(f"\n[DRY RUN - No files modified]")

    # Run mapping if requested
    if args.run_mapping and not args.dry_run:
        print(f"\n{'=' * 60}")
        print("Running MACSE mapping...")
        print(f"{'=' * 60}")
        mapping_script = SCRIPT_DIR / 'build_macse_mapping.py'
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
