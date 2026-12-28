"""JSON Schema validation for the skill's data files (schemas/*.schema.json)."""
from __future__ import annotations

import functools
import json
from typing import Any, List

from .env import SKILL_DIR

SCHEMA_DIR = SKILL_DIR / "schemas"


@functools.lru_cache(maxsize=None)
def _validator(name: str):
    import jsonschema

    schema = json.loads((SCHEMA_DIR / f"{name}.schema.json").read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    return jsonschema.Draft202012Validator(schema)


def problems(name: str, data: Any, limit: int = 40) -> List[str]:
    """Human-readable schema errors, most specific first."""
    v = _validator(name)
    out = []
    for e in sorted(v.iter_errors(data), key=lambda e: list(e.absolute_path)):
        where = "/".join(str(p) for p in e.absolute_path) or "(top)"
        out.append(f"{where}: {e.message}")
        if len(out) >= limit:
            out.append("... more errors not shown")
            break
    return out


def names() -> List[str]:
    return sorted(p.name.replace(".schema.json", "") for p in SCHEMA_DIR.glob("*.schema.json"))
