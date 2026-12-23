r"""Installing plugins for the minions -- text only.

A plugin may be installed only when it is words -- skills, commands, agents,
instructions -- and nothing that runs by itself. A plugin with hooks (commands the tool runs on its
own), connectors of its own, language servers, or program files is shown with the reason and is not
installed. Those wait for the isolated box.

WHERE FROM: Anthropic's official market, as Claude Code keeps it on this machine. A plugin that lives
inside the market is copied from there; one that lives in its own GitHub repository is downloaded at
the exact commit the market pinned (every one of them names a sha), from codeload.github.com only,
and unpacked by hand: no links, nothing outside its own folder, capped in size and number of files.
Checked before it is kept; a plugin that fails the check is deleted, not stored.

HOW A MINION GETS ONE: Claude Code loads it for that minion's sessions only (--plugin-dir). Codex has
no per-session way that has been checked, so Codex minions get none for now.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import shutil
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path, PurePosixPath
from typing import Any

import connectors
import i18n
import settings as app_settings
import instance

ROOT = Path(__file__).resolve().parent
STORE = instance.state_dir() / "plugins-store"          # out of git
SECTION = "plugins"                     # settings.json: {minion id: [plugin ids]}
MARKET = (Path.home() / ".claude" / "plugins" / "marketplaces" / "claude-plugins-official")
DOWNLOAD_HOST = "codeload.github.com"
MAX_DOWNLOAD = 40 * 1024 * 1024         # a repository's archive, before the one folder is taken out
MAX_PLUGIN = 5 * 1024 * 1024            # the plugin itself
MAX_FILES = 400
TIMEOUT = 60

# Files that are programs, or that make the tool run something by itself.
CODE = {".sh", ".bash", ".zsh", ".py", ".pyc", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".ps1", ".psm1",
        ".bat", ".cmd", ".exe", ".dll", ".so", ".dylib", ".rb", ".go", ".rs", ".java", ".jar", ".class",
        ".php", ".pl", ".lua", ".wasm", ".bin", ".vbs", ".msi", ".com", ".scr", ".node"}
#: Keys into the books (i18n.py), said when read.
RUNS_BY_ITSELF = {"hooks": "server.plugins.runs.hooks", "mcpServers": "server.plugins.runs.mcp",
                  "lspServers": "server.plugins.runs.lsp", "monitors": "server.plugins.runs.monitors"}


class PluginError(Exception):
    pass


def _market() -> dict[str, Any]:
    try:
        return json.loads((MARKET / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PluginError(i18n.t("server.plugins.error.no-market")) from exc


def entry(plugin_id: str) -> dict[str, Any]:
    """The market's own entry for anthropic:<name>. The id is the only thing taken from the page."""
    market, _, name = str(plugin_id or "").partition(":")
    if market != "anthropic" or not name:
        raise PluginError(i18n.t("server.plugins.error.anthropic-only"))
    for one in _market().get("plugins") or []:
        if isinstance(one, dict) and one.get("name") == name:
            return one
    raise PluginError(i18n.t("server.plugins.error.not-in-market"))


def key(plugin_id: str) -> str:
    return connectors.key(plugin_id.replace(":", "__"))


# ---------------------------------------------------------------- the check


