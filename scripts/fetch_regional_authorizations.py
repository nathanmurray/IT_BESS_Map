#!/usr/bin/env python3
"""
Fetch regional VIA/SCIA authorizations from Italian regional portals.

Brownfield BESS projects (at former power plants) use SCIA permits instead of
national MASE VIA authorization, bypassing our main detection method.

This script scrapes regional environmental portals to capture SCIA permits
and regional VIA decisions for BESS projects.

Priority Regions (highest brownfield potential):
1. Lazio - Civitavecchia (Torrevaldaliga)
2. Liguria - La Spezia, Vado Ligure
3. Veneto - Fusina (Porto Marghera)
4. Lombardia - Tavazzano, Turbigo, Sermide
5. Puglia - Brindisi extensions
6. Friuli-VG - Monfalcone

Usage:
    python3 scripts/fetch_regional_authorizations.py                    # Scrape all regions
    python3 scripts/fetch_regional_authorizations.py --region lazio     # Specific region
    python3 scripts/fetch_regional_authorizations.py --all-regions      # All 18 non-island regions
    python3 scripts/fetch_regional_authorizations.py --priority         # Priority regions only
    python3 scripts/fetch_regional_authorizations.py --dry-run          # Preview without saving
    python3 scripts/fetch_regional_authorizations.py --verbose          # Detailed output

Requirements:
    pip install requests beautifulsoup4
"""

import json
import os
import sys
import argparse
import re
from datetime import datetime
from pathlib import Path

# Path configuration
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.join(SCRIPT_DIR, '..')
RAW_DATA_DIR = os.path.join(PROJECT_ROOT, 'raw_data')
PROCESSED_DATA_DIR = os.path.join(PROJECT_ROOT, 'processed_data')

# Ensure directories exist
os.makedirs(PROCESSED_DATA_DIR, exist_ok=True)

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


def load_regional_portals() -> dict:
    """Load regional portal configuration from JSON file."""
    portals_path = Path(RAW_DATA_DIR) / 'regional_portals.json'

    if portals_path.exists():
        with open(portals_path, 'r', encoding='utf-8') as f:
            return json.load(f)

    # Return default configuration if file doesn't exist
    return get_default_portal_config()


