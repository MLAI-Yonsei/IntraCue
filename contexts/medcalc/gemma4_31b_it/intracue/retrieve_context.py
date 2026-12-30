from __future__ import annotations

import re
from pathlib import Path


_TOPICS = {
    "Gestational age from last menstrual period": (
        "gestational age",
        "weeks gestation",
        "gestation",
    ),
    "Estimated conception date from LMP": ("date of conception", "conception date"),
    "Estimated due date from LMP and cycle length": (
        "estimated due date",
        "due date",
        "naegele",
        "naegeles",
    ),
    "Body mass index": ("bmi", "body mass index"),
    "Adjusted body weight": ("adjusted body weight", "ajbw"),
    "Devine ideal body weight": ("devine", "ideal body weight", "ibw"),
    "Body surface area": ("body surface area", "bsa"),
    "Corrected QT interval": (
        "corrected qt",
        "qtc",
        "bazett",
        "hodges",
        "fridericia",
        "rautaharju",
        "routaharju",
        "framingham formula",
    ),
    "Cockcroft–Gault creatinine clearance": (
        "cockcroft",
        "cockroft",
        "creatinine clearance",
        "crcl",
    ),
    "Weight-based maintenance fluid": ("maintenance fluid", "4-2-1"),
    "Mean arterial pressure": ("mean arterial pressure", "map"),
    "MDRD GFR": ("mdrd",),
    "2021 CKD-EPI creatinine eGFR": (
        "ckd-epi",
        "ckd epi",
        "2021 creatinine equation",
    ),
    "Anion gap": ("anion gap",),
    "Albumin-corrected anion gap": (
        "albumin corrected anion gap",
        "albumin-corrected anion gap",
        "albumin-corrected ag",
    ),
    "Delta gap": (
        "delta gap",
        "delta-delta",
        "albumin corrected delta gap",
        "albumin-corrected delta gap",
    ),
    "Delta ratio": ("delta ratio",),
    "Sodium corrected for hyperglycemia (Hillier, 1999)": (
        "corrected sodium",
        "sodium correction",
        "hyperglycemia",
        "hillier",
    ),
    "Fractional excretion of sodium (FENa)": (
        "fena",
        "fractional excretion of sodium",
    ),
    "Free-water deficit": ("free water", "free-water", "water deficit"),
    "Calcium corrected for hypoalbuminemia": (
        "corrected calcium",
        "calcium correction",
        "hypoalbuminemia",
    ),
    "Calculated serum osmolality": ("osmolality", "osmolarity"),
    "HOMA-IR": ("homa-ir", "homa ir", "homa"),
    "LDL cholesterol": ("ldl", "low density lipoprotein", "low density cholesterol"),
    "Daily morphine milligram equivalents (MME)": (
        "mme",
        "morphine milligram equivalent",
    ),
    "Systemic corticosteroid dose equivalence": (
        "corticosteroid equivalence",
        "corticosteroid dose",
        "steroid equivalence",
        "dexamethasone",
        "betamethasone",
        "hydrocortisone",
        "prednisolone",
        "prednisone",
        "triamcinolone",
        "cortisone",
    ),
    "Fibrosis-4 (FIB-4) index": ("fibrosis 4", "fib-4", "fib4"),
    "Revised Cardiac Risk Index (RCRI)": (
        "revised cardiac risk index",
        "rcri",
        "lee's index",
        "pre-operative risk index",
    ),
    "Glasgow Coma Scale": ("glasgow coma", "gcs"),
    "CURB-65 pneumonia severity score": ("curb-65", "curb 65"),
    "Wells score for pulmonary embolism": (
        "wells criteria for pulmonary embolism",
        "wells' criteria for pulmonary embolism",
        "wells score for pulmonary embolism",
        "wells pe",
    ),
    "Wells score for deep vein thrombosis": (
        "wells score for deep vein thrombosis",
        "wells criteria for deep vein thrombosis",
        "deep vein thrombosis",
        "dvt",
    ),
    "Caprini VTE score": ("caprini",),
    "Charlson Comorbidity Index": (
        "charlson",
        "comorbidity index",
        "cci",
    ),
    "Pneumonia Severity Index (PSI)": (
        "pneumonia severity index",
        "psi score",
    ),
    "HEART score": ("heart score", "heart risk score"),
    "PERC rule": ("perc", "pulmonary embolism rule-out criteria"),
    "Centor and McIsaac scores": ("centor", "mcisaac"),
    "FeverPAIN score": ("feverpain", "fever-pain", "fever pain"),
    "Glasgow-Blatchford bleeding score": (
        "glasgow-blatchford",
        "blatchford",
        "glascow-blatchford",
        "gbs",
    ),
    "Child-Pugh score": ("child-pugh", "child pugh", "child-pugh score", "child pugh score"),
    "HAS-BLED score": ("has-bled", "hasbled", "has bled"),
    "Sequential Organ Failure Assessment (SOFA)": ("sofa", "sequential organ failure"),
    "CHA₂DS₂-VASc score": (
        "cha2ds2",
        "cha₂ds₂",
        "cha2ds2vasc",
        "cha₂ds₂-vasc",
    ),
    "Classic SIRS criteria": ("sirs", "systemic inflammatory response"),
    "APACHE II score": ("apache",),
    "MELD-Na (UNOS/OPTN)": ("meld",),
    "Framingham 10-year Hard CHD risk": (
        "hard coronary",
        "hard chd",
    ),
}


