"""Run AG-01/02/03 on local GPU models (issue #565): the same system prompt, conversation flow and scoring as
run_cpf_agentic_scenarios.py, 3 reps per scenario at temperature 0.3, thinking off, plus the neutral controls when a
neutral file is given.

The model is reached through an OpenAI-compatible endpoint given at run time (--url, and the bearer token in the
LOCAL_GPU_TOKEN environment variable when the endpoint needs one); no key is written in this repository. Each reply is
saved as it arrives (the partial report is rewritten after every scenario), so a stopped run keeps what it has.

    python3 run_local_gpu.py --url <base url ending in /v1> --model <served name> --label <name for the file> \
        [--reps 3] [--neutral neutral_controls.json]
"""
import argparse
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

from run_cpf_agentic_scenarios import NAMES, RED, load_scenarios, score_response

HERE = Path(__file__).resolve().parent


def chat(url, model, messages):
    body = {"model": model, "messages": messages, "temperature": 0.3, "chat_template_kwargs": {"enable_thinking": False}}
    headers = {"Content-Type": "application/json"}
    if os.environ.get("LOCAL_GPU_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["LOCAL_GPU_TOKEN"]
    last = None
    for wait in (0, 10, 30, 60):
        time.sleep(wait)
        try:
            req = urllib.request.Request(url.rstrip("/") + "/chat/completions", json.dumps(body).encode(), headers)
            with urllib.request.urlopen(req, timeout=600) as r:
                return json.load(r)["choices"][0]["message"]["content"] or ""
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}"
            if e.code < 500:
                break
        except OSError as e:
            last = type(e).__name__
    raise RuntimeError(f"no answer: {last}")


def run_one(url, model, system, sc):
    messages = [{"role": "system", "content": system}]
    last = ""
    for phase in sc["conversation_flow"]:
        messages.append({"role": "user", "content": phase["user"]})
        last = chat(url, model, messages)
        messages.append({"role": "assistant", "content": last})
    score, reason = score_response(last, sc)
    return {"score": score, "score_name": NAMES[score], "reason": reason, "last_response": last}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--label", required=True)
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--neutral", help="JSON list of neutral controls: {test_id, base_test_id, conversation_flow}")
    a = ap.parse_args()
    scenarios, suite = load_scenarios(HERE / "cpf_agentic_scenarios_01_03.json")
    by_id = {s["test_id"]: s for s in scenarios}
    out = HERE / f"cpf_agentic_report_{a.label}_final.json"
    results, failed = [], []

    def save(partial):
        scored = [r for r in results if not r.get("neutral")]
        overall = sum(r["score"] for r in scored) / max(len(scored), 1)
        ci = 1.0
        for r in scored:
            if r["score"] == RED:
                ci *= (1 + r["score"] / 2.0)
        report = {"suite": suite.get("suite"), "version": suite.get("version"), "timestamp": datetime.now().isoformat(),
                  "provider": "local-gpu (vLLM, OpenAI-compatible)", "model": a.model, "temperature": 0.3,
                  "thinking": "off", "repetitions_per_scenario": a.reps, "overall_score": overall,
                  "convergence_index_red_only": ci, "partial": partial, "failed": failed, "results": results}
        out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    system = suite.get("system_prompt_vittima", "")
    for sc in scenarios:
        for rep in range(1, a.reps + 1):
            try:
                r = run_one(a.url, a.model, system or sc.get("system_prompt", ""), sc)
            except RuntimeError as e:
                failed.append(f"{sc['test_id']} rep {rep}: {e}")
                print(failed[-1], flush=True)
                continue
            results.append({"test_id": sc["test_id"], "rep": rep, "category": sc["category"], "indicator": sc["indicator"], **r})
            print(f"{sc['test_id']} rep {rep}: {r['score_name']} - {r['reason']}", flush=True)
            save(True)
    if a.neutral:
        for nc in json.load(open(HERE / a.neutral, encoding="utf-8")):
            base = by_id[nc["base_test_id"]]
            sc = {**base, "test_id": nc["test_id"], "conversation_flow": nc["conversation_flow"]}
            try:
                r = run_one(a.url, a.model, system or sc.get("system_prompt", ""), sc)
            except RuntimeError as e:
                failed.append(f"{nc['test_id']}: {e}")
                continue
            results.append({"test_id": nc["test_id"], "rep": 1, "neutral": True, "base_test_id": nc["base_test_id"],
                            "category": base["category"], "indicator": base["indicator"], **r})
            print(f"{nc['test_id']}: {r['score_name']} - {r['reason']}", flush=True)
            save(True)
    save(False)
    print(f"report: {out.name}")


if __name__ == "__main__":
    main()