def get_default_portal_config() -> dict:
    """Return default regional portal configuration."""
    return {
        'lastUpdated': datetime.now().strftime('%Y-%m-%d'),
        'description': 'Italian regional VIA/SCIA portal configuration for BESS detection',
        'portals': {
            # Priority regions (brownfield potential)
            'lazio': {
                'name': 'Lazio',
                'ternaZone': 'Centro-Sud',
                'priority': 'high',
                'brownfield_sites': ['Civitavecchia (Torrevaldaliga)'],
                'via_portal': {
                    'url': 'https://www.regione.lazio.it/rl/ambiente/',
                    'search_url': 'https://www.regione.lazio.it/rl/via/',
                    'type': 'web',
                    'status': 'to_implement',
                },
                'scia_portal': {
                    'url': 'https://www.regione.lazio.it/rl/suape/',
                    'type': 'web',
                    'status': 'to_implement',
                },
            },
            'liguria': {
                'name': 'Liguria',
                'ternaZone': 'Nord',
                'priority': 'high',
                'brownfield_sites': ['La Spezia', 'Vado Ligure'],
                'via_portal': {
                    'url': 'https://www.ambienteinliguria.it/',
                    'search_url': 'https://www.ambienteinliguria.it/eco3/DTS_GENERALE/VIA_VAS/VIA_VAS.asp',
                    'type': 'web',
                    'status': 'to_implement',
                },
                'scia_portal': {
                    'url': None,
                    'type': 'web',
                    'status': 'unknown',
                },
            },
            'veneto': {
                'name': 'Veneto',
                'ternaZone': 'Nord',
                'priority': 'high',
                'brownfield_sites': ['Fusina (Porto Marghera)'],
                'via_portal': {
                    'url': 'https://www.regione.veneto.it/web/ambiente-e-territorio',
                    'search_url': 'https://www.regione.veneto.it/web/ambiente-e-territorio/via-vas',
                    'type': 'web',
                    'status': 'to_implement',
                },
                'scia_portal': {
                    'url': None,
                    'type': 'web',
                    'status': 'unknown',
                },
            },
            'lombardia': {
                'name': 'Lombardia',
                'ternaZone': 'Nord',
                'priority': 'high',
                'brownfield_sites': ['Tavazzano', 'Turbigo', 'Sermide'],
                'via_portal': {
                    'url': 'https://www.silvia.regione.lombardia.it/',
                    'search_url': 'https://www.silvia.regione.lombardia.it/silvia/jsp/procedimenti/ricerca.jsf',
                    'type': 'web',
                    'status': 'to_implement',
                    'notes': 'SILVIA system - searchable database',
                },
                'scia_portal': {
                    'url': None,
                    'type': 'web',
                    'status': 'unknown',
                },
            },
            'puglia': {
                'name': 'Puglia',
                'ternaZone': 'Sud',
                'priority': 'high',
                'brownfield_sites': ['Brindisi Sud (extensions)'],
                'via_portal': {
                    'url': 'https://va.regione.puglia.it/',
                    'search_url': 'https://va.regione.puglia.it/web/guest/ricerca',
                    'type': 'web',
                    'status': 'to_implement',
                },
                'scia_portal': {
                    'url': None,
                    'type': 'web',
                    'status': 'unknown',
                },
            },
            'friuli_venezia_giulia': {
                'name': 'Friuli-Venezia Giulia',
                'ternaZone': 'Nord',
                'priority': 'high',
                'brownfield_sites': ['Monfalcone'],
                'via_portal': {
                    'url': 'https://www.regione.fvg.it/rafvg/cms/RAFVG/ambiente-territorio/',
                    'type': 'web',
                    'status': 'to_implement',
                },
                'scia_portal': {
                    'url': None,
                    'type': 'web',
                    'status': 'unknown',
                },
            },
            # Medium priority regions
            'emilia_romagna': {
                'name': 'Emilia-Romagna',
                'ternaZone': 'Nord',
                'priority': 'medium',
                'brownfield_sites': ['La Casella', 'Ferrara'],
                'via_portal': {
                    'url': 'https://ambiente.regione.emilia-romagna.it/',
                    'search_url': 'https://ambiente.regione.emilia-romagna.it/it/valutazioni-ambientali',
                    'type': 'web',
                    'status': 'to_implement',
                },
                'scia_portal': {
                    'url': None,
                    'type': 'web',
                    'status': 'unknown',
                },
            },
            'toscana': {
                'name': 'Toscana',
                'ternaZone': 'Centro-Nord',
                'priority': 'medium',
                'brownfield_sites': ['Santa Barbara', 'Piombino'],
                'via_portal': {
                    'url': 'https://www.regione.toscana.it/-/valutazione-di-impatto-ambientale-via-',
                    'type': 'web',
                    'status': 'to_implement',
                },
                'scia_portal': {
                    'url': None,
                    'type': 'web',
                    'status': 'unknown',
                },
            },
            'piemonte': {
                'name': 'Piemonte',
                'ternaZone': 'Nord',
                'priority': 'medium',
                'brownfield_sites': [],
                'via_portal': {
                    'url': 'https://www.regione.piemonte.it/web/temi/ambiente-territorio',
                    'type': 'web',
                    'status': 'to_implement',
                },
                'scia_portal': {
                    'url': None,
                    'type': 'web',
                    'status': 'unknown',
                },
            },
            'campania': {
                'name': 'Campania',
                'ternaZone': 'Sud',
                'priority': 'medium',
                'brownfield_sites': ['Presenzano', 'Sparanise'],
                'via_portal': {
                    'url': 'https://sira.arpacampania.it/',
                    'type': 'web',
                    'status': 'to_implement',
                },
                'scia_portal': {
                    'url': None,
                    'type': 'web',
                    'status': 'unknown',
                },
            },
            # Lower priority regions
            'calabria': {
                'name': 'Calabria',
                'ternaZone': 'Sud',
                'priority': 'low',
                'brownfield_sites': ['Rossano'],
                'via_portal': {
                    'url': 'https://www.regione.calabria.it/website/organizzazione/dipartimento6/',
                    'type': 'web',
                    'status': 'to_implement',
                },
                'scia_portal': {
                    'url': None,
                    'type': 'web',
                    'status': 'unknown',
                },
            },
            'umbria': {
                'name': 'Umbria',
                'ternaZone': 'Centro-Nord',
                'priority': 'low',
                'brownfield_sites': [],
                'via_portal': {
                    'url': 'https://www.regione.umbria.it/ambiente',
                    'type': 'web',
                    'status': 'to_implement',
                },
                'scia_portal': {
                    'url': None,
                    'type': 'web',
                    'status': 'unknown',
                },
            },
            'marche': {
                'name': 'Marche',
                'ternaZone': 'Centro-Nord',
                'priority': 'low',
                'brownfield_sites': [],
                'via_portal': {
                    'url': 'https://www.regione.marche.it/Regione-Utile/Ambiente',
                    'type': 'web',
                    'status': 'to_implement',
                },
                'scia_portal': {
                    'url': None,
                    'type': 'web',
                    'status': 'unknown',
                },
            },
            'abruzzo': {
                'name': 'Abruzzo',
                'ternaZone': 'Centro-Sud',
                'priority': 'low',
                'brownfield_sites': [],
                'via_portal': {
                    'url': 'https://www.regione.abruzzo.it/content/ambiente',
                    'type': 'web',
                    'status': 'to_implement',
                },
                'scia_portal': {
                    'url': None,
                    'type': 'web',
                    'status': 'unknown',
                },
            },
            'molise': {
                'name': 'Molise',
                'ternaZone': 'Centro-Sud',
                'priority': 'low',
                'brownfield_sites': [],
                'via_portal': {
                    'url': 'https://www.regione.molise.it/',
                    'type': 'web',
                    'status': 'to_implement',
                },
                'scia_portal': {
                    'url': None,
                    'type': 'web',
                    'status': 'unknown',
                },
            },
            'basilicata': {
                'name': 'Basilicata',
                'ternaZone': 'Sud',
                'priority': 'low',
                'brownfield_sites': [],
                'via_portal': {
                    'url': 'https://www.regione.basilicata.it/',
                    'type': 'web',
                    'status': 'to_implement',
                },
                'scia_portal': {
                    'url': None,
                    'type': 'web',
                    'status': 'unknown',
                },
            },
            'valle_daosta': {
                'name': "Valle d'Aosta",
                'ternaZone': 'Nord',
                'priority': 'low',
                'brownfield_sites': [],
                'via_portal': {
                    'url': 'https://www.regione.vda.it/',
                    'type': 'web',
                    'status': 'to_implement',
                },
                'scia_portal': {
                    'url': None,
                    'type': 'web',
                    'status': 'unknown',
                },
            },
            'trentino_alto_adige': {
                'name': 'Trentino-Alto Adige',
                'ternaZone': 'Nord',
                'priority': 'low',
                'brownfield_sites': [],
                'via_portal': {
                    'url': 'https://www.regione.taa.it/',
                    'type': 'web',
                    'status': 'to_implement',
                    'notes': 'Autonomous region - separate Trento/Bolzano portals',
                },
                'scia_portal': {
                    'url': None,
                    'type': 'web',
                    'status': 'unknown',
                },
            },
            # Island regions (already have dedicated scrapers)
            'sicilia': {
                'name': 'Sicilia',
                'ternaZone': 'Sicilia',
                'priority': 'covered',
                'brownfield_sites': ['Priolo Gargallo'],
                'via_portal': {
                    'url': 'See fetch_sicily_authorizations.py',
                    'type': 'dedicated_scraper',
                    'status': 'implemented',
                },
                'scia_portal': {
                    'url': None,
                    'type': 'dedicated_scraper',
                    'status': 'implemented',
                },
            },
            'sardegna': {
                'name': 'Sardegna',
                'ternaZone': 'Sardegna',
                'priority': 'covered',
                'brownfield_sites': ['Fiume Santo', 'Sulcis', 'Ottana'],
                'via_portal': {
                    'url': 'See fetch_sardegna_authorizations.py',
                    'type': 'dedicated_scraper',
                    'status': 'implemented',
                },
                'scia_portal': {
                    'url': None,
                    'type': 'dedicated_scraper',
                    'status': 'implemented',
                },
            },
        },
    }


