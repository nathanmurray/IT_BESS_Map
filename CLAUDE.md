# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Italian Electricity Infrastructure Interactive Map with integrated Battery Energy Storage System (BESS) asset tracking. A static web application (Leaflet.js) with Python data processing scripts for analyzing Italian electricity transmission infrastructure and BESS projects.

## Tech Stack

- **Frontend**: Vanilla JavaScript + Leaflet.js 1.9.4 (modular JS in `js/` folder, loaded via `index.html`)
- **Data Processing**: Python 3 with pandas, requests, beautifulsoup4, pdfplumber, geopy, shapely
- **Python command**: Always use `python3` (not `python`) when running scripts
- **Data Formats**: JSON, GeoJSON
- **External APIs**: TERNA API, GME (Gestore Mercati Energetici), MASE (Ministry of Environment)

## Common Commands

### Data Processing Pipeline

```bash
# Install Python dependencies
pip install pandas requests beautifulsoup4 pdfplumber geopy shapely feedparser playwright openpyxl

# Install OCR dependencies (required for TERNA MACSE PDF parsing)
pip install pdf2image pytesseract Pillow

# System dependencies for OCR (macOS)
brew install poppler tesseract tesseract-lang

# Install Playwright browser (required for TERNA scraper)
playwright install chromium

# Fetch BESS authorization data from MASE (with regional scrapers)
python3 scripts/fetch_mase_authorizations.py --include-sicily --include-sardegna

# Or run regional scrapers individually
python3 scripts/fetch_sicily_authorizations.py
python3 scripts/fetch_sardegna_authorizations.py

# Backfill historical MASE 2022-2023 decrees (known missing authorizations)
python3 scripts/fetch_mase_historical.py                    # Add all known missing decrees
python3 scripts/fetch_mase_historical.py --year 2022        # Only 2022 decrees
python3 scripts/fetch_mase_historical.py --year 2023        # Only 2023 decrees
python3 scripts/fetch_mase_historical.py --dry-run          # Preview without saving

# Fetch substations from OpenStreetMap (132kV+)
python3 scripts/fetch_osm_substations.py

# Fetch transmission lines from OpenStreetMap (220kV+)
python3 scripts/fetch_osm_transmission.py

# Fetch TERNA capacity data (legacy - substations now from OSM)
python3 scripts/fetch_terna_data.py

# Fetch GME market data (prices, capacity market)
python3 scripts/fetch_gme_data.py

# Fetch GME Capacity Market auction data
python3 scripts/fetch_gme_cm_data.py --check-gaps

# Build contract mappings (CM, MACSE, and Toll)
python3 scripts/build_cm_mapping.py --verbose
python3 scripts/build_macse_mapping.py --verbose
python3 scripts/build_toll_mapping.py

# Fetch official TERNA MACSE auction results (OCR from PDF)
python3 scripts/fetch_terna_macse_results.py              # Download & parse PDF
python3 scripts/fetch_terna_macse_results.py --skip-ocr   # Use cached/manual data
python3 scripts/fetch_terna_macse_results.py --run-mapping  # Also run build_macse_mapping.py

# Fetch official TERNA Capacity Market auction results (OCR from PDF)
python3 scripts/fetch_terna_cm_results.py                    # Parse all years (2023-2027)
python3 scripts/fetch_terna_cm_results.py --delivery-year 2027  # Parse specific year
python3 scripts/fetch_terna_cm_results.py --dry-run          # Preview without saving
python3 scripts/fetch_terna_cm_results.py --run-mapping      # Also run build_cm_mapping.py

# Build revenue estimates for BESS assets
python3 scripts/build_revenue_estimates.py

# Fetch regional boundary GeoJSON
python3 scripts/fetch_regions_geojson.py

# Build TERNA market zone GeoJSON from regions
python3 scripts/build_zone_geojson.py

# Process planned infrastructure data
python3 scripts/build_planned_infrastructure.py

# Monitor news for new CM/toll/brownfield announcements
python3 scripts/monitor_bess_news.py --output-json

# Cross-reference brownfield sites (coal, gas, thermal) with BESS
python3 scripts/fetch_brownfield_sites.py --report
python3 scripts/fetch_brownfield_sites.py --auto-tag
python3 scripts/fetch_brownfield_sites.py --type coal  # Filter by type

# Update operational status from news-confirmed sources
python3 scripts/update_operational_status.py --dry-run  # Preview changes
python3 scripts/update_operational_status.py            # Apply changes

# Fetch TERNA grid connection requests (Accumuli - early BESS detection)
python3 scripts/fetch_terna_accumuli.py --use-sample    # Use sample data
python3 scripts/fetch_terna_accumuli.py --near-brownfield  # Show brownfield-adjacent only
python3 scripts/fetch_terna_accumuli.py --headed        # Visible browser for debugging
```

