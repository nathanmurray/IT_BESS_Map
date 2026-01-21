#!/usr/bin/env python3
"""
Validate BESS data quality for Italian electricity infrastructure map.

This script performs comprehensive data quality checks:
1. Coordinate validation (within Italy bounds)
2. Contract field consistency (hasCm/hasMacse/hasToll with related fields)
3. Duplicate detection (nearby locations with similar capacity)
4. Missing required fields
5. Status consistency
6. Regional coverage analysis

Usage:
    python3 scripts/validate_bess_data.py
    python3 scripts/validate_bess_data.py --regions Puglia,Sicilia,Lombardia
    python3 scripts/validate_bess_data.py --fix-contracts  # Auto-fix contract inconsistencies
    python3 scripts/validate_bess_data.py --report  # Generate detailed report
"""

import json
import argparse
from pathlib import Path
from datetime import datetime
from math import radians, cos, sin, asin, sqrt

# Italy coordinate bounds
ITALY_BOUNDS = {
    'lat_min': 35.5,
    'lat_max': 47.5,
    'lng_min': 6.5,
    'lng_max': 18.5,
}

# TERNA market zones by region
REGION_TO_ZONE = {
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
    'Sardegna': 'Sardegna',
}

# Valid statuses
VALID_STATUSES = ['grid_requested', 'approved', 'construction', 'operational']


def haversine(lat1, lng1, lat2, lng2):
    """Calculate the great circle distance in km between two points."""
    lat1, lng1, lat2, lng2 = map(radians, [lat1, lng1, lat2, lng2])
    dlat = lat2 - lat1
    dlng = lng2 - lng1
    a = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlng / 2) ** 2
    c = 2 * asin(sqrt(a))
    r = 6371  # Radius of Earth in km
    return c * r


def load_bess_data():
    """Load BESS data from JSON file."""
    bess_path = Path('processed_data/bess.json')
    if not bess_path.exists():
        print(f"ERROR: BESS data file not found: {bess_path}")
        return None
    with open(bess_path, 'r', encoding='utf-8') as f:
        return json.load(f)


def save_bess_data(bess_assets):
    """Save BESS data to JSON file."""
    bess_path = Path('processed_data/bess.json')
    with open(bess_path, 'w', encoding='utf-8') as f:
        json.dump(bess_assets, f, indent=2, ensure_ascii=False)


def validate_coordinates(asset):
    """Check if coordinates are within Italy bounds."""
    issues = []
    lat = asset.get('lat')
    lng = asset.get('lng')

    if lat is None or lng is None:
        issues.append(('missing_coords', 'Missing latitude or longitude'))
        return issues

    if not (ITALY_BOUNDS['lat_min'] <= lat <= ITALY_BOUNDS['lat_max']):
        issues.append(('invalid_lat', f"Latitude {lat} outside Italy bounds ({ITALY_BOUNDS['lat_min']}-{ITALY_BOUNDS['lat_max']})"))

    if not (ITALY_BOUNDS['lng_min'] <= lng <= ITALY_BOUNDS['lng_max']):
        issues.append(('invalid_lng', f"Longitude {lng} outside Italy bounds ({ITALY_BOUNDS['lng_min']}-{ITALY_BOUNDS['lng_max']})"))

    return issues


