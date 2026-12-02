"""POINT D'ENTRÉE ÉVALUÉ.

L'évaluation appelle `answer(question)` sur chaque question du jeu caché, sans
historique. Vous pouvez tout changer derrière, mais PAS :
- le nom du fichier, ni le nom / la signature de `answer` ;
- le format de retour (voir src/contract.py) ;
- le client LLM (src/llm.py : modèle imposé).
"""

from src.agent import get_agent


def answer(question: str, history: list[dict] | None = None) -> dict:
    return get_agent().run(question, history).to_dict()


if __name__ == "__main__":
    import sys

    result = answer(" ".join(sys.argv[1:]) or "Quelles tables sont disponibles ?")
    print(result["answer"])
    print("\nRéponse courte :", result["value"])
    print("Sources :", result["sources"])
    print("Outils :", [c["name"] for c in result["tool_calls"]])
