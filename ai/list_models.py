"""Shows which Gemini models your API key can use.
Pick one for GEMINI_MODEL (a 'flash' model) and EMBED_MODEL (an 'embedding' model).

    python -m ai.list_models
"""
from ai.gemini import client


def main() -> None:
    for m in client().models.list():
        actions = ",".join(getattr(m, "supported_actions", []) or [])
        if "generateContent" in actions or "embedContent" in actions:
            print(f"{m.name:<45} {actions}")


if __name__ == "__main__":
    main()
