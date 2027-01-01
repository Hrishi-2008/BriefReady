"""Curated domain lexicons and deterministic pattern definitions for Stage 06 extraction."""

import re

WORD_NUMBERS: dict[str, int] = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
}

WORD_NUMBER_PATTERN = "|".join(sorted(WORD_NUMBERS.keys(), key=len, reverse=True))

CURRENCY_SYMBOL_MAP: dict[str, str] = {
    "₹": "INR",
    "rs.": "INR",
    "rs": "INR",
    "inr": "INR",
    "$": "USD",
    "usd": "USD",
    "€": "EUR",
    "eur": "EUR",
    "£": "GBP",
    "gbp": "GBP",
}

QUANTITY_UNITS: tuple[str, ...] = (
    "pages",
    "page",
    "screens",
    "screen",
    "sections",
    "section",
    "forms",
    "form",
    "features",
    "feature",
    "revisions",
    "revision",
    "rounds",
    "round",
    "days",
    "day",
    "weeks",
    "week",
    "months",
    "month",
    "hours",
    "hour",
    "users",
    "user",
    "products",
    "product",
    "items",
    "item",
    "photos",
    "photo",
    "images",
    "image",
    "languages",
    "language",
    "emails",
    "email",
    "integrations",
    "integration",
)

# Action verb lemmas strongly associated with builder work vs client-supplied inputs.
BUILDER_VERBS: frozenset[str] = frozenset(
    {
        "build",
        "create",
        "design",
        "develop",
        "implement",
        "make",
        "set",
        "setup",
        "configure",
        "deploy",
        "launch",
        "add",
        "integrate",
        "redesign",
        "migrate",
        "host",
        "style",
        "code",
        "wire",
        "ship",
        "deliver",
        "optimize",
        "include",
        "support",
        "work",
        "run",
        "load",
        "showcase",
        "display",
        "browse",
        "update",
        "handle",
        "allow",
        "enable",
        "connect",
    }
)

CLIENT_INPUT_VERBS: frozenset[str] = frozenset(
    {
        "send",
        "provide",
        "supply",
        "share",
        "upload",
        "give",
        "email",
        "approve",
        "review",
        "confirm",
        "pay",
        "write",
        "prepare",
        "deliver",
    }
)

CLIENT_SUBJECT_TOKENS: frozenset[str] = frozenset(
    {"we", "i", "our", "my", "client", "team", "owner", "founder", "marketing"}
)

BUILDER_SUBJECT_TOKENS: frozenset[str] = frozenset(
    {"you", "your", "builder", "developer", "freelancer", "agency", "designer", "contractor"}
)

# Relative duration phrases like "within 3 weeks", "ideally within 10 business days".
DURATION_RE = re.compile(
    rf"\b(?:ideally\s+|preferably\s+|target(?:\s+of)?\s+|aim(?:ing)?\s+for\s+)?"
    rf"(?:within|in|inside(?:\s+of)?)\s+(?:\d+(?:\.\d+)?|{WORD_NUMBER_PATTERN})\s+"
    rf"(?:business\s+|working\s+)?(?:days?|weeks?|months?|hours?)\b",
    re.IGNORECASE,
)

# Maintenance verbs paired with "later" must not be treated as vague delivery deadlines.
MAINTENANCE_LATER_RE = re.compile(
    r"\b(?:update|edit|maintain|manage|change|modify|tweak|refresh|post|publish)"
    r"(?:\s+\w+){0,2}\s+later\b",
    re.IGNORECASE,
)

VAGUE_TIMING_RE = re.compile(
    r"\b(?:asap|as\s+soon\s+as\s+possible|soon|quickly|fast|urgent|urgently|"
    r"immediately|right\s+away|at\s+the\s+earliest|shortly|in\s+a\s+rush|tbd)\b",
    re.IGNORECASE,
)

# Relative/explicit date phrases suitable for dateparser ONLY when reference_date is given.
DATE_PHRASE_RE = re.compile(
    r"\b(?:"
    r"\d{4}-\d{2}-\d{2}"
    r"|\d{1,2}/\d{1,2}/\d{2,4}"
    r"|(?:on|by|before|after)\s+(?:next\s+|this\s+)?(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)"
    r"|(?:next|this)\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|week|month)"
    r"|(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?"
    r"|\d{1,2}(?:st|nd|rd|th)?\s+(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)(?:,?\s+\d{4})?"
    r"|tomorrow|today|end\s+of\s+(?:the\s+)?(?:week|month)"
    r")\b",
    re.IGNORECASE,
)

EXCLUSION_PHRASE_RE = re.compile(
    r"\b(?:leave\s+(?:it|them|this|that|the\s+[a-z][a-z0-9_-]*)\s+out|"
    r"out\s+of\s+scope|not\s+required|not\s+needed|skip\s+(?:it|this|that|the\s+[a-z]+)|"
    r"exclude[sd]?|excluding|omit|without\s+(?:any\s+)?[a-z]+|no\s+[a-z]+|"
    r"don['\u2019]?t\s+(?:need|want|include|add)|do\s+not\s+(?:need|want|include|add))\b",
    re.IGNORECASE,
)

NEGATION_WORD_RE = re.compile(
    r"\b(?:no|not|never|none|nothing|neither|nor|without|don['\u2019]?t|doesn['\u2019]?t|"
    r"didn['\u2019]?t|won['\u2019]?t|can['\u2019]?t|cannot|isn['\u2019]?t|aren['\u2019]?t|"
    r"exclude[sd]?|excluding|omit|leave\s+\w+\s+out|not\s+required|not\s+needed)\b",
    re.IGNORECASE,
)

EXCEPTION_RE = re.compile(
    r"\b(except(?:\s+for)?|unless|other\s+than|apart\s+from|besides?)\s+([^.;,\n]+)",
    re.IGNORECASE,
)

