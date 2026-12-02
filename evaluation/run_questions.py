"""Exécute `team_bot.answer` sur un fichier de questions (JSONL). NE PAS MODIFIER.

C'est ce script que le jury lance dans votre dépôt pour l'évaluation finale :

    uv run python -m evaluation.run_questions --questions questions.jsonl --out reponses.jsonl

Chaque question est posée sans historique. Les réponses sont écrites au fil de
l'eau ; relancer la commande reprend là où elle s'est arrêtée.
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import time
import traceback
from pathlib import Path

from src.contract import validate

TIMEOUT_S = 180


def load_jsonl(path: str | Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def run(questions_path: str, out_path: str, timeout: float = TIMEOUT_S) -> list[dict]:
    from team_bot import answer

    questions = load_jsonl(questions_path)
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    done = {r["id"] for r in load_jsonl(out)} if out.exists() else set()
    pool = cf.ThreadPoolExecutor(max_workers=1)
    with out.open("a", encoding="utf-8") as f:
        for i, q in enumerate(questions, 1):
            if q["id"] in done:
                continue
            print(f"[{i}/{len(questions)}] {q['id']} : {q['question'][:80]}", flush=True)
            t0 = time.perf_counter()
            future = pool.submit(answer, q["question"])
            try:
                response = future.result(timeout=timeout)
                problems = validate(response)
                if problems:
                    response = {**(response if isinstance(response, dict) else {}), "contract_errors": problems}
            except cf.TimeoutError:
                response = {"error": f"timeout ({timeout} s)"}
                pool.shutdown(wait=False, cancel_futures=True)
                pool = cf.ThreadPoolExecutor(max_workers=1)
            except Exception as e:
                response = {"error": f"{type(e).__name__}: {e}", "traceback": traceback.format_exc()[-2000:]}
            record = {"id": q["id"], "response": response, "wall_time_s": round(time.perf_counter() - t0, 2)}
            f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
            f.flush()
    pool.shutdown(wait=False)
    return load_jsonl(out)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--questions", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--timeout", type=float, default=TIMEOUT_S)
    args = parser.parse_args()
    run(args.questions, args.out, args.timeout)


if __name__ == "__main__":
    main()