### Enhanced MASE Scraper Options

```bash
# Lower threshold to capture more projects (default: 25 MW)
python3 scripts/fetch_mase_authorizations.py --min-capacity 25

# Run all regional scrapers together
python3 scripts/fetch_mase_authorizations.py --include-sicily --include-sardegna

# Dry run to preview changes
python3 scripts/fetch_mase_authorizations.py --dry-run
```

### Running the Application

```bash
# Option 1: Open directly in browser
open index.html

# Option 2: Local dev server (recommended for development)
python3 -m http.server 8000
# Then visit http://localhost:8000
```

## Architecture

### Data Flow

```
External Sources (MASE, TERNA, GME) --> Python Scripts --> processed_data/*.json --> index.html --> Browser
```

### Directory Structure

- `index.html` - Entry point (loads CSS and JS modules)
- `js/` - Frontend JavaScript modules (see Frontend Architecture below)
- `styles/` - CSS stylesheets
- `scripts/` - Python data processing pipeline
- `processed_data/` - Generated JSON/GeoJSON consumed by frontend
- `raw_data/` - Source data files (CM contracts, planned infrastructure)

### Key Data Files

| File | Location | Contents |
|------|----------|----------|
| `bess.json` | `processed_data/` | Italian BESS assets from MASE/Sicily/Sardegna authorizations |
| `substations.json` | `processed_data/` | Italian substations (132kV+) from OpenStreetMap |
| `transmission-lines.geojson` | `processed_data/` | Italian HV transmission grid (220kV+) from OpenStreetMap |
| `zones.geojson` | `processed_data/` | TERNA market zones (6 zones) |
| `regions.geojson` | `processed_data/` | Italian regional boundaries (20 regions) |
| `market-data.json` | `processed_data/` | GME market prices and statistics |
| `planned-infrastructure.json` | `processed_data/` | TERNA Piano di Sviluppo projects |
| `terna_connections.json` | `processed_data/` | TERNA storage connection requests (Accumuli) with brownfield cross-ref |
| `cm_contracts.json` | `raw_data/` | Verified CM contract winners with match patterns |
| `macse_contracts.json` | `raw_data/` | MACSE storage auction winners (TERNA long-term contracts) |
| `toll_contracts.json` | `raw_data/` | Verified toll/offtake agreements with counterparties |
| `operational_bess.json` | `raw_data/` | News-confirmed operational BESS assets |
| `italy_coal_plants.json` | `raw_data/` | Italian coal plants for brownfield cross-reference |
| `italy_thermal_plants.json` | `raw_data/` | Gas/CCGT/thermal plants with BESS conversion potential |
| `enel_conversion_sites.json` | `raw_data/` | Enel brownfield conversion tracker (Futur-E program) |
| `regional_portals.json` | `raw_data/` | Regional VIA/SCIA portal configurations for brownfield detection |

### Frontend Architecture (js/)

Modular JavaScript using IIFE pattern, exporting to `window` namespace. Load order matters (defined in `index.html`).

**Foundation Layer:**
- `config.js` - `AppConfig`: Colors, revenue assumptions, zone multipliers, CAPEX estimates
- `state.js` - `AppState`: Global state (map instance, data stores, markers, filter state)

**Utilities Layer:**
- `utils.js` - Helper functions (formatting, distance calculations)
- `icons.js` - Leaflet marker icon factories
- `economics.js` - Revenue and investment metric calculations (`calculateRevenueEstimate`, `calculateInvestmentMetrics`)

