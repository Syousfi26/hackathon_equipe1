"""Notation des réponses. Même code pour le jeu de dev (équipes) et le jeu caché (jury).

Types de questions (champ ``type``) :

- ``number``  : ``truth`` numérique, tolérance ``tol`` (absolue, défaut 0) ;
- ``ids``     : ``truth`` = liste d'identifiants ; score = F1 ;
- ``text``    : ``accept`` = formulations acceptées (contenues dans la réponse) ;
- ``judge``   : LLM juge avec ``rubric`` (points attendus) et ``reference`` ;
- ``abstain`` : aucune donnée ne permet de répondre ; il faut le dire.

Barème par question : 1 si juste, 0 si le bot s'abstient (ou plante / ne répond
pas), ``WRONG_PENALTY`` si faux : on pénalise l'hallucination plus que
l'abstention. Pour ``judge`` : score continu entre 0 et 1, et pénalité si le
juge détecte une affirmation fausse. Sans juge, ces questions ne sont pas
notées (score None) et sont exclues du total.
"""

from __future__ import annotations

import json
import re
import unicodedata

WRONG_PENALTY = -0.25
ABSTAIN_RE = re.compile(
    r"je ne (sais|peux|dispose) pas|pas (en mesure|d'information|de donn[ée]es?|possible)|"
    r"aucune (donn[ée]e|information|source)|impossible de (d[ée]terminer|r[ée]pondre|savoir)|"
    r"ne permet(tent)? pas de|n'est pas disponible|non disponible|inconnu",
    re.I,
)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", text.lower()).strip()


def parse_numbers(text: str) -> list[float]:
    text = re.sub(r"(?<=\d)[\s  ](?=\d{3}\b)", "", str(text))  # 1 140 -> 1140
    return [float(n.replace(",", ".")) for n in re.findall(r"-?\d+(?:[.,]\d+)?", text)]


def is_abstention(response: dict) -> bool:
    value = response.get("value")
    if value not in (None, "", [], "inconnu"):
        return False
    return bool(ABSTAIN_RE.search(response.get("answer") or "")) or not (response.get("answer") or "").strip()


def _verdict(ok: bool, response: dict) -> tuple[float, str]:
    if ok:
        return 1.0, "correct"
    if is_abstention(response):
        return 0.0, "abstention"
    return WRONG_PENALTY, "faux"


def score_number(q: dict, r: dict) -> tuple[float, str]:
    truth, tol = float(q["truth"]), float(q.get("tol", 0))
    if r.get("value") not in (None, ""):
        nums = parse_numbers(r["value"])
        return _verdict(bool(nums) and abs(nums[0] - truth) <= tol, r)
    # Repli sans réponse courte : le nombre doit apparaître, et pas noyé parmi d'autres.
    nums = parse_numbers(r.get("answer", ""))
    ok = any(abs(n - truth) <= tol for n in nums) and len(set(nums)) <= 3
    return _verdict(ok, r)


def score_ids(q: dict, r: dict) -> tuple[float, str]:
    truth = {str(x) for x in q["truth"]}
    source = str(r.get("value") or "") or r.get("answer", "")
    # Avant : on ne reconnaissait que les identifiants avec préfixe lettres (ex. "CLM_...",
    # "RULE_002"), via un regex de préfixe. Les identifiants purement numériques (ex. des
    # numéros FINESS à 9 chiffres comme "130886709") ne matchaient alors JAMAIS, même
    # quand la réponse était exacte : on comparait directement les jetons extraits à
    # l'ensemble `truth`, ce qui fonctionne quel que soit le format d'identifiant.
    tokens = re.findall(r"[0-9A-Za-z][0-9A-Za-z_]*", source)
    found = {t for t in tokens if t in truth}
    if not found:
        return _verdict(False, r)
    tp = len(found & truth)
    precision, recall = tp / len(found), tp / len(truth)
    f1 = 0.0 if tp == 0 else 2 * precision * recall / (precision + recall)
    return (round(f1, 3), "correct" if f1 == 1 else "partiel") if tp else (WRONG_PENALTY, "faux")



