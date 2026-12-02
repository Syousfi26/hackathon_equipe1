"""Évaluation locale sur le jeu de dev public.

    uv run python -m evaluation.eval_local              # toutes les questions
    uv run python -m evaluation.eval_local --ids D01,D07 # une sélection
    uv run python -m evaluation.eval_local --no-judge    # sans LLM juge (moins cher)

Les vérités des questions sur la base interne sont recalculées à la volée sur
`QDD_DB_PATH` : même mécanique que pour le jeu caché.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from src.config import DB_PATH

from .run_questions import load_jsonl, run
from .scoring import make_judge, score_one, summarize
from .truth import compute_truths

HERE = Path(__file__).resolve().parent


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--questions", default=str(HERE / "dev_set.jsonl"))
    parser.add_argument("--ids", help="identifiants séparés par des virgules")
    parser.add_argument("--no-judge", action="store_true")
    args = parser.parse_args()

    questions = compute_truths(load_jsonl(args.questions), DB_PATH)
    if args.ids:
        wanted = set(args.ids.split(","))
        questions = [q for q in questions if q["id"] in wanted]

    results_dir = HERE / "results"
    results_dir.mkdir(exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    qfile = results_dir / f"questions-{stamp}.jsonl"
    qfile.write_text("\n".join(json.dumps({"id": q["id"], "question": q["question"]}, ensure_ascii=False) for q in questions) + "\n", encoding="utf-8")
    answers = {a["id"]: a for a in run(str(qfile), str(results_dir / f"reponses-{stamp}.jsonl"))}

    judge = None if args.no_judge else make_judge()
    scores = []
    print("\n" + "=" * 100)
    for q in questions:
        a = answers.get(q["id"], {})
        s = score_one(q, a.get("response"), judge)
        scores.append(s)
        r = a.get("response") or {}
        score_txt = "  n/a" if s["score"] is None else f"{s['score']:>5.2f}"
        print(f"{q['id']:<5} {score_txt:>6}  {q['type']:<8} value={str(r.get('value'))[:30]!r:<34} "
              f"attendu={str(q.get('truth', q.get('accept', '—')))[:30]!r}\n      {s['verdict'][:110]}")
    summary = summarize(questions, scores)
    latencies = [a.get("wall_time_s", 0) for a in answers.values()]
    tokens = sum(
        (a.get("response") or {}).get("usage", {}).get("prompt_tokens", 0)
        + (a.get("response") or {}).get("usage", {}).get("completion_tokens", 0)
        for a in answers.values()
    )
    print("=" * 100)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"Latence moyenne : {sum(latencies) / max(len(latencies), 1):.1f} s · tokens totaux : {tokens}")
    (results_dir / f"scores-{stamp}.json").write_text(
        json.dumps({"summary": summary, "scores": scores}, ensure_ascii=False, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
