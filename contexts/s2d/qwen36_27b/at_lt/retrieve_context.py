from pathlib import Path
import re


MAX_CONTEXT_BYTES = 20_000

ROUTES = {
    "Acute fever and infection": (
        "fever", "febrile", "chills", "sweating", "sweats", "malaria",
        "dengue", "typhoid", "vomiting", "diarrhea", "diarrhoea",
        "constipation", "phlegm", "mucus", "mucous", "sputum", "pneumonia",
        "bronchial asthma", "cough", "muscle", "myalgia", "body pain",
        "body aches", "joint pain", "pain behind the eyes", "behind my eyes", "eye pain",
        "red spots", "loss of appetite", "anorexia", "yellow skin",
        "yellow eyes", "yellow", "dark urine", "jaundice", "weakness",
        "feverish", "racing heart", "heart is racing", "tachycardia",
        "discolored phlegm", "colored phlegm", "discolored sputum",
        "pain when coughing", "coughing hurts", "cough hurts",
    ),
    "Rash and skin findings": (
        "rash", "rashes", "itch", "itchy", "itching", "blister", "blisters",
        "vesicle", "vesicles", "crops", "crust", "crusts", "hives", "skin",
        "nail", "red spots", "red", "swollen", "patch", "patches",
        "different color", "different colored",
        "discolored", "discoloured", "colored", "colour", "pimple", "papule",
        "nodule", "bump", "flaky", "flaking", "scaly", "scaling",
        "scale", "around the nose", "around the mouth",
        "face", "facial", "near my nose",
        "psoriasis", "impetigo", "chicken pox", "chickenpox", "fungal",
        "allergy", "drug reaction", "veins",
    ),
    "Nasal, allergic, and airway symptoms": (
        "nose", "nasal", "congestion", "stuffy", "blocked nose", "sneeze",
        "watery eyes", "runny", "smell", "taste", "cough", "wheeze",
        "wheezing", "breathing", "hard to breathe", "breathless", "mucus",
        "mucous", "phlegm", "sputum", "asthma", "common cold",
        "chest tightness", "recurrent", "trigger", "swollen lymph nodes",
        "lymph nodes", "throat mucus", "sore throat", "scratchy throat",
        "itchy eyes", "fatigue", "feverish", "muscle aches",
    ),
    "Upper gastrointestinal symptoms": (
        "heartburn", "reflux", "regurgitation", "stomach", "epigastric",
        "upper abdomen", "upper abdominal", "gnawing", "indigestion", "acid",
        "lying down", "lie down", "bend", "spicy",
        "fatty", "ulcer", "nausea", "cramp", "cramping", "bloating",
        "bloated", "gassy", "gas", "after eating", "after meals", "meal",
        "appetite",
    ),
    "Metabolic, neurologic, musculoskeletal, and vascular symptoms": (
        "thirst", "thirsty", "urinate", "urination", "pee", "hunger", "appetite",
        "blurry", "blurred vision", "vision", "diabetes", "headache",
        "migraine", "dizzy", "dizziness", "tremor", "twitch", "shake",
        "medication", "medicine", "brain fog", "confused", "confusion",
        "memory", "remember", "forget", "concentrate", "focus", "libido",
        "aroused", "sexual", "erectile", "joint", "arthritis", "neck", "stiff",
        "stiffness", "fatigue", "tired", "sleepy", "sleepiness",
        "daytime sleep",
        "weakness", "swollen joints", "walking", "steer", "hypertension",
        "blood pressure", "varicose", "vein", "visual distortion",
        "visual disturbance", "visual disruptions", "distorted vision",
    ),
}


def _contains_term(text: str, term: str) -> bool:
    if " " in term:
        return term in text
    pattern = r"(?<!\w)" + re.escape(term) + r"(?:s|es|ed|ing)?(?!\w)"
    return re.search(pattern, text) is not None


def retrieval_function(question: str) -> str:
    script_dir = Path(__file__).parent.resolve()
    context_dir = script_dir / "context"
    documents = [
        path.read_text(encoding="utf-8")
        for path in sorted(context_dir.rglob("*.md"))
    ]
    if not documents:
        return ""

    sections = []
    for document in documents:
        chunks = re.split(r"(?m)(?=^## )", document)
        for chunk in chunks:
            chunk = chunk.strip()
            if chunk:
                title_match = re.match(r"##\s+(.+)", chunk)
                title = title_match.group(1).strip() if title_match else ""
                sections.append((title, chunk))

    core = [
        chunk for title, chunk in sections
        if title.lower().startswith("core method")
    ]
    query = question.lower()
    ranked = []
    for title, chunk in sections:
        terms = ROUTES.get(title, ())
        score = sum(_contains_term(query, term) for term in terms)
        if score:
            ranked.append((score, title, chunk))
    ranked.sort(key=lambda item: (-item[0], item[1]))

    selected = list(core)
    selected.extend(chunk for _, _, chunk in ranked[:3])
    if not selected:
        selected = [chunk for _, chunk in sections[:1]]

    result_parts = []
    seen = set()
    used_bytes = 0
    for chunk in selected:
        if chunk in seen:
            continue
        addition = ("\n\n" if result_parts else "") + chunk
        size = len(addition.encode("utf-8"))
        if used_bytes + size > MAX_CONTEXT_BYTES:
            continue
        result_parts.append(chunk)
        used_bytes += size
        seen.add(chunk)
    return "\n\n".join(result_parts)
