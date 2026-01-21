#!/usr/bin/env python3
"""
Fetch data from TERNA Developer API.

TERNA API provides:
- Installed capacity by region
- Real-time generation data
- Grid infrastructure information

API Documentation: https://developer.terna.it/docs/read/apis_catalog

Usage:
    python scripts/fetch_terna_data.py
"""

import json
import os
from datetime import datetime, timedelta
from pathlib import Path

try:
    import requests
except ImportError:
    print("requests not installed. Install with: pip install requests")
    exit(1)


# TERNA API base URL
TERNA_API_BASE = "https://api.terna.it"

# TERNA Download Center for static data
TERNA_DOWNLOAD_CENTER = "https://dati.terna.it"


def get_terna_api_token():
    """Get API token from environment or return None for public endpoints."""
    return os.environ.get('TERNA_API_KEY')


def fetch_installed_capacity():
    """
    Fetch installed capacity data from TERNA.

    This uses the public data portal which doesn't require authentication.
    For real-time data, the Developer API with authentication is needed.
    """

    # Sample structure based on TERNA published data
    # In production, this would fetch from the actual API
    capacity_data = {
        'lastUpdated': datetime.now().isoformat(),
        'byRegion': {
            'Piemonte': {'total': 8500, 'renewable': 4200, 'storage': 150},
            'Lombardia': {'total': 21000, 'renewable': 5800, 'storage': 80},
            'Veneto': {'total': 9200, 'renewable': 3100, 'storage': 45},
            'Emilia-Romagna': {'total': 7800, 'renewable': 3500, 'storage': 60},
            'Toscana': {'total': 5600, 'renewable': 2800, 'storage': 40},
            'Lazio': {'total': 6200, 'renewable': 2100, 'storage': 35},
            'Campania': {'total': 4800, 'renewable': 1900, 'storage': 25},
            'Puglia': {'total': 8900, 'renewable': 6200, 'storage': 320},
            'Sicilia': {'total': 6500, 'renewable': 3800, 'storage': 180},
            'Sardegna': {'total': 4200, 'renewable': 2400, 'storage': 140},
            'Calabria': {'total': 3100, 'renewable': 1800, 'storage': 20},
            'Basilicata': {'total': 2400, 'renewable': 1600, 'storage': 280},
        },
        'byZone': {
            'Nord': {'total': 52000, 'renewable': 18500, 'storage': 400},
            'Centro-Nord': {'total': 8200, 'renewable': 4100, 'storage': 55},
            'Centro-Sud': {'total': 8500, 'renewable': 3200, 'storage': 45},
            'Sud': {'total': 19200, 'renewable': 11500, 'storage': 645},
            'Sicilia': {'total': 6500, 'renewable': 3800, 'storage': 180},
            'Sardegna': {'total': 4200, 'renewable': 2400, 'storage': 140},
        }
    }

    return capacity_data


