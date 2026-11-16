"""A small bundled vocabulary of common English and business-document words.

This is the default vocabulary for :func:`pdf_extract_core.triage.dictionary.dict_word_share`.
It is intentionally compact: word frequency is Zipfian, so a few hundred common words plus
structural-token handling cover the bulk of tokens in ordinary business text, while any
domain-specific terms are added through configuration rather than baked in here. Callers
override or extend it via ``TriageConfig.domain_vocabulary``.
"""

# fmt: off
_WORDS: tuple[str, ...] = (
    # high-frequency function/content words
    "the", "of", "and", "a", "to", "in", "is", "be", "that", "was", "for", "it", "with",
    "as", "his", "on", "at", "by", "this", "had", "not", "are", "but", "from", "or", "have",
    "an", "they", "which", "one", "you", "were", "her", "all", "she", "there", "would",
    "their", "we", "him", "been", "has", "when", "who", "will", "no", "more", "if", "out",
    "so", "up", "said", "what", "its", "about", "into", "than", "them", "can", "only",
    "other", "new", "some", "could", "time", "these", "two", "may", "then", "do", "first",
    "any", "my", "now", "such", "like", "our", "over", "man", "me", "even", "most", "made",
    "after", "also", "did", "many", "before", "must", "through", "back", "years", "where",
    "much", "your", "way", "well", "down", "should", "because", "each", "just", "those",
    "people", "how", "too", "little", "state", "good", "very", "make", "see", "us",
    "year", "day", "use", "no", "please", "thank", "regards", "sincerely", "dear",
    # business / invoice / document vocabulary (fixtures and typical sources)
    "invoice", "number", "date", "total", "subtotal", "amount", "due", "paid", "payment",
    "balance", "tax", "vat", "rate", "quantity", "qty", "unit", "price", "description",
    "item", "items", "order", "purchase", "customer", "client", "vendor", "supplier",
    "company", "address", "street", "city", "state", "country", "phone", "email", "bill",
    "billing", "ship", "shipping", "account", "reference", "ref", "terms", "net", "days",
    "currency", "dollars", "cents", "charge", "charges", "fee", "fees", "discount",
    "service", "services", "product", "products", "contract", "agreement", "party",
    "parties", "signature", "signed", "page", "document", "report", "summary", "details",
    "name", "title", "department", "project", "line", "code", "status", "received",
    "sent", "shipped", "delivered", "note", "notes", "attached", "attachment", "subject",
    "dated", "issued", "valid", "expires", "effective", "period", "month", "quarter",
    "annual", "monthly", "weekly", "daily", "hours", "hour", "minute", "week", "today",
    "and", "per", "each", "from", "to", "for",
)
# fmt: on

COMMON_WORDS: frozenset[str] = frozenset(w.casefold() for w in _WORDS)
"""Default vocabulary: lower-cased common English and business words."""
