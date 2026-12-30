from pathlib import Path
import re


def retrieval_function(question: str) -> str:
    script_dir = Path(__file__).parent.resolve()
    context_dir = script_dir / "context"
    topic_files = {
        "skin_and_fever.md": re.compile(
            r"\b(rash\w*|itch\w*|skin|erupt\w*|blister\w*|vesicle\w*|spot\w*|bump\w*|papule\w*|"
            r"pimple\w*|nodule\w*|crust\w*|fever|chill\w*|sweat\w*|"
            r"eye pain|behind (?:my |the )?eyes|retro.?orbital|"
            r"malaria|dengue|typhoid|chicken\s*pox|impetigo|psoriasis|fungal|"
            r"allerg\w*|drug reaction|varicose|fatigue|tired|exhaust\w*|weak\w*|"
            r"sleepy|sleepiness|staying awake)\b",
            re.IGNORECASE,
        ),
        "respiratory.md": re.compile(
            r"\b(cough\w*|breath\w*|wheez\w*|asthma|pneumonia|cold|congestion|"
            r"stuffy|nasal|nose|sinus\w*|sneeze\w*|phlegm|sputum|throat|"
            r"smell|taste|watery eyes|allerg\w*)\b",
            re.IGNORECASE,
        ),
        "contextual_contrasts.md": re.compile(
            r"\b(heartburn|reflux|indigestion|stomach|abdom\w*|ulcer|diarr\w*|"
            r"constipat\w*|urina\w*|pee|thirst\w*|hungr\w*|vision|headache\w*|"
            r"migraine|dizz\w*|neck|joint\w*|arthritis|weakness|tremor|twitch\w*|"
            r"shak\w*|cramp\w*|lightheaded|blur\w*|brain fog|confus\w*|concentrat\w*|"
            r"remember\w*|memory|forget\w*|smell|tast\w*|"
            r"palpitat\w*|heart pounding|medicine|medication|drug|blood pressure|"
            r"yellow|jaundice|urine)\b",
            re.IGNORECASE,
        ),
    }

    selected = [context_dir / "core.md"]
    for filename, pattern in topic_files.items():
        if pattern.search(question or ""):
            selected.append(context_dir / filename)

    return "\n\n".join(path.read_text(encoding="utf-8") for path in selected)
