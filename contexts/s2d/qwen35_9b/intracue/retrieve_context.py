import re
from pathlib import Path


def retrieval_function(question: str) -> str:
    script_dir = Path(__file__).parent.resolve()
    context_dir = script_dir / "context"

    match = re.search(
        r"patient symptoms\s*:?(.*)",
        question,
        flags=re.IGNORECASE | re.DOTALL,
    )
    symptom_text = match.group(1) if match else question
    normalized = re.sub(r"[^a-z0-9]+", " ", symptom_text.lower())

    sections = [
        (
            "gi_and_fever.md",
            (
                "heartburn", "reflux", "indigestion", "stomach", "abdominal",
                "epigastric", "ulcer", "burning", "nausea", "nauseous",
                "vomit", "diarrhea", "constipation", "appetite", "yellow",
                "jaundice", "dark urine", "burp", "belch", "sour taste",
                "gas", "bloat", "cramp", "body pain", "body ache",
                "muscle pain", "muscle ache", "joint pain", "fever",
                "feverish", "chill", "shiver", "sweat", "rash", "red spots",
                "behind the eyes", "eye pain", "retro orbital",
            ),
        ),
        (
            "respiratory_and_allergy.md",
            (
                "cough", "wheez", "breath", "asthma", "pneumonia", "cold",
                "nose", "nasal", "congestion", "sneeze", "throat", "sinus",
                "smell", "taste", "watery eyes", "allerg", "mucus", "phlegm",
                "sputum", "chest tight", "chest pain", "runny nose",
            ),
        ),
        (
            "skin_and_reactions.md",
            (
                "rash", "itch", "blister", "vesicle", "skin", "crust",
                "scaly", "scale", "flaky", "peel", "plaque", "spot",
                "nodule", "vein", "hives", "drug", "medicine", "sore",
                "weeping", "oozing",
            ),
        ),
        (
            "metabolic_neurologic_musculoskeletal.md",
            (
                "thirst", "hungry", "hunger", "urinate", "pee", "vision",
                "eyesight", "visual", "distort", "diabetes", "headache",
                "migraine", "dizz", "blood pressure", "hypertension", "neck",
                "joint", "arthritis", "stiff", "walking", "limb", "urinary",
                "blood in my urine", "legs", "swelling", "brain fog", "confus",
                "fog", "forget", "memory", "concentrat", "libido", "aroused",
                "sexually", "disorient", "sex drive", "tremor", "shak",
                "back pain", "weakness",
            ),
        ),
    ]

    core = (context_dir / "core.md").read_text(encoding="utf-8").strip()
    selected = []
    for filename, keywords in sections:
        if any(keyword in normalized for keyword in keywords):
            selected.append(
                (context_dir / filename).read_text(encoding="utf-8").strip()
            )

    max_bytes = 19_000

    def assemble(items: list[str]) -> str:
        return "\n\n".join([core, *items]).strip()

    context = assemble(selected)
    while len(context.encode("utf-8")) > max_bytes and selected:
        selected.pop()
        context = assemble(selected)

    if len(context.encode("utf-8")) > max_bytes:
        raise ValueError("The global context exceeds the retrieval byte budget.")
    return context
