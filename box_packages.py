r"""The packages a skill's program may be given inside the box -- pinned, hashed, wheels only.

WHY (): a standing leave to download from the official Python index (PyPI)
for the box's Python alone, never the customer's. So a package reaches the box only as:

  * a line in catalog/box-packages.json -- written by `python box_packages.py pin <name>` from PyPI's
    own JSON, read by a person before it is committed, with every dependency pinned beside it;
  * wheels (never a source archive: a wheel is unpacked, a source archive runs its setup code);
  * each wheel checked against its sha256 from that file before pip sees it, and pip told
    `--no-index`, so nothing it installs comes from anywhere but the checked folder.

`net` in an entry says the package talks to the internet, so a skill that imports it runs in tier 2.

WHAT THIS IS NOT: a review of the package's code. Pinning says "this exact file, from this host";
whether the file is good is what the person reading the pin is for.
"""
from __future__ import annotations

import hashlib
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CATALOG = ROOT / "catalog" / "box-packages.json"
PYPI, FILES = "pypi.org", "files.pythonhosted.org"
MOST_WHEEL = 32 * 1024 * 1024
TIMEOUT = 30


def load(path: Path = CATALOG) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"imports": {}, "wheels": {}}
    return {"imports": data.get("imports") or {}, "wheels": data.get("wheels") or {}}


def _get(url: str, host: str, most: int) -> bytes:
    if not url.startswith(f"https://{host}/"):
        raise ValueError("host not allowed")
    request = urllib.request.Request(url, headers={"User-Agent": "groo"})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as answer:  # noqa: S310 - host checked above
        if answer.url.split("/")[2] != host:
            raise ValueError("redirected elsewhere")
        data = answer.read(most + 1)
    if len(data) > most:
        raise ValueError("too large")
    return data


def needs(imports: list[str], catalog: dict | None = None) -> dict:
    """For a skill's third-party imports: the pip names to install, the wheels they take, whether any
    talks to the network, and the imports nobody has pinned (the box cannot give those)."""
    catalog = catalog or load()
    names, wheels, net, missing = [], set(), False, []
    for top in imports:
        entry = catalog["imports"].get(top)
        if not entry:
            missing.append(top)
            continue
        names.append(entry["requirement"])
        wheels.update(entry["wheels"])
        net = net or bool(entry.get("net"))
    return {"names": sorted(set(names)), "wheels": sorted(wheels), "net": net, "missing": sorted(missing)}


def fetch(wheels: list[str], into: Path, catalog: dict | None = None) -> Path:
    """Download (or reuse) the named wheels into `into`, each checked against its pinned sha256. A
    file that does not match is deleted and the whole call refused -- pip never sees a half set."""
    catalog = catalog or load()
    into.mkdir(parents=True, exist_ok=True)
    for name in wheels:
        pin = catalog["wheels"].get(name)
        if not pin or "/" in name or "\\" in name or not name.endswith(".whl"):
            raise ValueError("a wheel that is not pinned")
        target = into / name
        if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == pin["sha256"]:
            continue
        data = _get(pin["url"], FILES, MOST_WHEEL)
        if hashlib.sha256(data).hexdigest() != pin["sha256"]:
            raise ValueError("a wheel did not match its pin")
        target.write_bytes(data)
    return into


# ---------------------------------------------------------------- writing a pin (by hand, then read)


def _best_wheel(files: list[dict]) -> dict | None:
    """A wheel this Python on Windows can install: pure first, then a Windows build that holds no
    Python extension (`py3-none-win_amd64` -- a library it loads with ctypes, as pypdfium2's pdfium),
    else this interpreter's own build."""
    tag = f"cp{sys.version_info.major}{sys.version_info.minor}"
    pure = [f for f in files if f["filename"].endswith("-py3-none-any.whl")
            or f["filename"].endswith("-py2.py3-none-any.whl")]
    any_python = [f for f in files if f["filename"].endswith("-py3-none-win_amd64.whl")]
    # `-cp314-cp314-`, never `-cp314-cp314t-`: the free-threaded build shares the tag and does not load
    # in this interpreter (ezdxf's numpy was pinned as cp314t).
    built = [f for f in files if f["filename"].endswith("win_amd64.whl") and f"-{tag}-{tag}-" in f["filename"]]
    return (pure or any_python or built or [None])[0]


def pin(requirement: str, net: bool, imports: list[str]) -> dict:
    """Resolve `requirement` and its dependencies on PyPI to one wheel each, with hashes."""
    from pip._vendor.packaging.requirements import Requirement
    wheels, seen, queue = {}, set(), [requirement]
    while queue:
        req = Requirement(queue.pop())
        key = req.name.lower().replace("_", "-")
        if key in seen:
            continue
        seen.add(key)
        info = json.loads(_get(f"https://{PYPI}/pypi/{key}/json", PYPI, 8 * 1024 * 1024))
        versions = [v for v in info["releases"] if req.specifier.contains(v, prereleases=False)]
        from pip._vendor.packaging.version import Version
        for version in sorted(versions, key=Version, reverse=True):
            wheel = _best_wheel(info["releases"][version])
            if wheel:
                break
        else:
            raise SystemExit(f"no wheel for {req}")
        wheels[wheel["filename"]] = {"url": wheel["url"], "sha256": wheel["digests"]["sha256"],
                                     "package": key, "version": version}
        release = json.loads(_get(f"https://{PYPI}/pypi/{key}/{version}/json", PYPI, 8 * 1024 * 1024))
        for dep in release["info"].get("requires_dist") or []:
            dep_req = Requirement(dep)
            if dep_req.marker and not dep_req.marker.evaluate({"extra": ""}):
                continue
            queue.append(dep)
    top = Requirement(requirement).name.lower().replace("_", "-")
    exact = next(f"{w['package']}=={w['version']}" for w in wheels.values() if w["package"] == top)
    entry = {"requirement": exact, "net": net, "wheels": sorted(wheels)}
    return {"imports": {top: entry for top in imports}, "wheels": wheels}


def main(argv: list[str]) -> int:
    if len(argv) < 3 or argv[0] != "pin":
        print("usage: box_packages.py pin <requirement==version> <import_name> [--net]")
        return 2
    made = pin(argv[1], "--net" in argv, [argv[2]])
    catalog = load()
    catalog["imports"].update(made["imports"])
    catalog["wheels"].update(made["wheels"])
    CATALOG.write_text(json.dumps(catalog, indent=1, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    for name, one in sorted(made["wheels"].items()):
        print(f"{name}  {one['sha256'][:16]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
