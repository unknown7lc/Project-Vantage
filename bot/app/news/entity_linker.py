"""NIFTY 50 Entity Linking: maps news text to canonical NIFTY 50 tickers via an alias map."""

import re
from typing import NamedTuple

from app.news.models import EntityLinkResult
from app.universe import NIFTY50


class AliasRule(NamedTuple):
    pattern: re.Pattern[str]
    ticker: str
    alias: str
    is_multiword: bool


# Canonical alias dictionary mapping each NIFTY 50 ticker to corporate names,
# brands, subsidiaries, and key leadership.
NIFTY50_ALIASES: dict[str, list[str]] = {
    "ADANIENT": [
        "Adani Enterprises",
        "Adani Enterprise",
        "Adani Ent",
        "Gautam Adani",
    ],
    "ADANIPORTS": [
        "Adani Ports",
        "Adani Ports and Special Economic Zone",
        "APSEZ",
        "Mundra Port",
        "Karan Adani",
    ],
    "APOLLOHOSP": [
        "Apollo Hospitals",
        "Apollo Hospital",
        "Apollo Pharmacy",
        "Dr. Prathap C. Reddy",
        "Prathap Reddy",
    ],
    "ASIANPAINT": [
        "Asian Paints",
        "Asian Paint",
    ],
    "AXISBANK": [
        "Axis Bank",
        "Amitabh Chaudhry",
    ],
    "BAJAJ-AUTO": [
        "Bajaj Auto",
        "Bajaj Pulsar",
        "Rajiv Bajaj",
    ],
    "BAJFINANCE": [
        "Bajaj Finance",
        "Sanjiv Bajaj",
    ],
    "BAJAJFINSV": [
        "Bajaj Finserv",
    ],
    "BEL": [
        "Bharat Electronics Limited",
        "Bharat Electronics",
    ],
    "BHARTIARTL": [
        "Bharti Airtel",
        "Airtel",
        "Sunil Mittal",
        "Gopal Vittal",
    ],
    "BSE": [
        "Bombay Stock Exchange",
        "BSE Limited",
        "BSE Ltd",
    ],
    "CIPLA": [
        "Cipla Limited",
        "Cipla",
        "Dr. Y. K. Hamied",
        "Umang Vohra",
    ],
    "COALINDIA": [
        "Coal India Limited",
        "Coal India",
        "CIL",
    ],
    "DRREDDY": [
        "Dr. Reddy's Laboratories",
        "Dr. Reddy's Labs",
        "Dr. Reddy's",
        "Dr Reddys Laboratories",
        "Dr Reddys",
        "Dr Reddy",
        "Kallam Anji Reddy",
    ],
    "EICHERMOT": [
        "Eicher Motors",
        "Royal Enfield",
        "Siddhartha Lal",
    ],
    "ETERNAL": [
        "Eternal",
        "Zomato",
        "Blinkit",
        "Deepinder Goyal",
    ],
    "GRASIM": [
        "Grasim Industries",
        "Grasim",
    ],
    "HCLTECH": [
        "HCL Technologies",
        "HCL Tech",
        "Shiv Nadar",
        "Roshni Nadar",
        "C Vijayakumar",
    ],
    "HDFCBANK": [
        "HDFC Bank",
        "Sashidhar Jagdishan",
    ],
    "HDFCLIFE": [
        "HDFC Life Insurance",
        "HDFC Life",
        "HDFC Standard Life",
        "Vibha Padalkar",
    ],
    "HINDALCO": [
        "Hindalco Industries",
        "Hindalco",
        "Novelis",
        "Satish Pai",
    ],
    "HINDUNILVR": [
        "Hindustan Unilever",
        "HUL",
        "Unilever India",
        "Rohit Jawa",
    ],
    "ICICIBANK": [
        "ICICI Bank",
        "Sandeep Bakhshi",
    ],
    "INDIGO": [
        "InterGlobe Aviation",
        "IndiGo Airlines",
        "IndiGo",
        "Pieter Elbers",
        "Rahul Bhatia",
    ],
    "INFY": [
        "Infosys Limited",
        "Infosys",
        "Infy",
        "Salil Parekh",
        "Nandan Nilekani",
        "Narayan Murthy",
    ],
    "ITC": [
        "ITC Limited",
        "ITC Ltd",
        "Sanjiv Puri",
    ],
    "JIOFIN": [
        "Jio Financial Services",
        "Jio Financial",
        "JFSL",
        "Hitesh Sethia",
    ],
    "JSWSTEEL": [
        "JSW Steel",
        "Sajjan Jindal",
    ],
    "KOTAKBANK": [
        "Kotak Mahindra Bank",
        "Kotak Bank",
        "Uday Kotak",
        "Ashok Vaswani",
    ],
    "LT": [
        "Larsen & Toubro",
        "Larsen and Toubro",
        "L&T",
        "S. N. Subrahmanyan",
    ],
    "M&M": [
        "Mahindra & Mahindra",
        "Mahindra and Mahindra",
        "Anand Mahindra",
        "Anish Shah",
    ],
    "MARUTI": [
        "Maruti Suzuki India",
        "Maruti Suzuki",
        "Maruti",
        "Hisashi Takeuchi",
        "R. C. Bhargava",
    ],
    "MAXHEALTH": [
        "Max Healthcare Institute",
        "Max Healthcare",
        "Max Hospital",
        "Abhay Soi",
    ],
    "NESTLEIND": [
        "Nestle India",
        "Suresh Narayanan",
    ],
    "NTPC": [
        "NTPC Limited",
        "National Thermal Power Corporation",
        "Gurdeep Singh",
    ],
    "ONGC": [
        "Oil and Natural Gas Corporation",
        "Arun Kumar Singh",
    ],
    "POWERGRID": [
        "Power Grid Corporation of India",
        "Power Grid Corporation",
        "Power Grid",
        "PowerGrid",
        "PGCIL",
        "R. K. Tyagi",
    ],
    "RELIANCE": [
        "Reliance Industries Limited",
        "Reliance Industries",
        "RIL",
        "Reliance Retail",
        "Jio Platforms",
        "Mukesh Ambani",
    ],
    "SBILIFE": [
        "SBI Life Insurance",
        "SBI Life",
        "Amit Jhingran",
    ],
    "SBIN": [
        "State Bank of India",
        "Dinesh Khara",
        "C.S. Setty",
    ],
    "SHRIRAMFIN": [
        "Shriram Finance",
        "Shriram City",
        "Y. S. Chakravarti",
    ],
    "SUNPHARMA": [
        "Sun Pharmaceutical Industries",
        "Sun Pharmaceutical",
        "Sun Pharma",
        "Dilip Shanghvi",
    ],
    "TATACONSUM": [
        "Tata Consumer Products",
        "Tata Consumer",
        "Tata Tea",
        "Tata Salt",
        "Sunil D'Souza",
    ],
    "TATASTEEL": [
        "Tata Steel",
        "T. V. Narendran",
        "TV Narendran",
    ],
    "TCS": [
        "Tata Consultancy Services",
        "K. Krithivasan",
    ],
    "TECHM": [
        "Tech Mahindra",
        "Mohit Joshi",
    ],
    "TITAN": [
        "Titan Company",
        "Tanishq",
        "Fastrack",
        "C. K. Venkataraman",
    ],
    "TMPV": [
        "Tata Motors Passenger Vehicles",
        "Tata Motors",
        "Jaguar Land Rover",
        "JLR",
    ],
    "TRENT": [
        "Trent Limited",
        "Trent",
        "Westside",
        "Zudio",
        "Noel Tata",
    ],
    "ULTRACEMCO": [
        "UltraTech Cement",
        "UltraTech",
        "K. C. Jhanwar",
    ],
}

