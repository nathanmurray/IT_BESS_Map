#!/usr/bin/env python3
"""
Monitor industry news sources for Italian BESS CM and toll contract announcements.

Sources monitored:
- ESS-News (ess-news.com/tags/italy)
- Energy Storage News (energy-storage.news)
- PV Magazine Italia (pv-magazine.it)
- Recharge News (rechargenews.com)
- Developer websites (when available)

This script:
1. Fetches latest articles from news sources
2. Filters for Italy BESS, CM, toll keywords
3. Extracts project details and announcements
4. Outputs potential new contracts/projects to add

Requirements:
    pip install requests beautifulsoup4 feedparser

Usage:
    python scripts/monitor_bess_news.py
    python scripts/monitor_bess_news.py --output-json  # Save to JSON
    python scripts/monitor_bess_news.py --since 2025-01-01  # Filter by date
"""

import json
import os
import sys
import argparse
import re
from datetime import datetime, timedelta
from pathlib import Path

# Path configuration
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.join(SCRIPT_DIR, '..')
RAW_DATA_DIR = os.path.join(PROJECT_ROOT, 'raw_data')
PROCESSED_DATA_DIR = os.path.join(PROJECT_ROOT, 'processed_data')

# Ensure directories exist
os.makedirs(RAW_DATA_DIR, exist_ok=True)

try:
    import requests
except ImportError:
    print("ERROR: requests package required. Install with: pip install requests")
    sys.exit(1)

try:
    from bs4 import BeautifulSoup
except ImportError:
    BeautifulSoup = None
    print("WARNING: beautifulsoup4 not installed. Web scraping limited.")

try:
    import feedparser
except ImportError:
    feedparser = None
    print("WARNING: feedparser not installed. RSS parsing limited.")
    print("Install with: pip install feedparser")


# News sources configuration
NEWS_SOURCES = {
    'ess_news': {
        'name': 'ESS-News',
        'url': 'https://www.ess-news.com/tags/italy/',
        'rss': None,  # No RSS available
        'type': 'scrape',
        'priority': 'high',
    },
    'energy_storage_news': {
        'name': 'Energy Storage News',
        'url': 'https://www.energy-storage.news/regions/europe/italy/',
        'rss': 'https://www.energy-storage.news/feed/',
        'type': 'rss',
        'priority': 'high',
    },
    'pv_magazine_it': {
        'name': 'PV Magazine Italia',
        'url': 'https://www.pv-magazine.it/category/storage/',
        'rss': 'https://www.pv-magazine.it/feed/',
        'type': 'rss',
        'priority': 'medium',
    },
    'recharge_news': {
        'name': 'Recharge News',
        'url': 'https://www.rechargenews.com/',
        'rss': None,
        'type': 'scrape',
        'priority': 'medium',
    },
    # New sources for MACSE and Enel tracking
    'enel_press': {
        'name': 'Enel Press Releases',
        'url': 'https://www.enel.com/media/explore/search-press-releases',
        'rss': None,
        'type': 'scrape',
        'priority': 'high',
        'keywords': ['storage', 'battery', 'BESS', 'accumulo', 'coal', 'brownfield'],
    },
    'enel_investors': {
        'name': 'Enel Investor Relations',
        'url': 'https://www.enel.com/investors/',
        'rss': None,
        'type': 'scrape',
        'priority': 'high',
        'keywords': ['storage', 'MW', 'GW', 'capacity'],
    },
    'terna_macse': {
        'name': 'TERNA MACSE',
        'url': 'https://www.terna.it/it/sistema-elettrico/mercato-capacita-stoccaggio',
        'rss': None,
        'type': 'scrape',
        'priority': 'high',
        'keywords': ['MACSE', 'stoccaggio', 'asta', 'auction'],
    },
    'timera_energy': {
        'name': 'Timera Energy Blog',
        'url': 'https://timera-energy.com/blog/',
        'rss': None,
        'type': 'scrape',
        'priority': 'medium',
        'keywords': ['Italy', 'capacity market', 'BESS', 'storage'],
    },
}

