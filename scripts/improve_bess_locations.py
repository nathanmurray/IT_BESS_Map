#!/usr/bin/env python3
"""
Improve BESS asset location accuracy by cross-referencing with substations.

This script:
1. Matches BESS gridConnection field to OSM substations
2. Offsets BESS coordinates to be near matched substations (100-500m)
3. Applies cluster offset for BESS sharing same municipality coordinates
4. Adds locationAccuracy and locationSource fields

Usage:
    python3 scripts/improve_bess_locations.py              # Apply improvements
    python3 scripts/improve_bess_locations.py --dry-run    # Preview changes
    python3 scripts/improve_bess_locations.py --verbose    # Detailed output
"""

import json
import os
import sys
import argparse
import math
import re
from datetime import datetime
from pathlib import Path
from difflib import SequenceMatcher
from collections import defaultdict

# Path configuration
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.join(SCRIPT_DIR, '..')
PROCESSED_DATA_DIR = os.path.join(PROJECT_ROOT, 'processed_data')

# Constants
SUBSTATION_OFFSET_M = 1000      # Offset from substation (1km)
CLUSTER_OFFSET_M = 400          # Offset for duplicate coordinates
FUZZY_MATCH_THRESHOLD = 0.70    # Minimum similarity for fuzzy match
HIGH_CONFIDENCE_THRESHOLD = 0.85 # High confidence match threshold
MAX_MATCH_DISTANCE_KM = 20      # Reject matches if substation > 20km from BESS

# Voltage priority for matching (prefer HV substations)
VOLTAGE_PRIORITY = {
    '380kV': 100,
    '400kV': 100,
    '220kV': 80,
    '150kV': 60,
    '132kV': 50,
}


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


def offset_coordinates(lat: float, lng: float, distance_m: float, bearing_deg: float) -> tuple:
    """
    Offset coordinates by distance (meters) and bearing (degrees).

    Args:
        lat, lng: Original coordinates
        distance_m: Distance to offset in meters
        bearing_deg: Bearing in degrees (0=North, 90=East, etc.)

    Returns:
        Tuple of (new_lat, new_lng)
    """
    R = 6371000  # Earth's radius in meters

    lat_rad = math.radians(lat)
    lng_rad = math.radians(lng)
    bearing_rad = math.radians(bearing_deg)

    # Calculate new latitude
    new_lat_rad = math.asin(
        math.sin(lat_rad) * math.cos(distance_m / R) +
        math.cos(lat_rad) * math.sin(distance_m / R) * math.cos(bearing_rad)
    )

    # Calculate new longitude
    new_lng_rad = lng_rad + math.atan2(
        math.sin(bearing_rad) * math.sin(distance_m / R) * math.cos(lat_rad),
        math.cos(distance_m / R) - math.sin(lat_rad) * math.sin(new_lat_rad)
    )

    return (math.degrees(new_lat_rad), math.degrees(new_lng_rad))


