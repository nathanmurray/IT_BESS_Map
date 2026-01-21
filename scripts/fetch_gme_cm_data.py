#!/usr/bin/env python3
"""
Fetch Capacity Market auction data from GME (Gestore Mercati Energetici).

GME publishes CM auction results at:
- https://www.mercatoelettrico.org/it/Mercati/MercatoCapacita/Esiti.aspx
- https://www.mercatoelettrico.org/it/Download/DownloadDati.aspx

TERNA also publishes aggregate results at:
- https://www.terna.it/en/electric-system/dispatching/capacity-market
- https://dati.terna.it

This script:
1. Fetches CM auction results from GME download portal
2. Parses auction data to identify BESS projects
3. Outputs potential CM contract additions

Requirements:
    pip install requests beautifulsoup4 pandas

Usage:
    python scripts/fetch_gme_cm_data.py
    python scripts/fetch_gme_cm_data.py --delivery-year 2027
"""

import json
import os
import sys
import argparse
from datetime import datetime
from pathlib import Path
import re

# Path configuration
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.join(SCRIPT_DIR, '..')
RAW_DATA_DIR = os.path.join(PROJECT_ROOT, 'raw_data')
PROCESSED_DATA_DIR = os.path.join(PROJECT_ROOT, 'processed_data')

# Ensure directories exist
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
    print("WARNING: beautifulsoup4 not installed. Web scraping limited.")

try:
    import pandas as pd
except ImportError:
    pd = None
    print("WARNING: pandas not installed. Excel/CSV parsing limited.")
    print("Install with: pip install pandas openpyxl")


# GME Capacity Market URLs
GME_BASE_URL = "https://www.mercatoelettrico.org"
GME_CM_RESULTS_URL = "https://www.mercatoelettrico.org/it/Mercati/MercatoCapacita/Esiti.aspx"
GME_DOWNLOAD_URL = "https://www.mercatoelettrico.org/it/Download/DownloadDati.aspx"

# TERNA URLs
TERNA_CM_URL = "https://www.terna.it/en/electric-system/dispatching/capacity-market"
TERNA_DATA_URL = "https://dati.terna.it"

# Keywords for identifying BESS in CM results
BESS_KEYWORDS = [
    'accumulo', 'bess', 'battery', 'batteria', 'storage',
    'stoccaggio', 'electrochemical', 'elettrochimico'
]


def fetch_gme_cm_page():
    """
    Fetch the GME Capacity Market results page.

    Returns the HTML content or None on error.
    """
    print(f"Fetching GME CM results from {GME_CM_RESULTS_URL}...")

    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (compatible; Italy-BESS-Tracker/1.0)',
            'Accept-Language': 'it-IT,it;q=0.9,en;q=0.8'
        }
        response = requests.get(GME_CM_RESULTS_URL, headers=headers, timeout=30)
        response.raise_for_status()
        return response.text

    except requests.exceptions.RequestException as e:
        print(f"  Error fetching GME page: {e}")
        return None


def parse_cm_results_page(html_content):
    """
    Parse the GME CM results page to find download links.

    Returns list of dicts with auction info and download URLs.
    """
    auctions = []

    if BeautifulSoup is None or html_content is None:
        return auctions

    soup = BeautifulSoup(html_content, 'html.parser')

    # Look for links to result files (typically Excel or PDF)
    for link in soup.find_all('a', href=True):
        href = link['href']
        text = link.get_text().lower()

        # Look for CM result files
        if any(ext in href.lower() for ext in ['.xlsx', '.xls', '.csv', '.pdf']):
            # Extract year information from text or href
            year_match = re.search(r'20\d{2}', text + href)
            year = year_match.group(0) if year_match else None

            full_url = href if href.startswith('http') else GME_BASE_URL + href

            auctions.append({
                'text': link.get_text().strip()[:100],
                'url': full_url,
                'year': year,
            })
            print(f"  Found: {link.get_text().strip()[:60]}...")

    return auctions


def download_cm_result_file(url: str, output_dir: str) -> str:
    """
    Download a CM result file (Excel/CSV).

    Returns local file path or None on error.
    """
    filename = os.path.basename(url.split('?')[0])
    local_path = os.path.join(output_dir, f"gme_cm_{filename}")

    # Skip if already downloaded recently
    if os.path.exists(local_path):
        file_age_days = (datetime.now().timestamp() - os.path.getmtime(local_path)) / 86400
        if file_age_days < 7:  # Cache for 7 days
            print(f"  Using cached: {filename}")
            return local_path

    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (compatible; Italy-BESS-Tracker/1.0)'
        }
        response = requests.get(url, headers=headers, timeout=60)
        response.raise_for_status()

        with open(local_path, 'wb') as f:
            f.write(response.content)

        print(f"  Downloaded: {filename}")
        return local_path

    except requests.exceptions.RequestException as e:
        print(f"  Error downloading {url}: {e}")
        return None


