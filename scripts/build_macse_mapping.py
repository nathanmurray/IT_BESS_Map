#!/usr/bin/env python3
"""
Build MACSE (storage capacity mechanism) contract mappings for Italian BESS assets.

This script:
1. Loads MACSE contract data from raw_data/macse_contracts.json
2. Matches contracts to BESS projects in processed_data/bess.json
3. Uses multiple matching strategies (name, developer, brownfield site, capacity)
4. Updates hasMacse flag and adds MACSE contract fields
5. Optionally adds missing BESS assets from MACSE contracts (brownfield sites)
6. Saves updated bess.json

Matching Strategies:
1. Exact project name match
2. Pattern match from matchPatterns array
3. Brownfield site name match
4. Developer + zone + capacity match (within 15% tolerance)

Usage:
    python3 scripts/build_macse_mapping.py
    python3 scripts/build_macse_mapping.py --verbose  # Show all matches
    python3 scripts/build_macse_mapping.py --add-missing  # Add missing BESS from contracts (includes inferred)
    python3 scripts/build_macse_mapping.py --add-missing --exclude-inferred  # Exclude inferred contracts
    python3 scripts/build_macse_mapping.py --dry-run  # Preview without saving
"""

import json
import re
import argparse
from pathlib import Path
from datetime import datetime

# Capacity matching tolerance (15% for MACSE due to auction capacity variations)
CAPACITY_TOLERANCE = 0.15