# Developer websites to monitor
DEVELOPER_SITES = {
    'aer_soleir': {
        'name': 'Aer Soléir',
        'url': 'https://aersoleir.com/',
        'news_path': '/news/',
    },
    'zelestra': {
        'name': 'Zelestra',
        'url': 'https://zelestra.com/',
        'news_path': '/news/',
    },
    'greenvolt': {
        'name': 'Greenvolt',
        'url': 'https://greenvolt.com/',
        'news_path': '/news/',
    },
    'enel': {
        'name': 'Enel',
        'url': 'https://www.enel.com/',
        'news_path': '/investors/',
    },
}

# Keywords for filtering relevant articles
ITALY_KEYWORDS = ['italy', 'italian', 'italia', 'italiano']
BESS_KEYWORDS = ['battery', 'bess', 'storage', 'accumulo', 'batteria']
CM_KEYWORDS = ['capacity market', 'mercato capacità', 'cm contract', 'cm auction', 'capacity auction']
TOLL_KEYWORDS = ['toll', 'tolling', 'offtake', 'merchant', 'ppa', 'power purchase']
MACSE_KEYWORDS = [
    'macse', 'storage auction', 'asta stoccaggio',
    'meccanismo approvvigionamento', 'storage capacity mechanism',
    'terna storage', 'long-term storage', 'stoccaggio lungo termine',
    '15-year storage', '15 year contract'
]

# Enel-specific keywords for IR monitoring
ENEL_IR_KEYWORDS = [
    # Futur-E program (brownfield conversion)
    'futur-e', 'future', 'futur e', 'futur-e program', 'futur-e programme',
    # Strategic plan storage targets
    '3 gw storage', '3gw storage', 'storage target', 'storage capacity target',
    'battery strategy', 'storage strategy', 'strategia accumulo',
    # Earnings/quarterly keywords
    'quarterly results', 'earnings call', 'capital markets day', 'cmd',
    'strategic plan', 'piano strategico', 'business plan',
    # Coal phase-out / conversion
    'coal phase-out', 'coal phase out', 'decarbonization', 'decarbonizzazione',
    'plant conversion', 'site conversion', 'reconversion', 'riconversione',
    # Specific sites (Enel coal plants)
    'torrevaldaliga', 'civitavecchia bess', 'la spezia bess', 'fusina bess',
    'brindisi storage', 'federico ii', 'cerano storage',
    # Investment/capacity announcements
    'mw battery', 'mw storage', 'gwh battery', 'gwh storage',
    'storage investment', 'battery investment', 'accumulo investimento',
]

# Earnings/Financial reporting keywords
EARNINGS_KEYWORDS = [
    'quarterly results', 'q1 results', 'q2 results', 'q3 results', 'q4 results',
    'half year', 'h1 results', 'h2 results', 'full year', 'annual results',
    'earnings call', 'earnings presentation', 'investor presentation',
    'capital markets day', 'cmd', 'strategy update', 'strategic plan',
    'guidance', 'outlook', 'forecast', 'target',
]

# SCIA/fast-track permit keywords
SCIA_KEYWORDS = [
    'scia', 'fast-track permit', 'brownfield permit', 'fast track',
    'segnalazione certificata', 'simplified permit', 'procedura semplificata',
    'existing permit', 'permit-ready', 'shovel-ready'
]

# Conversion/site repurposing keywords
CONVERSION_KEYWORDS = [
    'plant conversion', 'site conversion', 'futur-e', 'future',
    'coal-to-battery', 'power plant conversion', 'repurposing',
    'decommissioned', 'closure', 'phase-out', 'phase out',
    'riconversione', 'dismissione', 'chiusura'
]