**Core Layer:**
- `filters.js` - `Filters`: BESS filtering logic, market stats updates
- `map-init.js` - `MapInit`: Leaflet map initialization

**Map Layers:**
- `map-substations.js` - `MapSubstations.displaySubstations()`: Substation markers
- `map-bess.js` - `MapBess.displayBess()`: BESS diamond markers with popups
- `map-lines.js` - `MapLines`: Transmission line GeoJSON layer
- `map-zones.js` - `MapZones`: TERNA zone boundaries, `showZoneBessWindow()`
- `map-planned.js` - `MapPlanned`: Planned infrastructure layer

**Features:**
- `search.js` - `Search.setupSearch()`: Autocomplete for substations/BESS
- `comparison.js` - `openComparisonWindow()`: Side-by-side asset comparison
- `export.js` - `exportBessCSV()`: CSV export with full economics

**Integration:**
- `ui-controls.js` - `UIControls`: Event handlers for buttons, toggles, options panel
- `app.js` - `App.init()`: Application entry point, data loading

### Python Scripts

#### Authorization Scrapers
- `fetch_mase_authorizations.py` - Scrapes MASE for BESS approvals, extracts from decree PDFs
- `fetch_mase_historical.py` - Backfills known missing MASE 2022-2023 decrees (research-based)
- `fetch_sicily_authorizations.py` - Sicily regional portal BESS authorizations
- `fetch_sardegna_authorizations.py` - Sardegna regional portal BESS authorizations

#### Data Sources
- `fetch_osm_substations.py` - OpenStreetMap Overpass API for substations (132kV+, meter-level accuracy)
- `fetch_osm_transmission.py` - OpenStreetMap Overpass API for transmission lines (220kV+)
- `fetch_terna_data.py` - TERNA API for capacity data (legacy, substations now from OSM)
- `fetch_terna_accumuli.py` - TERNA Download Center storage connections (early BESS detection, 12-24 months before permits)
- `fetch_gme_data.py` - GME market data integration
- `fetch_gme_cm_data.py` - GME Capacity Market auction data

#### Contract Mapping
- `build_cm_mapping.py` - Matches BESS to Capacity Market contracts (improved fuzzy matching)
- `build_macse_mapping.py` - Matches BESS to MACSE storage auction contracts (TERNA 15-year)
- `build_toll_mapping.py` - Matches BESS to tolling/offtake agreements
- `fetch_terna_macse_results.py` - Fetches official TERNA MACSE auction results PDF, uses OCR to extract contract data
- `fetch_terna_cm_results.py` - Fetches official TERNA Capacity Market auction PDFs (2023-2027), extracts BESS from "Elenco Unità Nuove Autorizzate" section via OCR

#### Analysis & Processing
- `build_revenue_estimates.py` - Calculates potential BESS revenues
- `build_zone_geojson.py` - Merges regions into TERNA market zones
- `monitor_bess_news.py` - Monitors industry news for CM/toll/MACSE/brownfield announcements
- `update_operational_status.py` - Updates BESS operational status from news-confirmed sources
- `fetch_brownfield_sites.py` - Cross-references all brownfield sites (coal, gas, thermal) with BESS
- `fetch_coal_plants.py` - Legacy coal plant cross-reference (use fetch_brownfield_sites.py instead)
- `improve_bess_locations.py` - Improves BESS coordinate accuracy by matching to nearby substations
- `convert_bess_it.py` - Converts BESS data from CSV/various sources to JSON format

#### Regional Authorization Scrapers
- `fetch_regional_authorizations.py` - Generic handler for mainland regional VIA/SCIA portals
- `fetch_lazio_authorizations.py` - Lazio regional VIA/SCIA scraper
- `fetch_liguria_authorizations.py` - Liguria regional VIA/SCIA scraper
- `fetch_lombardia_authorizations.py` - Lombardia regional VIA/SCIA scraper
- `fetch_puglia_authorizations.py` - Puglia regional VIA/SCIA scraper

#### Utilities
- `validate_bess_data.py` - Validates BESS data integrity and schema compliance
- `enrich_grid_connection.py` - Enriches BESS data with nearest grid connection points

## Data Schemas

### BESS Asset Schema (bess.json)