def calculate_bearing(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """
    Calculate the initial bearing from point 1 to point 2.

    Returns bearing in degrees (0-360, where 0=North, 90=East, etc.)
    """
    lat1_rad = math.radians(lat1)
    lat2_rad = math.radians(lat2)
    delta_lng = math.radians(lng2 - lng1)

    x = math.sin(delta_lng) * math.cos(lat2_rad)
    y = math.cos(lat1_rad) * math.sin(lat2_rad) - \
        math.sin(lat1_rad) * math.cos(lat2_rad) * math.cos(delta_lng)

    bearing_rad = math.atan2(x, y)
    bearing_deg = math.degrees(bearing_rad)

    # Normalize to 0-360
    return (bearing_deg + 360) % 360


def normalize_name(name: str) -> str:
    """Normalize a name for matching (lowercase, remove common suffixes)."""
    if not name:
        return ""

    name = name.lower().strip()

    # Remove common suffixes and prefixes
    patterns_to_remove = [
        r'\s*\d+kv\s*', r'\s*kv\s*', r'\s*\(.*\)\s*',
        r'\bsubstation\b', r'\bstazione\b', r'\btrasformazione\b',
        r'\bse\b', r'\bs\.e\.\b', r'\bcp\b', r'\bc\.p\.\b',
        r'\bsud\b', r'\bnord\b', r'\best\b', r'\bovest\b',
        r'\bcentrale\b', r'\bimpianto\b',
    ]

    for pattern in patterns_to_remove:
        name = re.sub(pattern, ' ', name)

    # Clean up whitespace
    name = ' '.join(name.split())

    return name


def extract_substation_name(grid_connection: str) -> list:
    """
    Extract potential substation names from gridConnection field.

    Returns list of candidate names to match against.
    """
    if not grid_connection:
        return []

    candidates = []

    # Original text as a candidate
    candidates.append(grid_connection)

    # Extract text before parentheses
    match = re.match(r'^([^(]+)', grid_connection)
    if match:
        candidates.append(match.group(1).strip())

    # Extract text after "Near" or "near"
    match = re.search(r'[Nn]ear\s+(.+?)(?:\s+(?:electrical|substation|station)|\s*$)', grid_connection)
    if match:
        candidates.append(match.group(1).strip())

    # Extract text after "connection to"
    match = re.search(r'connection\s+to\s+(.+?)(?:\s*$|\s+(?:substation|station))', grid_connection, re.I)
    if match:
        candidates.append(match.group(1).strip())

    # Extract city/location name (often first word before "substation" or similar)
    match = re.match(r'^(\w+(?:\s+\w+)?)\s+(?:substation|station|SE|S\.E\.|transformation)', grid_connection, re.I)
    if match:
        candidates.append(match.group(1).strip())

    # Remove voltage patterns from all candidates
    cleaned = []
    for c in candidates:
        c = re.sub(r'\d+\s*kV', '', c, flags=re.I).strip()
        c = re.sub(r'\s+', ' ', c)
        if c and len(c) > 2:
            cleaned.append(c)

    return list(set(cleaned))


def fuzzy_match_score(str1: str, str2: str) -> float:
    """Calculate fuzzy match score between two strings."""
    str1_norm = normalize_name(str1)
    str2_norm = normalize_name(str2)

    if not str1_norm or not str2_norm:
        return 0.0

    # Direct match
    if str1_norm == str2_norm:
        return 1.0

    # One contains the other
    if str1_norm in str2_norm or str2_norm in str1_norm:
        min_len = min(len(str1_norm), len(str2_norm))
        max_len = max(len(str1_norm), len(str2_norm))
        return 0.7 + 0.3 * (min_len / max_len)

    # Sequence matcher
    return SequenceMatcher(None, str1_norm, str2_norm).ratio()


def get_voltage_priority(voltage: str) -> int:
    """Get priority score for a voltage level."""
    if not voltage:
        return 0

    for v, priority in VOLTAGE_PRIORITY.items():
        if v in voltage:
            return priority

    return 0


def find_best_substation_match(bess: dict, substations: list, verbose: bool = False) -> tuple:
    """
    Find the best matching substation for a BESS asset.

    Returns: (substation, match_score, match_source) or (None, 0, None)
    """
    bess_name = bess.get('name', '')
    grid_connection = bess.get('gridConnection', '')
    nearest_substation = bess.get('nearestSubstation', '')
    connection_voltage = bess.get('connectionVoltage')
    bess_lat = bess.get('lat')
    bess_lng = bess.get('lng')

    best_match = None
    best_score = 0
    match_source = None

    # Build list of candidate names to match
    candidates = []

    if grid_connection:
        candidates.extend([(c, 'gridConnection') for c in extract_substation_name(grid_connection)])

    if nearest_substation:
        candidates.append((nearest_substation, 'nearestSubstation'))

    # Extract location names from BESS name as fallback
    # e.g., "Avetrana-Erchie BESS" -> ["Avetrana", "Erchie"]
    if bess_name:
        # Remove common suffixes
        name_clean = re.sub(r'\s*(BESS|Storage|Battery|SPV|S\.r\.l\.?)\s*$', '', bess_name, flags=re.I)
        # Split on common delimiters
        name_parts = re.split(r'[-/,\s]+', name_clean)
        for part in name_parts:
            # Only consider parts that look like location names (capitalized, 3+ chars)
            if len(part) >= 3 and part[0].isupper() and part.lower() not in ['the', 'and', 'for', 'bess', 'spv', 'energy']:
                candidates.append((part, 'bessName'))

    if not candidates:
        return (None, 0, None)

    if verbose:
        print(f"  Candidates for {bess_name}: {[c[0] for c in candidates]}")

    for candidate, source in candidates:
        for sub in substations:
            sub_name = sub.get('name', '')
            sub_voltage = sub.get('voltage', '')
            sub_lat = sub.get('lat')
            sub_lng = sub.get('lng')

            # Calculate name match score
            score = fuzzy_match_score(candidate, sub_name)

            if score < FUZZY_MATCH_THRESHOLD:
                continue

            # Bonus for voltage match
            if connection_voltage:
                if str(connection_voltage) in sub_voltage:
                    score += 0.05

            # Bonus for high voltage substations
            voltage_priority = get_voltage_priority(sub_voltage)
            score += voltage_priority * 0.001

            # Bonus for proximity (if within 50km)
            if bess_lat and bess_lng and sub_lat and sub_lng:
                distance = haversine_distance(bess_lat, bess_lng, sub_lat, sub_lng)
                if distance < 50:
                    # Proximity bonus scales from 0.1 (50km) to 0.15 (0km)
                    score += 0.1 + (0.05 * (1 - distance / 50))

            if score > best_score:
                best_score = score
                best_match = sub
                match_source = source

                if verbose:
                    print(f"    Match: '{candidate}' -> '{sub_name}' (score: {score:.3f})")

    # Reject match if substation is too far from BESS original coordinates
    if best_match and bess_lat and bess_lng:
        sub_lat = best_match.get('lat')
        sub_lng = best_match.get('lng')
        if sub_lat and sub_lng:
            distance = haversine_distance(bess_lat, bess_lng, sub_lat, sub_lng)
            if distance > MAX_MATCH_DISTANCE_KM:
                if verbose:
                    print(f"    REJECTED: {best_match.get('name')} is {distance:.1f}km away (max: {MAX_MATCH_DISTANCE_KM}km)")
                return (None, 0, None)

    return (best_match, best_score, match_source)


def apply_cluster_offset(bess_assets: list, verbose: bool = False) -> int:
    """
    Apply offset to BESS assets sharing identical coordinates.

    Returns count of assets offset.
    """
    # Group by coordinates
    coord_groups = defaultdict(list)

    for bess in bess_assets:
        # Use display coordinates if available, otherwise original
        lat = bess.get('displayLat', bess.get('lat'))
        lng = bess.get('displayLng', bess.get('lng'))

        if lat and lng:
            # Round to 4 decimal places for grouping (~11m precision)
            key = (round(lat, 4), round(lng, 4))
            coord_groups[key].append(bess)

    offset_count = 0

    for coord, group in coord_groups.items():
        if len(group) <= 1:
            continue

        if verbose:
            print(f"\nCluster at ({coord[0]}, {coord[1]}): {len(group)} assets")

        # Apply spiral offset pattern
        for i, bess in enumerate(group):
            if i == 0:
                continue  # Keep first asset at original position

            # Calculate spiral offset
            # Each ring has more positions, offset increases with ring
            ring = int(math.sqrt(i))
            position_in_ring = i - ring * ring
            angle = (position_in_ring / ((ring + 1) * 4)) * 360
            distance = CLUSTER_OFFSET_M * (ring + 1)

            base_lat = bess.get('displayLat', bess.get('lat'))
            base_lng = bess.get('displayLng', bess.get('lng'))

            new_lat, new_lng = offset_coordinates(base_lat, base_lng, distance, angle)

            bess['displayLat'] = round(new_lat, 6)
            bess['displayLng'] = round(new_lng, 6)

            if verbose:
                print(f"  Offset '{bess['name']}' by {distance}m @ {angle:.0f}°")

            offset_count += 1

    return offset_count


def load_substations() -> list:
    """Load substations from processed_data."""
    sub_path = Path(PROCESSED_DATA_DIR) / 'substations.json'

    if not sub_path.exists():
        print(f"ERROR: Substations data not found at {sub_path}")
        sys.exit(1)

    with open(sub_path, 'r', encoding='utf-8') as f:
        return json.load(f)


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


def improve_locations(bess_assets: list, substations: list, verbose: bool = False) -> dict:
    """
    Improve BESS location accuracy.

    Returns statistics dict.
    """
    stats = {
        'total': len(bess_assets),
        'precise_brownfield': 0,
        'substation_matched': 0,
        'municipality': 0,
        'cluster_offset': 0,
    }

    print(f"\nProcessing {len(bess_assets)} BESS assets...")

    for bess in bess_assets:
        bess_name = bess.get('name', 'Unknown')

        # Check if already precise (brownfield)
        if bess.get('isBrownfield'):
            bess['locationAccuracy'] = 'precise'
            bess['locationSource'] = 'brownfield'
            stats['precise_brownfield'] += 1

            if verbose:
                print(f"\n{bess_name}: Brownfield site (precise)")
            continue

        # Try to match to substation
        match, score, source = find_best_substation_match(bess, substations, verbose=verbose)

        if match and score >= FUZZY_MATCH_THRESHOLD:
            sub_lat = match.get('lat')
            sub_lng = match.get('lng')
            sub_name = match.get('name')

            # Calculate bearing from substation toward original BESS location (municipality)
            # This places the BESS in the most likely direction (toward the municipality)
            bess_lat = bess.get('lat')
            bess_lng = bess.get('lng')
            bearing = calculate_bearing(sub_lat, sub_lng, bess_lat, bess_lng)

            # Place BESS 1km from substation in that direction
            new_lat, new_lng = offset_coordinates(sub_lat, sub_lng, SUBSTATION_OFFSET_M, bearing)

            # Store both original and display coordinates
            bess['displayLat'] = round(new_lat, 6)
            bess['displayLng'] = round(new_lng, 6)
            bess['locationAccuracy'] = 'substation'
            bess['locationSource'] = source
            bess['matchedSubstation'] = sub_name
            bess['matchScore'] = round(score, 3)

            stats['substation_matched'] += 1

            if verbose:
                confidence = "HIGH" if score >= HIGH_CONFIDENCE_THRESHOLD else "MEDIUM"
                print(f"\n{bess_name}: Matched to '{sub_name}' ({confidence}, score={score:.2f})")
                print(f"  Offset {SUBSTATION_OFFSET_M}m @ {bearing:.0f}° (toward municipality)")
        else:
            # Keep original coordinates (municipality centroid)
            bess['locationAccuracy'] = 'municipality'
            bess['locationSource'] = 'geocoded'
            # Clear any stale display coordinates from previous runs
            bess.pop('displayLat', None)
            bess.pop('displayLng', None)
            bess.pop('matchedSubstation', None)
            bess.pop('matchScore', None)
            stats['municipality'] += 1

            if verbose:
                print(f"\n{bess_name}: No substation match (municipality centroid)")

    # Apply cluster offset for duplicate coordinates
    print("\nApplying cluster offset...")
    stats['cluster_offset'] = apply_cluster_offset(bess_assets, verbose=verbose)

    return stats


def print_summary(stats: dict):
    """Print summary of location improvements."""
    print("\n" + "=" * 60)
    print("LOCATION IMPROVEMENT SUMMARY")
    print("=" * 60)

    total = stats['total']

    print(f"\nTotal BESS assets: {total}")
    print(f"\nAccuracy breakdown:")
    print(f"  Precise (brownfield):     {stats['precise_brownfield']:3d} ({100*stats['precise_brownfield']/total:.1f}%)")
    print(f"  Substation-matched:       {stats['substation_matched']:3d} ({100*stats['substation_matched']/total:.1f}%)")
    print(f"  Municipality centroid:    {stats['municipality']:3d} ({100*stats['municipality']/total:.1f}%)")

    improved = stats['precise_brownfield'] + stats['substation_matched']
    print(f"\nTotal with improved accuracy: {improved}/{total} ({100*improved/total:.1f}%)")

    if stats['cluster_offset'] > 0:
        print(f"\nCluster offsets applied: {stats['cluster_offset']} (visual separation)")

    print("\n" + "=" * 60)


def main():
    parser = argparse.ArgumentParser(description='Improve BESS location accuracy')
    parser.add_argument('--dry-run', action='store_true',
                        help='Preview changes without saving')
    parser.add_argument('--verbose', '-v', action='store_true',
                        help='Show detailed matching output')
    args = parser.parse_args()

    print("=" * 60)
    print("BESS Location Accuracy Improvement")
    print("=" * 60)

    # Load data
    print("\nLoading data...")
    substations = load_substations()
    bess_assets = load_bess_assets()

    print(f"  Substations: {len(substations)}")
    print(f"  BESS assets: {len(bess_assets)}")

    # Improve locations
    stats = improve_locations(bess_assets, substations, verbose=args.verbose)

    # Print summary
    print_summary(stats)

    # Save results
    if args.dry_run:
        print("\n[DRY RUN] No changes saved.")
        print("Run without --dry-run to apply changes.")
    else:
        save_bess_assets(bess_assets)
        print("\nLocation improvements saved to bess.json")
        print("  - locationAccuracy field added (precise/substation/municipality)")
        print("  - locationSource field added (brownfield/gridConnection/nearestSubstation/geocoded)")
        print("  - displayLat/displayLng for improved visualization")


if __name__ == '__main__':
    main()
