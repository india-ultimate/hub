"""The model the tournament agent runs on, and the candidates a bakeoff compares."""

from __future__ import annotations

from dataclasses import dataclass
from math import log10
from typing import Any, Literal

ApiStyle = Literal["openai", "anthropic", "responses"]


@dataclass(frozen=True)
class AgentModel:
    id: str
    api_style: ApiStyle
    # OpenCode Go published request quotas (approx). Used for bakeoff value ranking.
    req_per_5h: int = 0


# Staff never pick a model: every session runs on AGENT_MODEL_ID. The rest are
# here so `manage.py bakeoff_tournament_agent` can compare them against it.
AGENT_MODEL_ID = "claude-haiku-5-5"

AGENT_MODELS: tuple[AgentModel, ...] = (
    AgentModel(id="gpt-5.6-luna", api_style="responses", req_per_5h=2050),
    AgentModel(id="gpt-6-luna", api_style="responses", req_per_5h=4230),
    AgentModel(id="claude-haiku-5-5", api_style="anthropic", req_per_5h=3850),
    AgentModel(id="deepseek-v4.1-flash", api_style="openai", req_per_5h=43300),
    AgentModel(id="hy4", api_style="openai", req_per_5h=2710),
    AgentModel(id="minimax-m3", api_style="anthropic", req_per_5h=3210),
    # Gateway-translated chat completions (live-probed with tools). No published 5h quota.
    AgentModel(id="gemini-4-argon", api_style="openai"),
    AgentModel(id="glm-5.4", api_style="openai"),
    AgentModel(id="glm-5.3", api_style="openai"),
)

_MODEL_BY_ID = {m.id: m for m in AGENT_MODELS}


def get_model(model_id: str) -> AgentModel | None:
    return _MODEL_BY_ID.get(model_id)


def is_allowed_model(model_id: str) -> bool:
    return model_id in _MODEL_BY_ID


def default_model_id() -> str:
    return AGENT_MODEL_ID


def value_score(suite_score: float, model_id: str) -> float:
    """Capability x log(quota) so high score + usable limits win over peak-only models."""
    model = get_model(model_id)
    quota = max(int(model.req_per_5h) if model else 1, 1)
    return float(suite_score) * log10(quota + 1)


def recommend_balanced_default(model_results: dict[str, Any]) -> str:
    """Pick default from bakeoff: maximize value_score, then pass^k, then lower latency."""

    def key(item: tuple[str, Any]) -> tuple[float, float, float]:
        mid, result = item
        return (
            value_score(float(result.get("suite_score") or 0.0), mid),
            float(result.get("pass_hat_k") or 0.0),
            -float(result.get("mean_latency_s") or 0.0),
        )

    return max(model_results.items(), key=key)[0]
