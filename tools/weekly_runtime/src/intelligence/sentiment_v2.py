from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

from src.models.intelligence_v2 import IntelligenceSentiment


METHOD_KEY = "governed-contextual-text-rules-v2"
METHOD_VERSION = "sentiment-rules-v2.2.0"


@dataclass(frozen=True)
class SentimentDecision:
    label: IntelligenceSentiment
    confidence: Decimal
    positive_evidence: tuple[str, ...]
    negative_evidence: tuple[str, ...]
    ambiguity_reasons: tuple[str, ...] = ()

    @property
    def ambiguous(self) -> bool:
        return bool(self.ambiguity_reasons)


@dataclass(frozen=True)
class _Rule:
    code: str
    pattern: re.Pattern[str]
    weight: int


def _rules(values: tuple[tuple[str, str, int], ...]) -> tuple[_Rule, ...]:
    return tuple(_Rule(code, re.compile(pattern, re.IGNORECASE), weight) for code, pattern, weight in values)


POSITIVE_RULES = _rules((
    ("easy_install", r"\beasy\s+(?:to\s+)?(?:install|set\s*up|mount|hang(?:\s+up)?|use|test)\b", 3),
    ("works_well", r"\b(?:works?|worked|working)\s+(?:very\s+)?(?:well|great|perfectly|fine)\b", 3),
    ("works_as_expected", r"\bworks?\s+as\s+(?:it\s+should|expected|advertised)\b", 3),
    ("good_working", r"\bgood\s+working\b", 3),
    ("clear_instructions", r"\bclear\s+(?:instructions?|directions?)\b", 2),
    ("extensive_instructions", r"\b(?:extensive|detailed|complete)\s+(?:set of\s+)?instructions?\b", 2),
    ("peace_of_mind", r"\b(?:peace|peace of mind|feel(?:s|ing)? safe)\b", 3),
    ("recommend", r"\b(?:highly\s+)?recommend(?:ed|ing)?\b", 3),
    ("strong_praise", r"\b(?:excellent|perfect|great|love|reliable|reliably|dependable|pleased|satisfied)\b", 2),
    ("positive_quality", r"\b(?:good|high)\s+quality\b", 2),
    ("good_option", r"\bgood\s+(?:option|choice|product|alarm|detector)\b", 2),
    ("otherwise_ok", r"\b(?:but\s+)?otherwise\s+(?:ok|okay|fine|good)\b", 3),
    ("simple_quick", r"\b(?:simple|quick)\s+(?:installation|setup|install|set\s*up|to\s+(?:install|use|test))\b", 2),
    ("no_false_alarms", r"\b(?:no|without|never had|haven['’]t had|have not had)\s+(?:issues?\s+(?:of|with)\s+)?false\s+alarms?\b", 3),
))