# Brownfield site keywords (coal/gas plant conversions, industrial sites)
BROWNFIELD_KEYWORDS = [
    # English
    'brownfield', 'conversion', 'converted', 'decommissioned',
    'former power plant', 'former coal', 'former thermal', 'former gas',
    'repowering', 'repurposed', 'industrial site', 'industrial zone',
    'coal plant', 'thermal plant', 'power station site', 'plant site',
    'energy park', 'coal-to-battery', 'plant conversion',
    # Italian
    'riconversione', 'dismesso', 'ex centrale', 'ex impianto',
    'area industriale', 'zona industriale', 'sito industriale',
    'centrale a carbone', 'centrale termoelettrica', 'polo energetico',
    # Specific Italian plant names (for detection)
    'brindisi', 'fiume santo', 'civitavecchia', 'la spezia',
    'fusina', 'monfalcone', 'sulcis', 'portovesme', 'vado ligure',
    'tavazzano', 'la casella', 'ottana', 'ferrara'
]


def fetch_page(url: str) -> str:
    """Fetch a web page with proper headers."""
    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (compatible; Italy-BESS-Tracker/1.0)',
            'Accept-Language': 'en-US,en;q=0.9,it;q=0.8'
        }
        response = requests.get(url, headers=headers, timeout=30)
        response.raise_for_status()
        return response.text
    except requests.exceptions.RequestException as e:
        print(f"  Error fetching {url}: {e}")
        return None


def parse_rss_feed(feed_url: str) -> list:
    """Parse an RSS feed and return article entries."""
    articles = []

    if feedparser is None:
        return articles

    try:
        feed = feedparser.parse(feed_url)

        for entry in feed.entries[:20]:  # Limit to recent entries
            articles.append({
                'title': entry.get('title', ''),
                'link': entry.get('link', ''),
                'published': entry.get('published', ''),
                'summary': entry.get('summary', ''),
            })

    except Exception as e:
        print(f"  Error parsing RSS {feed_url}: {e}")

    return articles


def scrape_ess_news() -> list:
    """Scrape ESS-News Italy tag page."""
    articles = []

    if BeautifulSoup is None:
        return articles

    html = fetch_page(NEWS_SOURCES['ess_news']['url'])
    if not html:
        return articles

    soup = BeautifulSoup(html, 'html.parser')

    # ESS-News uses article cards
    for article in soup.find_all('article')[:15]:
        title_elem = article.find('h2') or article.find('h3')
        link_elem = article.find('a', href=True)

        if title_elem and link_elem:
            articles.append({
                'title': title_elem.get_text().strip(),
                'link': link_elem['href'],
                'source': 'ESS-News',
            })

    return articles


def scrape_generic_news_page(url: str, source_name: str) -> list:
    """Generic scraper for news pages."""
    articles = []

    if BeautifulSoup is None:
        return articles

    html = fetch_page(url)
    if not html:
        return articles

    soup = BeautifulSoup(html, 'html.parser')

    # Look for common article patterns
    for article in soup.find_all(['article', 'div'], class_=re.compile(r'post|article|news|entry'))[:15]:
        title_elem = article.find(['h2', 'h3', 'h4'])
        link_elem = article.find('a', href=True)

        if title_elem and link_elem:
            articles.append({
                'title': title_elem.get_text().strip(),
                'link': link_elem['href'],
                'source': source_name,
            })

    return articles


