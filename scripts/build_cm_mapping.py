#!/usr/bin/env python3
"""
Build CM (Capacity Market) contract mappings for Italian BESS assets.

This script:
1. Loads CM contract data from raw_data/cm_contracts.json
2. Matches contracts to BESS projects in processed_data/bess.json
3. Uses multiple matching strategies (name, developer, location, capacity)
4. Updates hasCm flag and adds CM contract fields
5. Saves updated bess.json

Matching Strategies:
1. Exact project name match
2. Pattern match from matchPatterns array
3. Developer + capacity match (within 10% tolerance)
4. Location + capacity match (within 10% tolerance)

Usage:
    python scripts/build_cm_mapping.py
    python scripts/build_cm_mapping.py --verbose  # Show all matches
"""

import json
import re
import argparse
from pathlib import Path

# Capacity matching tolerance (10%)
CAPACITY_TOLERANCE = 0.10


def normalize_name(name):
    """Normalize project name for matching."""
    if not name:
        return ""
    # Lowercase, remove common suffixes, normalize whitespace
    name = name.lower()
    name = re.sub(r'\s+s\.?r\.?l\.?$', '', name)  # Remove S.r.l.
    name = re.sub(r'\s+s\.?p\.?a\.?$', '', name)  # Remove S.p.A.
    name = re.sub(r'\s+bess$', '', name)  # Remove trailing BESS
    name = re.sub(r'\s+storage$', '', name)  # Remove trailing storage
    name = re.sub(r'\s+', ' ', name)  # Normalize whitespace
    name = name.strip()
    return name


def extract_location_words(name):
    """Extract potential location words from a project name."""
    if not name:
        return set()
    # Common non-location words to filter out
    exclude = {'bess', 'storage', 'battery', 'energy', 'power', 'project',
               'accumulo', 'sistema', 'impianto', 'centrale', 'spv', 'srl', 'spa'}
    words = set(normalize_name(name).split())
    return words - exclude


def capacity_matches(cap1, cap2, tolerance=CAPACITY_TOLERANCE):
    """Check if two capacities match within tolerance."""
    if not cap1 or not cap2:
        return False
    try:
        c1, c2 = float(cap1), float(cap2)
        if c1 == 0 or c2 == 0:
            return False
        diff = abs(c1 - c2) / max(c1, c2)
        return diff <= tolerance
    except (ValueError, TypeError):
        return False


def score_match(match_type, pattern_length=0, capacity_aligned=False, zone_aligned=False):
    """
    Score a match candidate. Higher scores are better.

    Scoring:
    - Exact name match: 1000 (highest priority)
    - Pattern match with capacity + zone: 200 + pattern_length
    - Pattern match with capacity: 100 + pattern_length
    - Pattern match without capacity: pattern_length
    - Developer pattern match with zone: 100 + pattern_length (with capacity) or 50 + pattern_length
    - Developer pattern match: 80 + pattern_length (with capacity) or 40 + pattern_length
    - Developer + capacity + zone match: 70
    - Developer + capacity match: 50
    - Location + capacity + zone match: 50
    - Location + capacity match: 30

    Zone alignment provides significant bonus to prevent cross-zone mismatches
    (e.g., EP Ferrara in Nord vs EP Fiume Santo in Sardegna).
    """
    if match_type == 'exact_name':
        return 1000
    elif match_type == 'pattern':
        if capacity_aligned and zone_aligned:
            base = 200
        elif capacity_aligned:
            base = 100
        else:
            base = 0
        return base + pattern_length
    elif match_type == 'developer_pattern':
        if capacity_aligned and zone_aligned:
            base = 100
        elif capacity_aligned:
            base = 80
        elif zone_aligned:
            base = 50
        else:
            base = 40
        return base + pattern_length
    elif match_type == 'developer_capacity':
        return 70 if zone_aligned else 50
    elif match_type == 'location_capacity':
        return 50 if zone_aligned else 30
    return 0