NEGATIVE_RULES = _rules((
    ("negated_product_praise", r"\bnot\s+(?:a\s+)?good\s+(?:alarm|detector|product|unit)\b", 4),
    ("short_battery_life", r"\b(?:battery\s+)?only\s+(?:lasted|runs?)\s+(?:about\s+)?(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s+(?:hours?|days?|weeks?|months?|years?)\b|\b(?:kills?|drains?)\s+the\s+batter(?:y|ies)\b", 4),
    ("false_alarm", r"\b(?:false(?:\s+error)?|nuisance)\s+alarms?\b", 4),
    ("unexplained_activation", r"\b(?:going|went|goes|kept going)\s+off\b.{0,45}\b(?:for\s+no\s+reason|no\s+(?:fire|smoke|carbon monoxide))\b", 4),
    ("wont_stop", r"\b(?:would|will|could)\s+not\s+stop\b|\bwon['’]?t\s+stop\b", 4),
    ("failed_operation", r"\b(?:stopped|quit)\s+working\b|\b(?:does|did|would|could|will)\s+not\s+work\b|\b(?:doesn['’]t|didn['’]t|wouldn['’]t|couldn['’]t|won['’]t)\s+work\b", 4),
    ("defective", r"\b(?:defective|faulty|broken|dead on arrival|doa)\b", 4),
    ("premature_failure", r"\b(?:failed?|dead|broke)\b.{0,40}\b(?:after|within|less than|months?|weeks?|days?)\b|\bless than\b.{0,30}\b(?:failed?|stopped|going off)\b", 4),
    ("cannot_activate", r"\b(?:could|can|would)\s+not\s+(?:be\s+)?(?:activate|reactivate|reset|connect|install)\w*\b|\b(?:couldn['’]t|can['’]t|wouldn['’]t)\s+(?:activate|reactivate|reset|connect|install)\w*\b", 4),
    ("not_clear", r"\b(?:not|isn['’]t|wasn['’]t|aren['’]t|weren['’]t)\s+(?:very\s+)?clear\b", 3),
    ("not_easy", r"\b(?:not|isn['’]t|wasn['’]t|aren['’]t|weren['’]t)\s+(?:very\s+)?easy\b", 3),
    ("installation_difficulty", r"\b(?:difficult|hard|confusing|frustrating)\s+(?:to\s+)?(?:install|set\s*up|activate|mount|use)\b|\b(?:installation|activation|setup)\s+(?:(?:was|is)\s+(?:(?:slightly|more|very)\s+)*(?:difficult|hard|confusing)|difficulty|problem|issue)\b", 2),
    ("refund_return_defect", r"\b(?:want|need|asked for|request(?:ed)?)\b.{0,25}\b(?:refund|money back|replacement)\b|\breturn(?:ed|ing)?\b.{0,35}\b(?:because|defect|problem|issue|wrong|failed|broken)\b", 3),
    ("fire_department", r"\bfire department\b", 3),
    ("forced_shutdown", r"\b(?:forced|had)\s+to\s+(?:shut|turn)\s+(?:it\s+)?down\b", 3),
    ("waste_money", r"\b(?:wasted?|waste of)\b.{0,20}\b(?:money|\$|\d)\b", 3),
    ("strong_criticism", r"\b(?:terrible|awful|horrible|useless|stupid|poor)\b|\b(?:product|unit|alarm|detector)\s+(?:is|was|seems?)\s+(?:dangerous|unsafe)\b", 3),
    ("explicit_complaint", r"\b(?:my\s+)?(?:only\s+)?complaint\b", 2),
    ("incomplete_used_item", r"\b(?:must have been|appears? to be)\s+(?:used|returned)\b|\barrived\b.{0,25}\bused\b|\b(?:no|missing)\s+(?:box|parts?)\b|\b(?:came|arrived)\b.{0,25}\b(?:no|missing)\s+batter(?:y|ies)\b", 3),
    ("instructions_omit", r"\b(?:instructions?|directions?)\b.{0,120}\b(?:failed|fail|did not|didn['’]t)\s+(?:to\s+)?(?:tell|show|explain|include)\b", 3),
    ("disposal_guidance_missing", r"\bno\s+instructions?\s+for\s+how\s+to\s+dispose\b", 2),
    ("listing_mismatch", r"\b(?:outdated|incorrect|wrong)\s+(?:picture|photo|listing|summary|description)\b|\breceiv(?:e|ed|ing)\b.{0,25}\bwhen\s+expecting\b", 3),
    ("severe_design_flaw", r"\b(?:serious|substantial|major)\s+design\s+flaws?\b|\bnot usable as is\b|\bbuyer beware\b|\bdoes not silence\b", 4),
    ("premature_replacement", r"\b(?:replace|replacement|buy another)\b.{0,45}\b(?:after|within|less than|months?|weeks?|days?|premature|early)\b|\b(?:after|within|less than)\b.{0,45}\b(?:replace|buy another)\b", 3),
    ("premature_eol", r"\b(?:end[ -]?of[ -]?life|battery(?:ies)?\s+(?:was|were|is|are)?\s*dead|already dead)\b.{0,55}\b(?:months?|weeks?|days?|year|early|already|continued|persisted)\b|\b(?:months?|weeks?|days?|year)\b.{0,55}\b(?:end[ -]?of[ -]?life|already dead|continued to (?:beep|chirp))\b", 4),
    ("persistent_chirp", r"\b(?:chirp|beep)(?:ed|ing|s)?\b.{0,35}\b(?:non[ -]?stop|continued|continues|persisted|every minute|middle of the night)\b|\b(?:continued|continues|persisted|non[ -]?stop)\b.{0,35}\b(?:chirp|beep)", 3),
))