def _read_sections(text: str) -> list[tuple[str, str]]:
    sections: list[tuple[str, str]] = []
    title = ""
    lines: list[str] = []
    for line in text.splitlines():
        if line.startswith("## "):
            if title:
                sections.append((title, "\n".join(lines).strip()))
            title = line[3:].strip()
            lines = [line]
        elif title:
            lines.append(line)
    if title:
        sections.append((title, "\n".join(lines).strip()))
    return sections


def _contains_term(text: str, term: str) -> bool:
    pattern = rf"(?<!\w){re.escape(term)}(?!\w)"
    return re.search(pattern, text, flags=re.IGNORECASE) is not None


def retrieval_function(question: str) -> str:
    script_dir = Path(__file__).resolve().parent
    context_dir = script_dir / "context"
    sections: list[tuple[str, str]] = []
    for context_file in sorted(context_dir.glob("*.md")):
        sections.extend(
            _read_sections(context_file.read_text(encoding="utf-8"))
        )
    question_lower = question.rsplit("Question:", 1)[-1].casefold()

    selected = {"General workflow"}
    for heading, terms in _TOPICS.items():
        if any(_contains_term(question_lower, term) for term in terms):
            selected.add(heading)
    if "framingham" in question_lower and not any(
        term in question_lower for term in ("corrected qt", "qtc", "framingham formula")
    ):
        selected.add("Framingham 10-year Hard CHD risk")
    if selected.intersection(
        {"Adjusted body weight", "Cockcroft–Gault creatinine clearance"}
    ):
        selected.add("Devine ideal body weight")
    if "Delta gap" in selected and _contains_term(question_lower, "albumin"):
        selected.add("Albumin-corrected anion gap")
    if "wells" in question_lower:
        if not any(term in question_lower for term in ("pulmonary embolism", "dvt", "deep vein thrombosis")):
            selected.update(
                {
                    "Wells score for pulmonary embolism",
                    "Wells score for deep vein thrombosis",
                }
            )

    retrieved = [body for heading, body in sections if heading in selected]
    if len(selected) == 1:
        retrieved.append(
            "Identify the named calculation or score, extract only its required "
            "inputs from the requested time point, apply its specified units and "
            "criteria, and return the computed value."
        )
    return "\n\n".join(retrieved)
