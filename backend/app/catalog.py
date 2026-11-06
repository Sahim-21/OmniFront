"""What a client can pick: a domain (the knowledge, see domains.py) × a model tier (the Ollama model
that writes the answers), what each tier needs, and which Ollama model answers for it.

Every domain uses the same three tiers. Sizes are the Ollama download sizes (4-bit quantised). A
tier fits a PC when it has the RAM, or when its graphics card can hold the whole model.
"""

from dataclasses import dataclass

GB = 1000 ** 3          # Ollama reports sizes in decimal gigabytes
EMBED_SIZE_GB = 0.27    # nomic-embed-text, needed by every domain for search


@dataclass(frozen=True)
class Version:
    tier: str
    ollama_model: str
    size_gb: float
    min_ram: int        # GB of system RAM
    gpu_vram: int       # GB of graphics memory that also qualifies (0 = RAM only)
    speed: str
    quality: str


TIERS = (
    # Ministral 3 3B (Apache 2.0) replaced Qwen 2.5 3B, whose licence is non-commercial and which
    # scored 2-7/20 on the eval (Ministral: 18/20, 3.3 GB in memory). Needs Ollama 0.13.1 or newer.
    # See docs/decision.md.
    Version("low", "ministral-3:3b", 3.0, 8, 0, "Fast", "Basic"),
    Version("medium", "qwen2.5:7b-instruct", 4.7, 16, 6, "Medium", "Good"),
    Version("high", "qwen2.5:14b-instruct", 9.0, 32, 12, "Slower", "Best"),
)

MINIMUM_RAM_GB = min(v.min_ram for v in TIERS)


@dataclass(frozen=True)
class Model:
    """One domain as the Models screen shows it: its knowledge plus the tiers that can answer."""
    id: str
    name: str
    description: str
    versions: tuple = TIERS
    domain: object = None

    @property
    def available(self):
        return bool(self.versions)


class Catalog:
    def __init__(self, domains):
        self.models = tuple(Model(d.id, d.name, d.description, TIERS, d) for d in domains)

    def get_model(self, model_id):
        return next((m for m in self.models if m.id == model_id), None)

    def get_version(self, model_id, tier):
        model = self.get_model(model_id)
        return next((v for v in model.versions if v.tier == tier), None) if model else None

    def resolve(self, model_id, tier):
        """Returns the Ollama model name, or None for an unknown domain or tier."""
        version = self.get_version(model_id, tier)
        return version.ollama_model if version else None

    def domain(self, model_id):
        model = self.get_model(model_id)
        return model.domain if model else None


def fits(version, ram_gb, vram_gb):
    # Slack because an "8 GB" laptop reports about 7.8 GB, and a "6 GB" card about 5.9 GB.
    if ram_gb is not None and ram_gb >= version.min_ram * 0.9:
        return True
    return bool(version.gpu_vram and vram_gb and vram_gb >= version.gpu_vram * 0.95)


def recommend(versions, ram_gb, vram_gb):
    """Highest tier that fits the PC, or None when even the lowest one doesn't."""
    fitting = [v.tier for v in versions if fits(v, ram_gb, vram_gb)]
    return fitting[-1] if fitting else None