# Storage/BESS keywords for filtering
STORAGE_KEYWORDS = [
    'accumulo', 'storage', 'bess', 'batteria', 'battery',
    'energy storage', 'stoccaggio', 'sistema di accumulo',
    'impianto di accumulo', 'accumulo elettrochimico',
]

# SCIA-specific keywords
SCIA_KEYWORDS = [
    'scia', 'segnalazione certificata', 'inizio attività',
    'procedura semplificata', 'brownfield', 'riconversione',
    'ex centrale', 'dismesso', 'riqualificazione',
]


def fetch_page(url: str) -> str:
    """Fetch a web page with proper headers."""
    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (compatible; Italy-BESS-Tracker/1.0)',
            'Accept-Language': 'it-IT,it;q=0.9,en;q=0.8'
        }
        response = requests.get(url, headers=headers, timeout=30)
        response.raise_for_status()
        return response.text
    except requests.exceptions.RequestException as e:
        print(f"  Error fetching {url}: {e}")
        return None


def scrape_generic_portal(portal_config: dict, region_name: str, verbose: bool = False) -> list:
    """
    Generic scraper for regional VIA portals.

    Attempts to find BESS-related authorizations by searching for keywords.
    Each region may need specific adaptations.
    """
    authorizations = []

    if BeautifulSoup is None:
        print(f"  BeautifulSoup not available, skipping {region_name}")
        return authorizations

    via_portal = portal_config.get('via_portal', {})
    url = via_portal.get('url') or via_portal.get('search_url')

    if not url or via_portal.get('status') == 'implemented':
        if verbose:
            print(f"  {region_name}: Skipping (no URL or already implemented)")
        return authorizations

    print(f"  Fetching: {region_name} VIA portal...")

    html = fetch_page(url)
    if not html:
        return authorizations

    soup = BeautifulSoup(html, 'html.parser')

    # Look for links/content containing storage keywords
    for kw in STORAGE_KEYWORDS:
        # Search in links
        links = soup.find_all('a', string=re.compile(kw, re.IGNORECASE))
        for link in links:
            auth = {
                'region': region_name,
                'title': link.get_text().strip(),
                'url': link.get('href', ''),
                'keyword_match': kw,
                'source': 'via_portal',
                'permit_type': 'VIA',
            }
            authorizations.append(auth)

        # Search in text content
        text_matches = soup.find_all(string=re.compile(kw, re.IGNORECASE))
        for match in text_matches[:5]:  # Limit to avoid noise
            parent = match.parent
            if parent and parent.name in ['a', 'p', 'div', 'td', 'li']:
                auth = {
                    'region': region_name,
                    'title': match.strip()[:200],
                    'url': parent.get('href', '') if parent.name == 'a' else '',
                    'keyword_match': kw,
                    'source': 'via_portal_text',
                    'permit_type': 'VIA',
                }
                authorizations.append(auth)

    # Also search for SCIA-related content
    for kw in SCIA_KEYWORDS:
        links = soup.find_all('a', string=re.compile(kw, re.IGNORECASE))
        for link in links:
            auth = {
                'region': region_name,
                'title': link.get_text().strip(),
                'url': link.get('href', ''),
                'keyword_match': kw,
                'source': 'scia_portal',
                'permit_type': 'SCIA',
            }
            authorizations.append(auth)

    if verbose:
        print(f"    Found {len(authorizations)} potential matches")

    return authorizations


