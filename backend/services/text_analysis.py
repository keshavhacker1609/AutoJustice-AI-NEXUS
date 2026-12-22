"""
Deterministic analysis of a complaint narrative.

Given free text in English, Hindi or romanised Hindi, this module extracts
entities, assigns a category, grades severity, and judges whether there is
enough information to act on. Every result carries the reasons behind it, and
the same text always produces the same result. Rules handle clear cases; a small
local classifier (category_model) covers wording the rules do not recognise. No
network access is needed.

It deliberately does not try to tell a true complaint from a false one by
writing style; there is no sound basis for that. `quality` only separates
actionable, incomplete and unusable submissions.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from services import category_model

CATEGORIES = [
    "Child Safety", "Data Breach", "Extortion", "Impersonation", "Identity Theft",
    "Financial Crime", "Cyber Fraud", "Online Harassment", "Other Cybercrime",
]

MIN_CONFIDENCE = 0.25   # below this, with no rule match, a complaint is left for an officer to categorise
HIGH_LOSS = 100_000     # rupees: loss at or above this is HIGH
MEDIUM_LOSS = 1_000     # rupees: loss at or above this is MEDIUM

_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFC", text or "").translate(_DEVANAGARI_DIGITS)
    text = text.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    return re.sub(r"[ \t]+", " ", text).strip()


# --- Entities ----------------------------------------------------------------

_UNITS = {
    "k": 1_000, "thousand": 1_000, "hazar": 1_000, "hazaar": 1_000, "हजार": 1_000, "हज़ार": 1_000,
    "lakh": 100_000, "lakhs": 100_000, "lac": 100_000, "lacs": 100_000, "लाख": 100_000,
    "crore": 10_000_000, "crores": 10_000_000, "cr": 10_000_000, "करोड़": 10_000_000,
}
_NUM = r"\d[\d,]*(?:\.\d+)?"
_UNIT = r"(?:thousand|hazaa?r|lakhs?|lacs?|crores?|cr|k|हजार|हज़ार|लाख|करोड़)"
_CUR_WORD = r"(?:rupees?|rupaya|rupaye|rupaiya|rupay|rupe|rs|inr|/-|रुपये|रुपए|रुपया|रूपये|रु)"
_RE_AMOUNT = re.compile(
    rf"(?:(?<![a-z])(?:rs|inr|रु)\.?\s*|₹\s*)(?P<a>{_NUM})\s*(?P<au>{_UNIT}(?![a-z]))?"
    rf"|(?<![\w.,@/-])(?P<b>{_NUM})\s*(?P<bu>{_UNIT}(?![a-z]))\s*{_CUR_WORD}?"
    rf"|(?<![\w.,@/-])(?P<c>{_NUM})\s*{_CUR_WORD}(?![a-z])",
    re.I,
)
# A bare number counts as money only next to a payment verb ("paid 11,500 advance").
_MONEY_VERB = (
    r"paid|pay|lost|lose|sent|transferred|debited|deducted|withdrawn|invested|charged|"
    r"nikal\w*|kat\w*|cut|le\s?liy[ea]|de\s?chuk\w*|maang\w*|mang\s+rah\w*|demand\w*|gone|advance"
)
_RE_BARE_AMOUNT = re.compile(
    rf"(?:\b(?:{_MONEY_VERB})\b\D{{0,12}}(?P<a>\d[\d,]{{2,9}})(?![\d/-])"
    rf"|(?<![\w.,@/+-])(?P<b>\d[\d,]{{2,9}})(?![\d/.-])\s+(?:\w+\s+){{0,3}}(?:{_MONEY_VERB})\b)", re.I)

_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*"
_MONTH_HI = r"(?:जनवरी|फरवरी|मार्च|अप्रैल|मई|जून|जुलाई|अगस्त|सितंबर|अक्टूबर|नवंबर|दिसंबर)"
_RE_DATE = re.compile(
    rf"\b\d{{1,2}}[/.-]\d{{1,2}}[/.-]\d{{2,4}}\b|\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTH}\b(?:,?\s+\d{{4}})?"
    rf"|\b{_MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?\b(?:,?\s+\d{{4}})?|\b{_MONTH}\s+\d{{4}}\b"
    rf"|\d{{1,2}}\s+{_MONTH_HI}(?:\s+\d{{4}})?", re.I)
_RE_PHONE = re.compile(r"(?<![\w@.])(?:\+?91[\s-]?|0)?([6-9]\d{4}[\s-]?\d{5})(?!\d)")
_RE_INTL_PHONE = re.compile(r"(?<!\w)\+(?!91)\d{1,3}[\s-]?\d{6,12}(?!\d)")
_RE_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}\b", re.I)
_RE_UPI = re.compile(r"\b[\w.-]{2,}@[a-z][a-z0-9]{1,20}\b(?!\.[a-z])", re.I)
_RE_URL = re.compile(
    r"\bhttps?://[^\s<>\"']+|\bwww\.[^\s<>\"']+"
    r"|\b(?:[a-z0-9-]+\.)+(?:com|in|org|net|xyz|online|site|shop|info|co|me|io|app|top|live|store|example|biz|club)\b(?:/[^\s<>\"',]*)?", re.I)
_RE_HANDLE = re.compile(r"(?<![\w.])@[a-z0-9_.]{3,30}\b|\b(?=\w*[_\d])[a-z][a-z0-9]*_[a-z0-9_]+\b", re.I)
_RE_TXN = re.compile(
    r"\b(?:utr|txn|transaction|reference|ref)\s*(?:id|no|number|ref)?\.?\s*(?:is|was|:|#|-)?\s*"
    r"([a-z]{0,6}\d[a-z0-9]{7,24})\b", re.I)

PLATFORMS = {
    "WhatsApp": r"whats\s?app|व्हाट्सएप|व्हाट्सऐप", "Telegram": r"telegram|\bt\.me/|टेलीग्राम",
    "Instagram": r"instagram|\binsta\b|इंस्टाग्राम", "Facebook": r"facebook|\bfb\b|फेसबुक", "Twitter/X": r"twitter|\bx\.com",
    "Snapchat": r"snapchat", "YouTube": r"youtube", "LinkedIn": r"linkedin", "Gmail": r"\bgmail\b",
    "OLX": r"\bolx\b", "Amazon": r"\bamazon\b", "Flipkart": r"\bflipkart\b", "Meesho": r"\bmeesho\b",
    "Skype": r"\bskype\b", "Quikr": r"\bquikr\b", "Discord": r"\bdiscord\b", "ShareChat": r"\bsharechat\b",
}
PAYMENT_CHANNELS = {
    "UPI": r"\bupi\b|यूपीआई", "PhonePe": r"phone\s?pe\b", "Google Pay": r"\bg\s?pay\b|google\s?pay", "Paytm": r"paytm",
    "BHIM": r"\bbhim\b", "Credit card": r"credit\s?card", "Debit card": r"debit\s?card", "ATM": r"\batm\b",
    "Net banking": r"net\s?banking", "NEFT/RTGS/IMPS": r"\b(?:neft|rtgs|imps)\b",
    "Cryptocurrency": r"bitcoin|\bbtc\b|crypto|\busdt\b|ethereum", "Gift card": r"gift\s?cards?",
}
BANKS = (
    r"\b(?:sbi|state bank|hdfc|icici|axis bank|pnb|punjab national|kotak|canara|bank of baroda|bob|union bank|"
    r"indusind|yes bank|idbi|idfc|bank of india|indian bank|federal bank|rbl|central bank|uco)\b"
)
_RE_SUSPECT = re.compile(
    r"(?:\b(?:named|by the name of|goes by|ex-?colleague|neighbou?r|employee|boyfriend|girlfriend|classmate|manager|landlord|cousin|friend),?"
    r"|\b(?:man|woman|person|boy|girl|guy) (?:named|called))\s+([A-Z][a-z]+(?: [A-Z][a-z]+){0,2})")


@dataclass
class Money:
    value: int
    text: str
    role: str   # lost | demanded | promised | mentioned


@dataclass
class TextAnalysis:
    category: str
    subcategory: str
    risk_level: str
    risk_score: float
    risk_reasons: List[str]
    category_reasons: List[str]
    category_confidence: float
    signals: List[str]
    quality: str                 # GENUINE (actionable) | REVIEW (incomplete) | REJECT (unusable)
    quality_score: float
    quality_reasons: List[str]
    missing_details: List[str]
    entities: Dict[str, object]
    money: List[Money] = field(default_factory=list)
    loss: int = 0
    summary: str = ""


_NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
                 "ek": 1, "do": 2, "teen": 3, "char": 4, "paanch": 5, "panch": 5, "das": 10, "fifteen": 15, "twenty": 20, "fifty": 50}
_RE_NUMBER_WORDS = re.compile(rf"\b({'|'.join(_NUMBER_WORDS)})\s+(?=(?:lakhs?|lacs?|crores?|thousand|hazaa?r)\b)", re.I)
_RE_COMPOUND = re.compile(r"\b(\d+)\s*(?:lakhs?|lacs?)\s+(?:and\s+)?(\d+)\s*(?:thousand|hazaa?r)\b", re.I)


def _expand_numbers(text: str) -> str:
    text = _RE_NUMBER_WORDS.sub(lambda m: f"{_NUMBER_WORDS[m.group(1).lower()]} ", text)
    return _RE_COMPOUND.sub(lambda m: f"Rs {int(m.group(1)) * 100_000 + int(m.group(2)) * 1_000}", text)


def _to_rupees(number: str, unit: Optional[str]) -> int:
    try:
        value = float(number.replace(",", ""))
    except ValueError:
        return 0
    return int(value * _UNITS.get((unit or "").lower(), 1))


_LOST = re.compile(
    r"\b(?:paid|lost|sent|donated|ordered|purchased|took|transferred|debited|deducted|withdrawn|invested|spent|took|taken|stolen|charged|collected|"
    r"purchases?|bought|gone|left|moved?|move|put|paying|cut|kat\w*|nikal\w*|le\s?liy[ea]|de\s?diy[ea]|de\s?chuk\w*|bhej\s?diy[ea]|cheated|duped|"
    r"payment|advances?|dues|loan of)\b|निकाल|ट्रांसफर|कट गए|काट|ठग|भेज दिए|दे दिए", re.I)
_DEMAND = re.compile(
    r"\b(?:demand\w*|asking|asks|asked for|wants?|unless|maang\w*|mang\s+rah\w*|to unlock|or (?:he|she|they)|ransom|protection money|"
    r"penalty|threaten\w*)\b|मांग|माँग", re.I)
_PROMISE = re.compile(r"\b(?:won|lottery|prize|kbc|returns?|profit|salary|offering|earn|jeet\w*|worth of)\b|इनाम|लॉटरी", re.I)
_NO_LOSS = re.compile(
    r"\b(?:(?:did not|didn't|have not|haven't|never|not) (?:pay|paid|lose|lost|send|sent|transfer|transferred|share|deposit|deposited|respond|give|given)\w*(?: (?:anything|any money|money|him|them))?"
    r"|(?:i )?(?:cut|disconnected|hung up|ended) the call|refused|ignored (?:it|the)|no (?:money|amount|loss|financial loss)(?: was| is)?(?: lost)?|lost nothing|nothing was (?:lost|debited)|paise nahi (?:diye|bheje|gaye))\b", re.I)


def _extract_money(text: str) -> List[Money]:
    found: Dict[Tuple[int, int], Tuple[int, str]] = {}
    for m in _RE_AMOUNT.finditer(text):
        number = m.group("a") or m.group("b") or m.group("c")
        unit = m.group("au") or m.group("bu")
        value = _to_rupees(number, unit)
        if value > 0:
            found[m.span()] = (value, m.group(0).strip(" ,."))
    for m in _RE_BARE_AMOUNT.finditer(text):
        key = "a" if m.group("a") else "b"
        span = m.span(key)
        if any(s < span[1] and span[0] < e for s, e in found):
            continue
        value = _to_rupees(m.group(key), None)
        if _RE_PHONE.fullmatch(m.group(key)):
            continue
        year = len(m.group(key)) == 4 and 1990 <= value <= 2100
        if value >= 100 and not year:
            found[span] = (value, m.group(key).strip(","))

    result = []
    for (start, end), (value, raw) in sorted(found.items()):
        # Judge the role of an amount from its own clause, not the whole complaint.
        left = max([text.rfind(c, 0, start) for c in (". ", "; ", "\n", "।")] + [-1]) + 1
        rights = [p for p in (text.find(c, end) for c in (". ", "; ", "\n", "।")) if p != -1]
        clause_left, clause_right = text[left:start], text[end:min(rights) if rights else len(text)]
        near = clause_left[-45:] + " " + clause_right[:45]
        if _PROMISE.search(clause_left[-30:] + clause_right[:12]) and not _LOST.search(clause_left[-20:]):
            role = "promised"
        elif re.match(r"\W*(?:\w+\W+){0,6}(?:which|and|so) (?:i|we) (?:have )?(?:paid|sent|transferred|gave)\b", clause_right, re.I):
            role = "lost"
        elif _DEMAND.search(clause_left[-40:]) and not re.search(r"\b(?:paid|sent|transferred|collected|lost|made me transfer)\b\W*$", clause_left[-25:], re.I):
            role = "demanded"
        elif _DEMAND.search(clause_right[:22]) and not _LOST.search(clause_left[-20:] + clause_right[:15]):
            role = "demanded"
        elif _LOST.search(near):
            role = "lost"
        else:
            role = "mentioned"
        result.append(Money(value, raw, role))
    return result


def _find(patterns: Dict[str, str], text: str) -> List[str]:
    return [name for name, pattern in patterns.items() if re.search(pattern, text, re.I)]


def _unique(items) -> List[str]:
    return list(dict.fromkeys(i for i in items if i))


def extract_entities(text: str) -> Dict[str, object]:
    """Pull verifiable facts out of any text (complaint narrative or OCR output)."""
    text = normalise(text)
    emails = _unique(m.group(0).lower() for m in _RE_EMAIL.finditer(text))
    without_email = _RE_EMAIL.sub(" ", text)
    upi = _unique(m.group(0).lower() for m in _RE_UPI.finditer(without_email))
    without_upi = _RE_UPI.sub(" ", without_email)
    urls = _unique(m.group(0).rstrip(".,)") for m in _RE_URL.finditer(without_upi))
    without_url = _RE_URL.sub(" ", without_upi)
    handles = _unique(m.group(0) for m in _RE_HANDLE.finditer(without_url))
    phones = _unique(re.sub(r"\D", "", m.group(1)) for m in _RE_PHONE.finditer(without_upi))
    phones += _unique(re.sub(r"[\s-]", "", m.group(0)) for m in _RE_INTL_PHONE.finditer(without_upi))
    suspect = _RE_SUSPECT.search(text)
    bank = _unique(m.group(0).upper() if len(m.group(0)) <= 5 else m.group(0).title() for m in re.finditer(BANKS, text, re.I))
    return {
        "suspect": suspect.group(1) if suspect else None,
        "platforms": _find(PLATFORMS, text),
        "payment_channels": _find(PAYMENT_CHANNELS, text),
        "banks": bank,
        "contact_numbers": phones,
        "upi_ids": upi,
        "emails": emails,
        "urls_links": urls,
        "handles": handles,
        "transaction_ids": _unique(m.group(1).upper() for m in _RE_TXN.finditer(text)),
        "dates": _unique(m.group(0) for m in _RE_DATE.finditer(text)),
    }


# --- Signals -----------------------------------------------------------------

def _rx(pattern: str) -> re.Pattern:
    return re.compile(pattern, re.I)


SIGNALS: Dict[str, re.Pattern] = {
    # People
    "minor": _rx(
        r"\b(?:kids?|very young|teenage\w*|class (?:[1-9]|1[0-2])|(?:in|of) (?:class|grade|standard) (?:[1-9]|1[0-2]|[ivx]+)|(?:[1-9]|1[0-2])(?:th|st|nd|rd) (?:class|grade|standard)|schoolgoing|child(?:ren)?|minors?|minor girls?|underage|toddler|school\s?(?:girls?|boys?)|juvenile|bacch[aei]|nabalig)\b"
        r"|\b(?:[1-9]|1[0-7])[\s-]?(?:years?|yrs?|yr|saal)[\s-]?(?:old|ka|ki)\b|\b(?:son|daughter|niece|nephew|brother|sister|student|girl|boy)\w*,? (?:who is |aged )?(?:[5-9]|1[0-7])\b"
        r"|\bclass (?:[1-9]|1[0-2]|[ivx]+)(?:th)? (?:girls?|boys?|students?)|नाबालिग|बच्च[ेीा]|बच्चों"),
    "sexual": _rx(
        r"\b(?:swimsuit|bikini|bath(?:ing|room)|bedroom|abuse videos|touch\w* (?:her|him|himself)|lingerie|topless|undergarments?|physical relations?|sleep with|sex\w*|csam|inappropriate|indecent|porn\w*|nudes?|naked|nudity|obscene|vulgar|explicit|intimate|undress|without clothes|strip|rape|molest\w*|private (?:photos?|pictures?|parts?|videos?|images?)|"
        r"personal (?:photos?|videos?|pictures?)|morphed|body pics?|ashleel|nang[ai])\b|अश्लील|नग्न|निजी (?:तस्वीर|फोटो|वीडियो)"),
    "child_approach": _rx(r"\b(?:persuaded (?:her|him)|not to (?:inform|tell) (?:his|her|the|my)? ?(?:parents|anyone|mother|father|us)|(?:met|talks?|talking|chats?) (?:\w+ ){0,3}on (?:roblox|a game|an app|discord)|groom\w*|turn on the camera|(?:send|asking|asked|asks|share)\b[^.]{0,50}\b(?:pictures?|photos?|selfies?|videos?|meet|acts?|undress|address|secret)|meet (?:him|her|me|alone|in)|lur(?:ed?|ing)|target\w*|exploit\w*|traffick\w*|befriend\w*|pocso|chatting|communicat\w*|contacting|messaging|(?:sends?|sent|sending) (?:her|him|my|messages?|gifts?))\b"),
    # Threat and coercion
    "violent_threat": _rx(
        r"\b(?:(?:cut|slash|disfigure|break|smash) (?:my|his|her|our) (?:face|hands?|legs?|throat|bones?)|(?:send|sending) (?:goons|men) to|beat (?:me|us) up|(?:finish|destroy) (?:me|us|my family)|bullet|with a (?:knife|gun)|(?:will|would|going to|threat\w* to|ko|se) (?:\w+ ){0,2}(?:kill|murder|shoot|stab|burn|attack|rape|kidnap|hurt|beat|harm)|death threats?|acid|jaan se maar\w*|maar (?:dunga|denge|dalunga)|"
        r"shot at|(?:plant\w*|placed) (?:a )?bomb|bomb threat|kidnapp?ed)\b|जान से मार|मार डाल|तेजाब|तेज़ाब"),
    "self_harm": _rx(r"\b(?:suicid\w*|end(?:ing)? my life|kill myself|don't want to live|marne ka man|khudkushi|aatmahatya)\b|आत्महत्या"),
    "blackmail": _rx(r"\b(?:blackmail\w*|ransom (?:email|note|call|demand)|compromising (?:material|video|photos?)|extort\w*|sextort\w*|protection money|hafta|rangdari)\b|ब्लैकमेल|रंगदारी"),
    "release_threat": _rx(
        r"\b(?:(?:otherwise|or else|unless|if i (?:do not|don't))\b[^.]{0,80}\b(?:pictures?|photos?|videos?|clips?|chats?|reviews?)|(?:pictures?|photos?|videos?|clips?|chats?) will (?:reach|go to|be (?:sent|shared|shown|posted))|listed the names of my (?:relatives|contacts|family|friends)|before midnight|threat\w*|will|would|or (?:he|she|they)|otherwise|warna|nahi to|unless|dhamki)\b[^.।]{0,70}\b(?:leak|send|share|release|post|upload|circulate|publish|expose|viral|bhej|goes?|forward)\w*"
        r"|\bthreat\w* to (?:leak|send|share|release|post|upload|expose)|वायरल[^.।]{0,20}धमकी|धमकी[^.।]{0,40}वायरल"),
    "money_demand": _rx(
        r"\b(?:(?:give|send|transfer|pay) (?:him|her|them|me) (?:rs|₹|\d|one|two|five|ten)|unless (?:i|we|you) (?:send|pay|give|transfer)|message to transfer|want(?:s)? (?:double|more money|the money)|or (?:give|pay) (?:him|her|them)|demand\w*|asks? (?:for )?(?:money|payment)|seeks? (?:money|payment)|asking (?:for )?(?:money|rs|₹|\d)|wants? (?:rs|₹|\d|money|payment)|unless i pay|pay (?:rs\.?|₹)?\s?[\d,]+ or|paise maang\w*|maang rah\w*|mang rah\w*|and asking for money|asking for money)"
        r"|मांग रह|माँग रह|पैसे मांग"),
    "account_hostage": _rx(r"\b(?:lending app|loan app|recovery agents?|(?:called|calling|told) (?:my|all my) (?:colleagues|contacts|relatives)[^.]{0,40}|locked|hijacked|took over|captured) (?:my|our)\b[^.]{0,60}\b(?:wants?|demands?|asking|pay)\b"),
    # Unauthorised transactions
    "unauthorised_debit": _rx(
        r"\b(?:(?:atm )?withdrawals?|(?:fixed deposit|savings|fd|balance)\b[^.]{0,60}(?:broken|moved|gone|emptied|nil|zero)|unknown (?:beneficiary|payee|transaction)|saaf ho gay[ea]|(?:is|was|been|being) (?:charged|billed) to my|(?:went|gone|moved|sent) to (?:some|an? unknown|a gaming|another)|khaali|khali ho|debited|deducted|withdrawn|(?:vanished|missing|disappeared|siphoned|emptied|drained|stolen) (?:\w+ )?(?:from|out of)|cut gay[ea]|kat gay[ea]|nikal (?:gay[ea]|liy[ea])|nikaal liy[ea]|(?:left|gone from|disappeared from) (?:my|his|her|our)\b[^.]{0,25}account|transferred out|from (?:my|his|her|our) (?:\w+ ){0,2}(?:account|wallet|card)|se (?:\S+ ){0,3}(?:cut|kat|nikal)\w*)\b"
        r"|खाते से|निकाल लिए|यूपीआई से"),
    "credential_theft": _rx(
        r"\b(?:(?:filled|entered|gave|typed|shared|told)\b[^.]{0,30}(?:card (?:number|details)|bank details|password|expiry)|app download kar\w*|install(?:ed)? (?:an |the )?(?:app|apk)|\bapk\b|reward points|pension update|life certificate|bank wala|otp|pin|cvv|kyc|one[- ]time password|any\s?desk|team\s?viewer|quick\s?support|screen[- ]?shar\w*|remote (?:access|app)|sim (?:swap|stopped|card stopped)|shared (?:a |the )?code|collect request|skimm\w*|clon\w*)\b|ओटीपी|पिन\b"),
    "card_misuse": _rx(r"\b(?:card was (?:in|with) (?:my|me)|card (?:is|was) (?:still )?with me|every month by an app|auto[- ]?debit|subscription|used my|my) (?:\w+ ){0,2}(?:credit|debit|atm) ?card\b|\btwice from my card\b|\bnot (?:done|authori[sz]ed?|authori[sz]e) (?:any |the |this |that )?(?:\w+ )?(?:transaction|payment)"),
    "phishing_link": _rx(r"\b(?:clicked?|opened|link)\b[^.]{0,50}\b(?:link|deducted|debited|cut|gaye)\b|\bphishing\b|link bhej\w*"),
    "bank_poser": _rx(r"\b(?:posing as|claiming to be|pretend\w* to be|said he was|said she was|from|as)\b[^.]{0,20}(?:bank\b|hdfc|sbi|icici|customer care)|\bcustomer care\b|बैंक (?:अधिकारी|मैनेजर)"),
    # Deceived into paying
    "shopping_fraud": _rx(
        r"\b(?:bought|hired|caterer|reseller|passes|vendor|contractor|token|never turned up|did not (?:turn up|show up|come|send|deliver)|duplicates?|counterfeit|advance|deposit for|rent(?:al|ed)?|broker|flat|pg accommodation|second hand|warranty|order(?:ed)?|purchas(?:e|ed)|donat(?:ed|ion)|insurance policy|admission|seat reservation|premium|never (?:received|arrived|transferred|delivered)|seller|buyer|deliver(?:ed|y)|marketplace|olx|refund|product|parcel never|courier receipt|booked|booking|qr code|hotel|accommodation|tickets?)\b"),
    "job_fraud": _rx(r"\b(?:selected for|college under|management quota|admission in|uniform|training fee|agent for|abroad|placement|scholarship|job|recruit\w*|work from home|part[- ]time|data entry|typing|registration fee|offer letter|interview|visa|work permit|naukri|placement)\b|नौकरी"),
    "investment_fraud": _rx(r"\b(?:shares|before listing|unlisted|chit fund|deposit scheme|scheme|broker persuaded|staking|mining|tokens?|invest\w*|trading|stock tips?|crypto trading|returns|withdrawal|ponzi|mlm|forex|ipo|mutual fund|doubl\w* (?:my |your )?money)\b|निवेश"),
    "task_fraud": _rx(r"\b(?:tasks?|like (?:youtube )?videos|rating hotels|prepaid task)\b"),
    "prize_fraud": _rx(r"\b(?:black magic|puja|pandit|astrolog\w*|tantrik|baba|vashikaran|gift card won|free (?:recharge|phone|laptop|gift)|scratch card|cashback|lottery|lucky draw|kbc|prize|won (?:a|rs|kbc)|gift parcel|customs has held|processing fee|file charge|personal loan at)\b|लॉटरी|इनाम"),
    "romance_fraud": _rx(r"\b(?:matrimonial site|dating (?:app|site)|met (?:a|this) (?:woman|man|girl|guy))\b"),
    "cheated": _rx(r"\b(?:(?:do|does|did) not exist|never heard of (?:him|her|them|it)|(?:is|was) (?:fake|bogus)|not genuine|(?:phone|number) is (?:switched )?off|blocked me|cheat\w*|scam\w*|fraud\w*|duped|dhokha|thag\w*|online fraud)\b|ठग|धोखा|धोखाधड़ी"),
    # Pretending to be someone
    "official_poser": _rx(
        r"\b(?:court order|telecom department|number will be (?:disconnected|blocked|deactivated)|cleared? my name|stay in my room|verification of my accounts|electricity (?:officer|department)|legal notice|summons|cbi|customs|narcotics|enforcement directorate|government officer|govt officer|\bed\b|trai|rbi officers?|income tax (?:officer|official|department)|police uniform|police officer|cyber police|court notice|digital arrest|money laundering|had drugs|arrest warrant|(?:prime minister|chief minister|government|ministry|embassy|court|police|supreme court)(?:\'s)? (?:office|department|officer|official)|threatening arrest|(?:fake|bogus) (?:rbi|police|cbi|customs|government|court)|(?:fake|bogus|posing as an?|impersonat\w+ an?|pretend\w* to be an?) (?:\w+ ){0,3}(?:officers?|officials?|inspector|judge|magistrate|lawyer|advocate|doctor|minister|police(?:man)?|court|agent|commissioner|collector))\b|डिजिटल अरेस्ट"),
    "known_person_poser": _rx(
        r"\b(?:(?:bank|account) details were changed|turned out not to be from|using the (?:dp|photo|picture|name) of (?:our|my|the)|(?:dp|photo) of (?:our|my)|principal|supplier'?s|not (?:really )?(?:him|her|them)\b|wrong party|boss'?s?|managing director|\bceo\b|\bmd\b|director|voice (?:exactly )?(?:like|clon\w*)|cloned voice|pretend\w* to be (?:my|our)|(?:my|a) friend'?s? (?:hacked )?(?:whatsapp|account|number)|"
        r"looked like it was from|(?:nephew|cousin|uncle|brother|son|friend|relative) (?:saying|asking|in trouble|had an accident)|(?:email|message)s? (?:\w+ ){0,4}from (?:our|my) (?:ceo|director|manager|principal|boss))\b"),
    "generic_poser": _rx(r"\b(?:impersonat\w*|posing as|posed as|pretend\w* to be|in the guise of)\b"),
    "business_poser": _rx(r"\b(?:pretending to be|in the name of|copy of|clone of|fake (?:page|website|site) of) (?:our|my) (?:company|shop|business|brand|firm|ngo|store|school|college|clinic|hospital|organi[sz]ation)|(?:using|in) (?:my|our) (?:company|shop|business|brand|firm|ngo|store|organi[sz]ation)(?:'s)? name|(?:fake|duplicate|cloned?) (?:website|page|app|campaign|store)\b[^.]{0,40}\b(?:our|my) (?:company|shop|business|brand|firm|ngo|store|organi[sz]ation)|\bfake website of\b"),
    # Identity misuse
    "fake_profile": _rx(
        r"\b(?:pretending to be me|(?:pictures?|photos?) (?:lifted|taken|copied|stolen) from my|posing as me|as if (?:he|she|it) (?:is|was|were) me|someone else is using my|(?:fake|duplicate|cloned|false) (?:\w+ ){0,2}(?:profiles?|accounts?|id|page)|impersonat\w+ me|profile with my|(?:my|our) (?:photos?|pictures?|name)[^.]{0,30}(?:being used|used on|using)|using my (?:name|photos?|pictures?|identity)|mere naam se)\b|फर्जी (?:प्रोफाइल|आईडी|अकाउंट)"),
    "document_misuse": _rx(
        r"\b(?:cibil|copy of my (?:pan|aadhaa?r|id)|never (?:dealt with|taken any loan|applied)|linked to a fraud case|(?:loan|sim cards?|credit card|company|account|registered|return)[^.]{0,70}\b(?:my (?:pan|aadhaa?r|documents|name)|never applied|did not apply|with my pan)|(?:my|mera) (?:pan|aadhaa?r)[^.]{0,30}(?:used|misus\w*|issue)|submitted my documents|(?:used?|using|stole\w*|misus\w*|forged?|cop(?:y|ied)) (?:of )?(?:my|our) (?:\w+ ){0,2}(?:pan|aadhaa?r|passport|voter id|driving licen[cs]e|licen[cs]e|gst\w*|id card|identity|company id|documents?|signature|certificates?|marksheet)|(?:my|our) (?:\w+ ){0,2}(?:pan|aadhaa?r|passport|voter id|licen[cs]e|gst|identity|documents?)\b[^.]{0,50}\b(?:stolen|used|misused|forged|issued?)|identity theft|(?:opened|registered|taken|filed|obtained|created|availed)\b[^.]{0,50}\b(?:in my name|using my identity|on my name))\b"),
    # Systems and accounts
    "ransomware": _rx(r"\b(?:(?:screen|computers?|systems?)\b[^.]{0,60}(?:skull|wallet address|countdown|ransom)|none of (?:the|our) (?:computers|systems|files)|ransomware|encrypted|\.locked|decrypt\w*|files (?:are|were) (?:locked|encrypted)|bitcoin to unlock)\b"),
    "account_takeover": _rx(
        r"\b(?:locked out of my|logins? from|login (?:email|number) (?:now|has|was)|sent mails were deleted|someone (?:else )?(?:is )?(?:logged in|using my account)|otp requests i did not make|recovery (?:email|number|phone)|(?:account|gmail|instagram|facebook|email|whatsapp|insta|id|channel|website)[^.]{0,30}(?:hack\w*|compromised|taken over)|hacked my|logged in to my|(?:changed|reset) (?:the |my )?(?:password|recovery)|cannot (?:log ?in|access)|can no longer log in|defaced|admin password|hack(?:ed|er|ing)|unauthori[sz]ed (?:access|login)|(?:used?|using|stole\w*|captured|access\w*) (?:my|our) (?:\w+ ){0,4}(?:credentials?|password|login|account|server|network|system|database|cloud|phone|laptop|computer)|(?:accessed|breached|entered|broke into) (?:our|my|the)\b|(?:was|were|been) (?:breached|accessed|infiltrated)|without (?:my )?authori[sz]ation|login credentials)\b|हैक"),
    "data_leak": _rx(
        r"\b(?:(?:pen ?drive|hard ?disk|copy|took|taken) (?:with |of )?(?:the )?(?:details|records|data|list)|details of all (?:our|the)|joined a (?:rival|competitor)|policy ?holders|data ?(?:breach|leak\w*|theft)|(?:data|records|details|information|source code|files|documents) (?:\w+ ){0,5}(?:leaked|stolen|exposed|exfiltrated|posted on|sold|copied|compromised|dumped)|(?:exfiltrat\w+|stole) (?:\w+ ){0,4}data|proprietary data|dark ?web|customer (?:database|data)|patient (?:list|records?)|(?:downloaded|copied|stole|leaked|selling)[^.]{0,40}(?:database|records|data|customer list)|for sale on (?:a|the) (?:\w+ )?(?:forum|market\w*)|\d[\d,]* (?:records|entries))\b"),
    "malware": _rx(r"\b(?:virus(?:es)?|malicious (?:file|app|software|link)|malware|trojan|spyware|keylogger)\b"),
    "insider": _rx(r"\b(?:(?:executive|manager|staff|employee|engineer|accountant)\b[^.]{0,30}\b(?:resigned|left|quit|terminated)|former|ex-?) ?employee\b"),
    # Harassment
    "abuse": _rx(
        r"\b(?:characterless|jokes about|bad messages|dirty (?:messages|talk)|calls? me (?:names|a)|calling me|mock\w*|taunt\w*|body ?sham\w*|casteist|rude|abus\w*|threatening (?:messages?|calls?|emails?)|hateful|slurs?|hate (?:speech|messages?)|offensive|unwanted|vulgar|obscene (?:language|words|messages?)|insult\w*|bully\w*|troll\w*|harass\w*|gaali|gali de|bad words|indecent|lewd|troubling me|humiliat\w*)\b|गाली|परेशान कर"),
    "stalking": _rx(
        r"\b(?:missed calls|waits outside|messages (?:me )?every day|calls (?:me )?(?:daily|every day)|(?:daily|every day|every night) (?:from|by)|\d+ times (?:today|a day|daily)|keeps? (?:on )?\w+ing me|won't leave me|shows up at|(?:cyber ?)?stalk\w*|(?:posts?|posting|shares?|sharing) my (?:location|address|phone|number|personal details)|(?:track|monitor)(?:s|ing|ed)? my (?:location|movements?|phone|activity)|repeatedly (?:calls?|calling|messag\w+|contact\w*)|follow(?:ed|ing|s) me|keeps? (?:calling|messaging|sending|making|contacting)|new accounts? to (?:message|contact)|even after i blocked|tracks? (?:me|when|my)|strangers call me|my phone number in groups)\b"),
    "synthetic_media": _rx(r"\b(?:deep ?fakes?|(?:ai|computer)[- ]generated|morphed|face ?swap\w*|using ai)\b"),
    "defamation": _rx(r"\b(?:defam\w*|false (?:stories|rumou?rs|information|allegations)|spreading (?:rumou?rs|lies|false)|character on|meme page)\b|बदनाम"),
    "intimate_images": _rx(
        r"\b(?:(?:secretly )?(?:filmed|recorded|photographed) (?:me|her)|hidden camera|clips? of (?:myself|me)|(?:our|my) (?:pictures|photos|videos) will|after a video (?:chat|call)|(?:intimate|nude|private|naked|morphed|obscene edited|personal)\s(?:\w+\s)?(?:photos?|pictures?|videos?|images?|clips?)|recorded me|recording (?:of me|to)|screen recording|photo edit\w*|without my consent)\b|निजी (?:तस्वीर|फोटो|वीडियो)"),
    "published": _rx(r"\b(?:(?:clip|video|photos?|pictures?) (?:is|are) on (?:a|the)|on a telegram group|posted|uploaded|shared|circulat\w*|published|went viral|have seen)\b"),
    # Other offences
    "copyright": _rx(r"\b(?:re-?uploads?|my logo (?:cropped|removed)|my (?:\w+ )?(?:videos|music|articles|designs|photographs)[^.]{0,40}(?:cropped|as (?:his|her|their) own|without credit)|stealing my content|copyright\w*|pirat\w*|without permission at|intellectual property|plagiari\w+|my (?:paid )?(?:course|book|software|song|film)s?\b[^.]{0,40}(?:pdf|streaming|without permission))\b"),
    "illegal_trade": _rx(r"\b(?:guns?|weapons?|firearms?|narcotics|drugs (?:online|with)|fake currency|dark ?web market)\b"),
    "civil_dispute": _rx(r"\b(?:owes? me|not (?:returning|repaying|returned)|had given (?:him|her)|lent (?:him|her)|borrowed|business partner|property dispute|promised to marry|not paying (?:rent|salary))\b"),
    "obscene_content": _rx(r"\b(?:porn\w*|obscene|vulgar|sexual videos?)\b|अश्लील"),
}

# category -> {signal: weight}
WEIGHTS: Dict[str, Dict[str, float]] = {
    "Financial Crime": {"unauthorised_debit": 3, "credential_theft": 3, "card_misuse": 3, "phishing_link": 2, "bank_poser": 2},
    "Cyber Fraud": {"shopping_fraud": 2.5, "job_fraud": 3, "investment_fraud": 3.5, "task_fraud": 3, "prize_fraud": 3.5, "romance_fraud": 2, "cheated": 1.5},
    "Impersonation": {"generic_poser": 3, "official_poser": 4.5, "known_person_poser": 4, "business_poser": 5},
    "Identity Theft": {"fake_profile": 4, "document_misuse": 5},
    "Extortion": {"blackmail": 5, "release_threat": 3, "money_demand": 2.5, "account_hostage": 5},
    "Data Breach": {"ransomware": 8, "account_takeover": 3.5, "data_leak": 5, "insider": 1, "malware": 2},
    "Online Harassment": {"abuse": 3, "stalking": 3, "violent_threat": 4, "defamation": 3, "intimate_images": 1.5, "published": 0.5, "synthetic_media": 2},
    "Other Cybercrime": {"copyright": 6, "illegal_trade": 6, "malware": 1.5},
}

SIGNAL_LABELS = {
    "minor": "refers to a child", "sexual": "sexual content", "child_approach": "approach towards a child",
    "violent_threat": "threat of physical violence", "self_harm": "complainant mentions self-harm",
    "blackmail": "blackmail or extortion described", "release_threat": "threat to release material",
    "money_demand": "money demanded", "account_hostage": "account held for payment",
    "unauthorised_debit": "money taken from an account", "credential_theft": "OTP, PIN, SIM or remote access involved",
    "card_misuse": "payment card misused", "phishing_link": "phishing link", "bank_poser": "caller posed as bank or customer care",
    "shopping_fraud": "purchase or booking fraud", "job_fraud": "job, visa or recruitment fraud",
    "investment_fraud": "investment or trading fraud", "task_fraud": "paid-task fraud", "prize_fraud": "prize, parcel or loan-fee fraud",
    "romance_fraud": "contact through a dating or matrimonial site", "cheated": "cheating described",
    "official_poser": "posed as a government or police official", "known_person_poser": "posed as someone known to the victim",
    "generic_poser": "impersonation described", "synthetic_media": "altered or generated media",
    "business_poser": "posed as the complainant's business", "fake_profile": "fake profile or misuse of photos",
    "document_misuse": "identity documents misused", "ransomware": "systems encrypted for ransom",
    "account_takeover": "account taken over", "data_leak": "records stolen or leaked", "malware": "malware suspected",
    "insider": "former employee involved", "abuse": "abusive or insulting messages", "stalking": "repeated unwanted contact",
    "defamation": "false statements published", "intimate_images": "intimate or altered images involved",
    "published": "material already published", "copyright": "copyright infringement", "illegal_trade": "sale of prohibited goods",
    "obscene_content": "obscene material", "civil_dispute": "may be a civil or personal dispute",
}


def _score_categories(signals: List[str], money: List[Money]) -> Dict[str, float]:
    present = set(signals)
    scores = {cat: sum(w for s, w in weights.items() if s in present) for cat, weights in WEIGHTS.items()}
    scores["Child Safety"] = 0.0
    if "minor" in present and present & {"sexual", "child_approach", "obscene_content"}:
        scores["Child Safety"] = 12.0

    demanded = any(m.role == "demanded" for m in money)
    coerced = present & {"release_threat", "blackmail", "violent_threat"}
    if coerced and (present & {"money_demand"} or demanded):
        scores["Extortion"] += 4
    if "blackmail" not in present and "money_demand" not in present and "account_hostage" not in present and not demanded:
        scores["Extortion"] = 0.0          # a threat with no demand is harassment, not extortion
    if "official_poser" in present and "blackmail" not in present:
        scores["Extortion"] *= 0.4         # "digital arrest" and fake-officer calls
    if "civil_dispute" in present and not present & {"abuse", "blackmail", "violent_threat", "stalking", "account_hostage", "money_demand", "release_threat", "investment_fraud", "sexual"}:
        scores["Cyber Fraud"] *= 0.2       # an unpaid personal debt is not a cyber offence
    # Money that leaves an account without the victim choosing to pay is not purchase fraud.
    if present & {"credential_theft", "card_misuse"} and "unauthorised_debit" in present:
        scores["Financial Crime"] += 2
    if "document_misuse" in present:
        scores["Financial Crime"] *= 0.4
        scores["Cyber Fraud"] *= 0.6
        scores["Data Breach"] *= 0.5
        if "official_poser" in present:
            scores["Identity Theft"] *= 0.5   # "your Aadhaar was used in a crime" is the caller's script
    if "fake_profile" in present and "stalking" not in present:
        scores["Impersonation"] -= min(scores["Impersonation"], 3) if "official_poser" not in present else 0
    if "bank_poser" in present and "official_poser" not in present:
        scores["Impersonation"] -= min(scores["Impersonation"], 3)
    if "credential_theft" in present and any(m.role == "lost" for m in money):
        scores["Financial Crime"] += 2
        scores["Data Breach"] *= 0.5
    if "ransomware" in present:
        scores["Extortion"] *= 0.4
    if present & {"known_person_poser", "business_poser"}:
        scores["Data Breach"] *= 0.5       # a friend's hacked account used to ask for money
        scores["Identity Theft"] *= 0.7
    return scores


SUBCATEGORY = {
    "Child Safety": [("child_approach", "Online grooming"), ("sexual", "Sexual content involving a child")],
    "Financial Crime": [("card_misuse", "Card fraud"), ("credential_theft", "OTP / remote-access fraud"), ("phishing_link", "Phishing"), ("unauthorised_debit", "Unauthorised transaction")],
    "Cyber Fraud": [("investment_fraud", "Investment fraud"), ("job_fraud", "Job / visa fraud"), ("task_fraud", "Task fraud"), ("prize_fraud", "Prize / advance-fee fraud"), ("romance_fraud", "Romance fraud"), ("shopping_fraud", "Purchase / booking fraud")],
    "Impersonation": [("official_poser", "Fake official / digital arrest"), ("business_poser", "Fake business page"), ("known_person_poser", "Posing as a known person"), ("generic_poser", "Impersonation")],
    "Identity Theft": [("document_misuse", "Misuse of identity documents"), ("fake_profile", "Fake profile")],
    "Extortion": [("intimate_images", "Sextortion"), ("sexual", "Sextortion"), ("account_hostage", "Account held to ransom"), ("violent_threat", "Threat to life for money"), ("blackmail", "Blackmail")],
    "Data Breach": [("ransomware", "Ransomware"), ("data_leak", "Data theft"), ("account_takeover", "Account takeover")],
    "Online Harassment": [("violent_threat", "Threat of violence"), ("intimate_images", "Non-consensual intimate images"), ("stalking", "Cyber stalking"), ("defamation", "Defamation"), ("abuse", "Abusive messages")],
    "Other Cybercrime": [("illegal_trade", "Sale of prohibited goods"), ("copyright", "Copyright infringement"), ("malware", "Malware"), ("civil_dispute", "Possible civil dispute")],
}


def _format_inr(value: int) -> str:
    digits = str(value)
    if len(digits) <= 3:
        return f"Rs {digits}"
    head, tail = digits[:-3], digits[-3:]
    head = re.sub(r"(?<=\d)(?=(\d\d)+$)", ",", head)
    return f"Rs {head},{tail}"


def _grade_risk(category: str, signals: List[str], loss: int, no_loss: bool, usable: bool, specific: bool) -> Tuple[str, float, List[str]]:
    present = set(signals)
    if not usable:
        return "LOW", 0.10, ["No usable complaint content"]
    high, medium = [], []
    if category == "Child Safety":
        high.append("Possible sexual exploitation of a child")
    if "self_harm" in present:
        high.append("Complainant may be at risk of self-harm")
    if "violent_threat" in present:
        high.append("Threat of physical violence")
    if category == "Extortion":
        high.append("Active extortion attempt")
    if category == "Online Harassment" and "intimate_images" in present and "published" in present:
        high.append("Intimate images published without consent")
    if "ransomware" in present:
        high.append("Systems disabled by ransomware")
    if "data_leak" in present:
        high.append("Personal records of other people exposed")
    if "illegal_trade" in present:
        high.append("Prohibited goods offered for sale")
    if loss >= HIGH_LOSS:
        high.append(f"Reported loss of {_format_inr(loss)}")

    if not high:
        if loss >= MEDIUM_LOSS:
            medium.append(f"Reported loss of {_format_inr(loss)}")
        if "account_takeover" in present and category == "Data Breach":
            medium.append("Account is under someone else's control")
        if category == "Identity Theft":
            medium.append("Identity is being misused")
        if category == "Online Harassment" and specific:
            medium.append("Continuing harassment")
        if category == "Impersonation" and not no_loss and specific:
            medium.append("Impersonation of a person or organisation")
        if "copyright" in present:
            medium.append("Continuing infringement")
        if no_loss and loss == 0 and category in ("Impersonation", "Cyber Fraud", "Financial Crime"):
            medium = []

    if high:
        score = 0.80 + 0.05 * (len(high) - 1)
        if loss >= 1_000_000:
            score += 0.05
        return "HIGH", round(min(score, 0.98), 2), high
    if medium:
        score = 0.50 + 0.05 * (len(medium) - 1)
        if loss >= 50_000:
            score += 0.08
        return "MEDIUM", round(min(score, 0.68), 2), medium
    if no_loss:
        return "LOW", 0.20, ["Attempt reported; no loss occurred"]
    if loss:
        return "LOW", 0.25, [f"Reported loss of {_format_inr(loss)}"]
    return "LOW", 0.20, ["No loss, threat or continuing harm described"]


# --- Quality -----------------------------------------------------------------

_PLACEHOLDER = _rx(r"\[(?:victim|suspect|date|name|amount|place)[^\]]*\]|insert (?:your )?name|\bxyz person\b|\babc (?:reason|mobile|person)\b|lorem ipsum|describe the incident here")
_TEST = _rx(r"\b(?:testing|test (?:message|complaint|submission|report)|(?:checking|check) if this|dummy (?:data|complaint))\b")
_FUNCTION_WORDS = set((
    "a an the i me my we our you your he she they his her their it is was were are am be been being has have had do did does not no "
    "to of in on at for from by with and or but if that this who which when after before then as so also there will would can could "
    "ne ka ki ke ko se me mein main mera mere meri hai hain tha thi the ho raha rahe rahi kar karke gaya gaye liya liye diya aur par pe "
    "koi kisi nahi mujhe usne uska uske woh ye yeh bola bolkar phir warna ab kiya"
).split())
_WORD = re.compile(r"[^\W\d_]+(?:'[a-z]+)?", re.U)


def _unusable_reason(text: str) -> Optional[str]:
    lower = text.lower()
    # \w misses Devanagari vowel signs, so count words on whitespace as well.
    tokens = [t for t in re.split(r"[\s,.;:!?]+", lower) if t]
    words = [w for w in _WORD.findall(lower)]
    if len(tokens) < 3:
        return "Too short to describe an incident"
    if _PLACEHOLDER.search(lower):
        return "Contains unfilled template placeholders"
    if _TEST.search(lower) and len(tokens) < 15:
        return "Appears to be a test submission"
    if len(tokens) >= 5 and len(set(tokens)) / len(tokens) <= 0.45:
        return "Same words repeated without a description"
    if any(re.fullmatch(r"(.)\1{5,}", t) for t in tokens):
        return "Contains meaningless repeated characters"
    has_devanagari = re.search(r"[\u0900-\u097F]", text)
    if not has_devanagari and len(tokens) >= 5:
        share = sum(w in _FUNCTION_WORDS for w in words) / max(len(words), 1)
        if share < 0.08 and not re.search(r"\d", text):
            return "List of words rather than a description"
    return None


def _judge_quality(text: str, entities: Dict[str, object], money: List[Money], signals: List[str]):
    reason = _unusable_reason(text)
    if reason:
        return "REJECT", 0.10, [reason], []
    present = {
        "amount": bool(money),
        "date": bool(entities["dates"]),
        "contact number": bool(entities["contact_numbers"]),
        "UPI ID or transaction reference": bool(entities["upi_ids"] or entities["transaction_ids"]),
        "link, email or username": bool(entities["urls_links"] or entities["handles"] or entities["emails"]),
        "name of suspect": bool(entities["suspect"]),
    }
    weight = sum(present.values()) + 0.5 * bool(entities["platforms"] or entities["banks"] or entities["payment_channels"])
    words = len(text.split())
    reasons = [f"States {name}" for name, ok in present.items() if ok]
    wanted = ["date"] if not money else ["date", "UPI ID or transaction reference"]
    missing = [n for n in wanted if not present[n]]
    if not (present["contact number"] or present["link, email or username"] or present["name of suspect"] or present["UPI ID or transaction reference"]):
        missing.append("any identifier for the suspect (number, UPI ID, link or name)")
    if words >= 12 and weight >= 1:
        return "GENUINE", round(min(0.74 + 0.05 * weight, 0.98), 2), reasons, missing
    # A coherent account of a recognisable offence is actionable even without identifiers.
    if words >= 18 and signals:
        return "GENUINE", 0.74, reasons or ["Clear account of the incident"], missing
    score = 0.40 + min(weight, 2) * 0.08 + (0.05 if signals else 0)
    return "REVIEW", round(score, 2), reasons + ["Too little detail to act on; contact the complainant"], missing


def _summarise(category: str, sub: str, entities, loss: int, demanded: int, reasons: List[str], quality: str) -> str:
    if quality == "REJECT":
        return "The submission does not contain a usable description of an incident."
    parts = [f"{sub} ({category})." if sub != category else f"{category}."]
    if loss:
        parts.append(f"Reported loss: {_format_inr(loss)}.")
    if demanded:
        parts.append(f"Amount demanded: {_format_inr(demanded)}.")
    if entities["platforms"]:
        parts.append(f"Platform: {', '.join(entities['platforms'])}.")
    if entities["payment_channels"]:
        parts.append(f"Payment channel: {', '.join(entities['payment_channels'])}.")
    leads = entities["contact_numbers"] + entities["upi_ids"] + entities["urls_links"] + entities["handles"]
    if leads:
        parts.append(f"Leads: {', '.join(leads[:5])}.")
    if entities["dates"]:
        parts.append(f"Date stated: {entities['dates'][0]}.")
    parts.append(f"Priority basis: {'; '.join(r[0].lower() + r[1:] for r in reasons)}.")
    return " ".join(parts)


def analyse(text: str) -> TextAnalysis:
    text = normalise(text)
    entities = extract_entities(text)
    money = _extract_money(_expand_numbers(text))
    narrative = _RE_URL.sub(" site ", _RE_HANDLE.sub(" account ", _RE_UPI.sub(" upi ", _RE_EMAIL.sub(" email ", text))))
    signals = [name for name, pattern in SIGNALS.items() if pattern.search(narrative)]
    quality, quality_score, quality_reasons, missing = _judge_quality(text, entities, money, signals)
    usable = quality != "REJECT"

    scores = _score_categories(signals, money) if usable else {}
    category, best = "Other Cybercrime", 0.0
    for name in CATEGORIES:
        if scores.get(name, 0.0) > best:
            category, best = name, scores[name]
    total = sum(scores.values()) or 1.0
    confidence = best / total if best else 0.0

    # Strong, unambiguous rule matches stand on their own. Otherwise the rule
    # scores and the statistical model vote, weighted by how strong the rules are.
    by_model = False
    if usable and not (best >= 4 and confidence >= 0.6):
        prediction = category_model.predict_all(text)
        if prediction:
            strength = min(best / 6, 1.0)
            combined = {c: prediction.get(c, 0.0) + strength * scores.get(c, 0.0) / total for c in CATEGORIES}
            rules_category = category
            category = max(CATEGORIES, key=combined.get)
            confidence = combined[category] / (1 + strength)
            by_model = category != rules_category or best < 1.5
    confidence = round(confidence, 2)

    no_loss = bool(_NO_LOSS.search(text))
    losses = [m.value for m in money if m.role == "lost"]
    loss = max(losses) if losses else 0
    if no_loss and not re.search(r"\b(?:debited|deducted|withdrawn|transferred|invested|nikal|cut)\b", text, re.I):
        loss = 0
    if not loss and not no_loss and category not in ("Extortion", "Data Breach"):
        loss = max([m.value for m in money if m.role == "mentioned"] or [0])
    demanded = max([m.value for m in money if m.role == "demanded"] or [0])

    specific = quality == "GENUINE"
    level, score, reasons = _grade_risk(category, signals, loss, no_loss, usable, specific)
    present = set(signals)
    unclassified = usable and best < 1.5 and confidence < MIN_CONFIDENCE
    if usable and level == "LOW" and not no_loss and not loss and len(text.split()) >= 10 and "malware" not in present:
        # Never present "not recognised" as "not serious".
        level, score = "MEDIUM", 0.45
        reasons = ["Severity could not be established automatically; an officer must assess it"]
    if "civil_dispute" in present and not present & {"stalking", "account_hostage", "money_demand", "abuse", "violent_threat"} and category in ("Other Cybercrime", "Financial Crime") and usable:
        category, level, score, reasons = "Other Cybercrime", "LOW", 0.20, ["May be a civil or personal dispute rather than a cyber offence"]
    sub = next((label for signal, label in SUBCATEGORY.get(category, []) if signal in present), category)
    if unclassified and sub == category:
        sub = "Unclassified - officer to categorise"
    if not usable:
        signals, sub = [], "Unusable submission"

    public_entities = {
        "victim": None, "suspect": entities["suspect"],
        "financial_amount": _format_inr(loss or demanded) if (loss or demanded) else None,
        "financial_vector": ", ".join(entities["payment_channels"]) or None,
        "platform": ", ".join(entities["platforms"]) or None,
        "location": None,
        "contact_numbers": entities["contact_numbers"],
        "urls_links": _unique(entities["urls_links"] + entities["handles"]),
        "upi_ids": entities["upi_ids"], "emails": entities["emails"], "banks": entities["banks"],
        "transaction_ids": entities["transaction_ids"], "dates": entities["dates"],
    }
    category_reasons = [SIGNAL_LABELS[s] for s in signals if s in WEIGHTS.get(category, {})
                        or (category == "Child Safety" and s in ("minor", "sexual", "child_approach"))]
    if by_model and not unclassified:
        category_reasons.append(f"wording is similar to {category} complaints ({confidence:.0%} match)")
    return TextAnalysis(
        category=category, subcategory=sub, risk_level=level, risk_score=score, risk_reasons=reasons,
        category_reasons=category_reasons,
        category_confidence=confidence, signals=signals, quality=quality, quality_score=quality_score,
        quality_reasons=quality_reasons, missing_details=missing, entities=public_entities, money=money, loss=loss,
        summary=_summarise(category, sub, entities, loss, demanded, reasons, quality),
    )
