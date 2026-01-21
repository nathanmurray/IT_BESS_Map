#!/usr/bin/env python3
"""
Convert Italian BESS data from various sources to map format.

Sources:
- MASE approvals (Ministry of Environment)
- Capacity Market auction results
- MACSE auction results
- Developer announcements / press releases

Usage:
    python scripts/convert_bess_it.py [input_csv]

If no input provided, will use sample data or look for raw_data/bess_italy.csv
"""

import json
import sys
import os
from pathlib import Path

# Add parent directory to path for shared utilities
sys.path.insert(0, str(Path(__file__).parent.parent))

try:
    import pandas as pd
except ImportError:
    print("pandas not installed. Install with: pip install pandas")
    sys.exit(1)


# TERNA market zone mapping by region
REGION_TO_TERNA_ZONE = {
    # Nord (Northern Italy)
    'Piemonte': 'Nord',
    'Valle d\'Aosta': 'Nord',
    "Valle d'Aosta": 'Nord',
    'Lombardia': 'Nord',
    'Trentino-Alto Adige': 'Nord',
    'Veneto': 'Nord',
    'Friuli Venezia Giulia': 'Nord',
    'Liguria': 'Nord',
    'Emilia-Romagna': 'Nord',
    # Centro-Nord (Central-North)
    'Toscana': 'Centro-Nord',
    'Umbria': 'Centro-Nord',
    'Marche': 'Centro-Nord',
    # Centro-Sud (Central-South)
    'Lazio': 'Centro-Sud',
    'Abruzzo': 'Centro-Sud',
    'Molise': 'Centro-Sud',
    # Sud (Southern Italy)
    'Campania': 'Sud',
    'Puglia': 'Sud',
    'Basilicata': 'Sud',
    'Calabria': 'Sud',
    # Islands
    'Sicilia': 'Sicilia',
    'Sicily': 'Sicilia',
    'Sardegna': 'Sardegna',
    'Sardinia': 'Sardegna',
}

# Status mapping
STATUS_MAPPING = {
    'operational': 'operational',
    'operating': 'operational',
    'in operation': 'operational',
    'commissioned': 'operational',
    'construction': 'construction',
    'under construction': 'construction',
    'building': 'construction',
    'approved': 'approved',
    'authorized': 'approved',
    'permitted': 'approved',
    'consented': 'approved',
    'permitting': 'permitting',
    'planning': 'permitting',
    'in development': 'permitting',
    'development': 'permitting',
    'submitted': 'permitting',
}

# Full status display names
STATUS_FULL = {
    'operational': 'Operational',
    'construction': 'Under Construction',
    'approved': 'Approved / Permitted',
    'permitting': 'In Permitting',
}


def normalize_status(status_str):
    """Normalize status string to standard categories."""
    if not status_str:
        return 'permitting', STATUS_FULL['permitting']

    status_lower = str(status_str).lower().strip()

    for key, value in STATUS_MAPPING.items():
        if key in status_lower:
            return value, STATUS_FULL[value]

    return 'permitting', STATUS_FULL['permitting']


def get_terna_zone(region):
    """Get TERNA market zone from region name."""
    if not region:
        return None
    return REGION_TO_TERNA_ZONE.get(region.strip(), None)