DISCLOSURE_PATTERN = re.compile(
    r"\[?\s*this review was (?:collected|submitted) as part of (?:a )?(?:promotion|incentive).*?(?:\]|$)",
    re.IGNORECASE,
)
CONTRAST_PATTERN = re.compile(r"\b(?:but|however|although|though|yet)\b", re.IGNORECASE)
SARCASTIC_PATTERN = re.compile(r"\b(?:great|perfect|love)\b\s*[,!.:-]+\s*(?:another|more|just what)", re.IGNORECASE)
WEAK_POSITIVE = re.compile(r"\b(?:ok|okay|fine|nice|good)\b", re.IGNORECASE)
WEAK_NEGATIVE = re.compile(r"\b(?:issue|problem|confusing|difficult|hard|returned|chirping)\b", re.IGNORECASE)


def _normalize(title: str | None, body: str | None) -> str:
    text = f"{title or ''}. {body or ''}".casefold().replace("%26", " and ")
    text = DISCLOSURE_PATTERN.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()


def _matches(text: str, rules: tuple[_Rule, ...]) -> list[tuple[_Rule, str, int]]:
    found: list[tuple[_Rule, str, int]] = []
    for rule in rules:
        match = rule.pattern.search(text)
        if match:
            prefix = text[max(0, match.start() - 25):match.start()]
            suffix = text[match.end():match.end() + 30]
            context = text[max(0, match.start() - 60):match.end() + 60]
            if rule.code == "false_alarm" and re.search(r"\b(?:no|without|never had|haven['’]t had|have not had|have not had issues? with|haven['’]t had issues? with|not had issues? with)\s*$", prefix):
                continue
            if rule.code == "recommend" and (
                re.search(r"\b(?:not|don['’]t|do not|wouldn['’]t|would not|cannot|can['’]t)\s+$", prefix)
                or re.match(r"\s+(?:ones?|batter(?:y|ies)|method|opening|using|trying)\b", suffix)
            ):
                continue
            if rule.code == "clear_instructions" and re.search(r"\b(?:look|looking)\s+for\s+$", prefix):
                continue
            if rule.code in {"works_as_expected", "failed_operation"} and re.search(r"\bif\b.{0,18}$", prefix):
                continue
            if rule.code in {"failed_operation", "defective", "premature_failure", "premature_replacement", "refund_return_defect"}:
                if re.search(r"\b(?:8|9|10)\s+years?\b", context):
                    continue
            if rule.code == "defective" and re.search(r"\breplac(?:e|ed|ing)\s+(?:an?\s+)?$", prefix):
                continue
            if rule.code == "refund_return_defect" and re.search(r"\b(?:doesn['’]t|does not|won['’]t|will not)\s+$", prefix):
                continue
            found.append((rule, match.group(0), rule.weight))
    return found