```json
{
  "name": "string",
  "lat": "number",
  "lng": "number",
  "capacity": "number (MW)",
  "duration": "number (hours)",
  "energyMWh": "number",
  "status": "connection_requested|grid_requested|approved|construction|operational",
  "developer": "string",
  "region": "string",
  "province": "string (optional - Italian province)",
  "municipality": "string (optional - Italian municipality/comune)",
  "ternaZone": "Nord|Centro-Nord|Centro-Sud|Sud|Sicilia|Sardegna",
  "hasMacse": "boolean",
  "macseCapacityMW": "number (optional - MACSE contract capacity)",
  "macseEnergyMWh": "number (optional - MACSE contract energy)",
  "macseContractPrice": "number (optional - €/MWh/year)",
  "macseDeliveryYear": "number (optional - contract start year)",
  "hasCm": "boolean",
  "cmCapacityMW": "number (optional - CM contract capacity)",
  "cmContractPrice": "number (optional - €/MW/year)",
  "cmDeliveryYear": "number (optional - delivery year)",
  "hasToll": "boolean",
  "tollCounterparty": "string (e.g., 'EGO Energy (Shell)')",
  "tollDurationYears": "number or null",
  "tollSource": "string (URL)",
  "tollSourceDate": "string (YYYY-MM)",
  "commissioningDate": "string (year)",
  "commissionedDate": "string (actual operational date, e.g., '2023', '2024-H1')",
  "operationalSourceUrl": "string (URL confirming operational status)",
  "gridConnection": "string",
  "isBrownfield": "boolean (optional - true if built on former power plant/industrial site)",
  "brownfieldType": "coal|gas|thermal|industrial|petrochemical|unknown (optional)",
  "siteHistory": "string (optional - e.g., 'Fiume Santo coal plant (640 MW, closed 2024)')",
  "permitType": "VIA|SCIA (optional - SCIA indicates fast-track brownfield permit)",
  "constructionConfirmed": "boolean (optional - true if construction confirmed via news)",
  "constructionSource": "string (optional - URL confirming construction status)"
}
```

### Revenue Estimation Model (build_revenue_estimates.py)

```
Annual Revenue = CM + MACSE + Toll + MSD + Arbitrage
- CM Price: 47,000 EUR/MW/year
- MACSE Price: 13,000 EUR/MWh/year
- Toll Revenue: 80% of MACSE equivalent (if applicable)
- MSD: 15,000 EUR/MW/year × 50% capture × zone multiplier
- Arbitrage: 8,000 EUR/MW/year × 35% capture × zone multiplier
```

### Zone Revenue Multipliers

| Zone | Multiplier | Rationale |
|------|------------|-----------|
| Nord | 0.92x | Competitive, lower spreads |
| Centro-Nord | 0.95x | Moderate competition |
| Centro-Sud | 1.00x | Baseline |
| Sud | 1.05x | Higher prices |
| Sicilia | 1.15x | Island premium, congestion |
| Sardegna | 1.12x | Island premium |

### CAPEX Estimates by Duration

| Duration | CAPEX (EUR/MW) |
|----------|----------------|
| 2h | €400,000 |
| 4h | €560,000 |
| 6h+ | €720,000 |

### Financial Assumptions

- Operating costs: €8,000/MW/year
- Degradation: 2.5%/year
- Discount rate: 8%
- Project life: 20 years

## Domain Knowledge

### TERNA Market Zones

Italy is divided into 6 electricity market zones:
- **Nord**: Piemonte, Valle d'Aosta, Lombardia, Trentino-Alto Adige, Veneto, Friuli-VG, Liguria, Emilia-Romagna
- **Centro-Nord**: Toscana, Umbria, Marche
- **Centro-Sud**: Lazio, Abruzzo, Molise
- **Sud**: Campania, Puglia, Basilicata, Calabria
- **Sicilia**: Sicilia
- **Sardegna**: Sardegna

### Coordinate Validation (Italy bounds)

- Latitude: 35.5°N to 47.5°N
- Longitude: 6.5°E to 18.5°E

## Data Integration Notes

