"""Additional category-only examples and an independent multilingual benchmark."""
import csv
import json
from collections import Counter

from prepare_data import DATA, CIVICDEX, obtain

NANDI = "https://huggingface.co/datasets/LatentAILabs/nandi-grievance-synthetic/resolve/cf76fd674a7bf03c770a92eaca0e81825cb949fc/"
SOURCES = {
    "Public_Grievance_Dataset.csv": (
        "https://huggingface.co/datasets/hackermango/Public_Grievance_Dataset/resolve/"
        "0f0eba3851e698758bba892c39bdf308c13472dd/Public_Grievance_Dataset.csv",
        "a5ef40442cd8beb359cb1b64486023dba05dcd981354e665e975acded7be6577"),
    "civicdex_adapted.csv": (
        "https://huggingface.co/datasets/JadeSamLee/civicdex/resolve/"
        "b46543ef1e35936ee713faf008d995fc28abbc1e/civicdex_adapted.csv",
        "bfc4d897bcc6b096571e901d829aa9dbb96048743c693e23b6e8894776307cf1"),
    "nandi_test.jsonl": (NANDI + "test.jsonl",
                         "c080b43eb27164f5bbe8a2e3654b03f2a2a3c24e6e8f15c08e0a7f90cc0daba8"),
    "nandi_train.jsonl": (NANDI + "train.jsonl",
                          "6c39a610b11001214096fffad2cb2479f87e584729989df2e18341d9982e3694"),
}
ISSUES = {
    "Public park maintenance": "parks", "Noise concern": "noise_pollution",
    "Community policing response": "law_enforcement", "Traffic management": "law_enforcement",
    "Public property repair": "infrastructure", "School infrastructure": "education",
    "Teaching or attendance service": "education", "Scholarship delay": "education",
    "Student support or examination": "education", "Streetlight outage": "street_lights",
    "Power interruption": "electricity", "Unsafe electrical equipment": "electricity",
    "Missed waste collection": "waste_management", "Public bin overflow": "waste_management",
    "Drain cleaning": "drainage", "Sewage overflow": "drainage",
    "Water quality concern": "water_supply", "Irregular water supply": "water_supply",
    "Pothole or damaged road": "roads", "Medicine availability": "health",
    "Hospital service delay": "health", "Birth or death certificate": "public_services",
}
NANDI_LABELS = {"gov.health_hospitals": "health", "gov.pension": "public_services",
                "gov.aadhaar": "public_services", "gov.passport": "public_services"}


def examples():
    # Preserve the original Nandi test split. P1/P2/P3 cannot supervise four levels.
    for part in ("test", "train"):
        counts = Counter()
        with (DATA / f"nandi_{part}.jsonl").open(encoding="utf-8") as f:
            for line in f:
                row = json.loads(line)
                category = NANDI_LABELS.get(row["category"])
                key = (category, row["language"])
                if not category or (part == "train" and counts[key] >= 12):
                    continue
                counts[key] += 1
                yield ("nandi", part, row["text"], category, None)

    # Only use the standalone problem sentence, never the templated routing request.
    with (DATA / "Public_Grievance_Dataset.csv").open(encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            issue = row["subcategory"]
            sentences = row["grievance_text"].split(". ")
            if issue in ISSUES and issue.casefold() in sentences[0].casefold() and len(sentences) > 1:
                problem = sentences[1]
                if not problem.startswith(("I am raising", "The concern falls")):
                    yield ("public_grievance", "train", problem, ISSUES[issue], None)

    with (DATA / "civicdex_main.csv").open(encoding="utf-8-sig") as f:
        original = list(csv.DictReader(f))
    ids = {row["request_id"] for row in original}
    glosses = {row["english_gloss"].strip().casefold() for row in original}
    with (DATA / "civicdex_adapted.csv").open(encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            if (row["request_id"] in ids or row["split"] != "train"
                    or row["english_gloss"].strip().casefold() in glosses
                    or row["intent"] not in {"complaint", "escalation", "follow_up"}):
                continue
            if row["category"] in CIVICDEX:
                yield ("adapted", "train", row["raw_text"], CIVICDEX[row["category"]], row["urgency"])


def supplement(rows):
    obtain(SOURCES)
    seen = {" ".join(r["complaint_text"].split()).casefold() for r in rows}
    extra = []
    for source, split, text, category, priority in examples():
        text = " ".join(text.split())
        key = text.casefold()
        if not text or len(text) > 6000 or key in seen:
            continue
        seen.add(key)
        extra.append(dict(complaint_text=text, category=category, priority=priority,
                          source=source, split="external" if split == "test" else split))
    return extra