def classify_sentiment(title: str | None, body: str | None) -> SentimentDecision:
    """Classify narrative sentiment with contextual, auditable deterministic rules.

    Ratings are intentionally absent from this function. They remain a diagnostic
    fact in the caller and never override explicit review language.
    """
    text = _normalize(title, body)
    if not text or not re.search(r"[a-z0-9]", text):
        return SentimentDecision(IntelligenceSentiment.NEUTRAL, Decimal("0.2000"), (), (), ("no narrative evidence",))

    positive = _matches(text, POSITIVE_RULES)
    negative = _matches(text, NEGATIVE_RULES)
    positive_score = sum(item[2] for item in positive)
    negative_score = sum(item[2] for item in negative)

    # Weak words are usable only when their local context is not negated.
    if not positive and WEAK_POSITIVE.search(text) and not re.search(r"\b(?:not|isn['’]t|wasn['’]t|no)\s+(?:very\s+)?(?:good|nice|ok|okay|fine)\b", text):
        match = WEAK_POSITIVE.search(text)
        positive.append((_Rule("weak_positive", WEAK_POSITIVE, 1), match.group(0), 1))
        positive_score += 1
    if not negative and WEAK_NEGATIVE.search(text):
        match = WEAK_NEGATIVE.search(text)
        negative.append((_Rule("weak_negative", WEAK_NEGATIVE, 1), match.group(0), 1))
        negative_score += 1

    ambiguity: list[str] = []
    if SARCASTIC_PATTERN.search(text):
        ambiguity.append("possible sarcasm")
    if re.search(r"\b(?:mattress|pillow|sheets?|bed frame)\b", text):
        ambiguity.append("narrative appears unrelated to the governed product")
    if re.search(r"\bno instructions?\b.{0,80}\b(?:still|but)\b.{0,30}\b(?:figured it out|works? as it should)\b", text):
        ambiguity.append("instruction issue was explicitly self-resolved")

    if positive_score and negative_score:
        parts = CONTRAST_PATTERN.split(text, maxsplit=1)
        if (negative_score >= 4 and positive_score <= 1) or (negative_score >= 6 and positive_score <= 3):
            label = IntelligenceSentiment.NEGATIVE
            confidence = Decimal("0.9000")
        elif positive_score >= 4 and negative_score <= 1:
            label = IntelligenceSentiment.POSITIVE
            confidence = Decimal("0.8800")
        elif len(parts) == 2:
            before_positive = sum(item[2] for item in _matches(parts[0], POSITIVE_RULES))
            before_negative = sum(item[2] for item in _matches(parts[0], NEGATIVE_RULES))
            after_positive = sum(item[2] for item in _matches(parts[1], POSITIVE_RULES))
            after_negative = sum(item[2] for item in _matches(parts[1], NEGATIVE_RULES))
            if WEAK_POSITIVE.search(parts[1]):
                after_positive += 1
            if WEAK_NEGATIVE.search(parts[0]):
                before_negative += 1
            if after_positive >= 3 and before_negative <= 3 and after_negative == 0:
                label = IntelligenceSentiment.POSITIVE
                confidence = Decimal("0.8800")
            elif after_negative >= 3 and before_positive == 0 and after_positive == 0:
                label = IntelligenceSentiment.NEGATIVE
                confidence = Decimal("0.9200")
            else:
                label = IntelligenceSentiment.MIXED
                confidence = Decimal("0.9000")
        else:
            label = IntelligenceSentiment.MIXED
            confidence = Decimal("0.8800")
    elif positive_score:
        label = IntelligenceSentiment.POSITIVE
        confidence = Decimal("0.9400") if positive_score >= 3 else Decimal("0.8200") if positive_score >= 2 else Decimal("0.6500")
    elif negative_score:
        label = IntelligenceSentiment.NEGATIVE
        confidence = Decimal("0.9500") if negative_score >= 4 else Decimal("0.9000") if negative_score >= 3 else Decimal("0.7600") if negative_score >= 2 else Decimal("0.6500")
    else:
        label = IntelligenceSentiment.NEUTRAL
        confidence = Decimal("0.4000")
        ambiguity.append("no governed polarity evidence")

    if max(positive_score, negative_score) <= 1 and label != IntelligenceSentiment.NEUTRAL:
        ambiguity.append("weak single polarity cue")
    if len(text.split()) <= 3 and max(positive_score, negative_score) < 3:
        ambiguity.append("short narrative")
    if ambiguity:
        confidence = min(confidence, Decimal("0.5500"))

    return SentimentDecision(
        label=label,
        confidence=confidence,
        positive_evidence=tuple(f"{rule.code}:{matched}" for rule, matched, _ in positive),
        negative_evidence=tuple(f"{rule.code}:{matched}" for rule, matched, _ in negative),
        ambiguity_reasons=tuple(ambiguity),
    )