def validate_contracts(asset):
    """Check contract field consistency."""
    issues = []

    # CM contract consistency
    has_cm = asset.get('hasCm', False)
    cm_fields = ['cmCapacityMW', 'cmContractPrice', 'cmDeliveryYear']
    cm_field_values = [asset.get(f) for f in cm_fields]

    if has_cm and not any(cm_field_values):
        issues.append(('cm_missing_fields', 'hasCm=True but no CM contract fields present'))
    if not has_cm and any(cm_field_values):
        issues.append(('cm_orphan_fields', f'hasCm=False but has CM fields: {[f for f, v in zip(cm_fields, cm_field_values) if v]}'))

    # MACSE contract consistency
    has_macse = asset.get('hasMacse', False)
    macse_fields = ['macseCapacityMW', 'macseEnergyMWh', 'macseContractPrice', 'macseDeliveryYear']
    macse_field_values = [asset.get(f) for f in macse_fields]

    if has_macse and not any(macse_field_values):
        issues.append(('macse_missing_fields', 'hasMacse=True but no MACSE contract fields present'))
    if not has_macse and any(macse_field_values):
        issues.append(('macse_orphan_fields', f'hasMacse=False but has MACSE fields: {[f for f, v in zip(macse_fields, macse_field_values) if v]}'))

    # Toll contract consistency
    has_toll = asset.get('hasToll', False)
    toll_fields = ['tollCounterparty', 'tollDurationYears']
    toll_field_values = [asset.get(f) for f in toll_fields]

    if has_toll and not any(toll_field_values):
        issues.append(('toll_missing_fields', 'hasToll=True but no toll contract fields present'))
    if not has_toll and any(toll_field_values):
        issues.append(('toll_orphan_fields', f'hasToll=False but has toll fields: {[f for f, v in zip(toll_fields, toll_field_values) if v]}'))

    # Check statusFull vs flag consistency (e.g., "MACSE Awarded" but hasMacse=False)
    status_full = (asset.get('statusFull') or '').lower()

    if 'macse' in status_full and not has_macse:
        issues.append(('macse_status_mismatch', f'statusFull mentions MACSE but hasMacse=False'))
    if 'cm ' in status_full or 'capacity market' in status_full:
        if not has_cm:
            issues.append(('cm_status_mismatch', f'statusFull mentions CM but hasCm=False'))
    if 'toll' in status_full and not has_toll:
        issues.append(('toll_status_mismatch', f'statusFull mentions Toll but hasToll=False'))

    return issues


def validate_required_fields(asset):
    """Check for missing required fields."""
    issues = []
    required = ['name', 'capacity', 'status', 'region']

    for field in required:
        if not asset.get(field):
            issues.append(('missing_field', f"Missing required field: {field}"))

    return issues


def validate_status(asset):
    """Check status field validity."""
    issues = []
    status = asset.get('status')

    if status and status not in VALID_STATUSES:
        issues.append(('invalid_status', f"Invalid status '{status}', expected one of {VALID_STATUSES}"))

    return issues


def validate_zone_region(asset):
    """Check zone-region consistency."""
    issues = []
    region = asset.get('region')
    zone = asset.get('ternaZone')

    if region and zone:
        expected_zone = REGION_TO_ZONE.get(region)
        if expected_zone and expected_zone != zone:
            issues.append(('zone_mismatch', f"Zone '{zone}' doesn't match region '{region}' (expected '{expected_zone}')"))

    return issues


def find_duplicates(bess_assets, distance_km=2.0, capacity_tolerance=0.2):
    """Find potential duplicate entries based on proximity and capacity."""
    duplicates = []

    for i, asset1 in enumerate(bess_assets):
        lat1, lng1 = asset1.get('lat'), asset1.get('lng')
        cap1 = asset1.get('capacity', 0) or 0

        if lat1 is None or lng1 is None:
            continue

        for j, asset2 in enumerate(bess_assets[i + 1:], start=i + 1):
            lat2, lng2 = asset2.get('lat'), asset2.get('lng')
            cap2 = asset2.get('capacity', 0) or 0

            if lat2 is None or lng2 is None:
                continue

            distance = haversine(lat1, lng1, lat2, lng2)

            if distance < distance_km:
                cap_diff = abs(cap1 - cap2) / max(cap1, cap2, 1)
                if cap_diff < capacity_tolerance:
                    duplicates.append({
                        'asset1': asset1.get('name'),
                        'asset2': asset2.get('name'),
                        'distance_km': round(distance, 2),
                        'capacity1': cap1,
                        'capacity2': cap2,
                        'region': asset1.get('region'),
                    })

    return duplicates


