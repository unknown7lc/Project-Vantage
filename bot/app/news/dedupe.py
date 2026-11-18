"""News deduplication: exact URL hash, normalized title hash, and fuzzy title similarity."""

import difflib
import re
from collections.abc import Iterable
from datetime import UTC, timedelta

from app.news.models import NormalizedNewsItem

# Common headline prefixes, brackets, and editorial noise
HEADLINE_PREFIX_PATTERN = re.compile(
    r"^(?:[\[\(]?(?:breaking|alert|just in|exclusive|live|"
    r"update\s*\d*|explained|watch|opinion)[\]\)]?\s*[:|-]?\s*)+",
    re.IGNORECASE,
)

# Common stop words for financial headline similarity
STOP_WORDS = frozenset({
    "a", "about", "above", "after", "again", "against", "all", "am", "an", "and",
    "any", "are", "as", "at", "be", "because", "been", "before", "being", "below",
    "between", "both", "but", "by", "could", "did", "do", "does", "doing", "down",
    "during", "each", "few", "for", "from", "further", "had", "has", "have",
    "having", "he", "her", "here", "hers", "herself", "him", "himself", "his",
    "how", "i", "if", "in", "into", "is", "it", "its", "itself", "just", "me",
    "more", "most", "my", "myself", "no", "nor", "not", "now", "of", "off", "on",
    "once", "only", "or", "other", "our", "ours", "ourselves", "out", "over",
    "own", "s", "same", "she", "should", "so", "some", "such", "than", "that",
    "the", "their", "theirs", "them", "themselves", "then", "there", "these",
    "they", "this", "those", "through", "to", "too", "under", "until", "up",
    "very", "was", "we", "were", "what", "when", "where", "which", "while",
    "who", "whom", "why", "will", "with", "would",
})


def clean_title_for_similarity(title: str) -> str:
    """Strips editorial tags and prefixes, punctuation, and returns lowercase clean text."""
    # Strip prefixes like "[BREAKING] ALERT:" or "(EXCLUSIVE)"
    cleaned = HEADLINE_PREFIX_PATTERN.sub("", title.strip())
    # Strip non-alphanumeric chars (keep spaces)
    cleaned = re.sub(r"[^\w\s]", " ", cleaned.lower())
    # Collapse multiple whitespace
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def tokenize_title(title: str) -> set[str]:
    """Tokenizes title into set of significant tokens excluding common stop words."""
    cleaned = clean_title_for_similarity(title)
    words = cleaned.split()
    return {w for w in words if w not in STOP_WORDS and len(w) > 1}


def compute_char_ngrams(text: str, n: int = 3) -> set[str]:
    """Computes character n-grams from normalized text."""
    clean = clean_title_for_similarity(text).replace(" ", "")
    if len(clean) < n:
        return {clean} if clean else set()
    return {clean[i : i + n] for i in range(len(clean) - n + 1)}


def jaccard_similarity(set_a: set[str], set_b: set[str]) -> float:
    """Computes Jaccard similarity index between two sets."""
    if not set_a and not set_b:
        return 1.0
    if not set_a or not set_b:
        return 0.0
    intersection = len(set_a & set_b)
    union = len(set_a | set_b)
    return intersection / union if union > 0 else 0.0


def compute_title_similarity(title_a: str, title_b: str) -> float:
    """Computes hybrid string sequence and token similarity between two headlines."""
    clean_a = clean_title_for_similarity(title_a)
    clean_b = clean_title_for_similarity(title_b)

    # 1. Levenshtein-like sequence similarity
    seq_sim = difflib.SequenceMatcher(None, clean_a, clean_b).ratio()

    # 2. Token overlap (Simpson/overlap coefficient)
    tokens_a = tokenize_title(title_a)
    tokens_b = tokenize_title(title_b)
    if tokens_a and tokens_b:
        overlap_sim = len(tokens_a & tokens_b) / min(len(tokens_a), len(tokens_b))
    else:
        overlap_sim = seq_sim

    # Hybrid measure: weighted blend
    return max(seq_sim, (0.5 * seq_sim) + (0.5 * overlap_sim))


class NewsDeduplicator:
    """Deduplication engine managing exact URL hashes and fuzzy title similarity."""

    def __init__(
        self,
        similarity_threshold: float = 0.70,
        window_hours: int = 48,
    ) -> None:
        self.similarity_threshold = similarity_threshold
        self.window_hours = window_hours

    def check_duplicate(
        self,
        candidate: NormalizedNewsItem,
        existing_items: Iterable[NormalizedNewsItem],
    ) -> tuple[bool, str | None, str | None]:
        """Checks if candidate is a duplicate of any item in existing_items.

        Returns:
            (is_duplicate, duplicate_of_id, reason)
        """
        window = timedelta(hours=self.window_hours)
        cand_pub = (
            candidate.published_at
            if candidate.published_at.tzinfo
            else candidate.published_at.replace(tzinfo=UTC)
        )

        for existing in existing_items:
            # 1. Skip if candidate is being compared to itself
            if existing.id == candidate.id:
                continue

            # 2. Check time window: don't compare articles separated by more than window_hours
            exist_pub = (
                existing.published_at
                if existing.published_at.tzinfo
                else existing.published_at.replace(tzinfo=UTC)
            )
            time_diff = abs(cand_pub - exist_pub)
            if time_diff > window:
                continue

            # 3. Check exact URL hash
            if (
                candidate.url_hash
                and existing.url_hash
                and candidate.url_hash == existing.url_hash
            ):
                return True, existing.id, "exact_url"

            # 4. Check exact title hash
            if candidate.title_hash and candidate.title_hash == existing.title_hash:
                return True, existing.id, "exact_title"

            # 5. Fuzzy title similarity
            hybrid_sim = compute_title_similarity(candidate.title, existing.title)
            if hybrid_sim >= self.similarity_threshold:
                return True, existing.id, f"title_similarity_{hybrid_sim:.2f}"

        return False, None, None
