from .ai_pipeline import MAX_AI_ITEMS_PER_BATCH, AIPipeline, select_funnel_candidates
from .hermes_hook import on_batch_complete, render_markdown
from .scoring import (
    compute_norm_scores,
    compute_outlier,
    compute_velocity,
    compute_weighted_engagement,
    detect_dark_horse_candidates,
    is_outlier_eligible,
    is_trending_eligible,
    score_batch,
    select_lazy_baseline_candidates,
    select_selective_retrack_ids,
)

__all__ = [
    "MAX_AI_ITEMS_PER_BATCH",
    "AIPipeline",
    "HalfDayPipeline",
    "compute_norm_scores",
    "compute_outlier",
    "compute_velocity",
    "compute_weighted_engagement",
    "detect_dark_horse_candidates",
    "is_outlier_eligible",
    "is_trending_eligible",
    "on_batch_complete",
    "render_markdown",
    "run_half_day_batch",
    "score_batch",
    "select_funnel_candidates",
    "select_lazy_baseline_candidates",
    "select_selective_retrack_ids",
]


def __getattr__(name):
    # Adapters import services.scoring during their own initialization.
    if name in {"HalfDayPipeline", "run_half_day_batch"}:
        from . import pipeline

        return getattr(pipeline, name)
    raise AttributeError(name)