CONDITION_RE = re.compile(
    r"\b(if|when|once|until|before|after|provided\s+that|depending\s+on|subject\s+to)\s+([^.;,\n]+)",
    re.IGNORECASE,
)

FUTURE_PHASE_RE = re.compile(
    r"\b(?:phase\s*[2-9]|later(?:\s+on)?|next\s+phase|v[2-9]|version\s*[2-9]|"
    r"in\s+the\s+future|future\s+release|eventually|down\s+the\s+road|next\s+year)\b",
    re.IGNORECASE,
)

OPTIONAL_PHASE_RE = re.compile(
    r"\b(?:optional(?:ly)?|nice\s+to\s+have|nice-to-have|bonus|if\s+time\s+permits|"
    r"if\s+budget\s+allows|stretch\s+goal|maybe|possibly)\b",
    re.IGNORECASE,
)

MODALITY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "must",
        re.compile(r"\b(?:must|need(?:s)?\s+to|required|has\s+to|have\s+to|mandatory)\b", re.I),
    ),
    ("should", re.compile(r"\b(?:should|ought\s+to|expected\s+to)\b", re.I)),
    ("prefer", re.compile(r"\b(?:prefer(?:ably)?|ideally|hoping\s+for)\b", re.I)),
    ("may", re.compile(r"\b(?:may|might|could|can\s+optionally|optional(?:ly)?)\b", re.I)),
)

# Subjective look-and-feel words that indicate open design direction (ask for example sites).
SUBJECTIVE_DESIGN_RE = re.compile(
    r"\b(?:modern|professional|clean|premium|sleek|minimal(?:ist)?|nice|attractive|"
    r"beautiful|stylish|elegant|luxury|luxurious|polished|high[- ]end|stunning|fresh)\b",
    re.IGNORECASE,
)

# Requests asking the builder for info/docs before work starts (not website features).
PREWORK_REQUEST_RE = re.compile(
    r"\b(?:let\s+us\s+know\s+what\s+you\s+(?:would\s+)?need|"
    r"tell\s+us\s+what\s+you\s+(?:would\s+)?need|"
    r"what\s+you\s+(?:would\s+)?need\s+from\s+us|"
    r"provide\s+a\s+(?:breakdown|quote|proposal|estimate|timeline|plan)|"
    r"give\s+(?:us\s+)?a\s+(?:breakdown|quote|proposal|estimate|timeline|plan)|"
    r"send\s+(?:us\s+)?a\s+(?:breakdown|quote|proposal|estimate|timeline|plan)|"
    r"share\s+a\s+(?:breakdown|quote|proposal|estimate|timeline|plan)|"
    r"before\s+(?:starting|we\s+start|work\s+starts|beginning))\b",
    re.IGNORECASE,
)

# Expressions of client uncertainty / undecided features.
DOUBT_RE = re.compile(
    r"\b(?:not\s+sure(?:\s+(?:whether|if|about))?|unsure(?:\s+(?:whether|if|about))?|"
    r"don['\u2019]?t\s+know\s+(?:whether|if)|haven['\u2019]?t\s+decided(?:\s+(?:whether|if|about))?|"
    r"undecided(?:\s+(?:on|about|whether))?|still\s+deciding|may\s+add|might\s+add)\b",
    re.IGNORECASE,
)

# Budget / cost constraint cues and negotiability cues.
BUDGET_RE = re.compile(
    r"\b(?:budget|cost|price|spend|spending|ceiling|cap|invest(?:ment)?)\b",
    re.IGNORECASE,
)
NEGOTIABLE_RE = re.compile(
    r"\b(?:can\s+discuss|open\s+to\s+discuss(?:ion|ing)?|negotiable|flexible|if\s+necessary)\b",
    re.IGNORECASE,
)

# Polite client requests where the BUILDER does the work despite We/It/The website subject.
POLITE_BUILDER_REQUEST_RE = re.compile(
    r"\b(?:looking\s+for\s+(?:someone|a\s+\w+|you)\s+to\s+\w+|"
    r"need\s+(?:someone|a\s+\w+|you)\s+to\s+\w+|"
    r"want\s+(?:you|someone)\s+to\s+\w+|"
    r"(?:we|i)\s+(?:want|need|would\s+(?:also\s+)?like|require|expect)|"
    r"(?:please\s+)?make\s+sure|"
    r"(?:it|they|the\s+(?:site|website|app|application|platform|portal|store))\s+"
    r"(?:should|must|needs?\s+to|has\s+to|will\s+need\s+to)\s+\w+|"
    r"(?:customers?|users?|visitors?|clients?|members?)\s+to\s+be\s+able\s+to|"
    r"only\s+[a-z]+\s+need(?:s)?\s+(?:a|an|the)?\s*[a-z]+)\b",
    re.IGNORECASE,
)

# Vague non-concrete request phrases ("something nice") that must not invent deliverables.
VAGUE_OBJECT_RE = re.compile(
    r"\b(?:something|anything|stuff|things?)\s+"
    r"(?:nice|good|cool|great|modern|clean|professional|premium|simple|better)\b",
    re.IGNORECASE,
)

AMBIGUOUS_PRONOUN_RE = re.compile(r"\b(?:it|its|they|them|their|this|that|these|those)\b", re.I)

NON_CONTENT_NOUNS: frozenset[str] = frozenset(
    {
        "it",
        "they",
        "them",
        "this",
        "that",
        "these",
        "those",
        "we",
        "i",
        "you",
        "he",
        "she",
        "site",
        "website",
        "page",
        "pages",
        "thing",
        "things",
        "stuff",
        "work",
        "project",
        "budget",
        "deadline",
        "time",
        "date",
    }
)
