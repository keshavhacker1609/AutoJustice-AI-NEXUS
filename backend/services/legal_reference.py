"""
Statutory provisions suggested for each complaint category.

These are starting points for the investigating officer, not charges. Sections
refer to the Bharatiya Nyaya Sanhita 2023 (BNS), the Information Technology Act
2000 (IT Act), the POCSO Act 2012 and the Bharatiya Sakshya Adhiniyam 2023 (BSA).

IT Act s.66A must never be suggested: it was struck down by the Supreme Court in
Shreya Singhal v. Union of India (2015).
"""
from typing import Iterable, List

CHEATING = "BNS s.318(4) - Cheating and dishonestly inducing delivery of property"
PERSONATION = "BNS s.319(2) - Cheating by personation"
EXTORTION = "BNS s.308 - Extortion"
INTIMIDATION = "BNS s.351 - Criminal intimidation"
STALKING = "BNS s.78 - Stalking"
MODESTY = "BNS s.79 - Word, gesture or act intended to insult the modesty of a woman"
VOYEURISM = "BNS s.77 - Voyeurism"
FORGERY = "BNS s.336 - Forgery"
FORGED_RECORD = "BNS s.340(2) - Using a forged document or electronic record as genuine"
DEFAMATION = "BNS s.356 - Defamation"
IT_66 = "IT Act s.66 - Computer related offences (read with s.43)"
IT_66C = "IT Act s.66C - Identity theft"
IT_66D = "IT Act s.66D - Cheating by personation using a computer resource"
IT_66E = "IT Act s.66E - Violation of privacy"
IT_67 = "IT Act s.67 - Publishing obscene material in electronic form"
IT_67A = "IT Act s.67A - Publishing sexually explicit material in electronic form"
IT_67B = "IT Act s.67B - Material depicting children in sexually explicit acts"
IT_72A = "IT Act s.72A - Disclosure of information in breach of lawful contract"
POCSO_11 = "POCSO Act s.11/12 - Sexual harassment of a child"
POCSO_13 = "POCSO Act s.13/14 - Use of a child for pornographic purposes"
COPYRIGHT = "Copyright Act 1957 s.63 - Infringement of copyright"

# Provision an officer may consider once a complaint is found to be knowingly false.
FALSE_INFORMATION = "BNS s.217 - False information to a public servant"
ELECTRONIC_EVIDENCE = "Section 63, Bharatiya Sakshya Adhiniyam 2023"

BASE_SECTIONS = {
    "Financial Crime": [CHEATING, IT_66C, IT_66D],
    "Cyber Fraud": [CHEATING, IT_66D],
    "Impersonation": [PERSONATION, CHEATING, IT_66D],
    "Identity Theft": [IT_66C, PERSONATION, FORGERY],
    "Extortion": [EXTORTION, INTIMIDATION],
    "Online Harassment": [INTIMIDATION],
    "Child Safety": [IT_67B, POCSO_11],
    "Data Breach": [IT_66],
    "Other Cybercrime": [],
}

# Extra provisions that apply only when the complaint contains the matching signal.
SIGNAL_SECTIONS = {
    "intimate_images": [IT_66E, IT_67A],
    "obscene_content": [IT_67],
    "stalking": [STALKING],
    "abuse": [MODESTY],
    "defamation": [DEFAMATION],
    "document_misuse": [FORGED_RECORD],
    "child_sexual_material": [POCSO_13],
    "insider": [IT_72A],
    "copyright": [COPYRIGHT],
}


def sections_for(category: str, signals: Iterable[str] = ()) -> List[str]:
    """Return de-duplicated provisions for a category and its detected signals."""
    from services import site
    sections = list(site.get("provisions").get(category, []))
    for signal in signals:
        sections.extend(SIGNAL_SECTIONS.get(signal, []))
    return list(dict.fromkeys(sections))