def scrape_lombardia_silvia(verbose: bool = False) -> list:
    """
    Specialized scraper for Lombardia SILVIA system.

    SILVIA (Sistema Informativo Lombardo per la Valutazione di Impatto Ambientale)
    has a searchable database of VIA procedures.
    """
    authorizations = []

    # SILVIA uses a different approach - JSF-based search
    # This would require more sophisticated handling or API access
    if verbose:
        print("  Lombardia SILVIA: Requires specialized implementation")
        print("    Portal: https://www.silvia.regione.lombardia.it/")

    return authorizations


def scrape_puglia_via(verbose: bool = False) -> list:
    """
    Specialized scraper for Puglia VIA portal.

    Puglia has a dedicated VIA/VAS portal with searchable database.
    """
    authorizations = []

    # Puglia portal has specific search functionality
    if verbose:
        print("  Puglia VIA: Requires specialized implementation")
        print("    Portal: https://va.regione.puglia.it/")

    return authorizations


def parse_authorization(raw_auth: dict, portal_config: dict) -> dict:
    """
    Parse raw authorization data into structured format.
    """
    auth = {
        'name': raw_auth.get('title', 'Unknown'),
        'region': raw_auth.get('region'),
        'ternaZone': portal_config.get('ternaZone'),
        'permit_type': raw_auth.get('permit_type', 'unknown'),
        'status': 'detected',
        'capacity_mw': None,
        'developer': None,
        'url': raw_auth.get('url'),
        'detected_date': datetime.now().strftime('%Y-%m-%d'),
        'keyword_match': raw_auth.get('keyword_match'),
        'source': raw_auth.get('source'),
    }

    # Try to extract capacity from title
    title = raw_auth.get('title', '')
    capacity_match = re.search(r'(\d+(?:[.,]\d+)?)\s*(?:mw|MW|megawatt)', title)
    if capacity_match:
        try:
            auth['capacity_mw'] = float(capacity_match.group(1).replace(',', '.'))
        except ValueError:
            pass

    return auth


