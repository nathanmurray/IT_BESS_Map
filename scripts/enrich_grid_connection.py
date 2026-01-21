#!/usr/bin/env python3
"""
Enrich BESS data with grid connection status fields.

This script adds standardized grid connection tracking fields to BESS assets:
- gridConnectionStatus: requested|approved|connected|unknown
- gridConnectionApprovalDate: YYYY-MM (when known)
- connectionCapacityMW: Connection capacity (when different from BESS capacity)

Data sources:
1. Existing gridConnection field content
2. TERNA accumuli connection data (if available)
3. Brownfield site data (assumed connected if at power plant)
4. Contract status (MACSE/CM winners likely have approved connections)

Usage:
    python3 scripts/enrich_grid_connection.py
    python3 scripts/enrich_grid_connection.py --dry-run     # Preview changes
    python3 scripts/enrich_grid_connection.py --verbose     # Show all enrichments
    python3 scripts/enrich_grid_connection.py --from-terna  # Use TERNA accumuli data

Output:
    Updates processed_data/bess.json with grid connection fields
"""

import json
import argparse
import re
from pathlib import Path
from datetime import datetime

# Valid grid connection statuses
VALID_STATUSES = ['requested', 'approved', 'connected', 'unknown']

# Keywords that indicate connection approval
APPROVED_KEYWORDS = ['approved', 'autorizzato', 'approvato', '380kv', '220kv', '132kv']
CONNECTED_KEYWORDS = ['connected', 'connesso', 'operational', 'operativo']
REQUESTED_KEYWORDS = ['requested', 'pending', 'richiesto', 'in attesa']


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


