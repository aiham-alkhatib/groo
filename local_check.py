r"""Local connectors: downloaded and checked, not run.

A connector that runs on the user's machine runs with all their rights -- it can read any file,
whichever minion it was given to. So it is not run until an isolated box exists.
What happens now: the exact version the registry names is downloaded, its
bytes are checked against what the package's own registry published (npm's sha512 integrity, PyPI's
sha256), what it declares is read, and OSV -- an open database of known vulnerabilities -- is asked
about that package and version. Only the name and version go to OSV, nothing of the user's.

The file is kept, never unpacked and never run, with a report beside it. When the box exists, this
is what goes into it.

npm and PyPI only; the registry also lists Docker images and bundles, which are said to be unsupported.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import connectors
import i18n

STORE = connectors.STORE / "local"
TIMEOUT = 40
MAX_META = 4 * 1024 * 1024
MAX_FILE = 25 * 1024 * 1024
HOSTS = {"registry.npmjs.org", "pypi.org", "files.pythonhosted.org", "api.osv.dev"}
INSTALL_SCRIPTS = ("preinstall", "install", "postinstall", "prepare")
ECOSYSTEM = {"npm": "npm", "pypi": "PyPI"}


class CheckError(Exception):
    pass


def _open(url: str, body: bytes | None = None, limit: int = MAX_META) -> bytes:
    host = urllib.parse.urlsplit(url).hostname
    if not url.startswith("https://") or host not in HOSTS:
        raise CheckError(i18n.t("server.check.error.host"))
    request = urllib.request.Request(url, data=body, headers={"User-Agent": "groo",
                                                              "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as answer:  # noqa: S310 - host checked above
            if urllib.parse.urlsplit(answer.url).hostname not in HOSTS:
                raise CheckError(i18n.t("server.check.error.redirect"))
            data = answer.read(limit + 1)
    except urllib.error.HTTPError as exc:
        raise CheckError(i18n.t("server.check.error.no-package" if exc.code == 404
                                 else "server.check.error.odd-answer")) from exc
    except (urllib.error.URLError, OSError) as exc:
        raise CheckError(i18n.t("server.check.error.unreachable")) from exc
    if len(data) > limit:
        raise CheckError(i18n.t("server.check.error.too-big"))
    return data


def _json(url: str, body: dict | None = None) -> Any:
    try:
        return json.loads(_open(url, json.dumps(body).encode() if body is not None else None))
    except ValueError as exc:
        raise CheckError(i18n.t("server.check.error.unreadable")) from exc


def _pinned(version: str) -> bool:
    return bool(re.fullmatch(r"\d+(\.\d+)*([.-]?[A-Za-z0-9.]+)?", version or "")) and version != "latest"


def _same_repo(a: str, b: str) -> bool:
    def norm(u: str) -> str:
        u = re.sub(r"^git\+|\.git$", "", (u or "").strip().lower())
        return re.sub(r"^(https?|ssh|git)://(git@)?", "", u).rstrip("/")
    return bool(a and b) and norm(a) == norm(b)


def _osv(ecosystem: str, name: str, version: str) -> list[dict[str, str]]:
    data = _json("https://api.osv.dev/v1/query",
                 {"package": {"name": name, "ecosystem": ecosystem}, "version": version})
    return [{"id": str(v.get("id")), "summary": str(v.get("summary") or "")[:200]}
            for v in data.get("vulns") or [] if isinstance(v, dict)][:20]


def _npm(name: str, version: str) -> dict[str, Any]:
    safe = name.replace("/", "%2F") if name.startswith("@") else urllib.parse.quote(name, safe="")
    meta = _json(f"https://registry.npmjs.org/{safe}/{urllib.parse.quote(version, safe='')}")
    dist = meta.get("dist") or {}
    integrity = str(dist.get("integrity") or "")
    if not integrity.startswith("sha512-"):
        raise CheckError(i18n.t("server.check.error.no-hash"))
    data = _open(str(dist.get("tarball") or ""), limit=MAX_FILE)
    if base64.b64encode(hashlib.sha512(data).digest()).decode() != integrity[7:]:
        raise CheckError(i18n.t("server.check.error.hash-mismatch"))
    scripts = meta.get("scripts") if isinstance(meta.get("scripts"), dict) else {}
    repo = meta.get("repository")
    return {"file": data, "filename": f"{name.split('/')[-1]}-{version}.tgz",
            "license": str(meta.get("license") or ""),
            "repository": str(repo.get("url") if isinstance(repo, dict) else repo or ""),
            "dependencies": len(meta.get("dependencies") or {}),
            "install_scripts": sorted(k for k in INSTALL_SCRIPTS if k in scripts),
            "publisher": str((meta.get("_npmUser") or {}).get("name") or ""),
            "signed": bool(dist.get("signatures")), "digest": integrity}


def _pypi(name: str, version: str) -> dict[str, Any]:
    meta = _json(f"https://pypi.org/pypi/{urllib.parse.quote(name, safe='')}/{urllib.parse.quote(version, safe='')}/json")
    files = [u for u in meta.get("urls") or [] if isinstance(u, dict)]
    pick = next((u for u in files if u.get("packagetype") == "bdist_wheel"), None) or \
        next((u for u in files if u.get("packagetype") == "sdist"), None)
    if not pick:
        raise CheckError(i18n.t("server.check.error.no-file"))
    want = str((pick.get("digests") or {}).get("sha256") or "")
    data = _open(str(pick.get("url") or ""), limit=MAX_FILE)
    if hashlib.sha256(data).hexdigest() != want:
        raise CheckError(i18n.t("server.check.error.hash-mismatch"))
    info = meta.get("info") or {}
    urls = info.get("project_urls") or {}
    repo = next((str(v) for k, v in urls.items() if re.search(r"source|repo|code|github", str(k), re.I)), "")
    return {"file": data, "filename": str(pick.get("filename") or f"{name}-{version}"),
            "license": str(info.get("license") or info.get("license_expression") or "")[:80],
            "repository": repo, "dependencies": len(info.get("requires_dist") or []),
            # An sdist builds with its own setup code on install; a wheel does not.
            "install_scripts": ["setup (sdist)"] if pick.get("packagetype") == "sdist" else [],
            "publisher": "", "signed": False, "digest": f"sha256-{want}"}


def check(name: str) -> dict[str, Any]:
    """Download the registry's pinned package for one connector, check it, keep file and report."""
    entry = connectors.raw_entry(name)
    server = entry.get("server") or {}
    packages = [p for p in server.get("packages") or [] if isinstance(p, dict)]
    package = next((p for p in packages if p.get("registryType") in ECOSYSTEM), None)
    if not package:
        kinds = ", ".join(sorted({str(p.get("registryType")) for p in packages})) or "—"
        raise CheckError(i18n.t("server.check.error.kind", kinds=kinds))
    kind, ident, version = package["registryType"], str(package.get("identifier") or ""), str(package.get("version") or "")
    if not ident or not _pinned(version):
        raise CheckError(i18n.t("server.check.error.not-pinned"))
    got = (_npm if kind == "npm" else _pypi)(ident, version)
    vulns = _osv(ECOSYSTEM[kind], ident, version)
    registry_repo = str((server.get("repository") or {}).get("url") or "")
    secrets = [str(e.get("name")) for e in package.get("environmentVariables") or []
               if isinstance(e, dict) and e.get("isSecret")]

    findings = []
    def say(level: str, text: str) -> None:
        findings.append({"level": level, "text": text})
    say("ok", i18n.t("server.check.hash-ok"))
    say("bad" if vulns else "ok", i18n.t("server.check.vulns", n=len(vulns)) if vulns else i18n.t("server.check.no-vulns"))
    if got["install_scripts"]:
        say("warn", i18n.t("server.check.install-scripts", scripts=', '.join(got['install_scripts'])))
    if registry_repo and got["repository"]:
        say("ok" if _same_repo(registry_repo, got["repository"]) else "warn",
            i18n.t("server.check.same-repo") if _same_repo(registry_repo, got["repository"])
            else i18n.t("server.check.other-repo"))
    else:
        say("warn", i18n.t("server.check.no-repo"))
    say("ok" if got["license"] else "warn", i18n.t("server.check.license", license=got['license']) if got["license"] else i18n.t("server.check.no-license"))
    say("ok" if got["dependencies"] <= 15 else "warn", i18n.t("server.check.dependencies", n=got['dependencies']))
    if secrets:
        say("warn", i18n.t("server.check.needs-key", keys=', '.join(secrets)))

    folder = STORE / connectors.key(name)
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.iterdir():
        if old.is_file():
            old.unlink()
    (folder / got["filename"]).write_bytes(got["file"])
    report = {"id": name, "type": kind, "package": ident, "version": version, "digest": got["digest"],
              "file": got["filename"], "size": len(got["file"]), "publisher": got["publisher"],
              "vulns": vulns, "findings": findings, "at": time.strftime("%Y-%m-%d"),
              "runs": False, "why_not": i18n.t("server.check.box-only")}
    (folder / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def reports() -> dict[str, dict[str, Any]]:
    out = {}
    if STORE.is_dir():
        for path in STORE.glob("*/report.json"):
            try:
                one = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(one, dict) and one.get("id"):
                out[str(one["id"])] = one
    return out
