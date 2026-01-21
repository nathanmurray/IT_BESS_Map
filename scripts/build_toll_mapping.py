#!/usr/bin/env python3
"""
Build toll contract mappings for Italian BESS assets.

This script:
1. Loads toll contract data from raw_data/toll_contracts.json
2. Matches contracts to BESS projects in processed_data/bess.json
3. Updates hasToll flag and adds toll contract fields
4. Saves updated bess.json

Usage:
    python scripts/build_toll_mapping.py
"""

import json
import re
from pathlib import Path


def normalize_name(name):
    """Normalize project name for matching."""
    if not name:
        return ""
    # Lowercase, remove common suffixes, normalize whitespace
    name = name.lower()
    name = re.sub(r'\s+s\.?r\.?l\.?$', '', name)  # Remove S.r.l.
    name = re.sub(r'\s+s\.?p\.?a\.?$', '', name)  # Remove S.p.A.
    name = re.sub(r'\s+', ' ', name)  # Normalize whitespace
    name = name.strip()
    return name


def match_contract_to_asset(asset, contracts):
    """
    Try to match a BESS asset to a toll contract.

    Matching strategy (in order of priority):
    1. Exact project name match (case-insensitive)
    2. Pattern match from matchPatterns
    3. Developer name match

    Returns the matched contract or None.
    """
    asset_name = normalize_name(asset.get('name', ''))
    asset_developer = normalize_name(asset.get('developer', ''))

    for contract in contracts:
        patterns = contract.get('matchPatterns', [])
        contract_name = normalize_name(contract.get('projectName', ''))

        # Strategy 1: Exact project name match
        if contract_name and asset_name == contract_name:
            return contract

        # Strategy 2: Pattern match
        for pattern in patterns:
            pattern_norm = normalize_name(pattern)
            if pattern_norm and pattern_norm in asset_name:
                return contract
            # Also check developer name against patterns
            if pattern_norm and asset_developer and pattern_norm in asset_developer:
                return contract

    return None


def main():
    print("Building toll contract mappings for Italian BESS assets...")

    # Paths
    toll_contracts_path = Path('raw_data/toll_contracts.json')
    bess_path = Path('processed_data/bess.json')

    # Load toll contracts
    if not toll_contracts_path.exists():
        print(f"ERROR: Toll contracts file not found: {toll_contracts_path}")
        return

    with open(toll_contracts_path, 'r', encoding='utf-8') as f:
        toll_data = json.load(f)

    contracts = toll_data.get('contracts', [])
    print(f"Loaded {len(contracts)} toll contracts")

    # Load BESS data
    if not bess_path.exists():
        print(f"ERROR: BESS data file not found: {bess_path}")
        return

    with open(bess_path, 'r', encoding='utf-8') as f:
        bess_assets = json.load(f)

    print(f"Loaded {len(bess_assets)} BESS assets")

    # Match contracts to assets
    matched_count = 0
    matched_capacity = 0

    for asset in bess_assets:
        contract = match_contract_to_asset(asset, contracts)

        if contract:
            # Update asset with toll data
            asset['hasToll'] = True
            asset['tollCounterparty'] = contract.get('tollCounterparty')
            asset['tollDurationYears'] = contract.get('tollDurationYears')
            asset['tollSource'] = contract.get('source')
            asset['tollSourceDate'] = contract.get('announcementDate')

            matched_count += 1
            matched_capacity += contract.get('tollCapacityMW', 0)
            print(f"  Matched: {asset['name']} -> {contract['tollCounterparty']} ({contract.get('tollCapacityMW')} MW)")
        else:
            # Ensure hasToll is false for non-matched assets (unless already set)
            if not asset.get('hasToll'):
                asset['hasToll'] = False
                # Remove any stale toll fields if present
                for field in ['tollCounterparty', 'tollDurationYears', 'tollSource', 'tollSourceDate']:
                    if field in asset:
                        del asset[field]

    # Save updated BESS data
    with open(bess_path, 'w', encoding='utf-8') as f:
        json.dump(bess_assets, f, indent=2, ensure_ascii=False)

    print(f"\nResults:")
    print(f"  Total BESS assets: {len(bess_assets)}")
    print(f"  Toll contracts matched: {matched_count}")
    print(f"  Toll contracted capacity: {matched_capacity} MW")
    print(f"\nUpdated: {bess_path}")

    # Show unmatched contracts
    matched_names = set()
    for asset in bess_assets:
        if asset.get('hasToll'):
            contract = match_contract_to_asset(asset, contracts)
            if contract:
                matched_names.add(contract['projectName'])

    unmatched_contracts = [c for c in contracts if c['projectName'] not in matched_names]
    if unmatched_contracts:
        print(f"\nWarning: {len(unmatched_contracts)} toll contracts could not be matched to BESS assets:")
        for c in unmatched_contracts:
            print(f"  - {c['projectName']} ({c.get('tollCapacityMW')} MW) with {c.get('tollCounterparty')}")


if __name__ == '__main__':
    main()