def load_terna_connections():
    """Load TERNA accumuli connection data if available."""
    terna_path = Path('processed_data/terna_connections.json')
    if terna_path.exists():
        with open(terna_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    return []


def infer_connection_status(asset):
    """
    Infer grid connection status from available asset data.

    Returns (status, reason) tuple.
    """
    # Check operational status - if operational, must be connected
    if asset.get('status') == 'operational':
        return 'connected', 'operational_status'

    # Check if already has commissioned date
    if asset.get('commissionedDate'):
        return 'connected', 'commissioned_date'

    # Check gridConnection field for keywords
    grid_conn = (asset.get('gridConnection') or '').lower()
    notes = (asset.get('notes') or '').lower()
    combined_text = f"{grid_conn} {notes}"

    # Check for connected keywords
    if any(kw in combined_text for kw in CONNECTED_KEYWORDS):
        return 'connected', 'keyword_match'

    # Check for approved keywords (voltage levels indicate approved connection)
    if any(kw in combined_text for kw in APPROVED_KEYWORDS):
        return 'approved', 'keyword_match'

    # MACSE winners have grid connection as prerequisite
    if asset.get('hasMacse'):
        return 'approved', 'macse_contract'

    # CM winners typically have approved connections
    if asset.get('hasCm'):
        return 'approved', 'cm_contract'

    # Brownfield sites typically have existing connections
    if asset.get('isBrownfield'):
        return 'approved', 'brownfield_site'

    # Check for requested keywords
    if any(kw in combined_text for kw in REQUESTED_KEYWORDS):
        return 'requested', 'keyword_match'

    # Default for approved projects
    if asset.get('status') in ['approved', 'construction']:
        return 'requested', 'approved_status'

    return 'unknown', 'no_data'


def extract_voltage(text):
    """Extract voltage level from text (e.g., '380kV' -> 380)."""
    if not text:
        return None

    # Look for voltage patterns
    match = re.search(r'(\d{2,3})\s*kv', text.lower())
    if match:
        return int(match.group(1))

    return None


def enrich_asset(asset, terna_connections=None, verbose=False):
    """
    Enrich a single asset with grid connection fields.

    Returns tuple of (modified, changes_made).
    """
    changes = []
    modified = False

    # Check if already has grid connection status
    if 'gridConnectionStatus' not in asset:
        status, reason = infer_connection_status(asset)
        asset['gridConnectionStatus'] = status
        changes.append(f"gridConnectionStatus={status} ({reason})")
        modified = True

    # Try to extract connection voltage
    if 'connectionVoltageKV' not in asset:
        grid_conn = asset.get('gridConnection') or ''
        notes = asset.get('notes') or ''
        voltage = extract_voltage(grid_conn) or extract_voltage(notes)

        if voltage:
            asset['connectionVoltageKV'] = voltage
            changes.append(f"connectionVoltageKV={voltage}")
            modified = True

    # Try to extract connection capacity (often same as BESS capacity)
    if 'connectionCapacityMW' not in asset:
        # Use BESS capacity as connection capacity if not specified
        capacity = asset.get('capacity')
        if capacity:
            asset['connectionCapacityMW'] = capacity
            changes.append(f"connectionCapacityMW={capacity}")
            modified = True

    # Check TERNA connections for matching entries
    if terna_connections:
        asset_lat = asset.get('lat')
        asset_lng = asset.get('lng')
        asset_capacity = asset.get('capacity', 0)

        for conn in terna_connections:
            conn_lat = conn.get('lat')
            conn_lng = conn.get('lng')
            conn_capacity = conn.get('capacity_mw', 0)

            if conn_lat and conn_lng and asset_lat and asset_lng:
                # Simple proximity check (within ~2km)
                lat_diff = abs(asset_lat - conn_lat)
                lng_diff = abs(asset_lng - conn_lng)

                if lat_diff < 0.02 and lng_diff < 0.02:
                    # Check capacity similarity
                    if conn_capacity > 0 and asset_capacity > 0:
                        cap_diff = abs(conn_capacity - asset_capacity) / max(conn_capacity, asset_capacity)
                        if cap_diff < 0.2:
                            # Update status from TERNA data
                            terna_status = conn.get('status', 'pending')
                            if terna_status == 'pending':
                                asset['gridConnectionStatus'] = 'requested'
                            elif terna_status == 'approved':
                                asset['gridConnectionStatus'] = 'approved'
                            changes.append(f"TERNA match: {conn.get('municipality', 'unknown')}")
                            modified = True
                            break

    return modified, changes


def main():
    parser = argparse.ArgumentParser(description='Enrich BESS data with grid connection fields')
    parser.add_argument('--dry-run', action='store_true',
                        help='Preview changes without saving')
    parser.add_argument('--verbose', '-v', action='store_true',
                        help='Show all enrichment details')
    parser.add_argument('--from-terna', action='store_true',
                        help='Use TERNA accumuli connection data')
    parser.add_argument('--regions', type=str,
                        help='Comma-separated list of regions to process')
    args = parser.parse_args()

    print("=" * 60)
    print("BESS Grid Connection Enrichment")
    print("=" * 60)

    # Load BESS data
    bess_assets = load_bess_data()
    if bess_assets is None:
        return

    print(f"\nLoaded {len(bess_assets)} BESS assets")

    # Load TERNA connections if requested
    terna_connections = []
    if args.from_terna:
        terna_connections = load_terna_connections()
        print(f"Loaded {len(terna_connections)} TERNA connection records")

    # Filter by regions if specified
    if args.regions:
        regions_filter = [r.strip() for r in args.regions.split(',')]
        print(f"Filtering to regions: {regions_filter}")
    else:
        regions_filter = None

    # Process assets
    modified_count = 0
    status_counts = {s: 0 for s in VALID_STATUSES}

    print(f"\n--- Processing Assets ---\n")

    for asset in bess_assets:
        # Skip if region filter and not matching
        if regions_filter and asset.get('region') not in regions_filter:
            continue

        modified, changes = enrich_asset(asset, terna_connections, args.verbose)

        if modified:
            modified_count += 1
            if args.verbose:
                print(f"  {asset.get('name')}: {', '.join(changes)}")

        # Count statuses
        status = asset.get('gridConnectionStatus', 'unknown')
        status_counts[status] = status_counts.get(status, 0) + 1

    # Summary
    print(f"\n--- Summary ---\n")
    print(f"Assets processed: {len(bess_assets)}")
    print(f"Assets modified: {modified_count}")

    print(f"\nGrid Connection Status Distribution:")
    for status, count in sorted(status_counts.items(), key=lambda x: -x[1]):
        if count > 0:
            print(f"  {status}: {count}")

    # Save if not dry run
    if not args.dry_run and modified_count > 0:
        # Sort by capacity
        bess_assets.sort(key=lambda x: x.get('capacity', 0) or 0, reverse=True)
        save_bess_data(bess_assets)
        print(f"\nSaved updated bess.json")
    elif args.dry_run:
        print(f"\n[DRY RUN - No files modified]")
    else:
        print(f"\nNo changes needed")

    print("\n" + "=" * 60)
    print(f"Completed at {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print("=" * 60)


if __name__ == '__main__':
    main()
