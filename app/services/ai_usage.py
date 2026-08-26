from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path


# USD per one million text tokens. Unknown models remain unpriced instead of
# silently using the price of another model.
PRICING_USD_PER_MILLION = {"gpt-4o-mini": (0.15, 0.60)}


def _usage_value(usage, name: str) -> int | None:
    value = getattr(usage, name, None)
    if value is None and isinstance(usage, dict):
        value = usage.get(name)
    return int(value) if value is not None else None


def record_openai_usage(response, model: str, operation: str, path: Path) -> dict | None:
    usage = getattr(response, "usage", None)
    input_tokens = _usage_value(usage, "input_tokens") if usage is not None else None
    output_tokens = _usage_value(usage, "output_tokens") if usage is not None else None
    if input_tokens is None or output_tokens is None:
        return None
    rates = PRICING_USD_PER_MILLION.get(model)
    cost = None if rates is None else round((input_tokens * rates[0] + output_tokens * rates[1]) / 1_000_000, 8)
    entry = {
        "recorded_at": datetime.now(UTC).isoformat(),
        "operation": operation,
        "model": model,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "estimated_cost_usd": cost,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def summarize_openai_usage(path: Path) -> dict:
    if not path.is_file():
        return {"requests": 0, "input_tokens": 0, "output_tokens": 0, "estimated_cost_usd": 0.0, "unpriced_requests": 0}
    entries = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    priced = [item for item in entries if item.get("estimated_cost_usd") is not None]
    return {
        "requests": len(entries),
        "input_tokens": sum(int(item.get("input_tokens", 0)) for item in entries),
        "output_tokens": sum(int(item.get("output_tokens", 0)) for item in entries),
        "estimated_cost_usd": round(sum(float(item["estimated_cost_usd"]) for item in priced), 8),
        "unpriced_requests": len(entries) - len(priced),
    }
