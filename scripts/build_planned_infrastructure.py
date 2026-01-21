#!/usr/bin/env python3
"""
Process and validate TERNA Piano di Sviluppo planned infrastructure data.

Reads raw_data/planned_infrastructure.json and produces
processed_data/planned-infrastructure.json with validated data.
"""

import json
from pathlib import Path
from datetime import datetime

# Valid status values
VALID_STATUSES = {"planned", "permitting", "authorized", "construction"}

# Valid voltage levels
VALID_VOLTAGES = {"132kV", "150kV", "220kV", "380kV", "500kV", "320kV", "525kV"}

# Valid line types
VALID_LINE_TYPES = {"AC", "HVDC"}

# Italy bounding box for coordinate validation
ITALY_BOUNDS = {
    "lat_min": 35.5,
    "lat_max": 47.5,
    "lng_min": 6.5,
    "lng_max": 18.5,
}


def validate_coordinates(lat, lng, name):
    """Validate that coordinates are within Italy's bounding box."""
    errors = []

    if lat < ITALY_BOUNDS["lat_min"] or lat > ITALY_BOUNDS["lat_max"]:
        errors.append(f"  Latitude {lat} out of Italy bounds for '{name}'")

    if lng < ITALY_BOUNDS["lng_min"] or lng > ITALY_BOUNDS["lng_max"]:
        errors.append(f"  Longitude {lng} out of Italy bounds for '{name}'")

    return errors


def validate_substation(station, index):
    """Validate a planned substation entry."""
    errors = []
    name = station.get("name", f"Substation {index}")

    # Required fields
    required = ["name", "lat", "lng", "voltage", "status", "project"]
    for field in required:
        if field not in station:
            errors.append(f"  Missing required field '{field}' for '{name}'")

    # Validate coordinates
    if "lat" in station and "lng" in station:
        errors.extend(validate_coordinates(station["lat"], station["lng"], name))

    # Validate voltage
    if "voltage" in station and station["voltage"] not in VALID_VOLTAGES:
        errors.append(f"  Invalid voltage '{station['voltage']}' for '{name}'")

    # Validate status
    if "status" in station and station["status"] not in VALID_STATUSES:
        errors.append(f"  Invalid status '{station['status']}' for '{name}'")

    return errors


def validate_transmission_line(line, index):
    """Validate a planned transmission line entry."""
    errors = []
    name = line.get("name", f"Line {index}")

    # Required fields
    required = ["name", "type", "voltage", "status", "project", "coordinates"]
    for field in required:
        if field not in line:
            errors.append(f"  Missing required field '{field}' for '{name}'")

    # Validate type
    if "type" in line and line["type"] not in VALID_LINE_TYPES:
        errors.append(f"  Invalid line type '{line['type']}' for '{name}'")

    # Validate status
    if "status" in line and line["status"] not in VALID_STATUSES:
        errors.append(f"  Invalid status '{line['status']}' for '{name}'")

    # Validate coordinates
    if "coordinates" in line:
        coords = line["coordinates"]
        if not isinstance(coords, list) or len(coords) < 2:
            errors.append(f"  Line '{name}' must have at least 2 coordinate points")
        else:
            for i, point in enumerate(coords):
                if not isinstance(point, list) or len(point) != 2:
                    errors.append(f"  Invalid coordinate point {i} for '{name}'")
                else:
                    point_errors = validate_coordinates(point[0], point[1], f"{name} point {i}")
                    errors.extend(point_errors)

    return errors


def process_data(raw_data):
    """Process and enrich the raw data."""
    processed = {
        "lastUpdated": datetime.now().strftime("%Y-%m-%d"),
        "source": raw_data.get("source", "TERNA Piano di Sviluppo"),
        "sourceUrl": raw_data.get("sourceUrl", ""),
        "substations": [],
        "transmissionLines": [],
    }

    # Process substations
    for station in raw_data.get("substations", []):
        processed_station = {
            "name": station["name"],
            "lat": station["lat"],
            "lng": station["lng"],
            "voltage": station["voltage"],
            "has36kV": station.get("has36kV", False),
            "status": station["status"],
            "expectedCompletion": station.get("expectedCompletion", "TBD"),
            "project": station["project"],
            "notes": station.get("notes", ""),
        }
        processed["substations"].append(processed_station)

    # Process transmission lines
    for line in raw_data.get("transmissionLines", []):
        processed_line = {
            "name": line["name"],
            "type": line["type"],
            "voltage": line["voltage"],
            "capacity": line.get("capacity", ""),
            "length": line.get("length", ""),
            "status": line["status"],
            "expectedCompletion": line.get("expectedCompletion", "TBD"),
            "project": line["project"],
            "investment": line.get("investment", ""),
            "notes": line.get("notes", ""),
            "coordinates": line["coordinates"],
        }
        processed["transmissionLines"].append(processed_line)

    return processed


def main():
    # Paths
    script_dir = Path(__file__).parent
    project_root = script_dir.parent
    input_path = project_root / "raw_data" / "planned_infrastructure.json"
    output_path = project_root / "processed_data" / "planned-infrastructure.json"

    # Load raw data
    print(f"Loading planned infrastructure from {input_path}")
    with open(input_path, "r", encoding="utf-8") as f:
        raw_data = json.load(f)

    # Validate data
    print("\nValidating data...")
    all_errors = []

    # Validate substations
    substations = raw_data.get("substations", [])
    print(f"  Validating {len(substations)} substations...")
    for i, station in enumerate(substations):
        errors = validate_substation(station, i)
        all_errors.extend(errors)

    # Validate transmission lines
    lines = raw_data.get("transmissionLines", [])
    print(f"  Validating {len(lines)} transmission lines...")
    for i, line in enumerate(lines):
        errors = validate_transmission_line(line, i)
        all_errors.extend(errors)

    # Report errors
    if all_errors:
        print("\nValidation errors:")
        for error in all_errors:
            print(error)
        print(f"\nTotal errors: {len(all_errors)}")
    else:
        print("  All data valid!")

    # Process data
    print("\nProcessing data...")
    processed = process_data(raw_data)

    # Write output
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(processed, f, indent=2, ensure_ascii=False)

    print(f"\nWrote processed data to {output_path}")

    # Summary
    print("\nSummary:")
    print(f"  Substations: {len(processed['substations'])}")
    for station in processed['substations']:
        status_icon = {
            'construction': '[C]',
            'authorized': '[A]',
            'permitting': '[P]',
            'planned': '[?]',
        }.get(station['status'], '[?]')
        print(f"    {status_icon} {station['name']} ({station['voltage']}) - {station['project']}")

    print(f"  Transmission Lines: {len(processed['transmissionLines'])}")
    for line in processed['transmissionLines']:
        status_icon = {
            'construction': '[C]',
            'authorized': '[A]',
            'permitting': '[P]',
            'planned': '[?]',
        }.get(line['status'], '[?]')
        line_type = 'HVDC' if line['type'] == 'HVDC' else 'AC'
        print(f"    {status_icon} {line['name']} ({line_type} {line['voltage']}) - {line['project']}")


if __name__ == "__main__":
    main()