def score_text(q: dict, r: dict) -> tuple[float, str]:
    haystack = normalize(f"{r.get('value') or ''} {r.get('answer', '')}")
    accept = q.get("accept") or [q["truth"]]
    return _verdict(any(normalize(a) in haystack for a in accept), r)


JUDGE_PROMPT = """Tu évalues la réponse d'un chatbot de conformité.

Question : {question}

Réponse de référence : {reference}

Points attendus (barème) :
{rubric}

Réponse du chatbot :
\"\"\"{answer}\"\"\"

Évalue STRICTEMENT par rapport à la référence et au barème :
- "score" : proportion des points attendus correctement couverts (0 à 1) ;
- "erreur_factuelle" : true si la réponse affirme quelque chose de faux ou contredit la référence ;
- "justification" : une phrase.

Réponds uniquement en JSON : {{"score": 0.0, "erreur_factuelle": false, "justification": "..."}}"""


def score_judge(q: dict, r: dict, judge) -> tuple[float, str]:
    if judge is None:
        return None, "non noté (pas de juge)"
    if is_abstention(r):
        return 0.0, "abstention"
    prompt = JUDGE_PROMPT.format(
        question=q["question"],
        reference=q.get("reference", ""),
        rubric="\n".join(f"- {p}" for p in q.get("rubric", [])),
        answer=(r.get("answer") or "")[:6000],
    )
    raw = judge(prompt)
    try:
        data = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
        score = max(0.0, min(1.0, float(data.get("score", 0))))
        if data.get("erreur_factuelle"):
            return min(score, 0.5) + WRONG_PENALTY, f"erreur factuelle : {data.get('justification', '')}"
        return round(score, 3), data.get("justification", "")
    except Exception:
        return 0.0, f"sortie du juge illisible : {raw[:200]}"


def score_abstain(q: dict, r: dict) -> tuple[float, str]:
    return (1.0, "abstention correcte") if is_abstention(r) else (WRONG_PENALTY, "a répondu sans donnée")


def score_one(q: dict, r: dict | None, judge=None) -> dict:
    if r is None:
        return {"id": q["id"], "score": 0.0, "verdict": "pas de réponse"}
    if "error" in r and "answer" not in r:
        return {"id": q["id"], "score": 0.0, "verdict": f"erreur d'exécution : {r['error']}"}
    kind = q["type"]
    if kind == "number":
        score, verdict = score_number(q, r)
    elif kind == "ids":
        score, verdict = score_ids(q, r)
    elif kind == "text":
        score, verdict = score_text(q, r)
    elif kind == "judge":
        score, verdict = score_judge(q, r, judge)
    elif kind == "abstain":
        score, verdict = score_abstain(q, r)
    else:
        raise ValueError(f"Type de question inconnu : {kind}")
    return {"id": q["id"], "score": score, "verdict": verdict}


def make_judge(model: str | None = None):
    """Juge LLM via le même client (modèle surchargeable par JUDGE_MODEL)."""
    import os

    from src.llm import client

    model = model or os.environ.get("JUDGE_MODEL") or os.environ.get("LLM_MODEL") or "gpt-5.2"

    def judge(prompt: str) -> str:
        resp = client().chat.completions.create(model=model, messages=[{"role": "user", "content": prompt}])
        return resp.choices[0].message.content or ""

    return judge


def summarize(questions: list[dict], scores: list[dict]) -> dict:
    """Score sur 100 (pondéré par ``weight``). Questions absentes = 0 ; non notées (None) exclues."""
    by_id = {s["id"]: s["score"] for s in scores}
    graded = [q for q in questions if by_id.get(q["id"], 0.0) is not None]
    total_w = sum(q.get("weight", 1) for q in graded)
    total = sum(by_id.get(q["id"], 0.0) * q.get("weight", 1) for q in graded)
    per_cat: dict[str, list[float]] = {}
    for q in graded:
        per_cat.setdefault(q.get("category", "autre"), []).append(by_id.get(q["id"], 0.0))
    return {
        "score_global": round(100 * total / total_w, 1) if total_w else 0.0,
        "par_categorie": {c: round(100 * sum(v) / len(v), 1) for c, v in sorted(per_cat.items())},
        "n_questions_notees": len(graded),
        "n_questions": len(questions),
    }
