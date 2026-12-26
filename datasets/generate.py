"""Synthetic fixtures only. Independent query examples live in evaluation.json."""
import json
from pathlib import Path
from uuid import uuid5,NAMESPACE_URL
issues={
"ROADS":("Deep pothole","रास्ते में गड्ढा","रस्त्यात खड्डा","Resurfaced asphalt"),
"WATER":("Leaking water pipe","पानी का पाइप फूटा","पाणी गळते","Replaced valve"),
"GARBAGE":("Uncollected waste","कचरा नहीं उठाया","कचरा साचला","Cleared bins"),
"DRAINAGE":("Sewer blocked","नाली बंद","गटार तुंबले","Cleared blockage"),
"ELECTRICITY":("Streetlight flickers","बत्ती खराब","दिवा बंद","Replaced lamp"),
"CAMPUS":("Broken lab benches","मेज टूटी","बाक तुटले","Repaired furniture"),
"ADMIN":("Certificate delayed","प्रमाणपत्र लंबित","प्रमाणपत्र प्रलंबित","Issued copy")}
with Path(__file__).with_name("history.jsonl").open("w") as f:
    for c,examples in issues.items():
        for n in range(12):
            text=examples[n%3]+" · "+["Market","Station","School","Park"][n//3]
            print(json.dumps(dict(id=str(uuid5(NAMESPACE_URL,c+str(n))),category=c,description=text,outcome=examples[-1],hours=8+(n*7)%65,source="SYNTHETIC"),ensure_ascii=False),file=f)
