from pathlib import Path
import re


TOPICS = [
    ("scores.md", "Wells score for deep vein thrombosis", [
        ("wells", "deep vein thrombosis"),
        ("wells", "dvt"),
    ]),
    ("scores.md", "Wells score for pulmonary embolism", [
        ("wells", "pulmonary embolism"),
        ("wells", "pe"),
    ]),
    ("scores.md", "CHA2DS2-VASc", [
        ("cha2ds2 vasc",),
        ("chads2 vasc",),
    ]),
    ("scores.md", "Caprini VTE risk score", [
        ("caprini",),
    ]),
    ("scores.md", "Charlson Comorbidity Index (CCI)", [
        ("charlson",),
        ("cci",),
    ]),
    ("scores.md", "Child-Pugh score", [
        ("child pugh",),
        ("child turcotte pugh",),
    ]),
    ("scores.md", "Glasgow Coma Scale (GCS)", [
        ("glasgow coma scale",),
        ("glasgow coma score",),
        ("gcs",),
    ]),
    ("scores.md", "CURB-65", [
        ("curb 65",),
        ("curb65",),
    ]),
    ("scores.md", "Framingham 10-year hard CHD risk", [
        ("framingham risk score",),
        ("hard coronary heart disease",),
        ("hard chd",),
        ("framingham", "risk"),
    ]),
    ("scores.md", "Pneumonia Severity Index (PSI / PORT)", [
        ("pneumonia severity index",),
        ("psi",),
        ("port score",),
    ]),
    ("scores.md", "HEART score", [("heart score",)]),
    ("scores.md", "SIRS criteria count", [("sirs",)]),
    ("scores.md", "APACHE II", [("apache ii",), ("apache 2",)]),
    ("scores.md", "Sequential Organ Failure Assessment (SOFA)", [
        ("sofa",),
        ("sequential organ failure assessment",),
    ]),
    ("scores.md", "Centor / McIsaac score", [
        ("centor",),
        ("mcisaac",),
    ]),
    ("scores.md", "FeverPAIN score", [
        ("feverpain",),
        ("fever pain",),
    ]),
    ("scores.md", "HAS-BLED score", [
        ("has bled",),
        ("hasbled",),
    ]),
    ("scores.md", "Revised Cardiac Risk Index (RCRI)", [
        ("revised cardiac risk index",),
        ("rcri",),
    ]),
    ("scores.md", "PERC rule count", [("perc",)]),
    ("scores.md", "Glasgow-Blatchford Bleeding Score", [
        ("glasgow blatchford",),
    ]),
    ("calculations.md", "2021 CKD-EPI creatinine eGFR", [
        ("2021 ckd epi",),
        ("ckd epi",),
        ("ckd e pi",),
    ]),
    ("calculations.md", "MDRD eGFR", [("mdrd",)]),
    ("calculations.md", "MELD-Na (UNOS/OPTN)", [
        ("meld na",),
        ("meldna",),
    ]),
    ("calculations.md", "HOMA-IR", [
        ("homa ir",),
        ("homa", "insulin resistance"),
    ]),
    ("calculations.md", "Corrected sodium for hyperglycemia", [
        ("hillier",),
        ("corrected sodium",),
    ]),
    ("calculations.md", "Fractional excretion of sodium (FENa)", [
        ("fena",),
        ("fractional excretion of sodium",),
    ]),
    ("calculations.md", "Corrected calcium", [
        ("corrected calcium",),
        ("hypoalbuminemia formula",),
    ]),
    ("calculations.md", "Free water deficit", [("free water deficit",)]),
    ("calculations.md", "Albumin-corrected delta ratio", [
        ("albumin corrected delta ratio",),
        ("albumin", "corrected", "delta", "ratio"),
    ]),
    ("calculations.md", "Albumin-corrected delta gap", [
        ("albumin corrected delta gap",),
        ("corrected", "delta", "gap"),
    ]),
    ("calculations.md", "Albumin-corrected anion gap", [
        ("albumin corrected anion gap",),
        ("albumin corrected anion",),
    ]),
    ("calculations.md", "Delta ratio", [("delta ratio",)]),
    ("calculations.md", "Delta gap", [("delta gap",)]),
    ("calculations.md", "Anion gap", [("anion gap",)]),
    ("calculations.md", "Mean arterial pressure", [
        ("mean arterial pressure",),
        ("map",),
    ]),
    ("calculations.md", "Serum osmolality", [
        ("serum osmolality",),
        ("osmolality",),
    ]),
    ("calculations.md", "Maintenance fluid rate", [
        ("maintenance fluid",),
        ("maintenance rate",),
    ]),
    ("calculations.md", "Estimated due date from LMP (Naegele's rule)", [
        ("naegeles rule",),
        ("estimated due date",),
        ("edd",),
    ]),
    ("calculations.md", "Estimated conception date from LMP", [
        ("estimated date of conception",),
        ("conception", "last menstrual period"),
        ("conception", "lmp"),
    ]),
    ("calculations.md", "Gestational age from LMP", [
        ("gestational age",),
        ("last menstrual period",),
        ("lmp",),
    ]),
    ("calculations.md", "Target weight from height and target BMI", [
        ("target weight",),
        ("target bmi",),
    ]),
    ("calculations.md", "Body mass index", [
        ("body mass index",),
        ("bmi",),
    ]),
    ("calculations.md", "Body surface area", [
        ("body surface area",),
        ("bsa",),
    ]),
    ("calculations.md", "Ideal body weight (Devine)", [
        ("ideal body weight",),
        ("devine",),
    ]),
    ("calculations.md", "Adjusted body weight", [
        ("adjusted body weight",),
        ("adjbw",),
        ("adj bw",),
    ]),
    ("calculations.md", "FIB-4 index", [
        ("fib 4",),
        ("fibrosis 4",),
    ]),
    ("calculations.md", "Creatinine clearance (Cockcroft–Gault)", [
        ("creatinine clearance",),
        ("cockcroft",),
        ("cockroft",),
    ]),
    ("calculations.md", "Corrected QT interval", [
        ("bazett",),
        ("hodges",),
        ("rautaharju",),
        ("framingham",),
        ("fridericia",),
        ("corrected qt",),
    ]),
    ("calculations.md", "Glucocorticoid dose equivalence", [
        ("prednisone", "dexamethasone"),
        ("prednisolone", "dexamethasone"),
        ("triamcinolone", "prednisone"),
        ("triamcinolone", "prednisolone"),
        ("methylprednisolone", "dexamethasone"),
        ("methylprednisolone", "equivalent dosage"),
        ("hydrocortisone", "dexamethasone"),
        ("dexamethasone", "betamethasone"),
        ("corticosteroid equivalence",),
        ("glucocorticoid equivalence",),
    ]),
    ("calculations.md", "LDL cholesterol", [
        ("ldl",),
        ("low density lipoprotein",),
    ]),
    ("calculations.md", "Daily morphine milligram equivalents (MME)", [
        ("morphine milligram equivalents",),
        ("morphine miligram equivalents",),
        ("mme",),
    ]),
]


def _normalize(text: str) -> str:
    text = text.lower().replace("₂", "2").replace("₁", "1")
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def _section(context_dir: Path, filename: str, title: str) -> str:
    content = (context_dir / filename).read_text(encoding="utf-8")
    heading = f"## {title}"
    match = re.search(
        rf"(?ms)^{re.escape(heading)}\n.*?(?=^## |\Z)",
        content,
    )
    return match.group(0).strip() if match else ""


def retrieval_function(question: str) -> str:
    script_dir = Path(__file__).parent.resolve()
    context_dir = script_dir / "context"

    query = _normalize(question.rsplit("Question:", 1)[-1])
    words = f" {query} "

    selected = None
    best_specificity = -1
    for filename, title, aliases in TOPICS:
        for alias in aliases:
            if all(f" {term} " in words for term in alias):
                specificity = sum(len(term.split()) for term in alias)
                if specificity > best_specificity:
                    selected = (filename, title)
                    best_specificity = specificity

    general = (context_dir / "general.md").read_text(encoding="utf-8").strip()
    result = [general]
    if selected:
        topic = _section(context_dir, *selected)
        if topic:
            result.append(topic)
    return "\n\n".join(result)