- **Substations (OSM)**: Fetched from OpenStreetMap Overpass API for 132kV+ substations (~4,300 total). Provides meter-level accuracy vs previous city-center approximations. Includes voltage levels, operators (TERNA, E-Distribuzione, RFI, etc.), and OSM IDs. Attribution required: "© OpenStreetMap contributors" (ODbL license).
- **Transmission Lines (OSM)**: Fetched from OpenStreetMap Overpass API for 220kV+ lines. Data includes full route geometry with actual pylon/waypoint locations. Attribution required: "© OpenStreetMap contributors" (ODbL license).
- **MASE Scraping**: Extracts project details from decree PDFs, geocodes municipalities
- **Sicily Portal**: Separate regional permitting process from MASE national
- **Sardegna Portal**: Autonomous region with separate permitting (captured via regional scraper)
- **Capacity Market**: Matches via project name/developer fuzzy matching with 10% capacity tolerance
- **Toll Contracts**: Tracked separately in `toll_contracts.json`, matched via developer patterns
- **Geocoding**: Uses geopy with `scripts/italian_municipalities.json` as fallback
- **Operational Status**: Tracked via news-confirmed sources in `raw_data/operational_bess.json`, updated by `update_operational_status.py`
- **Brownfield Sites**: BESS at former power plants/industrial sites tracked with `isBrownfield`, `brownfieldType`, `siteHistory` fields

## Brownfield Site Tracking

### Why Brownfield Matters
Brownfield sites (former coal plants, gas plants, industrial zones) bypass MASE VIA process because they have existing permits and grid connections. These projects use SCIA declarations instead of full environmental assessments.

### Currently Tracked Brownfield BESS (13 confirmed)

| Project | Capacity | Site Type | Site History |
|---------|----------|-----------|--------------|
| Brindisi 3 | 574 MW | coal | Brindisi Sud coal plant (MACSE awarded) |
| Priolo Bess | 130 MW | gas | Priolo Gargallo CCGT area |
| WeBess Priolo | 101 MW | gas | Priolo Gargallo CCGT area |
| Sulcis Storage Hub | 100 MW | coal | Sulcis (Portovesme) coal plant |
| Constantine Storage Priolo | 87.5 MW | gas | Priolo Gargallo CCGT area |
| EP Fiume Santo | 85 MW | coal | Fiume Santo coal plant |
| EP Ferrara BESS | 85 MW | industrial | Ferrara Energy Center |
| La Casella BESS | 70 MW | gas | La Casella gas plant |
| Ottana Energy Storage | 60 MW | petrochemical | Ottana petrochemical plant |
| Santeramo in Colle BESS | 54.4 MW | thermal | Thermal plant site |
| Brindisi A2A BESS | 50 MW | coal | Brindisi coal complex |
| EP BESS Fiume Santo 2 | 44 MW | coal | Fiume Santo coal plant |
| Central EP Tavazzano | 31 MW | thermal | Tavazzano thermal plant |

### Brownfield Cross-Reference

```bash
# Show all brownfield sites report (coal, gas, thermal)
python3 scripts/fetch_brownfield_sites.py --report

# Auto-tag matched BESS assets as brownfield
python3 scripts/fetch_brownfield_sites.py --auto-tag --verbose

# Filter by brownfield type
python3 scripts/fetch_brownfield_sites.py --type coal
python3 scripts/fetch_brownfield_sites.py --type gas
```

The script cross-references multiple brownfield databases with BESS pipeline:
- `italy_coal_plants.json` - Coal plants (9 sites)
- `italy_thermal_plants.json` - Gas/CCGT/thermal plants (19 sites)
- `enel_conversion_sites.json` - Enel Futur-E conversion sites

Matching strategies:
1. Proximity matching (within 5km of plant coordinates)
2. Name/keyword matching in BESS notes and grid connection fields

### Unlinked Coal Plants (Potential BESS Sites)
Coal plants closing without announced BESS (good grid connections available):
- Civitavecchia (1980 MW, 380kV) - Lazio, Centro-Sud zone - likely MACSE winner
- La Spezia (1280 MW, 380kV) - Liguria, Nord zone - likely MACSE winner
- Fusina (976 MW, 380kV) - Veneto, Nord zone - possible MACSE
- Monfalcone (336 MW, 220kV) - Friuli-VG, Nord zone
- Vado Ligure (660 MW, 380kV) - Liguria, Nord zone

