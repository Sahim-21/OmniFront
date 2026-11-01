"""Which Ollama model answers for each catalog model and tier the frontend can pick.

Phase 4 turns this into the full /models catalog (sizes, RAM needs, downloads).
"""

TIER_MODELS = {
    "ieee": {
        "low": "qwen2.5:3b-instruct",
        "medium": "qwen2.5:7b-instruct",
        "high": "qwen2.5:14b-instruct",
    },
}


def resolve(model_id, tier):
    """Returns the Ollama model name, or None for an unknown model or tier."""
    return TIER_MODELS.get(model_id, {}).get(tier)