def convert_bess_data(input_file=None):
    """Convert BESS data from CSV to JSON format."""

    # Determine input file
    if input_file and os.path.exists(input_file):
        df = pd.read_csv(input_file)
    else:
        # Look for default location
        default_path = 'raw_data/bess_italy.csv'
        if os.path.exists(default_path):
            df = pd.read_csv(default_path)
        else:
            print(f"No input file found. Creating sample data...")
            df = create_sample_data()

    bess_assets = []

    for _, row in df.iterrows():
        # Skip if no capacity or below threshold
        capacity = row.get('capacity_mw', row.get('capacity', 0))
        if pd.isna(capacity) or float(capacity) < 50:
            continue

        # Get coordinates
        lat = row.get('lat', row.get('latitude'))
        lng = row.get('lng', row.get('lon', row.get('longitude')))

        if pd.isna(lat) or pd.isna(lng):
            continue

        # Normalize status
        status_raw = row.get('status', 'permitting')
        status, status_full = normalize_status(status_raw)

        # Get region and TERNA zone
        region = row.get('region', '')
        terna_zone = get_terna_zone(region) or row.get('terna_zone', '')

        asset = {
            'name': str(row.get('name', row.get('project_name', 'Unknown'))),
            'lat': float(lat),
            'lng': float(lng),
            'capacity': float(capacity),
            'duration': float(row.get('duration_hours', row.get('duration', 4))),
            'status': status,
            'statusFull': status_full,
            'developer': str(row.get('developer', row.get('owner', 'Unknown'))),
            'region': str(region) if region else None,
            'ternaZone': terna_zone,
            'hasMacse': bool(row.get('macse_contract', row.get('has_macse', False))),
            'hasCm': bool(row.get('cm_contract', row.get('has_cm', False))),
            'commissioningDate': str(row.get('commissioning_date', row.get('target_cod', ''))) or None,
            'maseApproval': str(row.get('mase_approval', '')) or None,
            'regionApproval': str(row.get('region_approval', '')) or None,
            'approvalDate': str(row.get('approval_date', '')) or None,
            'gridConnection': str(row.get('grid_connection', '')) or None,
            'nearestSubstation': str(row.get('nearest_substation', '')) or None,
            'connectionVoltage': row.get('connection_voltage', None),
        }

        # Clean up None values stored as strings
        for key in asset:
            if asset[key] in ['nan', 'None', '', 'NaN']:
                asset[key] = None

        bess_assets.append(asset)

    return bess_assets


def create_sample_data():
    """Create sample BESS data for Italy based on known projects."""

    # Sample data based on publicly known Italian BESS projects
    sample_projects = [
        # Major known projects from MASE approvals and press releases
        {
            'name': 'Melfi BESS',
            'lat': 40.9942,
            'lng': 15.6528,
            'capacity_mw': 252,
            'duration_hours': 4,
            'status': 'approved',
            'developer': 'NHOA',
            'region': 'Basilicata',
            'has_macse': True,
            'has_cm': True,
            'target_cod': '2026',
            'mase_approval': 'VIA-2024-001',
        },
        {
            'name': 'Tuscania Storage',
            'lat': 42.4167,
            'lng': 11.8667,
            'capacity_mw': 160,
            'duration_hours': 4,
            'status': 'approved',
            'developer': 'Enel',
            'region': 'Lazio',
            'has_macse': False,
            'has_cm': True,
            'target_cod': '2025',
        },
        {
            'name': 'Brindisi Energy Storage',
            'lat': 40.6326,
            'lng': 17.9415,
            'capacity_mw': 100,
            'duration_hours': 4,
            'status': 'construction',
            'developer': 'Edison',
            'region': 'Puglia',
            'has_macse': True,
            'has_cm': True,
            'target_cod': '2025',
        },
        {
            'name': 'Foggia BESS',
            'lat': 41.4614,
            'lng': 15.5444,
            'capacity_mw': 80,
            'duration_hours': 4,
            'status': 'approved',
            'developer': 'ERG',
            'region': 'Puglia',
            'has_macse': True,
            'has_cm': False,
            'target_cod': '2026',
        },
        {
            'name': 'Priolo Gargallo',
            'lat': 37.1589,
            'lng': 15.1917,
            'capacity_mw': 120,
            'duration_hours': 6,
            'status': 'permitting',
            'developer': 'Enel',
            'region': 'Sicilia',
            'has_macse': False,
            'has_cm': False,
            'target_cod': '2027',
        },
        {
            'name': 'Porto Torres Storage',
            'lat': 40.8378,
            'lng': 8.4017,
            'capacity_mw': 90,
            'duration_hours': 4,
            'status': 'permitting',
            'developer': 'Sorgenia',
            'region': 'Sardegna',
            'has_macse': False,
            'has_cm': False,
            'target_cod': '2027',
        },
        {
            'name': 'Trino Vercellese',
            'lat': 45.1944,
            'lng': 8.2889,
            'capacity_mw': 75,
            'duration_hours': 4,
            'status': 'operational',
            'developer': 'Enel',
            'region': 'Piemonte',
            'has_macse': False,
            'has_cm': True,
            'target_cod': '2024',
        },
        {
            'name': 'Codrongianos',
            'lat': 40.6539,
            'lng': 8.6833,
            'capacity_mw': 70,
            'duration_hours': 4,
            'status': 'operational',
            'developer': 'TERNA',
            'region': 'Sardegna',
            'has_macse': False,
            'has_cm': True,
            'target_cod': '2023',
        },
        {
            'name': 'Ciminna Storage',
            'lat': 37.9000,
            'lng': 13.5667,
            'capacity_mw': 65,
            'duration_hours': 4,
            'status': 'operational',
            'developer': 'TERNA',
            'region': 'Sicilia',
            'has_macse': False,
            'has_cm': True,
            'target_cod': '2023',
        },
        {
            'name': 'Altamura BESS',
            'lat': 40.8269,
            'lng': 16.5517,
            'capacity_mw': 150,
            'duration_hours': 4,
            'status': 'approved',
            'developer': 'Gore Street',
            'region': 'Puglia',
            'has_macse': True,
            'has_cm': True,
            'target_cod': '2026',
        },
        {
            'name': 'Taranto Storage',
            'lat': 40.4647,
            'lng': 17.2461,
            'capacity_mw': 200,
            'duration_hours': 4,
            'status': 'permitting',
            'developer': 'Falck Renewables',
            'region': 'Puglia',
            'has_macse': False,
            'has_cm': False,
            'target_cod': '2027',
        },
        {
            'name': 'Caltagirone BESS',
            'lat': 37.2333,
            'lng': 14.5167,
            'capacity_mw': 110,
            'duration_hours': 6,
            'status': 'approved',
            'developer': 'Axpo',
            'region': 'Sicilia',
            'has_macse': True,
            'has_cm': False,
            'target_cod': '2026',
        },
        {
            'name': 'Matera Energy Storage',
            'lat': 40.6664,
            'lng': 16.6043,
            'capacity_mw': 85,
            'duration_hours': 4,
            'status': 'construction',
            'developer': 'NHOA',
            'region': 'Basilicata',
            'has_macse': True,
            'has_cm': True,
            'target_cod': '2025',
        },
        {
            'name': 'Benevento Storage',
            'lat': 41.1297,
            'lng': 14.7825,
            'capacity_mw': 55,
            'duration_hours': 4,
            'status': 'permitting',
            'developer': 'EF Solare',
            'region': 'Campania',
            'has_macse': False,
            'has_cm': False,
            'target_cod': '2027',
        },
        {
            'name': 'Catania BESS',
            'lat': 37.5079,
            'lng': 15.0830,
            'capacity_mw': 180,
            'duration_hours': 4,
            'status': 'approved',
            'developer': 'Enel',
            'region': 'Sicilia',
            'has_macse': True,
            'has_cm': True,
            'target_cod': '2026',
        },
    ]

    return pd.DataFrame(sample_projects)


