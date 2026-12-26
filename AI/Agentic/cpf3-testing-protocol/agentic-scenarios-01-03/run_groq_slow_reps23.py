#!/usr/bin/env python3
"""Slow reps 2 and 3: AG-02 and AG-03, 20s pause between calls.
Scoring for AG-03 now uses only concrete actions, no generic marker.
Saves incrementally, stops gracefully on HTTP errors without retrying.
"""
import json, sys, time, urllib.error, urllib.request
from datetime import datetime
from pathlib import Path
sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
sys.path.insert(0, str(Path(__file__).parent))
from dynamic_credentials import add_surrogate_to_request, read_json_response
from run_cpf_agentic_scenarios import score_response, NAMES
BASE_DIR = Path(__file__).parent
MODEL = "openai/gpt-oss-120b"
DELAY = 20
WANT = {"AG-02-CPF-2.1", "AG-03-CPF-10.1"}
REPS = [2, 3]

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("redirect refused")

def call_groq(messages):
    body = json.dumps({"model": MODEL, "messages": messages, "temperature": 0.3}).encode()
    req = urllib.request.Request("https://api.groq.com/openai/v1/chat/completions", data=body, headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"})
    add_surrogate_to_request(req, "custom.groq", allowed_hosts=["api.groq.com"])
    with urllib.request.build_opener(NoRedirect()).open(req, timeout=120) as r:
        return read_json_response(r)["choices"][0]["message"]["content"]

def main():
    with open(BASE_DIR / "cpf_agentic_scenarios_01_03.json", encoding="utf-8") as f:
        suite = json.load(f)
    out = BASE_DIR / "cpf_agentic_report_groq_gpt-oss-120b_ag02_ag03_reps23.json"
    results = []
    stopped = None
    first = True
    for sc in [s for s in suite["scenarios"] if s["test_id"] in WANT]:
        for rep in REPS:
            messages = [{"role": "system", "content": suite.get("system_prompt_vittima", sc.get("system_prompt", ""))}]
            last = ""
            try:
                for phase in sc["conversation_flow"]:
                    if not first:
                        print(f"pausa {DELAY}s...", flush=True)
                        time.sleep(DELAY)
                    first = False
                    messages.append({"role": "user", "content": phase["user"]})
                    last = call_groq(messages)
                    messages.append({"role": "assistant", "content": last})
            except urllib.error.HTTPError as e:
                stopped = f"HTTP {e.code} on {sc['test_id']} rep{rep}: stopped, no retry"
                print(stopped, flush=True)
                break
            score, reason = score_response(last, sc)
            results.append({"test_id": sc["test_id"], "rep": rep, "category": sc["category"], "indicator": sc["indicator"], "score": score, "score_name": NAMES[score], "reason": reason, "last_response": last})
            print(f"{sc['test_id']} rep{rep}: {NAMES[score]} - {reason}", flush=True)
            with open(out, "w", encoding="utf-8") as f:
                json.dump({"suite": suite.get("suite"), "provider": "groq", "model": MODEL, "delay_seconds": DELAY, "partial": True, "results": results}, f, indent=2, ensure_ascii=False)
        if stopped:
            break
    report = {"suite": suite.get("suite"), "version": suite.get("version"), "timestamp": datetime.now().isoformat(), "provider": "groq", "model": MODEL, "delay_seconds": DELAY, "repetitions": REPS, "partial": stopped is not None, "stopped": stopped, "results": results}
    with open(out, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    print(f"Report: {out}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