def is_relevant_article(article: dict) -> dict:
    """
    Check if an article is relevant to Italian BESS, CM, toll, MACSE contracts, or brownfield sites.

    Returns dict with relevance scores and matched keywords.
    """
    text = (article.get('title', '') + ' ' + article.get('summary', '')).lower()

    result = {
        'is_italy': any(kw in text for kw in ITALY_KEYWORDS),
        'is_bess': any(kw in text for kw in BESS_KEYWORDS),
        'is_cm': any(kw in text for kw in CM_KEYWORDS),
        'is_toll': any(kw in text for kw in TOLL_KEYWORDS),
        'is_macse': any(kw in text for kw in MACSE_KEYWORDS),
        'is_brownfield': any(kw in text for kw in BROWNFIELD_KEYWORDS),
        'is_scia': any(kw in text for kw in SCIA_KEYWORDS),
        'is_conversion': any(kw in text for kw in CONVERSION_KEYWORDS),
        'is_enel': 'enel' in text,
        'is_enel_ir': any(kw in text for kw in ENEL_IR_KEYWORDS),
        'is_earnings': any(kw in text for kw in EARNINGS_KEYWORDS),
        'matched_keywords': [],
        'brownfield_keywords': [],
        'macse_keywords': [],
        'scia_keywords': [],
        'enel_ir_keywords': [],
    }

    # Collect matched keywords by category
    for kw in CM_KEYWORDS + TOLL_KEYWORDS:
        if kw in text:
            result['matched_keywords'].append(kw)

    for kw in MACSE_KEYWORDS:
        if kw in text:
            result['macse_keywords'].append(kw)

    for kw in BROWNFIELD_KEYWORDS:
        if kw in text:
            result['brownfield_keywords'].append(kw)

    for kw in SCIA_KEYWORDS:
        if kw in text:
            result['scia_keywords'].append(kw)

    for kw in ENEL_IR_KEYWORDS:
        if kw in text:
            result['enel_ir_keywords'].append(kw)

    # Calculate relevance score
    score = 0
    if result['is_italy']:
        score += 2
    if result['is_bess']:
        score += 2
    if result['is_cm']:
        score += 3
    if result['is_toll']:
        score += 3
    if result['is_macse']:
        score += 4  # MACSE is high priority
    if result['is_brownfield']:
        score += 2
    if result['is_scia']:
        score += 2  # SCIA indicates brownfield fast-track
    if result['is_conversion']:
        score += 2  # Conversion news is relevant
    if result['is_enel']:
        score += 1  # Enel mention adds slight relevance
    if result['is_enel_ir']:
        score += 3  # Enel IR keywords are high priority for early detection
    if result['is_earnings'] and result['is_enel']:
        score += 2  # Enel earnings reports may contain storage updates

    result['score'] = score
    result['is_relevant'] = (result['is_italy'] or 'europe' in text) and result['is_bess'] and score >= 4

    return result


def extract_project_details(article: dict) -> dict:
    """
    Extract project details from article title/summary.

    Returns dict with extracted fields.
    """
    text = article.get('title', '') + ' ' + article.get('summary', '')

    details = {
        'capacity_mw': None,
        'developer': None,
        'counterparty': None,
        'contract_type': None,
        'brownfield_type': None,
        'brownfield_site': None,
    }

    # Extract capacity (e.g., "250 MW", "100MW")
    capacity_match = re.search(r'(\d+(?:[.,]\d+)?)\s*MW', text, re.IGNORECASE)
    if capacity_match:
        details['capacity_mw'] = float(capacity_match.group(1).replace(',', '.'))

    # Extract common developer names
    developers = [
        'Aer Soléir', 'Aer Soleir', 'Zelestra', 'Enel', 'Edison', 'A2A',
        'EP Produzione', 'Greenvolt', 'RWE', 'Statkraft', 'Neoen',
        'EDPR', 'X-Elio', 'Cero Generation', 'Mytilineos', 'Metlen'
    ]
    for dev in developers:
        if dev.lower() in text.lower():
            details['developer'] = dev
            break

    # Extract counterparties for toll deals
    counterparties = ['Shell', 'EGO Energy', 'BKW', 'Statkraft', 'Axpo', 'Engie', 'RWE']
    for cp in counterparties:
        if cp.lower() in text.lower():
            details['counterparty'] = cp
            break

    # Determine contract type
    text_lower = text.lower()
    if any(kw in text_lower for kw in ['capacity market', 'cm auction', 'cm contract']):
        details['contract_type'] = 'CM'
    elif any(kw in text_lower for kw in ['toll', 'tolling']):
        details['contract_type'] = 'TOLL'
    elif 'macse' in text_lower:
        details['contract_type'] = 'MACSE'

    # Extract brownfield site type
    if any(kw in text_lower for kw in ['coal', 'carbone']):
        details['brownfield_type'] = 'coal'
    elif any(kw in text_lower for kw in ['gas', 'ccgt', 'combined cycle']):
        details['brownfield_type'] = 'gas'
    elif any(kw in text_lower for kw in ['thermal', 'termoelettrica']):
        details['brownfield_type'] = 'thermal'
    elif any(kw in text_lower for kw in ['industrial', 'industriale', 'petrochemical']):
        details['brownfield_type'] = 'industrial'
    elif any(kw in text_lower for kw in BROWNFIELD_KEYWORDS[:15]):  # Generic brownfield
        details['brownfield_type'] = 'unknown'

    # Extract specific site names
    italian_sites = {
        'brindisi': 'Brindisi Sud',
        'fiume santo': 'Fiume Santo',
        'civitavecchia': 'Civitavecchia (Torrevaldaliga)',
        'la spezia': 'La Spezia',
        'fusina': 'Fusina',
        'monfalcone': 'Monfalcone',
        'sulcis': 'Sulcis (Portovesme)',
        'portovesme': 'Sulcis (Portovesme)',
        'vado ligure': 'Vado Ligure',
        'tavazzano': 'Tavazzano e Montanaso',
        'la casella': 'La Casella',
        'ottana': 'Ottana',
        'ferrara': 'Ferrara',
    }
    for site_key, site_name in italian_sites.items():
        if site_key in text_lower:
            details['brownfield_site'] = site_name
            break

    return details


