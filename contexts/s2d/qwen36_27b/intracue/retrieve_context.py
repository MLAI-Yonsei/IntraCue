from pathlib import Path
import re


def retrieval_function(question: str) -> str:
    script_dir = Path(__file__).parent.resolve()
    context_dir = script_dir / "context"

    core = context_dir / "decision_framework.md"
    if not core.is_file():
        return ""

    guides = {
        "skin_patterns.md": {
            "rash", "rashes", "itch", "itching", "itchy", "blister", "blisters",
            "blistering", "vesicle", "vesicles", "vesicular", "fluid", "flaky",
            "scaly", "skin", "spots", "hives", "crust", "veins", "chicken",
            "impetigo", "psoriasis", "fungal", "sore", "sores", "lesion",
            "lesions", "oozing", "weeping", "lips", "face", "leg", "legs",
            "inflamed", "marks", "papule", "papules", "nodule", "nodules",
            "bump", "bumps", "pimple", "pimples",
            "spread", "spreads", "spreading",
        },
        "respiratory_patterns.md": {
            "cough", "phlegm", "wheeze", "breath", "breathe", "breathing",
            "dyspnea", "asthma", "pneumonia",
            "cold", "allergy", "nose", "nasal", "sinus", "congestion", "smell",
            "taste", "sneeze", "sneezing", "mucus", "mucous", "lymph",
            "throat", "swollen", "swelling", "sore", "sores", "runny",
            "coryza", "sputum", "saliva",
        },
        "gastrointestinal_patterns.md": {
            "heartburn", "reflux", "stomach", "indigestion", "abdominal",
            "epigastric", "spicy", "fatty", "acid", "ulcer", "diarrhea",
            "constipation", "stool", "nausea", "vomiting", "urine", "urinate",
            "urination", "pee", "dysuria", "yellow", "jaundice", "appetite",
            "bowel", "heartburn", "burning", "cramp", "cramps", "spasm",
            "spasms", "bloat", "bloated", "bloating", "gas", "gassy",
        },
        "neuro_musculoskeletal_patterns.md": {
            "headache", "migraine", "vision", "visual", "thirst", "diabetes",
            "tremor", "twitch", "dizzy", "dizziness", "neck", "joint", "joints",
            "muscle", "arthritis", "stiff", "steer", "walking", "back", "sore",
            "soreness", "weak", "weakness", "limb", "limbs", "unsteady", "unsteadiness",
            "headaches", "migraines", "muscles", "twitching", "trembling",
            "thirsty", "urinating", "urinate", "tremors", "dizziness",
            "brain", "fog", "confused", "confusion", "memory", "remember",
            "concentrate", "concentration", "cognitive", "sex", "libido",
            "aroused", "arousal", "palpitations", "pounding", "blurred",
            "blurry", "mind", "clear", "forget", "forgetting",
            "remembering", "concentrating", "focus", "focusing",
            "balance", "balanced", "unstable", "insomnia", "sleepless", "eye", "eyes",
            "retroorbital", "orbital",
            "sleep", "trembling", "tremble",
        },
    }

    words = set(re.findall(r"[a-z]+", question.lower()))
    selected = []
    for filename, cues in guides.items():
        score = len(words & cues)
        if filename == "skin_patterns.md" and (
            words & {"fever", "chills", "sweating", "sweats"}
        ) and (words & {"rash", "rashes", "itch", "itching", "itchy", "spots"}):
            score += 2
        if filename == "respiratory_patterns.md" and (
            words & {"fever", "chills", "sweating", "sweats"}
        ) and (words & {"cough", "wheeze", "breath", "breathe", "breathing", "dyspnea"}):
            score += 1
        if filename == "skin_patterns.md" and (
            words & {"fever", "feverish", "chills", "sweating", "sweats", "rigors"}
        ) and (
            words & {"nausea", "nauseous", "vomiting", "vomit", "muscle", "muscles", "headache", "joint", "joints"}
        ) and (
            words & {"rash", "rashes", "itch", "itching", "itchy", "spots", "skin", "bump", "bumps", "pimple", "pimples", "papule", "papules"}
        ):
            score += 2
        if filename == "skin_patterns.md" and (
            words & {"rash", "rashes", "spots", "skin", "blister", "blisters", "vesicle", "vesicles"}
        ) and (
            words & {"fatigue", "tired", "exhausted", "weak", "weakness", "appetite", "anorexia"}
        ):
            score += 3
        if filename == "skin_patterns.md" and (
            words & {"rash", "rashes", "spots", "skin"}
        ) and (
            words & {"face", "nose", "mouth", "lips"}
        ) and (
            words & {"spread", "spreads", "spreading"}
        ) and (
            words & {"arm", "arms", "leg", "legs", "limb", "limbs"}
        ):
            score += 4
        if filename == "skin_patterns.md" and (
            words & {"fever", "feverish", "chills", "rigors"}
        ) and (
            words & {"headache", "headaches"}
        ) and (
            words & {"eye", "eyes", "orbital", "retroorbital"}
        ):
            score += 3
        if filename == "neuro_musculoskeletal_patterns.md" and (
            words & {"neck", "cervical"}
        ) and (
            words & {"back", "limb", "limbs", "weak", "weakness", "stiff", "stiffness"}
        ) and (
            words & {"balance", "balanced", "unsteady", "unsteadiness", "dizzy", "dizziness"}
        ):
            score += 4
        if filename == "skin_patterns.md" and (
            words & {"sore", "sores", "lesion", "lesions"}
        ) and (words & {"face", "nose", "lips", "mouth", "spread", "spreading"}):
            score += 2
        if filename == "skin_patterns.md" and (
            words & {"joint", "joints", "muscle", "muscles", "body", "ache", "aches", "pain", "pains"}
        ) and (
            words & {"nausea", "nauseous", "vomiting", "vomit", "appetite", "diarrhea", "constipation"}
        ):
            score += 3
        if filename == "neuro_musculoskeletal_patterns.md" and (
            words & {"taste", "smell", "scent"}
        ) and (words & {"muscle", "muscles", "joint", "joints", "ache", "aches", "aching"}):
            score += 2
        path = context_dir / filename
        if score and path.is_file():
            selected.append((score, filename, path))

    selected.sort(key=lambda item: (-item[0], item[1]))
    parts = [core.read_text(encoding="utf-8")]
    parts.extend(path.read_text(encoding="utf-8") for _, _, path in selected[:3])
    return "\n\n".join(parts)
