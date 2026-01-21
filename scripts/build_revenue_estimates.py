#!/usr/bin/env python3
"""
Build revenue estimates for Italian BESS assets.

Calculates potential annual revenues based on:
- Capacity Market contracts (CM)
- MACSE storage contracts
- MSD ancillary services (merchant estimate)
- Day-ahead arbitrage (merchant estimate)

Usage:
    python scripts/build_revenue_estimates.py
"""

import json
from pathlib import Path
from datetime import datetime


# Revenue assumptions (conservative estimates in EUR)
REVENUE_ASSUMPTIONS = {
    # Contracted revenues (high certainty)
    'cm_price': 47000,          # EUR/MW/year - Capacity Market clearing price
    'macse_price': 13000,       # EUR/MWh/year - MACSE average auction price

    # Merchant revenues (estimates with capture rate)
    'msd_gross': 30000,         # EUR/MW/year - MSD gross potential
    'msd_capture': 0.50,        # 50% capture rate assumption
    'arbitrage_gross': 25000,   # EUR/MW/year - Arbitrage gross potential
    'arbitrage_capture': 0.35,  # 35% capture rate assumption

    # Operating costs
    'opex_per_mw': 8000,        # EUR/MW/year - Operating expenses
    'degradation_rate': 0.025,  # 2.5% annual degradation

    # Financial assumptions
    'discount_rate': 0.08,      # 8% discount rate for NPV
    'project_life': 20,         # 20 year project life
    'cm_contract_duration': 15, # CM contract duration in years
    'macse_contract_duration': 15,  # MACSE contract duration
}


def calculate_revenue(asset, market_data=None):
    """
    Calculate annual revenue potential for a BESS asset.

    Returns dict with revenue breakdown and metrics.
    """
    capacity_mw = asset.get('capacity', 0)
    duration_h = asset.get('duration', 4)
    energy_mwh = capacity_mw * duration_h

    has_cm = asset.get('hasCm', False)
    has_macse = asset.get('hasMacse', False)
    terna_zone = asset.get('ternaZone', 'Sud')

    # Zone-specific price adjustment
    zone_multiplier = {
        'Nord': 0.92,        # Lower prices, more competition
        'Centro-Nord': 0.95,
        'Centro-Sud': 1.00,
        'Sud': 1.05,         # Higher prices, more renewable curtailment
        'Sicilia': 1.15,     # Island premium
        'Sardegna': 1.12,    # Island premium
    }.get(terna_zone, 1.00)

    # Calculate revenue streams
    revenues = {
        # Contracted revenues
        'cm': capacity_mw * REVENUE_ASSUMPTIONS['cm_price'] if has_cm else 0,
        'macse': energy_mwh * REVENUE_ASSUMPTIONS['macse_price'] if has_macse else 0,

        # Merchant revenues (apply zone multiplier and capture rates)
        'msd': capacity_mw * REVENUE_ASSUMPTIONS['msd_gross'] * REVENUE_ASSUMPTIONS['msd_capture'] * zone_multiplier,
        'arbitrage': capacity_mw * REVENUE_ASSUMPTIONS['arbitrage_gross'] * REVENUE_ASSUMPTIONS['arbitrage_capture'] * zone_multiplier,
    }

    # Total revenues
    revenues['total_contracted'] = revenues['cm'] + revenues['macse']
    revenues['total_merchant'] = revenues['msd'] + revenues['arbitrage']
    revenues['total_gross'] = revenues['total_contracted'] + revenues['total_merchant']

    # Operating costs
    opex = capacity_mw * REVENUE_ASSUMPTIONS['opex_per_mw']
    revenues['opex'] = opex
    revenues['total_net'] = revenues['total_gross'] - opex

    # Metrics
    revenues['revenue_per_mw'] = revenues['total_net'] / capacity_mw if capacity_mw > 0 else 0
    revenues['revenue_per_mwh'] = revenues['total_net'] / energy_mwh if energy_mwh > 0 else 0

    # Contract coverage
    revenues['contracted_share'] = revenues['total_contracted'] / revenues['total_gross'] if revenues['total_gross'] > 0 else 0

    return revenues


def calculate_npv(asset, revenues, capex_per_mw=None):
    """
    Calculate simple NPV for investment analysis.
    """
    capacity_mw = asset.get('capacity', 0)

    # CAPEX estimate (if not provided)
    if capex_per_mw is None:
        duration_h = asset.get('duration', 4)
        # CAPEX varies by duration: ~€200k/MWh for 2h, ~€150k/MWh for 4h, ~€120k/MWh for 6h+
        if duration_h <= 2:
            capex_per_mw = 400000
        elif duration_h <= 4:
            capex_per_mw = 600000
        else:
            capex_per_mw = 720000 + (duration_h - 4) * 100000

    total_capex = capacity_mw * capex_per_mw

    # Simple NPV calculation (ignoring degradation for simplicity)
    annual_cash_flow = revenues['total_net']
    discount_rate = REVENUE_ASSUMPTIONS['discount_rate']
    project_life = REVENUE_ASSUMPTIONS['project_life']

    # NPV = -CAPEX + sum of discounted cash flows
    npv = -total_capex
    for year in range(1, project_life + 1):
        # Apply simple degradation
        degradation = (1 - REVENUE_ASSUMPTIONS['degradation_rate']) ** year
        npv += (annual_cash_flow * degradation) / ((1 + discount_rate) ** year)

    # Simple IRR approximation
    # IRR ~ (Annual Cash Flow / CAPEX) + growth adjustment
    simple_yield = annual_cash_flow / total_capex if total_capex > 0 else 0

    return {
        'capex': total_capex,
        'capex_per_mw': capex_per_mw,
        'npv': npv,
        'simple_yield': simple_yield,
        'payback_years': total_capex / annual_cash_flow if annual_cash_flow > 0 else float('inf'),
    }