def parse_cm_excel_file(file_path: str, delivery_year: int = None) -> list:
    """
    Parse a CM results Excel file to extract BESS winners.

    Returns list of BESS project dicts found.
    """
    projects = []

    if pd is None:
        print("  Skipping Excel parsing (pandas not installed)")
        return projects

    try:
        # Try reading Excel file
        if file_path.endswith('.csv'):
            df = pd.read_csv(file_path, encoding='utf-8')
        else:
            df = pd.read_excel(file_path)

        print(f"  Loaded {len(df)} rows from {os.path.basename(file_path)}")

        # Look for BESS entries
        for idx, row in df.iterrows():
            row_text = ' '.join(str(v).lower() for v in row.values if pd.notna(v))

            if any(kw in row_text for kw in BESS_KEYWORDS):
                # Extract project details (column names vary by file format)
                project = {
                    'raw_data': row.to_dict(),
                    'detected_as_bess': True,
                    'source_file': os.path.basename(file_path),
                }

                # Try to extract common fields
                for col in df.columns:
                    col_lower = col.lower() if isinstance(col, str) else str(col).lower()
                    val = row[col]

                    if pd.isna(val):
                        continue

                    if 'capacity' in col_lower or 'potenza' in col_lower or 'mw' in col_lower:
                        try:
                            project['capacity'] = float(val)
                        except (ValueError, TypeError):
                            pass

                    if 'nome' in col_lower or 'name' in col_lower or 'progetto' in col_lower:
                        project['name'] = str(val)

                    if 'prezzo' in col_lower or 'price' in col_lower:
                        try:
                            project['price'] = float(val)
                        except (ValueError, TypeError):
                            pass

                    if 'zona' in col_lower or 'zone' in col_lower:
                        project['zone'] = str(val)

                projects.append(project)

        print(f"  Found {len(projects)} potential BESS entries")

    except Exception as e:
        print(f"  Error parsing {file_path}: {e}")

    return projects


def fetch_terna_cm_summary():
    """
    Fetch aggregate CM data from TERNA.

    TERNA provides high-level CM statistics without individual project details.
    Returns dict with summary data.
    """
    print(f"\nFetching TERNA CM summary from {TERNA_CM_URL}...")

    summary = {
        'source': TERNA_CM_URL,
        'fetched': datetime.now().isoformat(),
        'note': 'TERNA provides aggregate data only. Individual BESS winners require press releases.',
    }

    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (compatible; Italy-BESS-Tracker/1.0)'
        }
        response = requests.get(TERNA_CM_URL, headers=headers, timeout=30)

        if response.status_code == 200 and BeautifulSoup:
            soup = BeautifulSoup(response.text, 'html.parser')

            # Extract any visible statistics
            text = soup.get_text()

            # Look for capacity figures
            capacity_match = re.search(r'(\d{1,3}[.,]\d{3})\s*MW', text)
            if capacity_match:
                summary['total_mw_mentioned'] = capacity_match.group(1)

            # Look for year references
            year_matches = re.findall(r'20(2[4-9]|3[0-5])', text)
            if year_matches:
                summary['years_mentioned'] = list(set(year_matches))

        print(f"  TERNA page accessible: {response.status_code == 200}")

    except requests.exceptions.RequestException as e:
        print(f"  Error accessing TERNA: {e}")

    return summary


def get_known_cm_auction_results():
    """
    Return known CM auction results from verified sources.

    These are confirmed CM awards from press releases and official announcements.
    """
    return {
        '2025_delivery': {
            'auction_date': '2024-07',
            'delivery_year': 2025,
            'clearing_price': 67500,  # EUR/MW/year
            'new_capacity_mw': 233,
            'bess_winners': [
                {
                    'name': 'EP Fiume Santo BESS',
                    'capacity': 85,
                    'developer': 'EP Produzione',
                    'source': 'https://www.ess-news.com/2024/08/01/ep-produzione-secures-170-mw-battery-storage-in-italian-capacity-market-auction/'
                },
                {
                    'name': 'EP Ferrara BESS',
                    'capacity': 85,
                    'developer': 'EP Produzione',
                    'source': 'https://www.ess-news.com/2024/08/01/ep-produzione-secures-170-mw-battery-storage-in-italian-capacity-market-auction/'
                },
            ]
        },
        '2026_delivery': {
            'auction_date': '2024-12',
            'delivery_year': 2026,
            'clearing_price': 56200,  # EUR/MW/year
            'new_capacity_mw': 89,
            'bess_share_pct': 95,
            'bess_winners': [
                {
                    'name': 'Central EP Tavazzano Montanaso',
                    'capacity': 31,
                    'developer': 'EP Produzione',
                    'source': 'https://timera-energy.com/blog/italian-capacity-market-auction-results-for-2026/'
                },
                {
                    'name': 'EP BESS Fiume Santo 2',
                    'capacity': 44,
                    'developer': 'EP Produzione',
                    'source': 'https://timera-energy.com/blog/italian-capacity-market-auction-results-for-2026/'
                },
                {
                    'name': 'MYT Apulia Storage 3',
                    'capacity': 14,
                    'developer': 'Mytilineos/Metlen',
                    'source': 'https://timera-energy.com/blog/italian-capacity-market-auction-results-for-2026/'
                },
            ]
        },
        '2027_delivery': {
            'auction_date': '2025-02',
            'delivery_year': 2027,
            'clearing_price': 47000,  # EUR/MW/year
            'new_capacity_mw': 564,
            'bess_share_pct': 95,
            'notes': 'Largest BESS share in any Italian CM auction',
            'bess_winners': [
                {
                    'name': 'Rondissone BESS',
                    'capacity': 250,
                    'developer': 'Aer Soléir',
                    'source': 'https://aersoleir.com/aer-soleir-250-mw-battery-storage-project-wins-in-italys-2025-capacity-market-auction/'
                },
                # Additional 2027 winners likely exist but not yet announced
                # Monitor ESS-News, Energy Storage News for announcements
            ]
        },
        '2028_delivery': {
            'auction_date': '2025-12',
            'delivery_year': 2028,
            'notes': 'Auction expected late 2025',
            'bess_winners': []
        }
    }


