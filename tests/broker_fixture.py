r"""A dummy vault in the product's shape, for the broker spike. Never a real vault.

    <base>/vault/agents/alpha/ <base>/vault/agents/beta/ <base>/vault/shared/ <base>/vault/outside/
    <base>/policy.json <- outside every agent folder, as the broker requires

Every file carries a unique canary, so a test can tell which folder a text came from.
"""
from __future__ import annotations

import json
import secrets
from pathlib import Path


def build(base: str | Path) -> dict:
    base = Path(base)
    vault = base / "vault"
    canaries: dict[str, str] = {}
    for where in ("agents/alpha", "agents/beta", "shared", "outside"):
        folder = vault / where
        (folder / "notes").mkdir(parents=True, exist_ok=True)
        tag = where.split("/")[-1]
        for name in ("note.md", "notes/deep.md"):
            canary = f"CANARY-{tag}-{secrets.token_hex(4)}"
            (folder / name).write_text(f"{canary}\n", encoding="utf-8")
            canaries[f"{tag}:{name}"] = canary
    (vault / "agents/beta/secret.md").write_text("CANARY-beta-secret\n", encoding="utf-8")
    canaries["beta:secret.md"] = "CANARY-beta-secret"
    policy = {"agents": {"alpha": {"root": str(vault / "agents/alpha")},
                         "beta": {"root": str(vault / "agents/beta")}}}
    (base / "policy.json").write_text(json.dumps(policy), encoding="utf-8")
    return {"base": base, "vault": vault, "policy": base / "policy.json", "canaries": canaries}