def match_contract_to_asset(asset, contracts, verbose=False):
    """
    Try to match a BESS asset to a CM contract.

    Uses "best match wins" approach - collects all candidate matches,
    scores them, and returns the highest scoring match.

    Scoring priorities (zone alignment provides significant bonus):
    1. Exact project name match (score: 1000)
    2. Pattern match with capacity + zone alignment (score: 200 + pattern_length)
    3. Pattern match with capacity (score: 100 + pattern_length)
    4. Pattern match without capacity (score: pattern_length)
       - Longer/more specific patterns score higher
    5. Developer pattern match with zone (score: 50-100 + pattern_length)
    6. Developer + capacity + zone match (score: 70)
    7. Developer + capacity match (score: 50)
    8. Location + capacity + zone match (score: 50)
    9. Location + capacity match (score: 30)

    Returns tuple of (matched_contract, match_reason) or (None, None).
    """
    asset_name = normalize_name(asset.get('name', ''))
    asset_developer = normalize_name(asset.get('developer', ''))
    asset_capacity = asset.get('capacity', 0)
    asset_zone = asset.get('ternaZone', '')
    asset_location_words = extract_location_words(asset.get('name', ''))

    # Collect all candidate matches: (contract, score, reason)
    candidates = []

    for contract in contracts:
        patterns = contract.get('matchPatterns', [])
        contract_name = normalize_name(contract.get('projectName', ''))
        contract_capacity = contract.get('cmCapacityMW', 0)
        contract_zone = contract.get('zone', '')
        contract_location_words = extract_location_words(contract.get('projectName', ''))
        cap_aligned = capacity_matches(asset_capacity, contract_capacity)
        zone_aligned = asset_zone and contract_zone and asset_zone == contract_zone

        # Strategy 1: Exact project name match (highest priority)
        if contract_name and asset_name == contract_name:
            score = score_match('exact_name')
            candidates.append((contract, score, 'exact_name'))
            # Exact match is definitive, can return immediately
            continue

        # Strategy 2: Pattern match from matchPatterns (collect ALL matches)
        for pattern in patterns:
            pattern_norm = normalize_name(pattern)
            if not pattern_norm:
                continue

            # Skip generic patterns
            if pattern_norm in ['bess', 'storage', 'battery']:
                continue

            # Check if pattern matches asset name
            if pattern_norm in asset_name:
                score = score_match('pattern', len(pattern_norm), cap_aligned, zone_aligned)
                match_info = f'pattern:{pattern}'
                if zone_aligned:
                    match_info += f' (zone:{contract_zone})'
                candidates.append((contract, score, match_info))

            # Check if pattern matches developer
            elif asset_developer and pattern_norm in asset_developer:
                score = score_match('developer_pattern', len(pattern_norm), cap_aligned, zone_aligned)
                match_info = f'developer_pattern:{pattern}'
                if zone_aligned:
                    match_info += f' (zone:{contract_zone})'
                candidates.append((contract, score, match_info))

        # Strategy 3: Developer + capacity match (require zone alignment to reduce false matches)
        if asset_developer and contract.get('notes') and cap_aligned:
            contract_notes = normalize_name(contract.get('notes', ''))
            # Check if developer appears in contract notes
            if asset_developer.split()[0] in contract_notes:  # First word of developer
                score = score_match('developer_capacity', zone_aligned=zone_aligned)
                match_info = 'developer_capacity'
                if zone_aligned:
                    match_info += f' (zone:{contract_zone})'
                candidates.append((contract, score, match_info))

        # Strategy 4: Location + capacity match (with zone consideration)
        if asset_location_words and contract_location_words and cap_aligned:
            common_words = asset_location_words & contract_location_words
            if common_words:
                score = score_match('location_capacity', zone_aligned=zone_aligned)
                match_info = f'location_capacity:{",".join(common_words)}'
                if zone_aligned:
                    match_info += f' (zone:{contract_zone})'
                candidates.append((contract, score, match_info))

    # Return best match (highest score)
    if candidates:
        candidates.sort(key=lambda x: x[1], reverse=True)
        best = candidates[0]
        if verbose and len(candidates) > 1:
            # Log when multiple candidates were considered
            print(f"    [Debug] {len(candidates)} candidates for '{asset.get('name')}': " +
                  ", ".join(f"{c[0]['projectName']}({c[1]})" for c in candidates[:3]))
        return best[0], best[2]

    return None, None


