#!/usr/bin/env python3
"""
Fetch Italian regional boundary GeoJSON from OpenDataSoft (ISTAT data).

Source: OpenDataSoft public dataset - simplified ISTAT regional boundaries
License: CC BY 4.0 (Open data)
"""

import json
import requests
from pathlib import Path

# OpenDataSoft API endpoint for Italian regions
API_URL = "https://public.opendatasoft.com/api/explore/v2.1/catalog/datasets/georef-italy-regione/exports/geojson"

# TERNA market zone mapping
TERNA_ZONES = {
    "Piemonte": "Nord",
    "Valle d'Aosta": "Nord",
    "Lombardia": "Nord",
    "Trentino-Alto Adige": "Nord",
    "Veneto": "Nord",
    "Friuli Venezia Giulia": "Nord",
    "Liguria": "Nord",
    "Emilia-Romagna": "Nord",
    "Toscana": "Centro-Nord",
    "Umbria": "Centro-Nord",
    "Marche": "Centro-Nord",
    "Lazio": "Centro-Sud",
    "Abruzzo": "Centro-Sud",
    "Molise": "Centro-Sud",
    "Campania": "Sud",
    "Puglia": "Sud",
    "Basilicata": "Sud",
    "Calabria": "Sud",
    "Sicilia": "Sicilia",
    "Sardegna": "Sardegna",
}

# Region name normalization (ISTAT names may vary slightly)
NAME_MAPPING = {
    "Valle d'Aosta/Vallée d'Aoste": "Valle d'Aosta",
    "Trentino-Alto Adige/Südtirol": "Trentino-Alto Adige",
    "Friuli-Venezia Giulia": "Friuli Venezia Giulia",
}

# ISTAT code to ISO 3166-2 code mapping
ISTAT_TO_ISO = {
    "01": "IT-21",  # Piemonte
    "02": "IT-23",  # Valle d'Aosta
    "03": "IT-25",  # Lombardia
    "04": "IT-32",  # Trentino-Alto Adige
    "05": "IT-34",  # Veneto
    "06": "IT-36",  # Friuli Venezia Giulia
    "07": "IT-42",  # Liguria
    "08": "IT-45",  # Emilia-Romagna
    "09": "IT-52",  # Toscana
    "10": "IT-55",  # Umbria
    "11": "IT-57",  # Marche
    "12": "IT-62",  # Lazio
    "13": "IT-65",  # Abruzzo
    "14": "IT-67",  # Molise
    "15": "IT-72",  # Campania
    "16": "IT-75",  # Puglia
    "17": "IT-77",  # Basilicata
    "18": "IT-78",  # Calabria
    "19": "IT-82",  # Sicilia
    "20": "IT-88",  # Sardegna
}


def fetch_regions():
    """Fetch regional boundaries from OpenDataSoft API."""
    print(f"Fetching regions from {API_URL}")
    response = requests.get(API_URL, timeout=60)
    response.raise_for_status()
    return response.json()


def transform_feature(feature):
    """Transform ISTAT feature properties to our schema."""
    props = feature.get("properties", {})

    # Get region name (try different possible field names)
    name = props.get("reg_name") or props.get("reg_name_fr") or props.get("name", "")

    # Normalize the name
    name = NAME_MAPPING.get(name, name)

    # Get ISTAT code and convert to ISO
    istat_code = props.get("reg_istat_code_num") or props.get("reg_code", "")
    if isinstance(istat_code, int):
        istat_code = str(istat_code).zfill(2)
    elif isinstance(istat_code, str):
        istat_code = istat_code.zfill(2)

    iso_code = ISTAT_TO_ISO.get(istat_code, f"IT-{istat_code}")

    # Get TERNA zone
    terna_zone = TERNA_ZONES.get(name, "")
    if not terna_zone:
        print(f"  Warning: No TERNA zone mapping for '{name}'")

    return {
        "type": "Feature",
        "properties": {
            "name": name,
            "ternaZone": terna_zone,
            "code": iso_code,
        },
        "geometry": feature.get("geometry"),
    }


def main():
    # Fetch data
    geojson = fetch_regions()

    print(f"Received {len(geojson.get('features', []))} features")

    # Transform features
    transformed_features = []
    for feature in geojson.get("features", []):
        transformed = transform_feature(feature)
        if transformed["properties"]["name"]:
            transformed_features.append(transformed)
            print(f"  Processed: {transformed['properties']['name']} -> {transformed['properties']['ternaZone']}")

    # Sort by name for consistent output
    transformed_features.sort(key=lambda f: f["properties"]["name"])

    # Create output GeoJSON
    output = {
        "type": "FeatureCollection",
        "features": transformed_features,
    }

    # Write to file
    output_path = Path(__file__).parent.parent / "processed_data" / "regions.geojson"
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2, ensure_ascii=False)

    print(f"\nWrote {len(transformed_features)} regions to {output_path}")

    # Verify all expected regions are present
    expected_regions = set(TERNA_ZONES.keys())
    actual_regions = {f["properties"]["name"] for f in transformed_features}
    missing = expected_regions - actual_regions
    if missing:
        print(f"Warning: Missing regions: {missing}")


if __name__ == "__main__":
    main()