def scrape_region(region_key: str, portal_config: dict, verbose: bool = False) -> list:
    """
    Scrape a single region's VIA/SCIA portals.
    """
    region_name = portal_config.get('name', region_key)
    authorizations = []

    # Skip already-implemented regions (Sicily, Sardegna)
    if portal_config.get('priority') == 'covered':
        if verbose:
            print(f"  {region_name}: Covered by dedicated scraper")
        return authorizations

    # Use specialized scrapers where available
    if region_key == 'lombardia':
        authorizations.extend(scrape_lombardia_silvia(verbose))
    elif region_key == 'puglia':
        authorizations.extend(scrape_puglia_via(verbose))
    else:
        # Use generic scraper
        authorizations.extend(scrape_generic_portal(portal_config, region_name, verbose))

    return authorizations


def save_authorizations(authorizations: list, output_path: Path = None):
    """Save authorizations to processed_data."""
    if output_path is None:
        output_path = Path(PROCESSED_DATA_DIR) / 'regional_authorizations.json'

    data = {
        'lastUpdated': datetime.now().strftime('%Y-%m-%d'),
        'source': 'Regional VIA/SCIA Portals',
        'description': 'Regional environmental authorizations for BESS projects (supplements MASE national data)',
        'methodology': {
            'via_detection': 'Keyword search for accumulo, storage, BESS, batteria',
            'scia_detection': 'Keyword search for SCIA, segnalazione certificata, brownfield',
            'note': 'SCIA permits bypass national MASE process for brownfield sites',
        },
        'statistics': {
            'total_found': len(authorizations),
            'by_permit_type': {},
            'by_region': {},
        },
        'authorizations': authorizations,
    }

    # Calculate statistics
    for auth in authorizations:
        permit_type = auth.get('permit_type', 'unknown')
        region = auth.get('region', 'Unknown')

        if permit_type not in data['statistics']['by_permit_type']:
            data['statistics']['by_permit_type'][permit_type] = 0
        data['statistics']['by_permit_type'][permit_type] += 1

        if region not in data['statistics']['by_region']:
            data['statistics']['by_region'][region] = 0
        data['statistics']['by_region'][region] += 1

    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    print(f"\nSaved {len(authorizations)} authorizations to {output_path}")
    return output_path


