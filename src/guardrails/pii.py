"""Covers personal data in everything that goes into a log or a trace

Presidio finds names with a small spaCy model, the rest are patterns for India: PAN, Aadhaar, mobile and
account numbers, email. It covers too much sooner than too little: the name of an officer or of a lender can
be covered too
"""
import threading
from functools import lru_cache

# headings the small model takes for names
NOT_NAMES = ["Repayment", "Principal", "Outstanding Dues", "Cooling", "Borrower", "Lender", "Salary Advance",
             "Personal Loan", "Key Facts Statement"]
_engine = None
_lock = threading.Lock()

PATTERNS = {
    "PAN": r"\b[A-Za-z]{3}[ABCFGHLJPTabcfghljpt][A-Za-z]\d{4}[A-Za-z]\b",
    "AADHAAR": r"(?<![\d,.])[2-9]\d{3}[ -]?\d{4}[ -]?\d{4}(?!\d|,\d)",
    "PHONE": r"(?<![\d,.])(?:\+?91[ -]?|0)?[6-9]\d{4}[ -]?\d{5}(?!\d|,\d)",
    "ACCOUNT": r"(?<![\d,.])\d{9,18}(?!\d|,\d)",
    "EMAIL": r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+",
    #the model misses many indian names, but a form says where the name stands
    "PERSON": r"(?<=(?i:\b(?:name of (?:the )?(?:co-?)?(?:borrower|applicant)|borrower'?s? name|dear|mr\.?"
              r"|mrs\.?|ms\.?|shri|smt\.?)[ :|]{1,4}))[A-Z][\w.']+(?: [A-Z][\w.']*){0,3}",
}

def engine():
    global _engine
    with _lock:
        if _engine is None:
            from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer, RecognizerRegistry
            from presidio_analyzer.nlp_engine import NlpEngineProvider
            from presidio_analyzer.predefined_recognizers import SpacyRecognizer
            nlp = NlpEngineProvider(nlp_configuration={
                "nlp_engine_name": "spacy", "models": [{"lang_code": "en", "model_name": "en_core_web_sm"}]})
            # only our own list. some of presidio's recognizers load a list of domains from the internet
            names = SpacyRecognizer(supported_entities=["PERSON"])
            reg = RecognizerRegistry(recognizers=[names], global_regex_flags=0)
            for name, regex in PATTERNS.items():
                reg.add_recognizer(PatternRecognizer(supported_entity=name, name=name, global_regex_flags=0,
                                                     patterns=[Pattern(name, regex, 0.9)]))
            _engine = AnalyzerEngine(registry=reg, nlp_engine=nlp.create_engine(), supported_languages=["en"])
    return _engine


@lru_cache(maxsize=512)       # the same system prompt comes with every call
def mask(text):
    """Ravi Sharma, 98765 43210 -> <PERSON>, <PHONE>"""
    if not text.strip():
        return text
    hits = engine().analyze(text, language="en", score_threshold=0.5,
                            allow_list=NOT_NAMES)
    out, end = [], 0
    # a mobile number fits the account pattern too, then the more exact name wins
    for h in sorted(hits, key=lambda h: (h.start, -h.end, h.entity_type == "ACCOUNT", h.entity_type)):
        if h.end <= end:
            continue
        if h.start >= end:
            out += [text[end:h.start], f"<{h.entity_type}>"]
        end = h.end          # two hits that overlap are covered as one
    return "".join(out) + text[end:]

def mask_all(x):
    """the same for everything inside a dict or list"""
    if isinstance(x, str):
        return mask(x)
    if isinstance(x, dict):
        return {k: mask_all(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [mask_all(v) for v in x]
    return x