def check(folder: Path) -> dict[str, Any]:
    """What a plugin folder holds, and why it may not be installed (empty = words only)."""
    why: list[str] = []
    counts = {"skills": 0, "commands": 0, "agents": 0}
    files = 0
    for path in folder.rglob("*"):
        if path.is_symlink():
            why.append(i18n.t("server.plugins.why.link-out"))
            continue
        if not path.is_file():
            continue
        files += 1
        parts = [p.lower() for p in path.relative_to(folder).parts]
        if path.suffix.lower() in CODE:
            why.append(i18n.t("server.plugins.why.program", ext=path.suffix.lower()))
        if path.name.lower() in ("hooks.json",) or (parts and parts[0] == "hooks"):
            why.append(i18n.t(RUNS_BY_ITSELF["hooks"]))
        if path.name.lower() == ".mcp.json":
            why.append(i18n.t(RUNS_BY_ITSELF["mcpServers"]))
        if path.name.lower() == ".lsp.json":
            why.append(i18n.t(RUNS_BY_ITSELF["lspServers"]))
        # A skill is its SKILL.md (its other files are its references); a command or agent is one file.
        if parts and parts[0] == "skills" and path.name.lower() == "skill.md":
            counts["skills"] += 1
        elif parts and parts[0] in ("commands", "agents") and path.suffix.lower() == ".md":
            counts[parts[0]] += 1
    manifest = folder / ".claude-plugin" / "plugin.json"
    meta: dict[str, Any] = {}
    try:
        meta = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        why.append(i18n.t("server.plugins.why.no-manifest"))
    for field, said in RUNS_BY_ITSELF.items():
        if isinstance(meta, dict) and meta.get(field):
            why.append(i18n.t(said))
    return {"why": list(dict.fromkeys(why)), "counts": counts, "files": files,
            "description": str(meta.get("description") or "")[:400] if isinstance(meta, dict) else ""}


def _digest(folder: Path) -> str:
    h = hashlib.sha256()
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        h.update(str(path.relative_to(folder)).replace("\\", "/").encode())
        h.update(path.read_bytes())
    return h.hexdigest()


# ---------------------------------------------------------------- getting it


