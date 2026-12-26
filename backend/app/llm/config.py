from pathlib import Path

from app.core.config import settings

# .litertlm files expected one per subfolder under settings.lite_llm_dir,
# named after the model key (e.g. models/qwen3_4b/qwen3_4b_mixed_int4.litertlm)
# - each model's own generated cache files (.xnnpack_cache, mldrift_*.bin,
# named after its .litertlm file and written alongside it) live in that same
# subfolder rather than all models' caches being dumped flat together, which
# got hard to tell apart as more models were added.
MODEL_FILES = {
    "qwen3_0_6b": "Qwen3-0.6B.litertlm",
    "qwen3_4b": "qwen3_4b_mixed_int4.litertlm",
    "smol_lm2": "SmolLM2_360M_instruct.litertlm",
}

# Human-readable names for the UI (e.g. "which model is answering this?").
MODEL_DISPLAY_NAMES = {
    "qwen3_0_6b": "Qwen3 0.6B",
    "qwen3_4b": "Qwen3 4B (int4)",
    "smol_lm2": "SmolLM2"
}

# Router config: which model handles which AI task. query_parse (chat query
# understanding) and summarize (monthly recap) both route to the bigger 4B
# model - in testing, the tiny 0.6B model was unreliable at multi-field
# extraction (category/range/aggregation) even with constrained decoding and
# a well-specified prompt; the two per-keystroke tasks (autocomplete,
# categorize) each stay on a small model since latency matters more there
# than for a deliberate, occasional chat question or recap.
TASK_MODEL = {
    "autocomplete": "smol_lm2",
    "categorize": "qwen3_0_6b",
    "query_parse": "qwen3_4b",
    "summarize": "qwen3_4b",
    "quick_add": "qwen3_4b",
}

# Tasks whose model gets loaded eagerly at startup (see LLMRouter.warm_up) -
# everything else loads lazily on first use. Keeps the small, always-useful
# model warm without paying qwen3_4b's much bigger load cost on every
# startup just in case chat/recap never gets used this session.
EAGER_TASKS = {"autocomplete", "categorize"}


# Where each model comes from (app/llm/models_store.py downloads them): its
# Hugging Face repo at a fixed version, so the file and its SHA-256 never
# change under us. `also` are older versions of the same file that this app
# was used with, accepted when uploaded.
MODEL_SOURCES = {
    "smol_lm2": {
        "repo": "litert-community/SmolLM2-360M-Instruct", "revision": "327625a06971d1333da38549f7680e30ced80a6e",
        "size": 373_719_040, "sha256": "8e2834da211b439751af968ed650febdde5a8cb8d88bc6c1a3059f049caa5c2e",
        "also": [], "for": "Suggestions while you type",
    },
    "qwen3_0_6b": {
        "repo": "litert-community/Qwen3-0.6B", "revision": "8d42ab5f1db14cad987fac57aeb17d070f9e180d",
        "size": 613_722_264, "sha256": "c5f39b4191926786c3e6668b62af4d6eb15248dfc7a5348252a9b406f33f2108",
        "also": ["555579ff2f4fd13379abe69c1c3ab5200f7338bc92471557f1d6614a6e5ab0b4"], "for": "Choosing categories",
    },
    "qwen3_4b": {
        "repo": "litert-community/Qwen3-4B", "revision": "69b011704fdc6859cee4413087e4b6487537afbc",
        "size": 2_272_935_936, "sha256": "4877b236f09c0b519958612afeb3c6fc6575c7ce56080d0d3a5406150e0ff9ce",
        "also": ["f0794bc77efeaaf4f7af815f04c483b19b8f2ae4a102cef1b7b760a25848a18e"],
        "for": "Ask, Quick add, AI search and the monthly summary",
    },
}

# With a task's own model missing, the next of these that is there does it
# (a smaller one is slower to get right, but better than nothing).
FALLBACK_ORDER = ["qwen3_4b", "qwen3_0_6b", "smol_lm2"]


def model_path(model_key: str) -> Path:
    return settings.lite_llm_dir / model_key / MODEL_FILES[model_key]
