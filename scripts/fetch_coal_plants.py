#!/usr/bin/env python3
"""
Cross-reference Italian coal plants with BESS assets for brownfield identification.

This script:
1. Loads coal plant data from italy_coal_plants.json
2. Loads BESS assets from bess.json
3. Cross-references by proximity and name matching
4. Identifies unlinked coal plants (potential BESS sites)
5. Auto-tags matched BESS as brownfield

Usage:
    python3 scripts/fetch_coal_plants.py              # Run cross-reference
    python3 scripts/fetch_coal_plants.py --report     # Show unlinked plants
    python3 scripts/fetch_coal_plants.py --auto-tag   # Auto-tag BESS assets
    python3 scripts/fetch_coal_plants.py --verbose    # Detailed output
"""

import json
import os
import sys
import argparse
import math
from datetime import datetime
from pathlib import Path

# Path configuration
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.join(SCRIPT_DIR, '..')
RAW_DATA_DIR = os.path.join(PROJECT_ROOT, 'raw_data')
PROCESSED_DATA_DIR = os.path.join(PROJECT_ROOT, 'processed_data')

# Constants
PROXIMITY_THRESHOLD_KM = 5.0  # Match BESS within 5km of coal plant


def haversine_distance(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """
    Calculate the great-circle distance between two points in kilometers.
    """
    R = 6371  # Earth's radius in km

    lat1_rad = math.radians(lat1)
    lat2_rad = math.radians(lat2)
    delta_lat = math.radians(lat2 - lat1)
    delta_lng = math.radians(lng2 - lng1)

    a = math.sin(delta_lat / 2) ** 2 + \
        math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(delta_lng / 2) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

    return R * c


def load_coal_plants() -> list:
    """Load coal plant data from raw_data."""
    coal_path = Path(RAW_DATA_DIR) / 'italy_coal_plants.json'

    if not coal_path.exists():
        print(f"ERROR: Coal plant data not found at {coal_path}")
        print("Please ensure italy_coal_plants.json exists in raw_data/")
        sys.exit(1)

    with open(coal_path, 'r', encoding='utf-8') as f:
        data = json.load(f)

    return data.get('plants', [])


def load_bess_assets() -> list:
    """Load BESS assets from processed_data."""
    bess_path = Path(PROCESSED_DATA_DIR) / 'bess.json'

    if not bess_path.exists():
        print(f"ERROR: BESS data not found at {bess_path}")
        sys.exit(1)

    with open(bess_path, 'r', encoding='utf-8') as f:
        return json.load(f)


def save_bess_assets(bess_assets: list):
    """Save BESS assets to processed_data."""
    bess_path = Path(PROCESSED_DATA_DIR) / 'bess.json'

    with open(bess_path, 'w', encoding='utf-8') as f:
        json.dump(bess_assets, f, indent=2, ensure_ascii=False)

    print(f"Saved BESS assets to {bess_path}")


def find_nearby_bess(coal_plant: dict, bess_assets: list, threshold_km: float = PROXIMITY_THRESHOLD_KM) -> list:
    """
    Find BESS assets within threshold distance of a coal plant.

    Returns list of (bess_asset, distance_km) tuples.
    """
    matches = []

    coal_lat = coal_plant.get('lat')
    coal_lng = coal_plant.get('lng')

    if coal_lat is None or coal_lng is None:
        return matches

    for bess in bess_assets:
        bess_lat = bess.get('lat')
        bess_lng = bess.get('lng')

        if bess_lat is None or bess_lng is None:
            continue

        distance = haversine_distance(coal_lat, coal_lng, bess_lat, bess_lng)

        if distance <= threshold_km:
            matches.append((bess, distance))

    # Sort by distance
    matches.sort(key=lambda x: x[1])

    return matches


def find_name_matches(coal_plant: dict, bess_assets: list) -> list:
    """
    Find BESS assets matching coal plant by name keywords.

    Returns list of matching BESS assets.
    """
    matches = []

    coal_name = coal_plant.get('name', '').lower()
    coal_operator = coal_plant.get('operator', '').lower()

    # Extract keywords from coal plant name
    keywords = []
    for word in coal_name.split():
        if len(word) > 3:  # Skip short words
            keywords.append(word.lower())

    for bess in bess_assets:
        bess_name = bess.get('name', '').lower()
        bess_notes = bess.get('notes', '').lower()
        bess_grid = bess.get('gridConnection', '').lower() if bess.get('gridConnection') else ''

        # Check for keyword matches
        search_text = f"{bess_name} {bess_notes} {bess_grid}"

        for kw in keywords:
            if kw in search_text:
                matches.append(bess)
                break

    return matches


def cross_reference(coal_plants: list, bess_assets: list, verbose: bool = False) -> dict:
    """
    Cross-reference coal plants with BESS assets.

    Returns dict with:
    - linked: coal plants with linked BESS
    - unlinked: coal plants without BESS (potential sites)
    - proximity_matches: BESS found by location
    - name_matches: BESS found by name
    """
    results = {
        'linked': [],
        'unlinked': [],
        'proximity_matches': [],
        'name_matches': [],
    }

    for plant in coal_plants:
        plant_name = plant.get('name', 'Unknown')

        if verbose:
            print(f"\nAnalyzing: {plant_name}")

        # Check if already linked
        if plant.get('linked_bess'):
            results['linked'].append({
                'plant': plant,
                'bess_name': plant['linked_bess'],
                'match_type': 'manual'
            })
            if verbose:
                print(f"  Already linked to: {plant['linked_bess']}")
            continue

        # Search by proximity
        nearby = find_nearby_bess(plant, bess_assets)
        if nearby:
            for bess, distance in nearby:
                results['proximity_matches'].append({
                    'plant': plant,
                    'bess': bess,
                    'distance_km': round(distance, 2),
                    'match_type': 'proximity'
                })
                if verbose:
                    print(f"  Proximity match: {bess['name']} ({distance:.2f} km)")

        # Search by name
        name_matches = find_name_matches(plant, bess_assets)
        for bess in name_matches:
            # Avoid duplicates from proximity search
            already_found = any(
                m['bess']['name'] == bess['name']
                for m in results['proximity_matches']
                if m['plant']['name'] == plant_name
            )
            if not already_found:
                results['name_matches'].append({
                    'plant': plant,
                    'bess': bess,
                    'match_type': 'name'
                })
                if verbose:
                    print(f"  Name match: {bess['name']}")

        # Check if unlinked
        has_matches = (
            any(m['plant']['name'] == plant_name for m in results['proximity_matches']) or
            any(m['plant']['name'] == plant_name for m in results['name_matches'])
        )

        if not has_matches:
            results['unlinked'].append(plant)
            if verbose:
                print(f"  No BESS found - potential brownfield site")

    return results


def auto_tag_bess(bess_assets: list, matches: list, verbose: bool = False) -> int:
    """
    Auto-tag BESS assets as brownfield based on matches.

    Returns count of newly tagged assets.
    """
    tagged_count = 0

    for match in matches:
        bess = match['bess']
        plant = match['plant']

        # Skip if already tagged
        if bess.get('isBrownfield'):
            if verbose:
                print(f"  {bess['name']}: Already tagged as brownfield")
            continue

        # Find the asset in the list and update it
        for i, asset in enumerate(bess_assets):
            if asset['name'] == bess['name']:
                bess_assets[i]['isBrownfield'] = True
                bess_assets[i]['brownfieldType'] = 'coal'
                bess_assets[i]['siteHistory'] = f"{plant['name']} coal plant ({plant.get('capacity_mw', '?')} MW, {plant.get('status', 'unknown')} {plant.get('closure_date', '')})"
                tagged_count += 1

                if verbose:
                    print(f"  Tagged: {bess['name']} as brownfield (coal)")
                break

    return tagged_count


def print_report(results: dict, coal_plants: list):
    """Print a detailed report of cross-reference results."""
    print("\n" + "=" * 60)
    print("COAL PLANT - BESS CROSS-REFERENCE REPORT")
    print("=" * 60)

    print(f"\nTotal coal plants analyzed: {len(coal_plants)}")
    print(f"Plants with linked BESS: {len(results['linked'])}")
    print(f"Proximity matches found: {len(results['proximity_matches'])}")
    print(f"Name matches found: {len(results['name_matches'])}")
    print(f"Unlinked plants: {len(results['unlinked'])}")

    # Show linked plants
    if results['linked']:
        print("\n--- LINKED COAL PLANTS ---")
        for item in results['linked']:
            plant = item['plant']
            print(f"\n  {plant['name']} ({plant.get('capacity_mw', '?')} MW)")
            print(f"    Operator: {plant.get('operator', 'Unknown')}")
            print(f"    Status: {plant.get('status', 'unknown')}")
            print(f"    Linked BESS: {item['bess_name']}")

    # Show unlinked plants (potential BESS sites)
    if results['unlinked']:
        print("\n--- UNLINKED COAL PLANTS (Potential BESS Sites) ---")
        for plant in results['unlinked']:
            print(f"\n  {plant['name']} ({plant.get('capacity_mw', '?')} MW)")
            print(f"    Operator: {plant.get('operator', 'Unknown')}")
            print(f"    Region: {plant.get('region', 'Unknown')} ({plant.get('ternaZone', '?')})")
            print(f"    Status: {plant.get('status', 'unknown')} (closure: {plant.get('closure_date', '?')})")
            print(f"    Grid: {plant.get('grid_connection', 'Unknown')}")
            print(f"    Coordinates: {plant.get('lat', '?')}, {plant.get('lng', '?')}")
            if plant.get('notes'):
                print(f"    Notes: {plant['notes']}")

    # Show proximity matches (potential links to verify)
    if results['proximity_matches']:
        print("\n--- PROXIMITY MATCHES (Verify These Links) ---")
        for match in results['proximity_matches']:
            plant = match['plant']
            bess = match['bess']
            print(f"\n  {plant['name']} <-> {bess['name']}")
            print(f"    Distance: {match['distance_km']} km")
            print(f"    BESS capacity: {bess.get('capacity', '?')} MW")
            print(f"    BESS status: {bess.get('status', 'unknown')}")

    # Summary
    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)

    total_unlinked_capacity = sum(p.get('capacity_mw', 0) for p in results['unlinked'])
    print(f"\nUnlinked coal plant capacity: {total_unlinked_capacity:,} MW")
    print("These sites have existing grid connections suitable for BESS development.")

    print("\nRecommended actions:")
    print("  1. Monitor news for BESS announcements at unlinked sites")
    print("  2. Verify proximity matches and update coal_plants.json")
    print("  3. Check CM/MACSE auctions for new brownfield projects")