def process_bess_assets():
    """Process all BESS assets and add revenue estimates."""

    # Load BESS data
    bess_file = Path('processed_data/bess.json')
    if not bess_file.exists():
        print("No BESS data found. Run convert_bess_it.py first.")
        return

    with open(bess_file, 'r', encoding='utf-8') as f:
        bess_assets = json.load(f)

    # Load market data if available
    market_file = Path('processed_data/market-data.json')
    market_data = None
    if market_file.exists():
        with open(market_file, 'r', encoding='utf-8') as f:
            market_data = json.load(f)

    # Process each asset
    total_capacity = 0
    total_revenue = 0
    assets_with_revenue = []

    for asset in bess_assets:
        revenues = calculate_revenue(asset, market_data)
        npv_metrics = calculate_npv(asset, revenues)

        # Add revenue data to asset
        asset['revenueEstimate'] = {
            'cm': revenues['cm'],
            'macse': revenues['macse'],
            'msd': revenues['msd'],
            'arbitrage': revenues['arbitrage'],
            'totalGross': revenues['total_gross'],
            'opex': revenues['opex'],
            'totalNet': revenues['total_net'],
            'contractedShare': revenues['contracted_share'],
        }

        asset['investmentMetrics'] = {
            'estimatedCapex': npv_metrics['capex'],
            'capexPerMW': npv_metrics['capex_per_mw'],
            'npv': npv_metrics['npv'],
            'simpleYield': npv_metrics['simple_yield'],
            'paybackYears': npv_metrics['payback_years'],
        }

        total_capacity += asset.get('capacity', 0)
        total_revenue += revenues['total_net']
        assets_with_revenue.append(asset)

    # Save updated BESS data
    with open(bess_file, 'w', encoding='utf-8') as f:
        json.dump(assets_with_revenue, f, indent=2, ensure_ascii=False)

    # Print summary
    print(f"\nProcessed {len(assets_with_revenue)} BESS assets")
    print(f"Total capacity: {total_capacity:.0f} MW")
    print(f"Total estimated annual revenue: €{total_revenue/1e6:.1f}M")
    print(f"Average revenue per MW: €{total_revenue/total_capacity:,.0f}/MW/year" if total_capacity > 0 else "N/A")

    # Summary by status
    print(f"\nBy status:")
    by_status = {}
    for asset in assets_with_revenue:
        status = asset.get('status', 'unknown')
        if status not in by_status:
            by_status[status] = {'count': 0, 'capacity': 0, 'revenue': 0}
        by_status[status]['count'] += 1
        by_status[status]['capacity'] += asset.get('capacity', 0)
        by_status[status]['revenue'] += asset.get('revenueEstimate', {}).get('totalNet', 0)

    for status, data in sorted(by_status.items()):
        print(f"  {status}: {data['count']} projects, {data['capacity']:.0f} MW, €{data['revenue']/1e6:.1f}M/year")

    # Summary by region
    print(f"\nBy region:")
    by_region = {}
    for asset in assets_with_revenue:
        region = asset.get('region', 'Unknown')
        if region not in by_region:
            by_region[region] = {'count': 0, 'capacity': 0, 'revenue': 0}
        by_region[region]['count'] += 1
        by_region[region]['capacity'] += asset.get('capacity', 0)
        by_region[region]['revenue'] += asset.get('revenueEstimate', {}).get('totalNet', 0)

    for region, data in sorted(by_region.items(), key=lambda x: -x[1]['capacity']):
        print(f"  {region}: {data['count']} projects, {data['capacity']:.0f} MW, €{data['revenue']/1e6:.1f}M/year")


def main():
    print("Building revenue estimates for Italian BESS assets...")
    print(f"\nRevenue assumptions:")
    print(f"  CM price: €{REVENUE_ASSUMPTIONS['cm_price']:,}/MW/year")
    print(f"  MACSE price: €{REVENUE_ASSUMPTIONS['macse_price']:,}/MWh/year")
    print(f"  MSD capture: {REVENUE_ASSUMPTIONS['msd_capture']*100:.0f}% of €{REVENUE_ASSUMPTIONS['msd_gross']:,}/MW")
    print(f"  Arbitrage capture: {REVENUE_ASSUMPTIONS['arbitrage_capture']*100:.0f}% of €{REVENUE_ASSUMPTIONS['arbitrage_gross']:,}/MW")
    print(f"  OPEX: €{REVENUE_ASSUMPTIONS['opex_per_mw']:,}/MW/year")

    process_bess_assets()

    print(f"\nRevenue estimates added to processed_data/bess.json")


if __name__ == '__main__':
    main()