def fix_contract_inconsistencies(bess_assets):
    """Auto-fix contract field inconsistencies."""
    fixed_count = 0

    for asset in bess_assets:
        # Fix CM inconsistencies
        cm_fields = [asset.get('cmCapacityMW'), asset.get('cmContractPrice'), asset.get('cmDeliveryYear')]
        if any(cm_fields) and not asset.get('hasCm'):
            asset['hasCm'] = True
            fixed_count += 1
            print(f"  Fixed: {asset['name']} - set hasCm=True")

        # Fix MACSE inconsistencies
        macse_fields = [asset.get('macseCapacityMW'), asset.get('macseEnergyMWh'), asset.get('macseContractPrice')]
        if any(macse_fields) and not asset.get('hasMacse'):
            asset['hasMacse'] = True
            fixed_count += 1
            print(f"  Fixed: {asset['name']} - set hasMacse=True")

        # Fix toll inconsistencies
        toll_fields = [asset.get('tollCounterparty'), asset.get('tollDurationYears')]
        if any(toll_fields) and not asset.get('hasToll'):
            asset['hasToll'] = True
            fixed_count += 1
            print(f"  Fixed: {asset['name']} - set hasToll=True")

    return fixed_count


def generate_coverage_report(bess_assets, regions_filter=None):
    """Generate regional coverage report."""
    report = {}

    for asset in bess_assets:
        region = asset.get('region', 'Unknown')
        if regions_filter and region not in regions_filter:
            continue

        if region not in report:
            report[region] = {
                'count': 0,
                'capacity_mw': 0,
                'with_cm': 0,
                'with_macse': 0,
                'with_toll': 0,
                'with_coords': 0,
                'brownfield': 0,
                'operational': 0,
            }

        report[region]['count'] += 1
        report[region]['capacity_mw'] += asset.get('capacity', 0) or 0

        if asset.get('hasCm'):
            report[region]['with_cm'] += 1
        if asset.get('hasMacse'):
            report[region]['with_macse'] += 1
        if asset.get('hasToll'):
            report[region]['with_toll'] += 1
        if asset.get('lat') and asset.get('lng'):
            report[region]['with_coords'] += 1
        if asset.get('isBrownfield'):
            report[region]['brownfield'] += 1
        if asset.get('status') == 'operational':
            report[region]['operational'] += 1

    return report