def identify_missing_cm_contracts(auction_results: dict, existing_contracts: list) -> list:
    """
    Compare auction results with existing CM contracts to identify gaps.

    Returns list of potential missing contracts.
    """
    existing_names = set()
    for c in existing_contracts:
        existing_names.add(c.get('projectName', '').lower())
        for pattern in c.get('matchPatterns', []):
            existing_names.add(pattern.lower())

    missing = []

    for auction_id, auction in auction_results.items():
        for winner in auction.get('bess_winners', []):
            name = winner.get('name', '').lower()
            if name and name not in existing_names:
                winner['auction'] = auction_id
                winner['delivery_year'] = auction.get('delivery_year')
                winner['clearing_price'] = auction.get('clearing_price')
                missing.append(winner)

    return missing


def main():
    parser = argparse.ArgumentParser(description='Fetch GME Capacity Market data')
    parser.add_argument('--delivery-year', type=int,
                        help='Filter for specific delivery year')
    parser.add_argument('--download', action='store_true',
                        help='Download result files from GME')
    parser.add_argument('--check-gaps', action='store_true',
                        help='Check for missing CM contracts')
    args = parser.parse_args()

    print("=" * 60)
    print("GME Capacity Market Data Fetcher")
    print("=" * 60)

    # Get known auction results
    known_results = get_known_cm_auction_results()
    print(f"\nKnown CM auctions: {len(known_results)}")

    for auction_id, auction in known_results.items():
        bess_count = len(auction.get('bess_winners', []))
        bess_mw = sum(w.get('capacity', 0) for w in auction.get('bess_winners', []))
        print(f"  {auction_id}: {bess_count} BESS winners, {bess_mw} MW")

    # Fetch GME page if requested
    if args.download:
        html = fetch_gme_cm_page()
        if html:
            auctions = parse_cm_results_page(html)
            print(f"\nFound {len(auctions)} potential result files on GME")

            for auction in auctions[:5]:  # Limit downloads
                if auction.get('url'):
                    file_path = download_cm_result_file(auction['url'], RAW_DATA_DIR)
                    if file_path and (file_path.endswith('.xlsx') or file_path.endswith('.csv')):
                        projects = parse_cm_excel_file(file_path, args.delivery_year)
                        if projects:
                            print(f"\n  Potential BESS from {os.path.basename(file_path)}:")
                            for p in projects[:5]:
                                print(f"    - {p.get('name', 'Unknown')}: {p.get('capacity', 'N/A')} MW")

    # Fetch TERNA summary
    terna_summary = fetch_terna_cm_summary()

    # Check for gaps if requested
    if args.check_gaps:
        print("\n" + "-" * 60)
        print("Checking for missing CM contracts...")
        print("-" * 60)

        # Load existing CM contracts
        cm_contracts_path = Path(RAW_DATA_DIR) / 'cm_contracts.json'
        if cm_contracts_path.exists():
            with open(cm_contracts_path, 'r', encoding='utf-8') as f:
                cm_data = json.load(f)
            existing = cm_data.get('contracts', [])
        else:
            existing = []

        missing = identify_missing_cm_contracts(known_results, existing)

        if missing:
            print(f"\nPotentially missing CM contracts: {len(missing)}")
            for m in missing:
                print(f"  - {m.get('name')}: {m.get('capacity')} MW ({m.get('delivery_year')} delivery)")
                print(f"    Developer: {m.get('developer')}")
                print(f"    Source: {m.get('source')}")
        else:
            print("\nNo obvious gaps found in CM contracts.")

    # Summary
    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)

    total_bess_mw = 0
    for auction in known_results.values():
        total_bess_mw += sum(w.get('capacity', 0) for w in auction.get('bess_winners', []))

    print(f"Known BESS CM contracted capacity: {total_bess_mw} MW")
    print("\nData sources:")
    print(f"  GME: {GME_CM_RESULTS_URL}")
    print(f"  TERNA: {TERNA_CM_URL}")

    print("\n" + "=" * 60)
    print("Notes:")
    print("  - GME publishes aggregate auction results, not individual winners")
    print("  - BESS winners typically announced via developer press releases")
    print("  - Monitor ESS-News, Energy Storage News for new announcements")
    print("  - Run with --check-gaps to identify missing contracts")
    print("=" * 60)


if __name__ == '__main__':
    main()