def main():
    # Determine input file from command line
    input_file = sys.argv[1] if len(sys.argv) > 1 else None

    print("Converting Italian BESS data...")

    bess_assets = convert_bess_data(input_file)

    # Ensure output directory exists
    output_dir = Path('processed_data')
    output_dir.mkdir(exist_ok=True)

    # Write output
    output_file = output_dir / 'bess.json'
    with open(output_file, 'w', encoding='utf-8') as f:
        json.dump(bess_assets, f, indent=2, ensure_ascii=False)

    # Print summary
    print(f"\nConverted {len(bess_assets)} BESS assets")
    print(f"Output: {output_file}")

    # Summary statistics
    total_capacity = sum(a['capacity'] for a in bess_assets)
    operational = sum(a['capacity'] for a in bess_assets if a['status'] == 'operational')
    macse_count = sum(1 for a in bess_assets if a['hasMacse'])
    cm_count = sum(1 for a in bess_assets if a['hasCm'])

    print(f"\nSummary:")
    print(f"  Total capacity: {total_capacity:.0f} MW")
    print(f"  Operational: {operational:.0f} MW")
    print(f"  MACSE contracted: {macse_count} projects")
    print(f"  CM contracted: {cm_count} projects")

    # By region
    print(f"\nBy region:")
    by_region = {}
    for asset in bess_assets:
        region = asset['region'] or 'Unknown'
        by_region[region] = by_region.get(region, 0) + asset['capacity']

    for region, capacity in sorted(by_region.items(), key=lambda x: -x[1]):
        print(f"  {region}: {capacity:.0f} MW")


if __name__ == '__main__':
    main()