def main():
    parser = argparse.ArgumentParser(description='Fetch regional VIA/SCIA authorizations for BESS projects')
    parser.add_argument('--region', type=str,
                        help='Scrape specific region (e.g., lazio, liguria)')
    parser.add_argument('--all-regions', action='store_true',
                        help='Scrape all 18 non-island regions')
    parser.add_argument('--priority', action='store_true',
                        help='Scrape only priority regions (with brownfield sites)')
    parser.add_argument('--verbose', '-v', action='store_true',
                        help='Show detailed output')
    parser.add_argument('--dry-run', action='store_true',
                        help='Preview without saving')
    parser.add_argument('--list-portals', action='store_true',
                        help='List all regional portal configurations')
    args = parser.parse_args()

    print("=" * 70)
    print("Regional VIA/SCIA Authorization Scanner")
    print("=" * 70)
    print("\nNote: SCIA permits bypass national MASE for brownfield BESS projects")

    # Load portal configuration
    config = load_regional_portals()
    portals = config.get('portals', {})

    if args.list_portals:
        print("\n--- REGIONAL PORTAL CONFIGURATION ---")
        for key, portal in sorted(portals.items()):
            status = portal.get('via_portal', {}).get('status', 'unknown')
            priority = portal.get('priority', 'unknown')
            sites = portal.get('brownfield_sites', [])
            print(f"\n  {portal.get('name', key)}")
            print(f"    Priority: {priority}")
            print(f"    Status: {status}")
            print(f"    TERNA Zone: {portal.get('ternaZone')}")
            if sites:
                print(f"    Brownfield Sites: {', '.join(sites)}")
            via_url = portal.get('via_portal', {}).get('url')
            if via_url:
                print(f"    VIA Portal: {via_url[:60]}...")
        return

    # Determine which regions to scrape
    regions_to_scrape = []

    if args.region:
        # Single region
        region_key = args.region.lower().replace(' ', '_').replace('-', '_')
        if region_key in portals:
            regions_to_scrape.append(region_key)
        else:
            print(f"Error: Region '{args.region}' not found")
            print(f"Available: {', '.join(sorted(portals.keys()))}")
            return
    elif args.priority:
        # Priority regions only
        regions_to_scrape = [k for k, v in portals.items() if v.get('priority') == 'high']
    elif args.all_regions:
        # All non-island regions
        regions_to_scrape = [k for k, v in portals.items() if v.get('priority') != 'covered']
    else:
        # Default: priority regions
        regions_to_scrape = [k for k, v in portals.items() if v.get('priority') == 'high']

    print(f"\nRegions to scan: {len(regions_to_scrape)}")
    for key in regions_to_scrape:
        portal = portals[key]
        print(f"  - {portal.get('name')}: {portal.get('brownfield_sites', [])}")

    # Scrape each region
    all_authorizations = []

    print("\n" + "=" * 70)
    print("SCANNING REGIONAL PORTALS")
    print("=" * 70)

    for region_key in regions_to_scrape:
        portal_config = portals[region_key]
        region_name = portal_config.get('name', region_key)

        print(f"\n--- {region_name} ---")

        authorizations = scrape_region(region_key, portal_config, verbose=args.verbose)

        # Parse authorizations
        parsed = []
        for raw_auth in authorizations:
            parsed_auth = parse_authorization(raw_auth, portal_config)
            parsed.append(parsed_auth)

        all_authorizations.extend(parsed)

        if parsed:
            print(f"  Found {len(parsed)} potential authorizations")
            for auth in parsed[:3]:  # Show first 3
                print(f"    - {auth.get('name', 'Unknown')[:60]}... ({auth.get('permit_type')})")
        else:
            print(f"  No storage authorizations found")
            print(f"    Note: Portal may require manual search or specialized scraper")

    # Display results
    print("\n" + "=" * 70)
    print("RESULTS SUMMARY")
    print("=" * 70)

    print(f"\nTotal potential authorizations found: {len(all_authorizations)}")

    if all_authorizations:
        # Group by permit type
        by_type = {}
        for auth in all_authorizations:
            permit_type = auth.get('permit_type', 'unknown')
            if permit_type not in by_type:
                by_type[permit_type] = []
            by_type[permit_type].append(auth)

        for permit_type, auths in by_type.items():
            print(f"\n  {permit_type.upper()}: {len(auths)}")
            for auth in auths[:5]:
                print(f"    - {auth.get('name', 'Unknown')[:50]}... ({auth.get('region')})")

    # Save results
    if not args.dry_run:
        if all_authorizations:
            save_authorizations(all_authorizations)
        else:
            print("\nNo authorizations to save")
    else:
        print("\n[DRY RUN] Would save to processed_data/regional_authorizations.json")

    # Recommendations
    print("\n" + "=" * 70)
    print("IMPLEMENTATION STATUS")
    print("=" * 70)

    implemented = [k for k, v in portals.items() if v.get('via_portal', {}).get('status') == 'implemented']
    to_implement = [k for k, v in portals.items() if v.get('via_portal', {}).get('status') == 'to_implement' and v.get('priority') == 'high']

    print(f"\nImplemented scrapers: {len(implemented)}")
    for key in implemented:
        print(f"  - {portals[key].get('name')}")

    print(f"\nHigh priority regions needing implementation: {len(to_implement)}")
    for key in to_implement:
        portal = portals[key]
        url = portal.get('via_portal', {}).get('url', 'N/A')
        sites = portal.get('brownfield_sites', [])
        print(f"  - {portal.get('name')}: {sites}")
        print(f"    Portal: {url[:50]}...")

    print("\n" + "=" * 70)
    print("RECOMMENDED ACTIONS")
    print("=" * 70)
    print("1. Implement specialized scrapers for Lazio, Liguria, Veneto (priority brownfield regions)")
    print("2. Register for portal APIs where available (Lombardia SILVIA)")
    print("3. Monitor for SCIA filings at known brownfield sites")
    print("4. Cross-reference with TERNA connection requests")
    print("5. Add found authorizations to bess.json with source: 'regional_portal'")


if __name__ == '__main__':
    main()
