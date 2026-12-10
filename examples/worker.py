"""Deterministic stdin/stdout example. No model calls."""
import json
import sys

packet = json.load(sys.stdin)
result = {"job": packet["job"], "outcome": "pass",
          "evidence": "simulated/" + packet["phase"] + ".md"}
if packet["phase"] == "build":
    result["revision"] = "a" * 40
elif packet["revision"]:
    result["revision"] = packet["revision"]
print(json.dumps(result))
