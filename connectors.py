r"""Connectors and plugins for the minions.

WHAT IS OFFERED:
  * the official shelves only: the MCP registry for connectors, and the two plugin markets the tools
    themselves keep on this machine (Anthropic's and OpenAI's);
  * the library plus connectors that run on the internet -- nothing downloaded, nothing of
    theirs run on the user's machine. Local connectors (npm, pip) and installing plugins are not offered;
  * a sign-in stays with the tool (Claude Code / Codex): the panel never sees or keeps a token, so a
    connector that wants a key typed in is not offered yet;
  * every minion may be given one -- a connector is a road out of the machine, so it is given by
    name and never by default.

WHAT "OFFICIAL" MEANS HERE: the registry is the protocol's own, and it proves who published an entry
(a domain, or a GitHub account). It does not review what the entry does. The card says who published
it; the choice is theirs.

How a minion gets one: its connectors are written to one small file per minion, and the driver hands
that file to the tool for that minion's sessions only (Claude: --mcp-config, Codex: -c mcp_servers).
Every connector call goes through the action gate (action_gate.py): a read runs, an action
waits for the user's yes to that exact call, and a tool nobody classified is refused. Codex gets no
connectors until it has a gate of its own (hub.connector_flags).
"""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import i18n
import settings as app_settings
# Running what was given is the core's (mcp_runtime.py); re-exported so no caller changes.
from mcp_runtime import (CLIENT_ID, KINDS_SECTION, SECTION, STORE, _known, _save_known, assignments,  # noqa: F401
                         blocked, codex_overrides, config_file, key, servers_for, tool_kind)
from mcp_runtime import _oauth as mcp_oauth

REGISTRY_HOST = "registry.modelcontextprotocol.io"
REGISTRY = f"https://{REGISTRY_HOST}/v0/servers"
TIMEOUT = 30                           # measured a search can take twenty seconds
PAGE = 30
MAX_BYTES = 2 * 1024 * 1024
REMOTE_TYPES = {"streamable-http": "http", "sse": "sse"}

# The plugin markets the tools keep up to date on this machine. Read, never written.
PLUGIN_MARKETS = [
    {"id": "anthropic", "label": "server.connectors.market.anthropic", "tool": "Claude Code",
     "file": Path.home() / ".claude" / "plugins" / "marketplaces" / "claude-plugins-official"
             / ".claude-plugin" / "marketplace.json"},
    {"id": "openai", "label": "server.connectors.market.openai", "tool": "Codex",
     "file": Path.home() / ".codex" / ".tmp" / "plugins" / ".agents" / "plugins" / "marketplace.json"},
]


class RegistryError(Exception):
    pass


# ---------------------------------------------------------------- the registry


