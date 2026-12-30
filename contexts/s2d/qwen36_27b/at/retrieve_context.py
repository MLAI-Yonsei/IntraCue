from pathlib import Path
import re


_ROUTES = {
    "skin": (
        "rash", "itch", "pruritus", "blister", "vesicle", "lesion",
        "skin", "flaky", "scale", "plaque", "crust", "spots", "hives",
        "redness", "inflamed", "nodules", "nodule", "bump", "pimple", "patch",
        "sores", "crusted", "oozing", "pus", "yellow discharge", "nose sores",
        "painful sores", "nail", "vein", "veins", "blood vessels", "visible veins",
        "enlarged veins", "twisted veins", "leg heaviness", "leg cramps",
        "leg swelling", "swelling in my legs", "swelling in the legs",
        "leg pain", "pain in my legs", "pain in my leg", "worse when standing",
        "stand for long periods", "standing for long periods",
        "ring-shaped", "annular", "peel", "peeling",
        "medication", "medicine",
        "drug", "side effect", "metallic taste",
    ),
    "respiratory": (
        "cough", "wheez", "breath", "phlegm", "sputum", "mucus", "mucous",
        "nose", "nasal", "stuffy", "congestion", "sneez", "sinus", "throat",
        "sore throat",
        "hoarse", "swollen throat",
        "watery", "itchy eyes", "runny nose", "smell", "taste", "chest tightness",
        "swelling around the eyes", "swelling around eyes", "swollen eyes",
        "eye swelling", "swelling of the eyes", "swelling around the lips",
        "swollen lips", "lip swelling", "swelling of the lips", "facial swelling",
        "face swelling", "eyes swell", "eyes swelling", "around my eyes",
        "area around my eyes", "area around eyes", "lips swell", "lips swell up",
    ),
    "febrile_infections": (
        "fever", "chills", "sweat", "vomit", "nause", "diarrhea", "stool",
        "headache", "body pain", "muscle pain", "joint pain", "joint aches",
        "myalgia", "rash", "red spots", "lost my appetite", "loss of appetite",
        "don't feel like eating", "do not feel like eating", "no appetite",
        "yellow", "dark urine", "appetite", "fatigue", "tired", "weak",
    ),
    "gi_metabolic": (
        "heartburn", "reflux", "indigestion", "stomach", "abdominal", "epigastric",
        "lying down", "bend", "spicy", "acidic", "meal", "after i eat",
        "cramp", "bloating", "gas", "queasy", "regurgitation", "belch",
        "burp", "sour taste", "bitter taste", "chest discomfort", "chest burning",
        "retrosternal",
        "thirst", "hungry",
        "urinate", "urination", "urinary", "urine", "pee", "bathroom",
        "urgency", "blurry vision", "blurred vision",
        "burning", "blood in urine", "painful urination",
    ),
    "neuro_msk": (
        "headache", "migraine", "dizz", "chest pain", "neck", "joint", "muscle",
        "stiff", "balance", "walking", "swollen", "concentrat", "vision",
        "lightheaded", "steer", "anxious", "tremor", "shaking", "disoriented",
        "libido",
    ),
}


def _matches(text: str, cue: str) -> bool:
    if " " in cue:
        return cue in text
    if len(cue) <= 3:
        return re.search(r"\b" + re.escape(cue) + r"\b", text) is not None
    return re.search(r"\b" + re.escape(cue), text) is not None


def retrieval_function(question: str) -> str:
    script_dir = Path(__file__).parent.resolve()
    context_dir = script_dir / "context"
    core = (context_dir / "00_core.md").read_text(encoding="utf-8").strip()

    normalized_question = " ".join(question.casefold().split())
    ranked = []
    for section, cues in _ROUTES.items():
        score = sum(_matches(normalized_question, cue) for cue in cues)
        if section == "skin":
            skin_anchor_cues = (
                "rash", "skin", "blister", "vesicle", "lesion", "flaky",
                "scale", "plaque", "crust", "spots", "hives", "redness",
                "inflamed", "nodules", "nodule", "bump", "pimple", "patch",
                "sores", "crusted", "oozing", "pus", "yellow discharge",
                "nose sores", "painful sores", "nail", "vein", "veins",
                "blood vessels", "visible veins", "enlarged veins",
                "twisted veins", "leg heaviness", "leg cramps", "leg swelling",
                "swelling in my legs", "swelling in the legs", "leg pain",
                "pain in my legs", "pain in my leg", "worse when standing",
                "stand for long periods", "standing for long periods",
                "ring-shaped", "annular", "peel", "peeling", "medication",
                "medicine", "drug", "side effect", "metallic taste",
            )
            if not any(
                _matches(normalized_question, cue) for cue in skin_anchor_cues
            ):
                score = 0
        if section == "gi_metabolic":
            gi_anchor_cues = (
                "heartburn", "reflux", "indigestion", "stomach", "abdominal",
                "epigastric", "lying down", "bend", "spicy", "acidic", "meal",
                "after i eat", "bloating", "gas", "regurgitation", "belch",
                "burp", "sour taste", "bitter taste", "chest burning",
                "retrosternal", "thirst", "hungry", "urinate", "urination",
                "urinary", "urine", "pee", "bathroom", "urgency",
                "blurry vision", "blurred vision", "blood in urine",
                "painful urination",
            )
            if not any(
                _matches(normalized_question, cue) for cue in gi_anchor_cues
            ):
                score = 0
        if section == "febrile_infections":
            infection_cues = (
                "fever", "chills", "sweat", "vomit", "nause", "diarrhea",
                "stool", "body pain", "muscle pain", "joint pain", "joint aches",
                "myalgia", "red spots", "lost my appetite", "loss of appetite",
                "don't feel like eating", "do not feel like eating", "no appetite",
            "yellow", "dark urine", "fatigue", "tired", "weak", "weakness",
            )
            has_infection_cue = any(
                _matches(normalized_question, cue) for cue in infection_cues
            )
            rash_with_systemic_cue = _matches(normalized_question, "rash") and any(
                _matches(normalized_question, cue)
                for cue in (
                    "appetite", "lost my appetite", "loss of appetite",
                    "don't feel like eating", "do not feel like eating",
                    "no appetite", "fatigue", "tired", "weakness",
                )
            )
            if not has_infection_cue and not rash_with_systemic_cue:
                score = 0
        if score:
            ranked.append((score, section))
    cough_and_breathing_difficulty = (
        _matches(normalized_question, "cough")
        and any(
            _matches(normalized_question, cue)
            for cue in ("breath", "dyspnea", "shortness of breath")
        )
    )
    if cough_and_breathing_difficulty:
        ranked.sort(
            key=lambda item: (
                item[1] != "respiratory",
                -item[0],
                item[1],
            )
        )
    else:
        ranked.sort(key=lambda item: (-item[0], item[1]))

    selected = [section for _, section in ranked[:3]]
    parts = [core]
    for section in selected:
        text = (context_dir / f"{section}.md").read_text(encoding="utf-8").strip()
        parts.append(text)

    result = "\n\n".join(parts)
    while len(result.encode("utf-8")) > 20_000 and len(parts) > 1:
        parts.pop()
        result = "\n\n".join(parts)
    return result