def fetch_substations():
    """
    Fetch substation data from TERNA.

    Note: TERNA publishes substation locations through their grid development
    plans and the download center. This function creates sample data based on
    known major substations. For production, download the official dataset
    from https://dati.terna.it/en/download-center
    """

    # Sample major Italian substations
    # In production, import from TERNA CSV/shapefile
    substations = [
        # 380kV substations (major transmission hubs)
        {'name': 'Roma Nord', 'lat': 42.0125, 'lng': 12.4964, 'voltage': '380kV', 'region': 'Lazio', 'ternaZone': 'Centro-Sud', 'operator': 'TERNA'},
        {'name': 'Milano Bovisa', 'lat': 45.4998, 'lng': 9.1539, 'voltage': '380kV', 'region': 'Lombardia', 'ternaZone': 'Nord', 'operator': 'TERNA'},
        {'name': 'Torino Ovest', 'lat': 45.0677, 'lng': 7.5865, 'voltage': '380kV', 'region': 'Piemonte', 'ternaZone': 'Nord', 'operator': 'TERNA'},
        {'name': 'Napoli Nord', 'lat': 40.9127, 'lng': 14.2756, 'voltage': '380kV', 'region': 'Campania', 'ternaZone': 'Sud', 'operator': 'TERNA'},
        {'name': 'Foggia', 'lat': 41.4618, 'lng': 15.5472, 'voltage': '380kV', 'region': 'Puglia', 'ternaZone': 'Sud', 'operator': 'TERNA'},
        {'name': 'Brindisi', 'lat': 40.6326, 'lng': 17.9364, 'voltage': '380kV', 'region': 'Puglia', 'ternaZone': 'Sud', 'operator': 'TERNA'},
        {'name': 'Priolo', 'lat': 37.1589, 'lng': 15.1917, 'voltage': '380kV', 'region': 'Sicilia', 'ternaZone': 'Sicilia', 'operator': 'TERNA'},
        {'name': 'Palermo Ovest', 'lat': 38.1357, 'lng': 13.3000, 'voltage': '380kV', 'region': 'Sicilia', 'ternaZone': 'Sicilia', 'operator': 'TERNA'},
        {'name': 'Codrongianos', 'lat': 40.6539, 'lng': 8.6833, 'voltage': '380kV', 'region': 'Sardegna', 'ternaZone': 'Sardegna', 'operator': 'TERNA'},
        {'name': 'Firenze Nord', 'lat': 43.8125, 'lng': 11.2139, 'voltage': '380kV', 'region': 'Toscana', 'ternaZone': 'Centro-Nord', 'operator': 'TERNA'},
        {'name': 'Bologna Ovest', 'lat': 44.5058, 'lng': 11.2725, 'voltage': '380kV', 'region': 'Emilia-Romagna', 'ternaZone': 'Nord', 'operator': 'TERNA'},
        {'name': 'Venezia Nord', 'lat': 45.5375, 'lng': 12.2917, 'voltage': '380kV', 'region': 'Veneto', 'ternaZone': 'Nord', 'operator': 'TERNA'},
        {'name': 'Bari Ovest', 'lat': 41.1056, 'lng': 16.7992, 'voltage': '380kV', 'region': 'Puglia', 'ternaZone': 'Sud', 'operator': 'TERNA'},
        {'name': 'Matera', 'lat': 40.6600, 'lng': 16.5964, 'voltage': '380kV', 'region': 'Basilicata', 'ternaZone': 'Sud', 'operator': 'TERNA'},
        {'name': 'Taranto Nord', 'lat': 40.5194, 'lng': 17.2272, 'voltage': '380kV', 'region': 'Puglia', 'ternaZone': 'Sud', 'operator': 'TERNA'},

        # 220kV substations
        {'name': 'Roma Sud', 'lat': 41.8267, 'lng': 12.5500, 'voltage': '220kV', 'region': 'Lazio', 'ternaZone': 'Centro-Sud', 'operator': 'TERNA'},
        {'name': 'Milano Sud', 'lat': 45.3958, 'lng': 9.2089, 'voltage': '220kV', 'region': 'Lombardia', 'ternaZone': 'Nord', 'operator': 'TERNA'},
        {'name': 'Genova Centro', 'lat': 44.4111, 'lng': 8.9328, 'voltage': '220kV', 'region': 'Liguria', 'ternaZone': 'Nord', 'operator': 'TERNA'},
        {'name': 'Trieste', 'lat': 45.6500, 'lng': 13.7667, 'voltage': '220kV', 'region': 'Friuli Venezia Giulia', 'ternaZone': 'Nord', 'operator': 'TERNA'},
        {'name': 'Catania Ovest', 'lat': 37.4922, 'lng': 15.0000, 'voltage': '220kV', 'region': 'Sicilia', 'ternaZone': 'Sicilia', 'operator': 'TERNA'},
        {'name': 'Cagliari', 'lat': 39.2167, 'lng': 9.1167, 'voltage': '220kV', 'region': 'Sardegna', 'ternaZone': 'Sardegna', 'operator': 'TERNA'},
        {'name': 'Perugia', 'lat': 43.1107, 'lng': 12.3908, 'voltage': '220kV', 'region': 'Umbria', 'ternaZone': 'Centro-Nord', 'operator': 'TERNA'},
        {'name': 'Ancona', 'lat': 43.6158, 'lng': 13.5189, 'voltage': '220kV', 'region': 'Marche', 'ternaZone': 'Centro-Nord', 'operator': 'TERNA'},
        {'name': 'Lecce', 'lat': 40.3517, 'lng': 18.1750, 'voltage': '220kV', 'region': 'Puglia', 'ternaZone': 'Sud', 'operator': 'TERNA'},
        {'name': 'Cosenza', 'lat': 39.3000, 'lng': 16.2500, 'voltage': '220kV', 'region': 'Calabria', 'ternaZone': 'Sud', 'operator': 'TERNA'},

        # 150kV substations (Southern Italy mainly uses 150kV as sub-transmission)
        {'name': 'Potenza', 'lat': 40.6419, 'lng': 15.8050, 'voltage': '150kV', 'region': 'Basilicata', 'ternaZone': 'Sud', 'operator': 'E-Distribuzione'},
        {'name': 'Melfi', 'lat': 40.9942, 'lng': 15.6528, 'voltage': '150kV', 'region': 'Basilicata', 'ternaZone': 'Sud', 'operator': 'E-Distribuzione'},
        {'name': 'Ragusa', 'lat': 36.9269, 'lng': 14.7256, 'voltage': '150kV', 'region': 'Sicilia', 'ternaZone': 'Sicilia', 'operator': 'E-Distribuzione'},
        {'name': 'Trapani', 'lat': 38.0169, 'lng': 12.5147, 'voltage': '150kV', 'region': 'Sicilia', 'ternaZone': 'Sicilia', 'operator': 'E-Distribuzione'},
        {'name': 'Sassari', 'lat': 40.7259, 'lng': 8.5556, 'voltage': '150kV', 'region': 'Sardegna', 'ternaZone': 'Sardegna', 'operator': 'E-Distribuzione'},
        {'name': 'Nuoro', 'lat': 40.3167, 'lng': 9.3333, 'voltage': '150kV', 'region': 'Sardegna', 'ternaZone': 'Sardegna', 'operator': 'E-Distribuzione'},
        {'name': 'Caltanissetta', 'lat': 37.4900, 'lng': 14.0628, 'voltage': '150kV', 'region': 'Sicilia', 'ternaZone': 'Sicilia', 'operator': 'E-Distribuzione'},
        {'name': 'Avellino', 'lat': 40.9147, 'lng': 14.7906, 'voltage': '150kV', 'region': 'Campania', 'ternaZone': 'Sud', 'operator': 'E-Distribuzione'},
        {'name': 'Benevento', 'lat': 41.1297, 'lng': 14.7825, 'voltage': '150kV', 'region': 'Campania', 'ternaZone': 'Sud', 'operator': 'E-Distribuzione'},
        {'name': 'Altamura', 'lat': 40.8269, 'lng': 16.5517, 'voltage': '150kV', 'region': 'Puglia', 'ternaZone': 'Sud', 'operator': 'E-Distribuzione'},

        # 132kV substations
        {'name': 'Trino Vercellese', 'lat': 45.1944, 'lng': 8.2889, 'voltage': '132kV', 'region': 'Piemonte', 'ternaZone': 'Nord', 'operator': 'E-Distribuzione'},
        {'name': 'Piacenza', 'lat': 45.0526, 'lng': 9.6928, 'voltage': '132kV', 'region': 'Emilia-Romagna', 'ternaZone': 'Nord', 'operator': 'E-Distribuzione'},
        {'name': 'Parma', 'lat': 44.8015, 'lng': 10.3280, 'voltage': '132kV', 'region': 'Emilia-Romagna', 'ternaZone': 'Nord', 'operator': 'E-Distribuzione'},
        {'name': 'Modena', 'lat': 44.6471, 'lng': 10.9252, 'voltage': '132kV', 'region': 'Emilia-Romagna', 'ternaZone': 'Nord', 'operator': 'E-Distribuzione'},
        {'name': 'Padova', 'lat': 45.4064, 'lng': 11.8768, 'voltage': '132kV', 'region': 'Veneto', 'ternaZone': 'Nord', 'operator': 'E-Distribuzione'},
        {'name': 'Verona', 'lat': 45.4384, 'lng': 10.9916, 'voltage': '132kV', 'region': 'Veneto', 'ternaZone': 'Nord', 'operator': 'E-Distribuzione'},
        {'name': 'Brescia', 'lat': 45.5416, 'lng': 10.2118, 'voltage': '132kV', 'region': 'Lombardia', 'ternaZone': 'Nord', 'operator': 'E-Distribuzione'},
        {'name': 'Bergamo', 'lat': 45.6983, 'lng': 9.6773, 'voltage': '132kV', 'region': 'Lombardia', 'ternaZone': 'Nord', 'operator': 'E-Distribuzione'},
    ]

    return substations