def _get(url: str) -> Any:
    """One GET to the registry, and nowhere else: a redirect to another host is refused."""
    if not url.startswith(f"https://{REGISTRY_HOST}/"):
        raise RegistryError(i18n.t("server.connectors.error.host"))
    request = urllib.request.Request(url, headers={"User-Agent": "groo", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as answer:  # noqa: S310 - host checked above
            if answer.url.split("/")[2] != REGISTRY_HOST:
                raise RegistryError(i18n.t("server.connectors.error.redirect"))
            return json.loads(answer.read(MAX_BYTES + 1)[:MAX_BYTES])
    except urllib.error.HTTPError as exc:
        raise RegistryError(i18n.t("server.connectors.error.not-found" if exc.code == 404
                                   else "server.connectors.error.odd-answer")) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RegistryError(i18n.t("server.connectors.error.no-answer")) from exc
    except ValueError as exc:
        raise RegistryError(i18n.t("server.connectors.error.unreadable")) from exc


def publisher(name: str) -> dict[str, str]:
    """Who stands behind an entry, from its name: the registry checks the namespace, not the code.
    io.github.<user>/x is a GitHub account; com.example/x is a domain someone proved they own."""
    space = name.split("/", 1)[0]
    parts = space.split(".")
    if len(parts) >= 3 and parts[0] == "io" and parts[1] == "github":
        return {"who": parts[2], "how": i18n.t("server.connectors.publisher.github")}
    if len(parts) >= 2:
        return {"who": ".".join(reversed(parts)), "how": i18n.t("server.connectors.publisher.domain")}
    return {"who": space, "how": ""}


def card(entry: dict[str, Any]) -> dict[str, Any] | None:
    """What the page needs from one registry entry. None when the entry has no name."""
    server = entry.get("server") if isinstance(entry, dict) else None
    if not isinstance(server, dict) or not isinstance(server.get("name"), str):
        return None
    name = server["name"]
    remotes = [r for r in server.get("remotes") or [] if isinstance(r, dict)]
    usable = [r for r in remotes if r.get("type") in REMOTE_TYPES
              and isinstance(r.get("url"), str) and r["url"].startswith("https://")]
    needs_key = any(isinstance(h, dict) and h.get("isRequired")
                    for r in usable for h in (r.get("headers") or []))
    needs_value = any("{" in r["url"] for r in usable) or any(r.get("variables") for r in usable)
    packages = [p for p in server.get("packages") or [] if isinstance(p, dict)]
    if usable and not needs_key and not needs_value:
        kind, why = "remote", ""
    elif usable:
        kind, why = "needs-key", i18n.t("server.connectors.kind.needs-key")
    elif packages:
        kind, why = "local", i18n.t("server.connectors.kind.local")
    else:
        kind, why = "none", i18n.t("server.connectors.kind.none")
    repo = server.get("repository") if isinstance(server.get("repository"), dict) else {}
    meta = ((entry.get("_meta") or {}).get("io.modelcontextprotocol.registry/official") or {})
    _ICONS[name] = icon_candidates(server, usable[0]["url"] if usable else "", str(repo.get("url") or ""))
    return {
        "id": name,
        "title": str(server.get("title") or name.split("/")[-1])[:80],
        "description": str(server.get("description") or "")[:400],
        "version": str(server.get("version") or ""),
        "publisher": publisher(name),
        "kind": kind,
        "why": why,
        "url": usable[0]["url"] if usable else "",
        "transport": REMOTE_TYPES.get(usable[0]["type"], "") if usable else "",
        "repository": str(repo.get("url") or "") if str(repo.get("url") or "").startswith("https://") else "",
        "updated": str(meta.get("updatedAt") or "")[:10],
    }


# ---------------------------------------------------------------- icons
#
# Fetched by the panel, never by the page: the page may only load its own images (server.py's CSP),
# and a picture from a stranger's host is a request from their machine to that host. So the server
# fetches it once, keeps it, and hands the page a copy. Only PNG, JPEG, GIF, WebP and ICO -- judged
# by the bytes, not by what the host says -- never SVG, which can carry script. And never a host on
# this machine or its network: an icon address is written by whoever published the entry, and "fetch
# this picture" must not become "knock on the panel's own door" (or the router's).

ICON_MAX = 256 * 1024
ICON_TIMEOUT = 8
_ICONS: dict[str, list[str]] = {}       # id -> where its picture might be, from the last registry reads
ICON_KINDS = [(b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"), (b"GIF8", "image/gif"),
              (b"\x00\x00\x01\x00", "image/x-icon")]


def icon_candidates(server: dict[str, Any], remote_url: str, repo_url: str) -> list[str]:
    """Where a connector's picture may be, best first: its own icons, the service's favicon, the
    publisher's GitHub picture."""
    out = []
    for one in server.get("icons") or []:
        src = one.get("src") if isinstance(one, dict) else None
        kind = str(one.get("mimeType") or "") if isinstance(one, dict) else ""
        if isinstance(src, str) and src.startswith("https://") and "svg" not in kind and not src.lower().endswith(".svg"):
            out.append(src)
    if remote_url.startswith("https://"):
        out.append(f"https://{urllib.parse.urlsplit(remote_url).hostname}/favicon.ico")
    owner = ""
    github = re.match(r"https://github\.com/([A-Za-z0-9-]{1,39})(/|$)", repo_url or "")
    if github:
        owner = github.group(1)
    elif server.get("name", "").startswith("io.github."):
        owner = server["name"].split("/", 1)[0].split(".")[2]
    if owner and re.fullmatch(r"[A-Za-z0-9-]{1,39}", owner):
        out.append(f"https://github.com/{owner}.png?size=64")
    return list(dict.fromkeys(out))[:4]


def _public(host: str | None) -> bool:
    """Every address the host resolves to is on the public internet."""
    import ipaddress
    import socket
    if not host:
        return False
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
    except OSError:
        return False
    return bool(infos) and all(ipaddress.ip_address(info[4][0].split("%")[0]).is_global for info in infos)


class _PublicRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: N802 - urllib's name
        parts = urllib.parse.urlsplit(newurl)
        if parts.scheme != "https" or not _public(parts.hostname):
            raise urllib.error.URLError(i18n.t("server.connectors.error.redirect-refused"))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _picture(url: str) -> tuple[bytes, str] | None:
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or not _public(parts.hostname):
        return None
    opener = urllib.request.build_opener(_PublicRedirects())
    request = urllib.request.Request(url, headers={"User-Agent": "groo", "Accept": "image/*"})
    try:
        with opener.open(request, timeout=ICON_TIMEOUT) as answer:
            data = answer.read(ICON_MAX + 1)
    except (urllib.error.URLError, OSError, ValueError):
        return None
    if not data or len(data) > ICON_MAX:
        return None
    for magic, kind in ICON_KINDS:
        if data.startswith(magic):
            return data, kind
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return data, "image/webp"
    return None


def icon(name: str) -> tuple[bytes, str] | None:
    """A connector's picture, from the panel's own copy when there is one. A miss is remembered too,
    so a page of thirty cards does not knock on thirty hosts every time it opens."""
    name = str(name or "")
    folder = STORE / "icons"
    base = folder / key(name)
    try:
        if base.with_suffix(".none").exists():
            return None
        kind = base.with_suffix(".type").read_text(encoding="utf-8").strip()
        return base.with_suffix(".bin").read_bytes(), kind
    except OSError:
        pass
    places = _ICONS.get(name) or (_known().get(name) or {}).get("icons") or []
    if not places:
        return None                           # not seen in this run: ask again after a search
    folder.mkdir(parents=True, exist_ok=True)
    for url in places:
        got = _picture(url)
        if got:
            base.with_suffix(".bin").write_bytes(got[0])
            base.with_suffix(".type").write_text(got[1], encoding="utf-8")
            return got
    base.with_suffix(".none").write_text(time.strftime("%Y-%m-%d"), encoding="utf-8")
    return None


def search(words: str = "", cursor: str = "") -> dict[str, Any]:
    """One page of the registry, searched there. Only the latest version of each entry."""
    query = {"limit": str(PAGE), "version": "latest"}
    if words.strip():
        query["search"] = words.strip()[:80]
    if cursor:
        query["cursor"] = cursor[:300]
    try:
        data = _get(f"{REGISTRY}?{urllib.parse.urlencode(query)}")
    except RegistryError as exc:
        return {"error": str(exc), "servers": []}
    cards = [c for c in (card(e) for e in data.get("servers") or []) if c]
    return {"servers": cards, "next": str((data.get("metadata") or {}).get("nextCursor") or "")}


def raw_entry(name: str) -> dict[str, Any]:
    """One entry as the registry has it, asked again -- never taken from what the page sent."""
    safe = urllib.parse.quote(str(name or "").strip(), safe="")
    if not safe:
        raise RegistryError(i18n.t("server.connectors.error.no-name"))
    return _get(f"{REGISTRY}/{safe}/versions/latest")


def detail(name: str) -> dict[str, Any]:
    one = card(raw_entry(name))
    if not one:
        raise RegistryError(i18n.t("server.connectors.error.unreadable"))
    return one


# ---------------------------------------------------------------- handing out (the runtime is in mcp_runtime.py)


def give(name: str, minions: list[str], family: dict[str, Any]) -> dict[str, Any]:
    """Hand one connector to a set of minions -- the whole set each time, so taking it away is the
    same save. The entry is read from the registry again here; the page's copy is not trusted."""
    name = str(name or "").strip()
    wanted = [str(m) for m in minions or [] if str(m) in family]
    refused = sorted(set(wanted) & blocked(family.values()))
    if refused:
        names = i18n.t("server.list.sep").join(getattr(family[m], "name", m) for m in refused)
        return {"error": i18n.t("server.connectors.error.walled", names=names)}
    known = _known()
    if wanted:
        try:
            one = detail(name)
        except RegistryError as exc:
            return {"error": str(exc)}
        if one["kind"] != "remote":
            return {"error": one["why"] or i18n.t("server.connectors.error.not-now")}
        known[name] = {k: one[k] for k in ("title", "url", "transport", "publisher", "version", "description")}
        known[name]["icons"] = _ICONS.get(name, [])
        known[name]["at"] = time.strftime("%Y-%m-%d")
        _save_known(known)
    held = assignments()
    for minion_id in family:
        mine = [n for n in held.get(minion_id, []) if n != name]
        if minion_id in wanted:
            mine.append(name)
        if mine != held.get(minion_id, []):
            app_settings.remember(SECTION, minion_id, mine)
    return {"ok": True, "name": name, "minions": wanted}


def listing(family: dict[str, Any]) -> dict[str, Any]:
    """What is given already, to whom, and who may not have any."""
    known = _known()
    held = assignments()
    names = sorted({n for owned in held.values() for n in owned})
    given = []
    for name in names:
        one = known.get(name) or {}
        given.append({"id": name, "title": one.get("title") or name, "description": one.get("description", ""),
                      "publisher": one.get("publisher") or publisher(name), "kind": "remote",
                      "url": one.get("url", ""), "minions": [m for m, owned in held.items() if name in owned]})
        oauth = mcp_oauth(one)
        if oauth:          # the public id and port only -- there is no secret here to leave out
            given[-1]["oauth"] = oauth
    return {"given": given, "blocked": sorted(blocked(family.values()))}


# ---------------------------------------------------------------- plugins (browse only)


def _plugin_text(root: Path, entry: dict[str, Any]) -> str:
    """OpenAI's market names a plugin and points at its folder; the words are in the folder."""
    source = entry.get("source")
    folder = source.get("path") if isinstance(source, dict) else None
    if not isinstance(folder, str):
        return ""
    for manifest in (".codex-plugin/plugin.json", ".claude-plugin/plugin.json"):
        path = (root / folder / manifest).resolve()
        if root.resolve() not in path.parents:
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        face = data.get("interface") if isinstance(data.get("interface"), dict) else {}
        return str(face.get("shortDescription") or data.get("description") or face.get("longDescription") or "")
    return ""


def plugins() -> dict[str, Any]:
    """Both markets as one list. Nothing is fetched: the tools keep these files current."""
    out, missing = [], []
    for market in PLUGIN_MARKETS:
        try:
            data = json.loads(market["file"].read_text(encoding="utf-8"))
        except (OSError, ValueError):
            missing.append(market["tool"])
            continue
        root = market["file"].parent.parent.parent if market["id"] == "openai" else market["file"].parent.parent
        for entry in data.get("plugins") or []:
            if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
                continue
            author = entry.get("author") if isinstance(entry.get("author"), dict) else {}
            said = entry.get("description") if isinstance(entry.get("description"), str) else ""
            out.append({
                "id": f"{market['id']}:{entry['name']}",
                "title": entry["name"],
                "description": (said or _plugin_text(root, entry))[:400],
                "category": str(entry.get("category") or "").lower(),
                "author": str(author.get("name") or ""),
                "market": i18n.t(market["label"]),
                "tool": market["tool"],
            })
    return {"plugins": out, "missing": missing}