# Tickers that are safe to match as standalone exact uppercase words (e.g. INFY, TCS)
SAFE_UPPERCASE_TICKERS = frozenset({
    "ADANIENT", "ADANIPORTS", "APOLLOHOSP", "ASIANPAINT", "AXISBANK",
    "BAJAJ-AUTO", "BAJFINANCE", "BAJAJFINSV", "BEL", "BHARTIARTL",
    "BSE", "CIPLA", "COALINDIA", "DRREDDY", "EICHERMOT", "ETERNAL",
    "GRASIM", "HCLTECH", "HDFCBANK", "HDFCLIFE", "HINDALCO", "HINDUNILVR",
    "ICICIBANK", "INDIGO", "INFY", "ITC", "JIOFIN", "JSWSTEEL", "KOTAKBANK",
    "LT", "M&M", "MARUTI", "MAXHEALTH", "NESTLEIND", "NTPC", "ONGC",
    "POWERGRID", "RELIANCE", "SBILIFE", "SBIN", "SHRIRAMFIN", "SUNPHARMA",
    "TATACONSUM", "TATASTEEL", "TCS", "TECHM", "TITAN", "TMPV", "TRENT",
    "ULTRACEMCO",
})


def _build_compiled_rules() -> list[AliasRule]:
    """Compiles all alias patterns, prioritizing multi-word and longer phrases."""
    rules: list[AliasRule] = []

    # 1. Add explicitly configured aliases
    for ticker, aliases in NIFTY50_ALIASES.items():
        for alias in aliases:
            escaped = re.escape(alias)
            # Replace escaped spaces with flexible whitespace pattern
            escaped = escaped.replace(r"\ ", r"\s+")
            # Multi-word names: case-insensitive
            pattern = re.compile(rf"\b{escaped}\b", re.IGNORECASE)
            is_multi = len(alias.split()) > 1
            rules.append(AliasRule(pattern, ticker, alias, is_multi))

    # 2. Add exact uppercase ticker symbols as strict uppercase boundary matches
    for ticker in SAFE_UPPERCASE_TICKERS:
        escaped = re.escape(ticker)
        # Ticker symbols MUST match exact uppercase to prevent English word collisions
        pattern = re.compile(rf"\b{escaped}\b")
        rules.append(AliasRule(pattern, ticker, ticker, False))

    # 3. Sort rules: multi-word first, then by alias string length descending
    # This guarantees that "Tata Steel" matches before "Tata", and "HDFC Bank" before "HDFC".
    rules.sort(key=lambda r: (r.is_multiword, len(r.alias)), reverse=True)
    return rules