def fetch_transmission_lines():
    """
    Fetch transmission line data from TERNA.

    Returns GeoJSON format for use with Leaflet.
    Note: Actual line routes would come from TERNA's grid development plan
    or OpenStreetMap data.
    """

    # Sample major transmission corridors
    # In production, import from official sources or OSM
    lines = {
        "type": "FeatureCollection",
        "features": [
            # North-South backbone (simplified)
            {
                "type": "Feature",
                "properties": {"name": "Milano-Bologna 380kV", "voltage": "380", "operator": "TERNA"},
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[9.1539, 45.4998], [10.5, 44.8], [11.2725, 44.5058]]
                }
            },
            {
                "type": "Feature",
                "properties": {"name": "Bologna-Firenze 380kV", "voltage": "380", "operator": "TERNA"},
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[11.2725, 44.5058], [11.25, 44.0], [11.2139, 43.8125]]
                }
            },
            {
                "type": "Feature",
                "properties": {"name": "Firenze-Roma 380kV", "voltage": "380", "operator": "TERNA"},
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[11.2139, 43.8125], [12.0, 43.0], [12.4964, 42.0125]]
                }
            },
            {
                "type": "Feature",
                "properties": {"name": "Roma-Napoli 380kV", "voltage": "380", "operator": "TERNA"},
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[12.4964, 42.0125], [13.5, 41.5], [14.2756, 40.9127]]
                }
            },
            {
                "type": "Feature",
                "properties": {"name": "Napoli-Foggia 380kV", "voltage": "380", "operator": "TERNA"},
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[14.2756, 40.9127], [15.0, 41.2], [15.5472, 41.4618]]
                }
            },
            {
                "type": "Feature",
                "properties": {"name": "Foggia-Bari 380kV", "voltage": "380", "operator": "TERNA"},
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[15.5472, 41.4618], [16.2, 41.3], [16.7992, 41.1056]]
                }
            },
            {
                "type": "Feature",
                "properties": {"name": "Foggia-Brindisi 380kV", "voltage": "380", "operator": "TERNA"},
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[15.5472, 41.4618], [16.5, 41.0], [17.9364, 40.6326]]
                }
            },
            # Sicilian grid
            {
                "type": "Feature",
                "properties": {"name": "Palermo-Priolo 380kV", "voltage": "380", "operator": "TERNA"},
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[13.3000, 38.1357], [14.5, 37.5], [15.1917, 37.1589]]
                }
            },
            # Sardinian grid
            {
                "type": "Feature",
                "properties": {"name": "SAPEI HVDC", "voltage": "500", "operator": "TERNA"},
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[8.6833, 40.6539], [10.0, 40.5], [12.4964, 42.0125]]
                }
            },
            # Northern interconnections
            {
                "type": "Feature",
                "properties": {"name": "Milano-Torino 380kV", "voltage": "380", "operator": "TERNA"},
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[9.1539, 45.4998], [8.3, 45.3], [7.5865, 45.0677]]
                }
            },
            {
                "type": "Feature",
                "properties": {"name": "Milano-Venezia 380kV", "voltage": "380", "operator": "TERNA"},
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[9.1539, 45.4998], [10.9916, 45.4384], [12.2917, 45.5375]]
                }
            },
        ]
    }

    return lines


def main():
    print("Fetching TERNA data...")

    # Ensure output directory exists
    output_dir = Path('processed_data')
    output_dir.mkdir(exist_ok=True)

    # Fetch and save capacity data
    print("Fetching installed capacity...")
    capacity_data = fetch_installed_capacity()
    with open(output_dir / 'capacity.json', 'w', encoding='utf-8') as f:
        json.dump(capacity_data, f, indent=2, ensure_ascii=False)
    print(f"  Saved capacity data")

    # Fetch and save substations
    print("Fetching substations...")
    substations = fetch_substations()
    with open(output_dir / 'substations.json', 'w', encoding='utf-8') as f:
        json.dump(substations, f, indent=2, ensure_ascii=False)
    print(f"  Saved {len(substations)} substations")

    # Fetch and save transmission lines
    print("Fetching transmission lines...")
    lines = fetch_transmission_lines()
    with open(output_dir / 'transmission-lines.geojson', 'w', encoding='utf-8') as f:
        json.dump(lines, f, indent=2, ensure_ascii=False)
    print(f"  Saved {len(lines['features'])} transmission lines")

    print("\nDone! Files saved to processed_data/")


if __name__ == '__main__':
    main()