def main():
    parser = argparse.ArgumentParser(description='Validate BESS data quality')
    parser.add_argument('--regions', type=str,
                        help='Comma-separated list of regions to validate (default: all)')
    parser.add_argument('--fix-contracts', action='store_true',
                        help='Auto-fix contract flag inconsistencies')
    parser.add_argument('--report', action='store_true',
                        help='Generate detailed coverage report')
    parser.add_argument('--check-duplicates', action='store_true',
                        help='Check for potential duplicate entries')
    parser.add_argument('--dry-run', action='store_true',
                        help='Preview changes without saving')
    parser.add_argument('--verbose', '-v', action='store_true',
                        help='Show all validation details')
    args = parser.parse_args()

    print("=" * 70)
    print("BESS Data Quality Validator")
    print("=" * 70)

    # Load data
    bess_assets = load_bess_data()
    if bess_assets is None:
        return

    print(f"\nLoaded {len(bess_assets)} BESS assets")

    # Parse region filter
    regions_filter = None
    if args.regions:
        regions_filter = [r.strip() for r in args.regions.split(',')]
        print(f"Filtering to regions: {regions_filter}")

    # Filter assets by region if specified
    if regions_filter:
        filtered_assets = [a for a in bess_assets if a.get('region') in regions_filter]
        print(f"Found {len(filtered_assets)} assets in specified regions")
    else:
        filtered_assets = bess_assets

    # Run validations
    all_issues = []

    print(f"\n--- Validating {len(filtered_assets)} assets ---\n")

    for asset in filtered_assets:
        asset_issues = []

        # Run all validation checks
        asset_issues.extend(validate_coordinates(asset))
        asset_issues.extend(validate_contracts(asset))
        asset_issues.extend(validate_required_fields(asset))
        asset_issues.extend(validate_status(asset))
        asset_issues.extend(validate_zone_region(asset))

        if asset_issues:
            all_issues.append({
                'name': asset.get('name', 'Unknown'),
                'region': asset.get('region', 'Unknown'),
                'issues': asset_issues,
            })

    # Report issues
    if all_issues:
        print(f"Found {len(all_issues)} assets with issues:\n")

        # Group by issue type
        issue_counts = {}
        for item in all_issues:
            for issue_type, _ in item['issues']:
                issue_counts[issue_type] = issue_counts.get(issue_type, 0) + 1

        print("Issue Summary:")
        for issue_type, count in sorted(issue_counts.items(), key=lambda x: -x[1]):
            print(f"  {issue_type}: {count}")

        if args.verbose:
            print("\nDetailed Issues:")
            for item in all_issues:
                print(f"\n  {item['name']} ({item['region']}):")
                for issue_type, message in item['issues']:
                    print(f"    - [{issue_type}] {message}")
    else:
        print("No validation issues found!")

    # Check duplicates
    if args.check_duplicates:
        print("\n--- Checking for Duplicates ---\n")
        duplicates = find_duplicates(filtered_assets)

        if duplicates:
            print(f"Found {len(duplicates)} potential duplicates:\n")
            for dup in duplicates:
                print(f"  - {dup['asset1']} <-> {dup['asset2']}")
                print(f"    Distance: {dup['distance_km']} km, Capacities: {dup['capacity1']} / {dup['capacity2']} MW")
        else:
            print("No potential duplicates found.")

    # Fix contract inconsistencies
    if args.fix_contracts:
        print("\n--- Fixing Contract Inconsistencies ---\n")
        fixed_count = fix_contract_inconsistencies(bess_assets)

        if fixed_count > 0:
            print(f"\nFixed {fixed_count} inconsistencies")
            if not args.dry_run:
                save_bess_data(bess_assets)
                print("Saved updated bess.json")
            else:
                print("[DRY RUN - No files modified]")
        else:
            print("No inconsistencies to fix.")

    # Generate coverage report
    if args.report:
        print("\n--- Regional Coverage Report ---\n")
        report = generate_coverage_report(bess_assets, regions_filter)

        # Sort by capacity
        sorted_regions = sorted(report.items(), key=lambda x: -x[1]['capacity_mw'])

        print(f"{'Region':<20} {'Count':>6} {'MW':>8} {'CM':>4} {'MACSE':>6} {'Toll':>5} {'Coords':>7} {'BF':>4} {'Op':>4}")
        print("-" * 70)

        total = {'count': 0, 'capacity_mw': 0, 'with_cm': 0, 'with_macse': 0,
                 'with_toll': 0, 'with_coords': 0, 'brownfield': 0, 'operational': 0}

        for region, data in sorted_regions:
            print(f"{region:<20} {data['count']:>6} {data['capacity_mw']:>8.0f} "
                  f"{data['with_cm']:>4} {data['with_macse']:>6} {data['with_toll']:>5} "
                  f"{data['with_coords']:>7} {data['brownfield']:>4} {data['operational']:>4}")
            for key in total:
                total[key] += data[key]

        print("-" * 70)
        print(f"{'TOTAL':<20} {total['count']:>6} {total['capacity_mw']:>8.0f} "
              f"{total['with_cm']:>4} {total['with_macse']:>6} {total['with_toll']:>5} "
              f"{total['with_coords']:>7} {total['brownfield']:>4} {total['operational']:>4}")

        # Contract coverage percentages
        print("\n--- Contract Coverage ---\n")
        if total['count'] > 0:
            cm_pct = (total['with_cm'] / total['count']) * 100
            macse_pct = (total['with_macse'] / total['count']) * 100
            toll_pct = (total['with_toll'] / total['count']) * 100
            coords_pct = (total['with_coords'] / total['count']) * 100
            bf_pct = (total['brownfield'] / total['count']) * 100

            print(f"  CM contracts:    {total['with_cm']:>4} / {total['count']} ({cm_pct:.1f}%)")
            print(f"  MACSE contracts: {total['with_macse']:>4} / {total['count']} ({macse_pct:.1f}%)")
            print(f"  Toll agreements: {total['with_toll']:>4} / {total['count']} ({toll_pct:.1f}%)")
            print(f"  With coords:     {total['with_coords']:>4} / {total['count']} ({coords_pct:.1f}%)")
            print(f"  Brownfield:      {total['brownfield']:>4} / {total['count']} ({bf_pct:.1f}%)")

    print("\n" + "=" * 70)
    print(f"Validation completed at {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print("=" * 70)


if __name__ == '__main__':
    main()