def main():
    parser = argparse.ArgumentParser(description='Cross-reference coal plants with BESS assets')
    parser.add_argument('--report', action='store_true',
                        help='Show detailed report of unlinked plants')
    parser.add_argument('--auto-tag', action='store_true',
                        help='Auto-tag matched BESS assets as brownfield')
    parser.add_argument('--verbose', '-v', action='store_true',
                        help='Show detailed analysis output')
    args = parser.parse_args()

    print("=" * 60)
    print("Italian Coal Plant - BESS Cross-Reference")
    print("=" * 60)

    # Load data
    print("\nLoading data...")
    coal_plants = load_coal_plants()
    bess_assets = load_bess_assets()

    print(f"  Coal plants: {len(coal_plants)}")
    print(f"  BESS assets: {len(bess_assets)}")

    # Cross-reference
    print("\nCross-referencing...")
    results = cross_reference(coal_plants, bess_assets, verbose=args.verbose)

    # Print report if requested
    if args.report or args.verbose:
        print_report(results, coal_plants)

    # Auto-tag if requested
    if args.auto_tag:
        print("\n" + "=" * 60)
        print("AUTO-TAGGING BROWNFIELD BESS")
        print("=" * 60)

        all_matches = results['proximity_matches'] + results['name_matches']
        if all_matches:
            tagged = auto_tag_bess(bess_assets, all_matches, verbose=True)

            if tagged > 0:
                save_bess_assets(bess_assets)
                print(f"\nTagged {tagged} new BESS assets as brownfield")
            else:
                print("\nNo new BESS assets to tag")
        else:
            print("\nNo untagged matches found")

    # Quick summary
    print("\n" + "=" * 60)
    print("QUICK SUMMARY")
    print("=" * 60)
    print(f"Coal plants with BESS: {len(results['linked'])}/{len(coal_plants)}")
    print(f"Unlinked (potential sites): {len(results['unlinked'])}")

    unlinked_names = [p['name'] for p in results['unlinked']]
    if unlinked_names:
        print(f"\nUnlinked plants: {', '.join(unlinked_names)}")

    print("\nUse --report for detailed analysis")
    print("Use --auto-tag to tag matched BESS as brownfield")


if __name__ == '__main__':
    main()