# TERNA market zone mapping by region
REGION_TO_TERNA_ZONE = {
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

# Brownfield site coordinates (from italy_coal_plants.json)
BROWNFIELD_COORDINATES = {
    'civitavecchia': {'lat': 42.0833, 'lng': 11.7833, 'region': 'Lazio'},
    'torrevaldaliga': {'lat': 42.0833, 'lng': 11.7833, 'region': 'Lazio'},
    'la spezia': {'lat': 44.1, 'lng': 9.8167, 'region': 'Liguria'},
    'spezia': {'lat': 44.1, 'lng': 9.8167, 'region': 'Liguria'},
    'fusina': {'lat': 45.4167, 'lng': 12.25, 'region': 'Veneto'},
    'monfalcone': {'lat': 45.8, 'lng': 13.5333, 'region': 'Friuli Venezia Giulia'},
    'brindisi': {'lat': 40.5606, 'lng': 18.0340, 'region': 'Puglia'},
    'sulcis': {'lat': 39.2086, 'lng': 8.3819, 'region': 'Sardegna'},
    'portovesme': {'lat': 39.2086, 'lng': 8.3819, 'region': 'Sardegna'},
    'fiume santo': {'lat': 40.8461, 'lng': 8.3068, 'region': 'Sardegna'},
    'vado ligure': {'lat': 44.2667, 'lng': 8.4333, 'region': 'Liguria'},
}


def normalize_name(name):
    """Normalize project name for matching."""
    if not name:
        return ""
    name = name.lower()
    name = re.sub(r'\s+s\.?r\.?l\.?$', '', name)
    name = re.sub(r'\s+s\.?p\.?a\.?$', '', name)
    name = re.sub(r'\s+bess$', '', name)
    name = re.sub(r'\s+storage$', '', name)
    name = re.sub(r'\s+', ' ', name)
    name = name.strip()
    return name


def extract_location_words(name):
    """Extract potential location words from a project name."""
    if not name:
        return set()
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


def energy_matches(e1, e2, tolerance=CAPACITY_TOLERANCE):
    """Check if two energy values match within tolerance."""
    if not e1 or not e2:
        return False
    try:
        en1, en2 = float(e1), float(e2)
        if en1 == 0 or en2 == 0:
            return False
        diff = abs(en1 - en2) / max(en1, en2)
        return diff <= tolerance
    except (ValueError, TypeError):
        return False


def score_match(match_type, pattern_length=0, capacity_aligned=False, energy_aligned=False):
    """
    Score a match candidate. Higher scores are better.

    Scoring:
    - Exact name match: 1000
    - Brownfield site match with capacity: 500
    - Pattern match with capacity + energy: 200 + pattern_length
    - Pattern match with capacity: 100 + pattern_length
    - Pattern match without capacity: pattern_length
    - Developer + zone match: 60
    - Location match: 30
    """
    if match_type == 'exact_name':
        return 1000
    elif match_type == 'brownfield_site':
        base = 500 if capacity_aligned else 200
        return base + (50 if energy_aligned else 0)
    elif match_type == 'pattern':
        if capacity_aligned and energy_aligned:
            base = 200
        elif capacity_aligned:
            base = 100
        else:
            base = 0
        return base + pattern_length
    elif match_type == 'developer_zone':
        return 60 + (30 if capacity_aligned else 0)
    elif match_type == 'location':
        return 30 + (20 if capacity_aligned else 0)
    return 0


def match_contract_to_asset(asset, contracts, verbose=False):
    """
    Try to match a BESS asset to a MACSE contract.

    Returns tuple of (matched_contract, match_reason) or (None, None).

    IMPORTANT: Zone matching is REQUIRED for all strategies. MACSE contracts are
    zone-specific (Sud, Centro-Sud, Sicilia, Sardegna only for 2028 delivery).
    Assets must be in the same TERNA zone as the contract to match.
    """
    asset_name = normalize_name(asset.get('name', ''))
    asset_developer = normalize_name(asset.get('developer', ''))
    asset_capacity = asset.get('capacity', 0)
    asset_energy = asset.get('energyMWh', 0)
    asset_zone = asset.get('ternaZone', '')
    asset_location_words = extract_location_words(asset.get('name', ''))
    asset_grid = normalize_name(asset.get('gridConnection', ''))
    asset_notes = normalize_name(asset.get('notes', ''))

    candidates = []

    for contract in contracts:
        patterns = contract.get('matchPatterns', [])
        contract_name = normalize_name(contract.get('projectName', ''))
        contract_capacity = contract.get('macseCapacityMW', 0)
        contract_energy = contract.get('macseEnergyMWh', 0)
        contract_zone = contract.get('zone', '')
        contract_brownfield_site = normalize_name(contract.get('brownfieldSite', ''))
        contract_location_words = extract_location_words(contract.get('projectName', ''))

        cap_aligned = capacity_matches(asset_capacity, contract_capacity)
        energy_aligned = energy_matches(asset_energy, contract_energy)

        # ZONE VALIDATION: Asset must be in the same zone as the contract
        # MACSE 2028 contracts are only in Sud, Centro-Sud, Sicilia, Sardegna
        # Skip contract if zones don't match (prevents false positives like Nord assets matching Sud contracts)
        if contract_zone and asset_zone and asset_zone != contract_zone:
            if verbose:
                # Only log if there would have been a potential match
                if contract_name and asset_name == contract_name:
                    print(f"    [Zone mismatch] {asset.get('name')} ({asset_zone}) != {contract['projectName']} ({contract_zone})")
            continue

        # Strategy 1: Exact project name match
        if contract_name and asset_name == contract_name:
            score = score_match('exact_name')
            candidates.append((contract, score, 'exact_name'))
            continue

        # Strategy 2: Pattern match from matchPatterns
        for pattern in patterns:
            pattern_norm = normalize_name(pattern)
            if not pattern_norm or pattern_norm in ['bess', 'storage', 'battery']:
                continue

            # Check if pattern matches asset name
            if pattern_norm in asset_name:
                score = score_match('pattern', len(pattern_norm), cap_aligned, energy_aligned)
                candidates.append((contract, score, f'pattern:{pattern}'))

            # Check if pattern matches developer name
            elif pattern_norm in asset_developer:
                score = score_match('pattern', len(pattern_norm), cap_aligned, energy_aligned)
                candidates.append((contract, score, f'pattern_dev:{pattern}'))

            # Check if pattern matches grid connection or notes
            elif pattern_norm in asset_grid or pattern_norm in asset_notes:
                score = score_match('pattern', len(pattern_norm) - 2, cap_aligned, energy_aligned)
                candidates.append((contract, score, f'pattern_notes:{pattern}'))

        # Strategy 3: Brownfield site match
        if contract_brownfield_site:
            brownfield_words = set(contract_brownfield_site.split())
            # Check if brownfield site name appears in asset name, grid, or notes
            search_text = f"{asset_name} {asset_grid} {asset_notes}"
            for word in brownfield_words:
                if len(word) > 4 and word in search_text:
                    score = score_match('brownfield_site', capacity_aligned=cap_aligned, energy_aligned=energy_aligned)
                    candidates.append((contract, score, f'brownfield:{word}'))
                    break

        # Strategy 4: Developer + zone match (zone already validated above)
        # Both asset developer AND contract developer must contain the same keyword
        # Requires BOTH capacity AND energy alignment to avoid false positives
        contract_developer = normalize_name(contract.get('developer', ''))
        if asset_developer and asset_zone and contract_zone and contract_developer:
            # Check for developer keywords - must match in BOTH asset and contract
            developer_keywords = ['enel', 'edison', 'a2a', 'ep produzione', 'terna', 'eni', 'plenitude']
            for kw in developer_keywords:
                if kw in asset_developer and kw in contract_developer:
                    # Require BOTH capacity AND energy alignment for developer-only matches
                    # This prevents false positives from generic developer matches
                    if cap_aligned and energy_aligned:
                        score = score_match('developer_zone', capacity_aligned=True)
                        candidates.append((contract, score, f'developer_zone:{kw}'))
                        break

        # Strategy 5: Location word match
        if asset_location_words and contract_location_words:
            common_words = asset_location_words & contract_location_words
            if common_words:
                score = score_match('location', capacity_aligned=cap_aligned)
                candidates.append((contract, score, f'location:{",".join(common_words)}'))

    # Return best match
    if candidates:
        candidates.sort(key=lambda x: x[1], reverse=True)
        best = candidates[0]
        if verbose and len(candidates) > 1:
            print(f"    [Debug] {len(candidates)} candidates for '{asset.get('name')}': " +
                  ", ".join(f"{c[0]['projectName']}({c[1]})" for c in candidates[:3]))
        return best[0], best[2]

    return None, None


def create_bess_entry_from_contract(contract):
    """
    Create a new BESS entry from a MACSE contract.

    Used for adding missing brownfield sites.
    """
    project_name = contract.get('projectName', 'Unknown MACSE Project')

    # Try to find coordinates from brownfield database
    lat, lng, region = None, None, None
    for patterns in contract.get('matchPatterns', []):
        pattern_lower = patterns.lower()
        for site_name, coords in BROWNFIELD_COORDINATES.items():
            if site_name in pattern_lower:
                lat = coords['lat']
                lng = coords['lng']
                region = coords['region']
                break
        if lat:
            break

    zone = contract.get('zone') or (REGION_TO_TERNA_ZONE.get(region) if region else None)

    return {
        'name': project_name,
        'lat': lat,
        'lng': lng,
        'capacity': contract.get('macseCapacityMW'),
        'duration': contract.get('macseDuration', 4),
        'energyMWh': contract.get('macseEnergyMWh'),
        'status': 'approved',
        'statusFull': 'MACSE Awarded',
        'developer': 'Enel',  # Most brownfield MACSE winners are Enel
        'region': region,
        'ternaZone': zone,
        'hasMacse': True,
        'macseCapacityMW': contract.get('macseCapacityMW'),
        'macseEnergyMWh': contract.get('macseEnergyMWh'),
        'macseContractPrice': contract.get('macseContractPrice'),
        'macseDeliveryYear': contract.get('macseDeliveryYear'),
        'macseContractDuration': contract.get('macseContractDuration'),
        'macseAuctionDate': contract.get('macseAuctionDate'),
        'hasCm': False,
        'commissioningDate': str(contract.get('macseDeliveryYear')) if contract.get('macseDeliveryYear') else None,
        'maseApproval': None,
        'regionApproval': None,
        'approvalDate': contract.get('macseAuctionDate'),
        'gridConnection': f"{contract.get('brownfieldSite', 'Brownfield site')} (380kV)",
        'nearestSubstation': None,
        'connectionVoltage': 380,
        'source': contract.get('source'),
        'sourceDate': datetime.now().strftime('%Y-%m'),
        'notes': contract.get('notes', 'MACSE auction winner - brownfield site'),
        'isBrownfield': contract.get('isBrownfield', True),
        'brownfieldType': contract.get('brownfieldType', 'coal'),
        'siteHistory': contract.get('brownfieldSite'),
        'locationAccuracy': 'brownfield' if lat else 'unknown',
        'locationSource': 'macse_contract',
        'sourceConfidence': contract.get('sourceConfidence', 'confirmed'),
    }


def main():
    parser = argparse.ArgumentParser(description='Build MACSE contract mappings for BESS assets')
    parser.add_argument('--verbose', '-v', action='store_true',
                        help='Show detailed match reasons')
    parser.add_argument('--dry-run', action='store_true',
                        help='Print matches without saving')
    parser.add_argument('--add-missing', action='store_true',
                        help='Add missing BESS assets from unmatched contracts')
    parser.add_argument('--include-inferred', action='store_true', default=True,
                        help='Include inferred/unconfirmed contracts when adding missing (default: True)')
    parser.add_argument('--exclude-inferred', action='store_true',
                        help='Exclude inferred/unconfirmed contracts when adding missing')
    args = parser.parse_args()

    print("Building MACSE contract mappings for Italian BESS assets...")

    # Paths
    macse_contracts_path = Path('raw_data/macse_contracts.json')
    bess_path = Path('processed_data/bess.json')

    # Load MACSE contracts
    if not macse_contracts_path.exists():
        print(f"ERROR: MACSE contracts file not found: {macse_contracts_path}")
        return

    with open(macse_contracts_path, 'r', encoding='utf-8') as f:
        macse_data = json.load(f)

    contracts = macse_data.get('contracts', [])
    print(f"Loaded {len(contracts)} MACSE contracts")

    # Load BESS data
    if not bess_path.exists():
        print(f"ERROR: BESS data file not found: {bess_path}")
        return

    with open(bess_path, 'r', encoding='utf-8') as f:
        bess_assets = json.load(f)

    print(f"Loaded {len(bess_assets)} BESS assets")

    # Phase 1: Match existing assets to contracts
    all_candidates = []

    for idx, asset in enumerate(bess_assets):
        contract, match_reason = match_contract_to_asset(asset, contracts, args.verbose)
        if contract:
            asset_capacity = asset.get('capacity', 0)
            contract_capacity = contract.get('macseCapacityMW', 0)
            asset_energy = asset.get('energyMWh', 0)
            contract_energy = contract.get('macseEnergyMWh', 0)
            cap_aligned = capacity_matches(asset_capacity, contract_capacity)
            energy_aligned = energy_matches(asset_energy, contract_energy)

            # Calculate score
            if match_reason == 'exact_name':
                score = 1000
            elif match_reason.startswith('brownfield:'):
                score = score_match('brownfield_site', capacity_aligned=cap_aligned, energy_aligned=energy_aligned)
            elif match_reason.startswith('pattern'):
                pattern = match_reason.split(':', 1)[1] if ':' in match_reason else ''
                score = score_match('pattern', len(pattern), cap_aligned, energy_aligned)
            elif match_reason.startswith('developer_zone'):
                score = score_match('developer_zone', capacity_aligned=cap_aligned)
            elif match_reason.startswith('location'):
                score = score_match('location', capacity_aligned=cap_aligned)
            else:
                score = 0

            all_candidates.append((idx, contract, score, match_reason))

    # Phase 2: Assign contracts greedily by score
    all_candidates.sort(key=lambda x: x[2], reverse=True)

    used_contracts = set()
    assigned_assets = set()

    matched_count = 0
    matched_capacity = 0
    matched_energy = 0

    for idx, contract, score, match_reason in all_candidates:
        contract_name = contract['projectName']

        if contract_name in used_contracts or idx in assigned_assets:
            if args.verbose:
                print(f"    [Skipped] {bess_assets[idx]['name']} -> {contract_name} (already assigned)")
            continue

        asset = bess_assets[idx]

        used_contracts.add(contract_name)
        assigned_assets.add(idx)

        # Update asset with MACSE data
        asset['hasMacse'] = True
        asset['macseCapacityMW'] = contract.get('macseCapacityMW')
        asset['macseEnergyMWh'] = contract.get('macseEnergyMWh')
        asset['macseContractPrice'] = contract.get('macseContractPrice')
        asset['macseDeliveryYear'] = contract.get('macseDeliveryYear')
        asset['macseContractDuration'] = contract.get('macseContractDuration')
        asset['macseAuctionDate'] = contract.get('macseAuctionDate')

        # Update brownfield status if from MACSE contract
        if contract.get('isBrownfield') and not asset.get('isBrownfield'):
            asset['isBrownfield'] = True
            asset['brownfieldType'] = contract.get('brownfieldType', 'unknown')
            asset['siteHistory'] = contract.get('brownfieldSite')

        matched_count += 1
        matched_capacity += contract.get('macseCapacityMW', 0)
        matched_energy += contract.get('macseEnergyMWh', 0)

        match_info = f"  Matched: {asset['name']} -> {contract['projectName']} ({contract.get('macseCapacityMW')} MW / {contract.get('macseEnergyMWh')} MWh)"
        if args.verbose:
            match_info += f" [reason: {match_reason}, score: {score}]"
        print(match_info)

    # Clear MACSE data from unassigned assets
    for idx, asset in enumerate(bess_assets):
        if idx not in assigned_assets:
            asset['hasMacse'] = False
            for field in ['macseCapacityMW', 'macseEnergyMWh', 'macseContractPrice',
                          'macseDeliveryYear', 'macseContractDuration', 'macseAuctionDate']:
                if field in asset:
                    del asset[field]

    # Phase 3: Add missing BESS from unmatched contracts
    added_assets = []
    if args.add_missing:
        print(f"\n--- Adding missing BESS from unmatched contracts ---")

        unmatched_contracts = [c for c in contracts if c['projectName'] not in used_contracts]

        for contract in unmatched_contracts:
            # Skip inferred contracts only if --exclude-inferred is specified
            if contract.get('sourceConfidence') == 'inferred' and args.exclude_inferred:
                print(f"  [Skipped] {contract['projectName']} - inferred/unconfirmed (--exclude-inferred)")
                continue

            new_asset = create_bess_entry_from_contract(contract)
            bess_assets.append(new_asset)
            added_assets.append(new_asset)
            print(f"  + Added: {new_asset['name']} ({new_asset.get('capacity')} MW / {new_asset.get('energyMWh')} MWh)")

    # Save updated BESS data
    if not args.dry_run:
        # Sort by capacity
        bess_assets.sort(key=lambda x: x.get('capacity', 0) or 0, reverse=True)

        with open(bess_path, 'w', encoding='utf-8') as f:
            json.dump(bess_assets, f, indent=2, ensure_ascii=False)

    # Results summary
    print(f"\n{'=' * 60}")
    print("RESULTS")
    print(f"{'=' * 60}")
    print(f"Total BESS assets: {len(bess_assets)}")
    print(f"MACSE contracts matched: {matched_count}")
    print(f"MACSE contracted capacity: {matched_capacity} MW")
    print(f"MACSE contracted energy: {matched_energy} MWh")

    if added_assets:
        print(f"New assets added: {len(added_assets)}")

    if not args.dry_run:
        print(f"\nUpdated: {bess_path}")
    else:
        print("\n[DRY RUN - No files modified]")

    # Show unmatched contracts
    unmatched_contracts = [c for c in contracts if c['projectName'] not in used_contracts]
    if unmatched_contracts:
        print(f"\n--- Unmatched MACSE Contracts ({len(unmatched_contracts)}) ---")
        for c in unmatched_contracts:
            confidence = c.get('sourceConfidence', 'confirmed')
            print(f"  - {c['projectName']} ({c.get('macseCapacityMW')} MW / {c.get('macseEnergyMWh')} MWh) [{confidence}]")
            if args.verbose:
                print(f"    Patterns: {c.get('matchPatterns', [])}")
                if c.get('brownfieldSite'):
                    print(f"    Brownfield: {c['brownfieldSite']}")

    # Gap analysis
    auction_summary = macse_data.get('auctionSummary', {}).get('2025_auction', {})
    if auction_summary:
        total_awarded = auction_summary.get('totalEnergyMWh', 0)
        confirmed = auction_summary.get('confirmedEnergyMWh', 0)
        gap = total_awarded - matched_energy if total_awarded else 0

        print(f"\n--- MACSE Gap Analysis ---")
        print(f"  Total awarded (2025): {total_awarded:,} MWh")
        print(f"  Matched in database: {matched_energy:,} MWh")
        print(f"  Untracked gap: {gap:,} MWh")


if __name__ == '__main__':
    main()