def fetch_all_news(since_date: datetime = None) -> list:
    """
    Fetch news from all configured sources.

    Returns list of relevant articles.
    """
    all_articles = []

    print("Fetching news from sources...")

    # ESS-News (scrape)
    print(f"\n  {NEWS_SOURCES['ess_news']['name']}...")
    articles = scrape_ess_news()
    print(f"    Found {len(articles)} articles")
    all_articles.extend(articles)

    # RSS feeds
    for source_id, source in NEWS_SOURCES.items():
        if source.get('rss'):
            print(f"\n  {source['name']} (RSS)...")
            articles = parse_rss_feed(source['rss'])
            for a in articles:
                a['source'] = source['name']
            print(f"    Found {len(articles)} articles")
            all_articles.extend(articles)

    # Filter for relevance
    relevant = []
    for article in all_articles:
        relevance = is_relevant_article(article)
        if relevance['is_relevant']:
            article['relevance'] = relevance
            article['details'] = extract_project_details(article)
            relevant.append(article)

    return relevant


def load_existing_contracts():
    """Load existing CM and toll contracts for comparison."""
    existing = {'cm': [], 'toll': []}

    # Load CM contracts
    cm_path = Path(RAW_DATA_DIR) / 'cm_contracts.json'
    if cm_path.exists():
        with open(cm_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
            existing['cm'] = data.get('contracts', [])

    # Load toll contracts
    toll_path = Path(RAW_DATA_DIR) / 'toll_contracts.json'
    if toll_path.exists():
        with open(toll_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
            existing['toll'] = data.get('contracts', [])

    return existing


def main():
    parser = argparse.ArgumentParser(description='Monitor BESS news for Italy')
    parser.add_argument('--output-json', action='store_true',
                        help='Save results to JSON file')
    parser.add_argument('--since', type=str,
                        help='Only show articles since date (YYYY-MM-DD)')
    parser.add_argument('--verbose', '-v', action='store_true',
                        help='Show all articles, not just relevant ones')
    args = parser.parse_args()

    print("=" * 60)
    print("Italian BESS News Monitor")
    print("=" * 60)

    # Parse since date if provided
    since_date = None
    if args.since:
        try:
            since_date = datetime.strptime(args.since, '%Y-%m-%d')
            print(f"\nFiltering for articles since {args.since}")
        except ValueError:
            print(f"Invalid date format: {args.since}")

    # Fetch news
    relevant_articles = fetch_all_news(since_date)

    print(f"\n{'=' * 60}")
    print(f"RELEVANT ARTICLES: {len(relevant_articles)}")
    print("=" * 60)

    # Group by contract type and brownfield status
    cm_articles = []
    toll_articles = []
    macse_articles = []
    brownfield_articles = []
    enel_articles = []
    enel_ir_articles = []  # Enel IR-specific (earnings, strategic plan, Futur-E)
    other_articles = []

    for article in relevant_articles:
        contract_type = article.get('details', {}).get('contract_type')
        relevance = article.get('relevance', {})
        is_brownfield = relevance.get('is_brownfield', False)
        is_macse = relevance.get('is_macse', False)
        is_enel = relevance.get('is_enel', False)
        is_enel_ir = relevance.get('is_enel_ir', False)
        is_earnings = relevance.get('is_earnings', False)

        if contract_type == 'CM':
            cm_articles.append(article)
        elif contract_type == 'TOLL':
            toll_articles.append(article)
        elif contract_type == 'MACSE' or is_macse:
            macse_articles.append(article)

        # Also track brownfield and Enel articles separately
        if is_brownfield:
            brownfield_articles.append(article)
        if is_enel:
            enel_articles.append(article)
        # Track Enel IR-specific articles (strategic plans, earnings, Futur-E)
        if (is_enel_ir or is_earnings) and is_enel:
            enel_ir_articles.append(article)
        if contract_type not in ('CM', 'TOLL', 'MACSE') and not is_macse:
            other_articles.append(article)

    # Display results
    if cm_articles:
        print(f"\n--- CM Contract Announcements ({len(cm_articles)}) ---")
        for a in cm_articles:
            print(f"\n  [{a.get('source', 'Unknown')}]")
            print(f"  Title: {a['title'][:80]}...")
            print(f"  Link: {a.get('link', 'N/A')}")
            details = a.get('details', {})
            if details.get('capacity_mw'):
                print(f"  Capacity: {details['capacity_mw']} MW")
            if details.get('developer'):
                print(f"  Developer: {details['developer']}")

    if toll_articles:
        print(f"\n--- Toll Contract Announcements ({len(toll_articles)}) ---")
        for a in toll_articles:
            print(f"\n  [{a.get('source', 'Unknown')}]")
            print(f"  Title: {a['title'][:80]}...")
            print(f"  Link: {a.get('link', 'N/A')}")
            details = a.get('details', {})
            if details.get('counterparty'):
                print(f"  Counterparty: {details['counterparty']}")
            if details.get('developer'):
                print(f"  Developer: {details['developer']}")

    if macse_articles:
        print(f"\n--- MACSE Storage Auction Articles ({len(macse_articles)}) ---")
        for a in macse_articles:
            print(f"\n  [{a.get('source', 'Unknown')}]")
            print(f"  Title: {a['title'][:80]}...")
            print(f"  Link: {a.get('link', 'N/A')}")
            details = a.get('details', {})
            relevance = a.get('relevance', {})
            if details.get('capacity_mw'):
                print(f"  Capacity: {details['capacity_mw']} MW")
            if details.get('developer'):
                print(f"  Developer: {details['developer']}")
            if relevance.get('macse_keywords'):
                print(f"  MACSE keywords: {', '.join(relevance['macse_keywords'][:3])}")

    # Enel IR articles (strategic plans, earnings, Futur-E) - HIGH PRIORITY for early detection
    if enel_ir_articles:
        print(f"\n--- Enel IR / Strategic Articles ({len(enel_ir_articles)}) [HIGH PRIORITY] ---")
        for a in enel_ir_articles[:10]:
            print(f"\n  [{a.get('source', 'Unknown')}]")
            print(f"  Title: {a['title'][:80]}...")
            print(f"  Link: {a.get('link', 'N/A')}")
            relevance = a.get('relevance', {})
            details = a.get('details', {})
            if relevance.get('enel_ir_keywords'):
                print(f"  IR Keywords: {', '.join(relevance['enel_ir_keywords'][:5])}")
            if details.get('capacity_mw'):
                print(f"  Capacity: {details['capacity_mw']} MW")
            if details.get('brownfield_site'):
                print(f"  Site: {details['brownfield_site']}")

    if enel_articles and len(enel_articles) > 0:
        # Only show unique Enel articles not already shown
        shown_articles = cm_articles + toll_articles + macse_articles + brownfield_articles + enel_ir_articles
        unique_enel = [a for a in enel_articles if a not in shown_articles]
        if unique_enel:
            print(f"\n--- Other Enel-Related Articles ({len(unique_enel)}) ---")
            for a in unique_enel[:5]:
                print(f"\n  [{a.get('source', 'Unknown')}]")
                print(f"  Title: {a['title'][:80]}...")
                print(f"  Link: {a.get('link', 'N/A')}")

    if brownfield_articles:
        print(f"\n--- Brownfield Site Articles ({len(brownfield_articles)}) ---")
        for a in brownfield_articles:
            print(f"\n  [{a.get('source', 'Unknown')}]")
            print(f"  Title: {a['title'][:80]}...")
            print(f"  Link: {a.get('link', 'N/A')}")
            details = a.get('details', {})
            relevance = a.get('relevance', {})
            if details.get('brownfield_type'):
                print(f"  Site Type: {details['brownfield_type']}")
            if details.get('brownfield_site'):
                print(f"  Site Name: {details['brownfield_site']}")
            if relevance.get('brownfield_keywords'):
                print(f"  Keywords: {', '.join(relevance['brownfield_keywords'][:5])}")
            if details.get('capacity_mw'):
                print(f"  Capacity: {details['capacity_mw']} MW")

    if other_articles and args.verbose:
        print(f"\n--- Other BESS Articles ({len(other_articles)}) ---")
        for a in other_articles[:10]:
            print(f"\n  [{a.get('source', 'Unknown')}]")
            print(f"  Title: {a['title'][:80]}...")

    # Save to JSON if requested
    if args.output_json:
        output = {
            'fetched': datetime.now().isoformat(),
            'total_relevant': len(relevant_articles),
            'cm_announcements': cm_articles,
            'toll_announcements': toll_articles,
            'macse_articles': macse_articles,
            'enel_ir_articles': enel_ir_articles,
            'brownfield_articles': brownfield_articles,
            'other_bess': other_articles,
        }
        output_path = Path(RAW_DATA_DIR) / 'news_monitor_results.json'
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(output, f, indent=2, ensure_ascii=False)
        print(f"\nSaved results to {output_path}")

    # Summary
    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    print(f"Total relevant articles: {len(relevant_articles)}")
    print(f"  CM-related: {len(cm_articles)}")
    print(f"  Toll-related: {len(toll_articles)}")
    print(f"  MACSE-related: {len(macse_articles)}")
    print(f"  Enel IR/Strategic: {len(enel_ir_articles)} [HIGH PRIORITY]")
    print(f"  Enel-related (other): {len(enel_articles)}")
    print(f"  Brownfield: {len(brownfield_articles)}")
    print(f"  Other BESS: {len(other_articles)}")

    print("\n" + "=" * 60)
    print("Recommended actions:")
    print("  1. Review CM articles and add to cm_contracts.json")
    print("  2. Review toll articles and add to toll_contracts.json")
    print("  3. Review MACSE articles and add to macse_contracts.json")
    print("  4. Review Enel IR articles for storage announcements (Futur-E, strategic plan)")
    print("  5. Review brownfield articles for new coal/industrial conversions")
    print("  6. Run build_cm_mapping.py, build_macse_mapping.py, build_toll_mapping.py")
    print("  7. Run fetch_brownfield_sites.py --infer-missing for early detection")
    print("=" * 60)


if __name__ == '__main__':
    main()
