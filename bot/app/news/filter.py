"""Cheap relevance filter: filters noise and preserves LLM free-tier quota."""

import re

from app.news.models import EntityLinkResult

# Indian equity market and macroeconomic relevance keywords
MACRO_KEYWORDS = [
    r"\bnifty\s*(?:50|bank)?\b",
    r"\bsensex\b",
    r"\bdalal\s+street\b",
    r"\bsebi\b",
    r"\brbi\b",
    r"\breserve\s+bank\s+of\s+india\b",
    r"\brepo\s+rate\b",
    r"\bmonetary\s+policy\b",
    r"\binflation\b",
    r"\bcpi\b",
    r"\bwpi\b",
    r"\bgdp\b",
    r"\bfiscal\s+deficit\b",
    r"\bunion\s+budget\b",
    r"\bgst\s+collection\b",
    r"\bfii\b",
    r"\bfpi\b",
    r"\bdii\b",
    r"\bforeign\s+institutional\s+investors\b",
    r"\bcrude\s+oil\b",
    r"\bbrent\s+crude\b",
    r"\brupee\b",
    r"\busd\s*/?\s*inr\b",
    r"\bforex\s+reserves\b",
]

# Noise keywords: lifestyle, sports, horoscopes, entertainment
NOISE_KEYWORDS = [
    r"\bhoroscope\b",
    r"\bzodiac\b",
    r"\bastrology\b",
    r"\bcelebrity\b",
    r"\bbollywood\b",
    r"\bhollywood\b",
    r"\bcricket\b",
    r"\bipl\b",
    r"\bfootball\b",
    r"\bmovie\s+review\b",
    r"\bbox\s+office\b",
    r"\brecipe\b",
    r"\bdating\b",
    r"\bfashion\b",
]

_COMPILED_MACRO = [re.compile(p, re.IGNORECASE) for p in MACRO_KEYWORDS]
_COMPILED_NOISE = [re.compile(p, re.IGNORECASE) for p in NOISE_KEYWORDS]


class NewsRelevanceFilter:
    """Zero-cost pre-filter ensuring only actionable market news consumes LLM quota."""

    def __init__(
        self,
        macro_patterns: list[re.Pattern[str]] | None = None,
        noise_patterns: list[re.Pattern[str]] | None = None,
        min_title_length: int = 12,
    ) -> None:
        self.macro_patterns = macro_patterns or _COMPILED_MACRO
        self.noise_patterns = noise_patterns or _COMPILED_NOISE
        self.min_title_length = min_title_length

    def is_relevant(
        self,
        title: str,
        text: str | None,
        entity_result: EntityLinkResult,
        category: str = "BUSINESS_NEWS",
    ) -> tuple[bool, str]:
        """Evaluates relevance of a news item.

        Returns:
            (is_relevant, reason)
        """
        # 1. Reject very short or empty headlines
        if not title or len(title.strip()) < self.min_title_length:
            return False, "title_too_short"

        # Official regulator or exchange announcements are always relevant
        if category in ("REGULATOR", "EXCHANGE"):
            return True, f"official_category:{category}"

        # 2. Direct NIFTY 50 entity match
        if entity_result.tickers:
            return True, f"linked_tickers:{','.join(entity_result.tickers)}"

        # 3. Macroeconomic / Market indicator match
        combined = f"{title}\n{text}" if text else title
        matched_macro: list[str] = []
        for mp in self.macro_patterns:
            match = mp.search(combined)
            if match:
                matched_macro.append(match.group(0))

        if matched_macro:
            return True, f"macro_keywords:{','.join(matched_macro[:3])}"

        # 4. Check noise patterns on unlinked, non-macro items
        for np in self.noise_patterns:
            if np.search(title):
                return False, "noise_keyword_detected"

        # 5. Default: irrelevant / unlinked general prose
        return False, "unlinked_non_macro"