### News Monitoring for Brownfield
The `monitor_bess_news.py` script detects brownfield keywords:
- English: brownfield, conversion, decommissioned, former plant, repowering
- Italian: riconversione, dismesso, ex centrale, area industriale
- SCIA-related: scia, fast-track permit, brownfield permit
- MACSE-related: macse, storage auction, asta stoccaggio

## TERNA Grid Connection Tracking (Early Detection)

### Why Grid Connections Matter
TERNA grid connection requests provide **12-24 months early warning** of BESS projects before permits are issued. Projects must apply for grid connection capacity before obtaining environmental permits.

### TERNA Download Center (Accumuli)
Data source: `https://dati.terna.it/download-center#/connessioni/accumuli`

The script uses Playwright browser automation to:
1. Navigate to TERNA Download Center SPA
2. Accept cookies and dismiss welcome modal
3. Download the Excel export with aggregate regional data
4. Parse and enrich with brownfield cross-reference

**Data characteristics:** Aggregate regional data showing total connection request pipeline (not individual projects). Example: Puglia has 83+ GW of standalone BESS connection requests.

Storage types tracked:
| Italian | English | Priority |
|---------|---------|----------|
| Accumulo stand-alone | Standalone BESS | High |
| Integrato a solare | Solar + Storage | Medium |
| Integrato a eolico | Wind + Storage | Medium |
| Pompaggio puro | Pumped hydro | Low (not battery) |

**Dependencies:**
```bash
pip install playwright pandas openpyxl
playwright install chromium
```

### Cross-Reference with Brownfield Sites
The `fetch_terna_accumuli.py` script automatically cross-references grid connection requests with brownfield sites using **strict classification**:

- **near_brownfield**: Within 5km of any power plant (informational only)
- **is_brownfield**: <1km distance AND plant is closing/closed (high confidence)

Only `is_brownfield=true` projects are tagged as brownfield when added to BESS database.

```bash
# Fetch connections and show brownfield analysis
python3 scripts/fetch_terna_accumuli.py --use-sample --verbose

# Filter to connections near brownfield sites only
python3 scripts/fetch_terna_accumuli.py --near-brownfield

# Add connections to BESS database as early-stage projects
python3 scripts/fetch_terna_accumuli.py --add-to-bess --dry-run  # Preview
python3 scripts/fetch_terna_accumuli.py --add-to-bess            # Add to bess.json

# Filter by region
python3 scripts/fetch_terna_accumuli.py --region lazio
```

### Output Schema (terna_connections.json)

```json
{
  "region": "Lazio",
  "province": "RM",
  "municipality": "Civitavecchia",
  "capacity_mw": 400,
  "storage_type": "standalone",
  "voltage": "380kV",
  "status": "pending",
  "ternaZone": "Centro-Sud",
  "near_brownfield": true,
  "is_brownfield": true,
  "nearest_plant": {
    "name": "Civitavecchia (Torrevaldaliga Nord)",
    "distance_km": 0.24,
    "type": "coal",
    "capacity_mw": 1980,
    "status": "closing",
    "is_brownfield": true,
    "brownfield_reason": "On-site (0.2km) at closing plant - true brownfield"
  }
}
```

### Adding to BESS Database

Use `--add-to-bess` to grow your BESS pipeline with early-stage projects:

```bash
python3 scripts/fetch_terna_accumuli.py --use-sample --add-to-bess --dry-run
```

Projects are added with:
- `status: "connection_requested"` (earliest stage)
- `isBrownfield: true` only if strict criteria met
- Deduplication against existing BESS entries (2km + 20% capacity match)

### Detection Timeline

```
EARLIEST ────────────────────────────────────────────────────────► LATEST

TERNA Grid      Regional SCIA    MASE VIA        MACSE/CM
Connection      Filing           Decree          Award
(12-24 mo)      (3-6 mo)         (permit)        (contracted)
    │               │                │               │
    ▼               ▼                ▼               ▼
   NEW            PARTIAL          FULL            FULL
 TRACKED         (Sicily/         TRACKED         TRACKED
 (accumuli)      Sardegna)
```

