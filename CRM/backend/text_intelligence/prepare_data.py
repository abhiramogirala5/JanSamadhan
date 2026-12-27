"""Build an attributed, local training CSV from two pinned Indian civic releases."""
import csv
import hashlib
import json
import random
import re
from collections import Counter
from pathlib import Path
from urllib.request import urlopen

DATA = Path(__file__).resolve().parent / "data"
SOURCES = {
    "bbmp.jsonl": (
        "https://raw.githubusercontent.com/MeenalSinha/CivicAI/"
        "348b6a8037c76c06a5a94cf9864951f841aea853/ai-service/training/civic_complaints_dataset.jsonl",
        "cecb999c23c7b8c898d81a800b99f7767ddf0b671467fb1aded0dceb246dd021",
    ),
    "civicdex_main.csv": (
        "https://huggingface.co/datasets/JadeSamLee/civicdex/resolve/"
        "b46543ef1e35936ee713faf008d995fc28abbc1e/civicdex_main.csv",
        "b75934af682fe2275b1147cbdde3bc8b2c3411f685b988ec5ca5a127472f5467",
    ),
}
CIVICDEX = {
    "sanitation": "waste_management", "water_supply": "water_supply",
    "roads": "roads", "certificates": "public_services", "drainage": "drainage",
    "street_lighting": "street_lights", "electricity": "electricity",
    "public_health": "health", "welfare": "public_services",
}
# The upstream broad labels include unrelated complaints. Keep explicit matches only.
BBMP = {
    "Garbage Overflow": ("waste_management", r"garbage|waste|trash|kachr|kood|कचरा|कूड़|कचरे"),
    "Pothole": ("roads", r"pot[\s-]*holes?|gadd?h|गड्ढ"),
    "Broken Streetlight": ("street_lights", r"street\s*lights?|road lights?|स्ट्रीट लाइट|सड़क की बत्ती"),
    "Water Leakage": ("water_supply", r"water supply|water leak|no water|water pipe|paani|पानी"),
    "Damaged Infrastructure": ("infrastructure", r"building|construction|boundary wall|निर्माण|इमारत"),
}


def obtain(sources=SOURCES):
    DATA.mkdir(exist_ok=True)
    for name, (url, digest) in sources.items():
        path = DATA / name
        if path.exists():
            raw = path.read_bytes()
        else:
            with urlopen(url, timeout=120) as response:
                raw = response.read()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError(f"Unexpected contents for {name}")
        if not path.exists():
            path.write_bytes(raw)


def records():
    with (DATA / "demo.csv").open(encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            yield dict(row, source="demo", split="train")

    # Keep the publisher's validation/test rows out of training, including copied glosses.
    with (DATA / "civicdex_main.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    held = {r["english_gloss"].strip().casefold() for r in rows if r["split"] != "train"}
    for r in rows:
        category = CIVICDEX.get(r["category"])
        if not category or r["intent"] not in {"complaint", "escalation", "follow_up"}:
            continue
        if r["split"] == "train" and r["english_gloss"].strip().casefold() in held:
            continue
        yield dict(complaint_text=r["raw_text"], category=category, priority=r["urgency"],
                   language=r["language_type"], split=r["split"], source="civicdex")

    with (DATA / "bbmp.jsonl").open(encoding="utf-8") as f:
        rows = [json.loads(line) for line in f]
    rng = random.Random(42)
    rng.shuffle(rows)
    counts = Counter()
    locations = set()
    for row in rows:
        labels = json.loads(row["output"])
        category, pattern = BBMP[labels["issueType"]]
        if category == "infrastructure" and labels["department"] == "Road Maintenance":
            continue
        # One per known landmark to reduce leakage across translated triplets.
        location = labels["location"].strip().casefold()
        if not location or location == "location not specified" or location in locations:
            continue
        text = row["instruction"].removeprefix('Classify this complaint: "').removesuffix('"')
        if not re.search(pattern, text, re.I) or counts[category] >= 250:
            continue
        locations.add(location)
        counts[category] += 1
        yield dict(complaint_text=text, category=category, priority=labels["priority"].lower(),
                   language=labels["detectedLanguage"], source="bbmp",
                   split="val" if counts[category] % 5 == 0 else "train")


def main():
    obtain()
    seen = set()
    counts = Counter()
    with (DATA / "complaints.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=[
            "complaint_text", "category", "priority", "language", "source", "split"
        ])
        writer.writeheader()
        # Keep held-out records first when identical text recurs across splits.
        for row in sorted(records(), key=lambda r: r["split"] == "train"):
            text = " ".join(row["complaint_text"].split())
            text = re.sub(r"https?://\S+|\S+@\S+|(?:\+?\d[\s-]?){10,}", "[removed]", text)
            key = text.casefold()
            if not key or key in seen:
                continue
            seen.add(key)
            writer.writerow(dict(row, complaint_text=text))
            counts[row["source"], row["split"]] += 1
    print(counts)


if __name__ == "__main__":
    main()
