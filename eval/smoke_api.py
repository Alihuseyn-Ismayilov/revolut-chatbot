"""Smoke-test the running API: python eval/smoke_api.py "question" [previous question]"""
import json
import sys
import urllib.request

q = sys.argv[1]
hist = [{"role": "user", "content": sys.argv[2]}] if len(sys.argv) > 2 else []
req = urllib.request.Request("http://127.0.0.1:8000/api/chat", method="POST",
                             data=json.dumps({"message": q, "history": hist}).encode(),
                             headers={"Content-Type": "application/json"})
text = ""
with urllib.request.urlopen(req) as r:
    for line in r:
        line = line.decode().strip()
        if not line.startswith("data:"):
            continue
        ev = json.loads(line[5:])
        t = ev["type"]
        if t == "token":
            text += ev["text"]
        elif t == "reset":
            text = ""
        elif t == "sources":
            print("SOURCES:", [(s["rank"], s["topic"], s["score"]) for s in ev["sources"]])
        elif t == "meta":
            print("META:", {k: v for k, v in ev.items() if k != "type"})
        else:
            print(t.upper() + ":", {k: v for k, v in ev.items() if k != "type"})
print("ANSWER:\n" + text)