## Regional Authorization Scraping

### Why Regional Portals Matter
Brownfield BESS projects (at former power plants) often use SCIA permits or regional VIA instead of national MASE authorization. This bypasses the main detection method. Regional scrapers capture these fast-track permits.

### Regional Portal Configuration
Portal URLs and scraping status tracked in `raw_data/regional_portals.json`. Each portal has:
- VIA portal URL (environmental assessments)
- SCIA portal URL (fast-track permits for brownfield)
- Priority level based on brownfield potential

### High-Priority Regions (brownfield potential)
| Region | Zone | Brownfield Sites | Expected MW |
|--------|------|------------------|-------------|
| Lazio | Centro-Sud | Civitavecchia | 400 |
| Liguria | Nord | La Spezia, Vado Ligure | 470 |
| Veneto | Nord | Fusina (Porto Marghera) | 250 |
| Lombardia | Nord | Tavazzano, Turbigo, Sermide | 300 |
| Puglia | Sud | Brindisi extensions | 200 |
| Friuli-VG | Nord | Monfalcone | 100 |

### Usage
```bash
# Scrape all priority regions
python3 scripts/fetch_regional_authorizations.py --priority

# Specific region
python3 scripts/fetch_regional_authorizations.py --region lazio

# All 18 mainland regions
python3 scripts/fetch_regional_authorizations.py --all-regions

# Preview changes
python3 scripts/fetch_regional_authorizations.py --dry-run --verbose
```

Note: Sicily and Sardegna have dedicated scrapers (`fetch_sicily_authorizations.py`, `fetch_sardegna_authorizations.py`) already implemented.

## Finding Additional CM/Toll Contracts

### Primary News Sources
- ESS-News Italy: `ess-news.com/tags/italy`
- Energy Storage News: `energy-storage.news/regions/europe/italy`
- PV Magazine Italia: `pv-magazine.it/category/storage`
- Timera Energy: `timera-energy.com/blog` (CM auction analysis)

### Developers to Monitor
- EP Produzione / EPH (major CM winner)
- Aer Soléir (Rondissone project)
- Enel / Enel X / Enel Green Power
- Zelestra (BKW toll deal)
- Greenvolt / V-Ridium
- MYT Energy / Mytilineos / Metlen
- EDPR, RWE, Statkraft

### Toll Counterparties
- EGO Energy (Shell) - active in Italy
- BKW (Switzerland)
- Statkraft, Axpo, Engie, RWE

### Search Keywords
- CM: "capacity market Italy battery", "mercato capacità accumulo"
- Toll: "tolling agreement Italy storage", "fixed toll BESS"

### Running the News Monitor
```bash
python3 scripts/monitor_bess_news.py --output-json
```

## Code Patterns

- All Python scripts use `SCRIPT_DIR` and `PROJECT_ROOT` for cross-platform path handling
- Assets track both machine status (`status`) and human-readable `statusFull`
- All processed data includes `lastUpdated` timestamp

## Performance Considerations

- All filtering is client-side (BESS data loaded into memory)
- Zone boundaries lazy-loaded on first toggle due to file size
- Marker sizes scale dynamically with zoom level

## Economic Assessment Features

### Zone Economics Panel
Click on a market zone (with zones enabled) to open the zone detail window, which displays:
- Day-ahead average price and peak/offpeak spread
- Zone revenue multiplier
- Total pipeline capacity and estimated zone revenue
- Estimated zone CAPEX

### Asset Comparison Mode
Select multiple BESS assets for side-by-side comparison:
1. **From Map**: Click a BESS marker, then click "Add to Compare" in the popup
2. **From Zone Window**: Check the compare boxes next to assets, then click "Compare Selected"

Comparison view shows:
- Technical specs (capacity, duration, energy)
- Contract status (CM, MACSE, Toll)
- Revenue breakdown (contracted vs merchant)
- Investment metrics (CAPEX, payback, net cash flow)

### CSV Export
Export filtered BESS data with full economic analysis:
- Click "Export CSV" button in the main controls
- Or use "Export Zone CSV" from zone detail windows
- Includes all revenue streams, contracted %, CAPEX, and payback calculations