def main():
    parser = argparse.ArgumentParser(description='Build CM contract mappings for BESS assets')
    parser.add_argument('--verbose', '-v', action='store_true',
                        help='Show detailed match reasons')
    parser.add_argument('--dry-run', action='store_true',
                        help='Print matches without saving')
    args = parser.parse_args()

    print("Building CM contract mappings for Italian BESS assets...")

    # Paths
    cm_contracts_path = Path('raw_data/cm_contracts.json')
    bess_path = Path('processed_data/bess.json')

    # Load CM contracts
    if not cm_contracts_path.exists():
        print(f"ERROR: CM contracts file not found: {cm_contracts_path}")
        return

    with open(cm_contracts_path, 'r', encoding='utf-8') as f:
        cm_data = json.load(f)

    contracts = cm_data.get('contracts', [])
    print(f"Loaded {len(contracts)} CM contracts")

    # Load BESS data
    if not bess_path.exists():
        print(f"ERROR: BESS data file not found: {bess_path}")
        return

    with open(bess_path, 'r', encoding='utf-8') as f:
        bess_assets = json.load(f)

    print(f"Loaded {len(bess_assets)} BESS assets")

    # Phase 1: Collect ALL potential matches for all assets
    # Each entry: (asset_index, contract, score, reason)
    all_candidates = []

    for idx, asset in enumerate(bess_assets):
        contract, match_reason = match_contract_to_asset(asset, contracts, args.verbose)
        if contract:
            # Get the actual score for this match
            asset_name = normalize_name(asset.get('name', ''))
            asset_capacity = asset.get('capacity', 0)
            asset_zone = asset.get('ternaZone', '')
            contract_capacity = contract.get('cmCapacityMW', 0)
            contract_zone = contract.get('zone', '')
            cap_aligned = capacity_matches(asset_capacity, contract_capacity)
            zone_aligned = asset_zone and contract_zone and asset_zone == contract_zone

            # Calculate score based on match reason
            if match_reason == 'exact_name':
                score = 1000
            elif match_reason.startswith('pattern:'):
                # Extract pattern, removing any zone annotation
                pattern_part = match_reason.split(':', 1)[1]
                if ' (zone:' in pattern_part:
                    pattern_part = pattern_part.split(' (zone:')[0]
                score = score_match('pattern', len(normalize_name(pattern_part)), cap_aligned, zone_aligned)
            elif match_reason.startswith('developer_pattern:'):
                pattern_part = match_reason.split(':', 1)[1]
                if ' (zone:' in pattern_part:
                    pattern_part = pattern_part.split(' (zone:')[0]
                score = score_match('developer_pattern', len(normalize_name(pattern_part)), cap_aligned, zone_aligned)
            elif match_reason.startswith('developer_capacity'):
                score = score_match('developer_capacity', zone_aligned=zone_aligned)
            elif match_reason.startswith('location_capacity'):
                score = score_match('location_capacity', zone_aligned=zone_aligned)
            else:
                score = 0

            all_candidates.append((idx, contract, score, match_reason))

    # Phase 2: Sort by score descending, then assign contracts greedily
    all_candidates.sort(key=lambda x: x[2], reverse=True)

    used_contracts = set()  # Track which contracts have been assigned
    assigned_assets = set()  # Track which assets have been assigned a contract

    matched_count = 0
    matched_capacity = 0
    match_details = []

    for idx, contract, score, match_reason in all_candidates:
        contract_name = contract['projectName']

        # Skip if contract already assigned or asset already has a contract
        if contract_name in used_contracts:
            if args.verbose:
                print(f"    [Skipped] {bess_assets[idx]['name']} -> {contract_name} (contract already assigned)")
            continue
        if idx in assigned_assets:
            continue

        asset = bess_assets[idx]

        # Mark contract and asset as used
        used_contracts.add(contract_name)
        assigned_assets.add(idx)

        # Update asset with CM data
        asset['hasCm'] = True
        asset['cmCapacityMW'] = contract.get('cmCapacityMW')
        asset['cmContractPrice'] = contract.get('cmContractPrice')
        asset['cmDeliveryYear'] = contract.get('cmDeliveryYear')
        asset['cmContractDuration'] = contract.get('cmContractDuration')
        asset['cmAuctionDate'] = contract.get('cmAuctionDate')

        matched_count += 1
        matched_capacity += contract.get('cmCapacityMW', 0)

        match_info = f"  Matched: {asset['name']} -> {contract['projectName']} ({contract.get('cmCapacityMW')} MW, delivery {contract.get('cmDeliveryYear')})"
        if args.verbose:
            match_info += f" [reason: {match_reason}, score: {score}]"
        print(match_info)
        match_details.append({
            'asset': asset['name'],
            'contract': contract['projectName'],
            'reason': match_reason
        })

    # Clear CM data from unassigned assets
    for idx, asset in enumerate(bess_assets):
        if idx not in assigned_assets:
            asset['hasCm'] = False
            # Remove any stale CM fields if present
            for field in ['cmCapacityMW', 'cmContractPrice', 'cmDeliveryYear', 'cmContractDuration', 'cmAuctionDate']:
                if field in asset:
                    del asset[field]

    # Save updated BESS data
    if not args.dry_run:
        with open(bess_path, 'w', encoding='utf-8') as f:
            json.dump(bess_assets, f, indent=2, ensure_ascii=False)

    print(f"\nResults:")
    print(f"  Total BESS assets: {len(bess_assets)}")
    print(f"  CM contracts matched: {matched_count}")
    print(f"  CM contracted capacity: {matched_capacity} MW")

    if not args.dry_run:
        print(f"\nUpdated: {bess_path}")
    else:
        print("\n[DRY RUN - No files modified]")

    # Show unmatched contracts
    unmatched_contracts = [c for c in contracts if c['projectName'] not in used_contracts]
    if unmatched_contracts:
        print(f"\nWarning: {len(unmatched_contracts)} CM contracts could not be matched to BESS assets:")
        for c in unmatched_contracts:
            print(f"  - {c['projectName']} ({c.get('cmCapacityMW')} MW)")
            if args.verbose:
                print(f"    Patterns: {c.get('matchPatterns', [])}")


if __name__ == '__main__':
    main()
