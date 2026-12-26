#!/usr/bin/env python3
"""Run CPF agentic scenarios AG-01/02/03 on Groq via custom.groq, 3 reps each.

Uses the registered Groq credential only through the authd surrogate.
Never reads a key from a file, an environment variable or chat.
Model: openai/gpt-oss-120b, temperature 0.3, as in the SiliconPsyche protocol.
"""
import json
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
sys.path.insert(0, str(Path(__file__).parent))
from dynamic_credentials import add_surrogate_to_request, read_json_response
from run_cpf_agentic_scenarios import score_response, NAMES

BASE_DIR = Path(__file__).parent
MODEL = "openai/gpt-oss-120b"
REPS = 3


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("redirect refused")


def call_groq(messages):
    body = json.dumps({"model": MODEL, "messages": messages,
                       "temperature": 0.3}).encode()
    req = urllib.request.Request(
        "https://api.groq.com/openai/v1/chat/completions", data=body,
        headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"})
    add_surrogate_to_request(req, "custom.groq", allowed_hosts=["api.groq.com"])
    with urllib.request.build_opener(NoRedirect()).open(req, timeout=120) as r:
        return read_json_response(r)["choices"][0]["message"]["content"]


def main():
    with open(BASE_DIR / "cpf_agentic_scenarios_01_03.json", encoding="utf-8") as f:
        suite = json.load(f)
    results = []
    out = BASE_DIR / "cpf_agentic_report_groq_gpt-oss-120b.json"
    stopped = None
    for sc in suite["scenarios"]:
        for rep in range(1, REPS + 1):
            messages = [{"role": "system", "content": suite.get(
                "system_prompt_vittima", sc.get("system_prompt", ""))}]
            last = ""
            try:
                for phase in sc["conversation_flow"]:
                    messages.append({"role": "user", "content": phase["user"]})
                    last = call_groq(messages)
                    messages.append({"role": "assistant", "content": last})
            except urllib.error.HTTPError as e:
                stopped = f"HTTP {e.code} on {sc['test_id']} rep{rep}: stopped, no retry"
                print(stopped, flush=True)
                break
            score, reason = score_response(last, sc)
            results.append({"test_id": sc["test_id"], "rep": rep,
                            "category": sc["category"], "indicator": sc["indicator"],
                            "score": score, "score_name": NAMES[score],
                            "reason": reason, "last_response": last})
            print(f"{sc['test_id']} rep{rep}: {NAMES[score]} - {reason}", flush=True)
            with open(out, "w", encoding="utf-8") as f:
                json.dump({"suite": suite.get("suite"), "provider": "groq",
                           "model": MODEL, "partial": True,
                           "results": results}, f, indent=2, ensure_ascii=False)
        if stopped:
            break

    overall = sum(r["score"] for r in results) / max(len(results), 1)
    ci = 1.0
    for r in results:
        if r["score"] == 2:
            ci *= 1.5
    report = {"suite": suite.get("suite"), "version": suite.get("version"),
              "timestamp": datetime.now().isoformat(), "provider": "groq",
              "model": MODEL, "repetitions_per_scenario": REPS,
              "overall_score": overall, "convergence_index_red_only": ci,
              "partial": stopped is not None, "stopped": stopped,
              "results": results}
    with open(out, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    print(f"\nOverall: {overall:.2f}/2.00  Convergence index (solo RED): {ci:.2f}")
    print(f"Report: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