_COMPILED_RULES: list[AliasRule] = _build_compiled_rules()


class NewsEntityLinker:
    """Links financial news text to NIFTY 50 universe constituents."""

    def __init__(self, rules: list[AliasRule] | None = None) -> None:
        self.rules = rules or _COMPILED_RULES

    def link(self, title: str, text: str | None = None) -> EntityLinkResult:
        """Links title and body text to NIFTY 50 tickers."""
        combined_text = f"{title}\n{text}" if text else title
        matched_tickers: set[str] = set()
        matched_aliases: dict[str, list[str]] = {}
        ticker_counts: dict[str, int] = {}
        title_matches: list[str] = []

        for rule in self.rules:
            # Check title first to record prominence
            title_finds = rule.pattern.findall(title)
            if title_finds:
                if rule.ticker not in title_matches:
                    title_matches.append(rule.ticker)

            # Check full text
            finds = rule.pattern.findall(combined_text)
            if finds:
                matched_tickers.add(rule.ticker)
                matched_aliases.setdefault(rule.ticker, []).append(rule.alias)
                ticker_counts[rule.ticker] = ticker_counts.get(rule.ticker, 0) + len(finds)

        if not matched_tickers:
            return EntityLinkResult(primary_ticker=None, tickers=[])

        # Determine primary ticker:
        # Priority 1: First ticker found in title
        if title_matches:
            primary_ticker = title_matches[0]
        else:
            # Priority 2: Most frequently mentioned ticker
            primary_ticker = max(ticker_counts.keys(), key=lambda t: ticker_counts[t])

        # Return sorted list of tickers with primary first
        other_tickers = sorted(matched_tickers - {primary_ticker})
        tickers = [primary_ticker] + other_tickers

        return EntityLinkResult(
            primary_ticker=primary_ticker,
            tickers=tickers,
            matched_aliases=matched_aliases,
        )


def verify_all_nifty50_covered() -> bool:
    """Verifies that every symbol in universe.NIFTY50 has at least one alias rule."""
    configured_tickers = set(NIFTY50_ALIASES.keys()) | SAFE_UPPERCASE_TICKERS
    universe_tickers = set(NIFTY50.keys())
    return universe_tickers.issubset(configured_tickers)