def _download(url: str, sha: str) -> bytes:
    m = re.fullmatch(r"https://github\.com/([A-Za-z0-9-]{1,39})/([A-Za-z0-9._-]{1,100}?)(\.git)?/?", url or "")
    if not m or not re.fullmatch(r"[0-9a-f]{40}", sha or ""):
        raise PluginError(i18n.t("server.plugins.error.source"))
    target = f"https://{DOWNLOAD_HOST}/{m.group(1)}/{m.group(2)}/tar.gz/{sha}"
    request = urllib.request.Request(target, headers={"User-Agent": "groo"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as answer:  # noqa: S310 - host fixed above
            if answer.url.split("/")[2] != DOWNLOAD_HOST:
                raise PluginError(i18n.t("server.plugins.error.redirect"))
            data = answer.read(MAX_DOWNLOAD + 1)
    except (urllib.error.URLError, OSError) as exc:
        raise PluginError(i18n.t("server.plugins.error.download")) from exc
    if len(data) > MAX_DOWNLOAD:
        raise PluginError(i18n.t("server.plugins.error.repo-too-big"))
    return data


def _unpack(archive: bytes, inside: str, into: Path) -> None:
    """Only the plugin's folder, file by file: no links, no absolute paths, no, capped."""
    inside = PurePosixPath(inside.strip("/")) if inside and inside.strip("/.") else None
    total = count = 0
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        for member in tar:
            parts = PurePosixPath(member.name).parts
            if len(parts) < 2:
                continue
            rel = PurePosixPath(*parts[1:])              # codeload wraps everything in <repo>-<sha>/
            if inside:
                if rel.parts[:len(inside.parts)] != inside.parts:
                    continue
                rel = PurePosixPath(*rel.parts[len(inside.parts):]) if len(rel.parts) > len(inside.parts) else None
            if rel is None or rel.is_absolute() or ".." in rel.parts:
                continue
            if member.issym() or member.islnk():
                raise PluginError(i18n.t("server.plugins.why.link-out"))
            if member.isdir():
                continue
            if not member.isfile():
                continue
            count += 1
            total += member.size
            if count > MAX_FILES or total > MAX_PLUGIN:
                raise PluginError(i18n.t("server.plugins.error.too-big"))
            target = into.joinpath(*rel.parts)
            if into.resolve() not in target.resolve().parents:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            source = tar.extractfile(member)
            target.write_bytes(source.read() if source else b"")
    if not count:
        raise PluginError(i18n.t("server.plugins.error.no-files"))


def bring(plugin_id: str) -> dict[str, Any]:
    """Get one plugin, check it, keep it only if it is words. Returns what was found either way."""
    one = entry(plugin_id)
    source = one.get("source")
    work = Path(tempfile.mkdtemp(prefix="plugin-"))
    try:
        got = work / "plugin"
        got.mkdir()
        if isinstance(source, str):
            origin = (MARKET / source).resolve()
            if MARKET.resolve() not in origin.parents or not origin.is_dir():
                raise PluginError(i18n.t("server.plugins.error.folder-not-in-market"))
            for path in origin.rglob("*"):
                if path.is_symlink():
                    raise PluginError(i18n.t("server.plugins.why.link-out"))
            shutil.copytree(origin, got, dirs_exist_ok=True)
            pinned = ""
        elif isinstance(source, dict) and source.get("source") in ("git-subdir", "url", "github"):
            url = source.get("url") or (f"https://github.com/{source['repo']}" if source.get("repo") else "")
            pinned = str(source.get("sha") or "")
            _unpack(_download(url, pinned), str(source.get("path") or ""), got)
        else:
            raise PluginError(i18n.t("server.plugins.error.unknown-source"))
        found = check(got)
        if found["why"]:
            return {"ok": False, "id": plugin_id, "why": found["why"], "counts": found["counts"]}
        home = STORE / key(plugin_id)
        if home.exists():
            shutil.rmtree(home)
        STORE.mkdir(exist_ok=True)
        shutil.copytree(got, home)
        record = {"id": plugin_id, "name": one.get("name"), "sha": pinned, "digest": _digest(home),
                  "counts": found["counts"], "at": time.strftime("%Y-%m-%d"),
                  "description": str(one.get("description") or found["description"])[:400]}
        (STORE / f"{key(plugin_id)}.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"ok": True, **record}
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ---------------------------------------------------------------- who has what


def installed() -> dict[str, dict[str, Any]]:
    out = {}
    if STORE.is_dir():
        for meta in STORE.glob("*.json"):
            try:
                record = json.loads(meta.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(record, dict) and (STORE / meta.stem).is_dir():
                out[str(record.get("id"))] = record
    return out


def assignments() -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for minion, held in app_settings.section(SECTION).items():
        if isinstance(held, list):
            out[str(minion)] = [str(n) for n in held if isinstance(n, str)]
    return out


def give(plugin_id: str, minions: list[str], family: dict[str, Any]) -> dict[str, Any]:
    plugin_id = str(plugin_id or "")
    if plugin_id not in installed():
        return {"error": i18n.t("server.plugins.error.download-first")}
    wanted = [str(m) for m in minions or [] if str(m) in family]
    refused = sorted(set(wanted) & connectors.blocked(family.values()))
    if refused:
        names = i18n.t("server.list.sep").join(getattr(family[m], "name", m) for m in refused)
        return {"error": i18n.t("server.plugins.error.walled", names=names)}
    held = assignments()
    for minion_id in family:
        mine = [n for n in held.get(minion_id, []) if n != plugin_id]
        if minion_id in wanted:
            mine.append(plugin_id)
        if mine != held.get(minion_id, []):
            app_settings.remember(SECTION, minion_id, mine)
    return {"ok": True, "id": plugin_id, "minions": wanted}


def flags_for(minion_id: str) -> list[str]:
    """--plugin-dir for each plugin this minion was given and that is still on disk, unchanged."""
    have = installed()
    out = []
    for plugin_id in assignments().get(minion_id, []):
        record = have.get(plugin_id)
        folder = STORE / key(plugin_id)
        if record and folder.is_dir() and _digest(folder) == record.get("digest"):
            out += ["--plugin-dir", str(folder)]
    return out


def listing(family: dict[str, Any]) -> dict[str, Any]:
    held = assignments()
    return {"installed": [{**r, "minions": [m for m, owned in held.items() if pid in owned]}
                          for pid, r in installed().items()],
            "blocked": sorted(connectors.blocked(family.values()))}
