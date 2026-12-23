r"""The skills a minion can be given, and who has which.

WHY: a person describes what they do, a skill is written for them, and from then
on their minions use it. The panel needs to show what is already on the machine before it can offer
anything from the internet -- so this reads two places and writes nothing but the assignment:

  * the vault's own `05 Skills/*.md` -- the rulebooks the user and their minions wrote;
  * the tool's skills folder (`~/.claude/skills/<name>/SKILL.md`) -- the open Agent Skills format.

No paths reach the screen, and nothing here downloads anything: a skill is instructions a
model will follow, so a skill from a stranger is an instruction from a stranger. That door opens in a
later stage, with a source shown and a decision asked for.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path, PurePosixPath
from typing import Any

import box_packages
import i18n
import settings as app_settings
import skill_check
import vault
# Using what a minion holds is the core's (skill_runtime.py); re-exported so no caller changes.
from skill_runtime import (GIVEN_FOLDER, ROOT, SAID_AR, SECTION, SKILL_TEXT, SLASH_NAME, STORE,  # noqa: F401
                           WHEELS, _front_matter, _from_markdown, _meta_of, _own_skill, _plain, _read,
                           _shelf, arabic, assignments, given_to, invocation, short)


def _error_said(why: BaseException, fallback: str) -> str:
    """An error said without the machine in it: an OSError's own text is
    the full path of a file, the user's folder name included. The network ones get a sentence."""
    if isinstance(why, (urllib.error.URLError, TimeoutError)):
        return i18n.t("server.skills.error.offline", what=fallback)
    if isinstance(why, OSError):
        import uploads
        return uploads.plain(why, fallback)
    return f"{fallback}: {why}"


VAULT_FOLDER = "05 Skills"
TOOL_FOLDER = Path.home() / ".claude" / "skills"
MAX_DESC = 400


# The official shelf, and the only host this module will talk to. A skill is instructions a model
# follows, so "from where" is the whole safety question: one repository, named here, in code.
OFFICIAL = {"owner": "anthropics", "repo": "skills", "branch": "main", "folder": "skills",
            "label": "Anthropic · الرسمي"}
API_HOST = "api.github.com"
RAW_HOST = "raw.githubusercontent.com"
CATALOG_CACHE = STORE / "catalog-official.json"
CATALOG_AGE = 60 * 60 * 6        # six hours; a refresh press asks again at once
MAX_BYTES = 512 * 1024           # one SKILL.md, not a repository
TIMEOUT = 20


def _vault_skills() -> list[dict[str, Any]]:
    root = vault.root()
    folder = root / VAULT_FOLDER if root else None
    if not folder or not folder.is_dir():
        return []
    found = []
    for path in sorted(folder.glob("*.md")):
        text = _read(path)
        title, desc = _from_markdown(text)
        found.append({"id": f"vault:{path.stem}", "name": title or path.stem,
                      "description": arabic(f"vault:{path.stem}") or short(desc),
                      "source": "vault", "where": VAULT_FOLDER})
    return found


def _tool_skills() -> list[dict[str, Any]]:
    if not TOOL_FOLDER.is_dir():
        return []
    found = []
    for folder in sorted(p for p in TOOL_FOLDER.iterdir() if p.is_dir()):
        head = folder / "SKILL.md"
        if not head.is_file():
            continue
        front = _front_matter(_read(head))
        found.append({"id": f"tool:{folder.name}", "name": front.get("name") or folder.name,
                      "description": arabic(f"tool:{folder.name}") or short(front.get("description") or ""),
                      "source": "tool", "where": "Claude Code"})
    return found


def listing() -> dict[str, Any]:
    skills = _store_skills() + _vault_skills() + _tool_skills()
    return {"skills": skills, "assignments": assignments()}


def give(skill: str, minions: list[str], known: set[str] | None = None,
         family: dict[str, Any] | None = None) -> dict[str, Any]:
    """Hand one skill to a set of minions -- the whole set each time, so taking one away is a save
    like any other. An id that names no minion here is dropped rather than stored."""
    skill = str(skill or "").strip()
    if not skill or ":" not in skill:
        return {"error": i18n.t("server.skills.error.unknown")}
    wanted = [str(m) for m in minions or []]
    if known is not None:
        wanted = [m for m in wanted if m in known]
    app_settings.remember(SECTION, skill, wanted)
    out = {"ok": True, "skill": skill, "minions": wanted}
    if family is not None:
        out["touched"] = apply(skill, wanted, family)
    return out


# ---------------------------------------------------------------- downloaded skills


def _store_skills() -> list[dict[str, Any]]:
    if not STORE.is_dir():
        return []
    found = []
    for folder in sorted(p for p in STORE.iterdir() if p.is_dir()):
        head = folder / "SKILL.md"
        if not head.is_file():
            continue
        front = _front_matter(_read(head))
        meta = {}
        try:
            meta = json.loads((folder / "source.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        found.append({"id": f"store:{folder.name}", "name": front.get("name") or folder.name,
                      "description": arabic(f"store:{folder.name}") or short(front.get("description") or ""),
                      "source": "store", "where": meta.get("label") or i18n.t("server.skills.downloaded"),
                      "at": meta.get("at", "")})
    return found


# ---------------------------------------------------------------- the official shelf


def _get(url: str, host: str, most: int = MAX_BYTES) -> bytes:
    """One GET, to one host this module names itself. A redirect anywhere else is refused.

    Reads one byte past `most`, so a caller can tell "exactly the limit" from "cut off"."""
    if not url.startswith(f"https://{host}/"):
        raise ValueError(i18n.t("server.skills.error.host", url=url))
    request = urllib.request.Request(url, headers={"User-Agent": "groo", "Accept": "*/*"})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as answer:  # noqa: S310 - host checked above
        if answer.url.split("/")[2] != host:
            raise ValueError(i18n.t("server.skills.error.redirect"))
        return answer.read(most + 1)[:most + 1]


def catalog(fresh: bool = False) -> dict[str, Any]:
    """What the official repository offers: folders with a SKILL.md in them.

    Cached on disk, because GitHub answers sixty times an hour to a program with no key and a page
    that merely opens is not worth one of those.
    """
    if not fresh and CATALOG_CACHE.is_file():
        try:
            held = json.loads(CATALOG_CACHE.read_text(encoding="utf-8"))
            if time.time() - held.get("at", 0) < CATALOG_AGE:
                # The Arabic line is read now, not when the list was cached: a translation written
                # today should show up without waiting six hours for the shelf to be asked again.
                for row in held.get("skills", []):
                    row["description"] = arabic(row.get("id", "")) or row.get("description", "")
                return held
        except (OSError, ValueError):
            pass
    url = (f"https://{API_HOST}/repos/{OFFICIAL['owner']}/{OFFICIAL['repo']}"
           f"/contents/{OFFICIAL['folder']}")
    try:
        rows = json.loads(_get(url, API_HOST).decode("utf-8"))
    except (urllib.error.URLError, ValueError, OSError, TimeoutError) as why:
        return {"error": _error_said(why, i18n.t("server.skills.error.official")), "skills": [], "at": 0}
    if not isinstance(rows, list):
        return {"error": i18n.t("server.skills.error.odd-answer"), "skills": [], "at": 0}
    names = [row["name"] for row in rows
             if isinstance(row, dict) and row.get("type") == "dir"
             and not str(row.get("name", "")).startswith(".")]
    # A row of bare names teaches nothing, so each skill's header is read once and kept with the list.
    # Only the header is wanted, but a SKILL.md is small; six hours of cache pays for the fetch.
    shelf = []
    for name in names:
        said, title = "", name
        try:
            text = _get(f"https://{RAW_HOST}/{OFFICIAL['owner']}/{OFFICIAL['repo']}/{OFFICIAL['branch']}"
                        f"/{OFFICIAL['folder']}/{name}/SKILL.md", RAW_HOST).decode("utf-8", errors="replace")
            front = _front_matter(text)
            said = front.get("description", "")
            title = front.get("name") or name
        except (urllib.error.URLError, ValueError, OSError, TimeoutError):
            pass
        shelf.append({"id": f"official:{name}", "name": title, "folder": name, "source": "official",
                      "where": OFFICIAL["label"],
                      "description": arabic(f"official:{name}") or short(said)})
    held = {"at": time.time(), "skills": shelf}
    try:
        STORE.mkdir(parents=True, exist_ok=True)
        CATALOG_CACHE.write_text(json.dumps(held, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    return held


#: The index of checked skills (skill_index.py). Read here as a file, not imported: it imports us.
CHECKED_INDEX = ROOT / "catalog" / "skills-index.json"
FILE_MOST = 2 * 1024 * 1024       # one file of a skill folder (the largest official one is under 400 KB)
FOLDER_MOST = 16 * 1024 * 1024    # a whole folder (the largest official one is 5.5 MB)


def _checked(skill_id: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """(entry, its source) from the checked index, when the entry has its file list. `skill_id` is the
    index's own id -- `official:pdf`, `hermes:memento-flashcards`."""
    try:
        index = json.loads(CHECKED_INDEX.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    sources = {s.get("repo"): s for s in index.get("sources", []) if isinstance(s, dict)}
    for entry in index.get("skills", []):
        if entry.get("id") == skill_id and isinstance(entry.get("blobs"), dict):
            source = sources.get((entry.get("source") or {}).get("repo"))
            return (entry, source) if source else None
    return None


def _blob_id(data: bytes) -> str:
    """The id git gives a file's contents -- what the index recorded for it at the pinned commit."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def _safe_relative(path: str) -> bool:
    bits = str(path).split("/")
    return (bool(path) and "\\" not in path and ":" not in path
            and all(bit and bit not in (".", "..") for bit in bits))


def _bring_folder(name: str, entry: dict[str, Any], origin: dict[str, Any]) -> dict[str, Any]:
    """The whole folder, at the commit the index pinned, every file checked against its blob id.

    WHY: SKILL.md alone would hand a minion docx and pdf without the scripts their
    instructions tell it to run, so the programs have to arrive too. Pinned and checked, not the branch head: the
    folder a minion gets is the one skill_check read. Saved as files, never run here.

    ANY SOURCE OF THE INDEX (the box): a skill from a source nobody vetted comes the same
    way, and its source.json says `boxed` with what its programs need -- so a locked minion's broker
    runs them in the box and nowhere else. The host is still one this module names; the repository
    comes from the index this program ships, never from a request.
    """
    source = entry.get("source") or {}
    commit, inside = str(source.get("commit") or ""), str(source.get("path") or "")
    repo = str(origin.get("repo") or "")
    blobs = entry["blobs"]
    if not commit or not inside or "SKILL.md" not in blobs or not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        return {"error": i18n.t("server.skills.error.index-incomplete")}
    if not all(_safe_relative(path) for path in blobs):
        return {"error": i18n.t("server.skills.error.bad-path")}
    if sum(int(size or 0) for _, size in blobs.values()) > FOLDER_MOST:
        return {"error": i18n.t("server.skills.error.too-big")}
    trusted = bool(origin.get("trusted"))
    theirs = STORE / name / "source.json"
    if theirs.is_file() and _meta_of(STORE / name).get("index_id", f"official:{name}") != entry["id"]:
        # Two sources with one skill name (Hermes has its own pdf): the store has one folder per name,
        # and silently swapping which one a minion gets is the thing not to do.
        return {"error": i18n.t("server.skills.error.same-name")}
    base = f"https://{RAW_HOST}/{repo}/{commit}/{inside}/"
    got: dict[str, bytes] = {}
    for path, (blob, _size) in sorted(blobs.items()):
        try:
            data = _get(base + urllib.parse.quote(path), RAW_HOST, FILE_MOST)
        except (urllib.error.URLError, ValueError, OSError, TimeoutError) as why:
            return {"error": _error_said(why, i18n.t("server.skills.error.download-file", path=path))}
        if len(data) > FILE_MOST or _blob_id(data) != blob:
            # Nothing is saved: half a folder is the bug this replaces.
            return {"error": i18n.t("server.skills.error.mismatch", path=path)}
        got[path] = data
    folder = STORE / name
    fresh = STORE / f".{name}.new"
    try:
        shutil.rmtree(fresh, ignore_errors=True)
        for path, data in got.items():
            target = fresh.joinpath(*path.split("/"))
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        meta = {"url": base + "SKILL.md", "label": OFFICIAL["label"] if trusted else origin.get("label", repo),
                "index_id": entry["id"], "commit": commit, "files": sorted(got),
                "programs": (entry.get("check") or {}).get("programs", []),
                "at": time.strftime("%Y-%m-%d %H:%M"), "bytes": sum(len(d) for d in got.values())}
        if not trusted:
            code = {p: d.decode("utf-8", errors="replace") for p, d in got.items()
                    if PurePosixPath(p).suffix.lower() in skill_check.CODE}
            meta["programs"] = sorted(code)
            meta["boxed"] = True
            needs = skill_check.program_needs(code)
            pip = box_packages.needs(needs["packages"])
            # The wheels come now, checked against their pins, so a run never downloads anything.
            box_packages.fetch(pip["wheels"], WHEELS)
            # Which programs get the internet, one by one a network module of their own, or a
            # package the pins say talks to the network.
            net_programs = sorted(n for n, one in needs.pop("per_program", {}).items()
                                  if one["net"] or box_packages.needs(one["packages"])["net"])
            meta["box"] = {**needs, "net": needs["net"] or pip["net"], "net_programs": net_programs,
                           "pip": pip["names"],
                           "wheels": pip["wheels"], "missing": pip["missing"]}
        (fresh / "source.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        shutil.rmtree(folder, ignore_errors=True)
        fresh.rename(folder)
    except (OSError, ValueError, urllib.error.URLError, TimeoutError) as why:
        shutil.rmtree(fresh, ignore_errors=True)
        return {"error": _error_said(why, i18n.t("server.skills.error.save"))}
    front = _front_matter(got["SKILL.md"].decode("utf-8", errors="replace"))
    return {"ok": True, "id": f"store:{name}", "name": front.get("name") or name,
            "description": (front.get("description") or "")[:MAX_DESC], "files": len(got)}


def bring(name: str) -> dict[str, Any]:
    """Download one official skill into the store. Saved as files, never run, and shown before anyone
    is given it. A skill in the checked index comes whole; one the index has not read yet comes as its
    instructions alone, and its source.json says so."""
    said = str(name or "").strip()
    kind, _, name = said.rpartition(":")
    if not name or not name.replace("-", "").replace("_", "").replace(".", "").isalnum():
        return {"error": i18n.t("server.skills.error.bad-name")}
    found = _checked(said if kind else f"official:{name}")
    if kind and kind != "official":
        # A source nobody vetted: only what the check let through, or what waits for the box with
        # nothing flagged. Anything with a flag waits for a review first.
        check = (found[0].get("check") or {}) if found else {}
        if not found or check.get("flags") or check.get("status") not in (skill_check.OK, skill_check.AFTER_BOX):
            return {"error": i18n.t("server.skills.error.not-downloadable")}
    if found:
        return _bring_folder(name, *found)
    if kind and kind != "official":
        return {"error": i18n.t("server.skills.error.not-downloadable")}
    url = (f"https://{RAW_HOST}/{OFFICIAL['owner']}/{OFFICIAL['repo']}/{OFFICIAL['branch']}"
           f"/{OFFICIAL['folder']}/{name}/SKILL.md")
    try:
        body = _get(url, RAW_HOST)
    except (urllib.error.URLError, ValueError, OSError, TimeoutError) as why:
        return {"error": _error_said(why, i18n.t("server.skills.error.download"))}
    if len(body) > MAX_BYTES:
        return {"error": i18n.t("server.skills.error.file-too-big")}
    text = body.decode("utf-8", errors="replace")
    front = _front_matter(text)
    folder = STORE / name
    try:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "SKILL.md").write_text(text, encoding="utf-8")
        (folder / "source.json").write_text(json.dumps(
            {"url": url, "label": OFFICIAL["label"], "at": time.strftime("%Y-%m-%d %H:%M"),
             "bytes": len(body), "text_only": True}, ensure_ascii=False), encoding="utf-8")
    except OSError as why:
        return {"error": _error_said(why, i18n.t("server.skills.error.save"))}
    return {"ok": True, "id": f"store:{name}", "name": front.get("name") or name,
            "description": (front.get("description") or "")[:MAX_DESC]}


# ---------------------------------------------------------------- handing one over


def _source_of(skill: str) -> Path | None:
    kind, _, name = skill.partition(":")
    head = None
    if kind == "store":
        head = STORE / name / "SKILL.md"
    elif kind == "tool":
        head = TOOL_FOLDER / name / "SKILL.md"
    elif kind == "vault":
        root = vault.root()
        head = (root / VAULT_FOLDER / f"{name}.md") if root else None
    return head if head and head.is_file() else None


def _folder_for(cwd: str, skill: str) -> Path:
    return Path(vault.resolve(cwd)) / GIVEN_FOLDER / skill.partition(":")[2]


def _copy_folder(source: Path, target: Path) -> None:
    """Every file under `source` except our own source.json. A link or junction is never followed:
    a locked session's broker refuses one, and a link out of the store is not part of the skill."""
    for here, folders, files in os.walk(source, followlinks=False):
        here_path = Path(here)
        folders[:] = [f for f in folders
                      if not (here_path / f).is_symlink() and not (here_path / f).is_junction()]
        for name in files:
            path = here_path / name
            relative = path.relative_to(source)
            if path.is_symlink() or relative.as_posix() == "source.json":
                continue
            (target / relative).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target / relative)


def apply(skill: str, minions: list[str], family: dict[str, Any]) -> list[str]:
    """Put the skill in the folder of every minion that has it, and take it out of the others.

    A skill written down in settings alone changes nothing in a
    turn. Only inside `.claude/skills/<name>`, and only a folder carrying our own source.json is ever
    removed -- a skill the user put there themselves is not ours to delete.
    """
    head = _source_of(skill)
    touched = []
    for who, minion in family.items():
        want = who in minions
        folder = _folder_for(getattr(minion, "cwd", ""), skill)
        try:
            if want and head:
                # The whole folder, not SKILL.md alone: a skill's instructions name its scripts and
                # references by path. An older copy of ours is replaced, not merged, so
                # a file the new version dropped does not linger.
                if (folder / "source.json").is_file():
                    shutil.rmtree(folder, ignore_errors=True)
                folder.mkdir(parents=True, exist_ok=True)
                _copy_folder(head.parent, folder)
                (folder / "source.json").write_text(json.dumps(
                    {"skill": skill, "by": "groo", "at": time.strftime("%Y-%m-%d %H:%M")},
                    ensure_ascii=False), encoding="utf-8")
                touched.append(who)
            elif not want and (folder / "source.json").is_file():
                shutil.rmtree(folder, ignore_errors=True)
                touched.append(who)
        except OSError:
            continue
    return touched


# ---------------------------------------------------------------- one skill, in full


def read_one(skill: str) -> dict[str, Any]:
    """Everything the panel can honestly say about one skill.

    `text` is the skill's own words -- the page shows them as text, never as markup, because this is
    a file someone else wrote. An official one that has not been downloaded is read without saving:
    seeing what a skill says is not the same as giving it to a minion.
    """
    kind, _, name = skill.partition(":")
    if not name:
        return {"error": "\u0633\u0643\u064a\u0644 \u063a\u064a\u0631 \u0645\u0639\u0631\u0648\u0641\u0629"}
    text, meta, where = "", {}, ""
    if kind == "official":
        if not name.replace("-", "").replace("_", "").replace(".", "").isalnum():
            return {"error": "\u0627\u0633\u0645 \u0633\u0643\u064a\u0644 \u063a\u064a\u0631 \u0635\u0627\u0644\u062d"}
        url = (f"https://{RAW_HOST}/{OFFICIAL['owner']}/{OFFICIAL['repo']}/{OFFICIAL['branch']}"
               f"/{OFFICIAL['folder']}/{name}/SKILL.md")
        try:
            text = _get(url, RAW_HOST).decode("utf-8", errors="replace")
        except (urllib.error.URLError, ValueError, OSError, TimeoutError) as why:
            return {"error": _error_said(why, "\u0645\u0627 \u0642\u062f\u0631\u062a \u0623\u0642\u0631\u0627\u0647\u0627")}
        meta = {"url": url, "label": OFFICIAL["label"]}
        where = OFFICIAL["label"]
    else:
        head = _source_of(skill)
        if not head:
            return {"error": "\u0645\u0627 \u0644\u0642\u064a\u062a \u0647\u0627\u0644\u0633\u0643\u064a\u0644"}
        text = _read(head)
        if kind == "store":
            meta = _meta_of(head.parent)
            where = meta.get("label", "")
        elif kind == "tool":
            where = "Claude Code"
        else:
            where = VAULT_FOLDER
    front = _front_matter(text)
    title, said = _from_markdown(text)
    whole = front.get("description") or said
    # The window opens on the Arabic summary; underneath are the skill writer's own words.
    return {"id": skill, "name": front.get("name") or title or name,
            "description": arabic(skill) or short(whole), "english": whole,
            "license": front.get("license", ""), "where": where,
            "from": meta.get("url", ""), "at": meta.get("at", ""),
            "bytes": len(text.encode("utf-8")), "text": text[:120_000],
            "downloaded": kind == "store" or (STORE / name / "SKILL.md").is_file(),
            "box": box_state(skill, meta) if kind == "store" else None,
            # Nothing rates these. The official shelf publishes no stars, votes or reviews per skill,
            # and a number invented here would be worse than the empty space.
            "ratings": None, "reviews": []}


# ---------------------------------------------------------------- the box: safe, or open by consent
#
# a program from a source nobody vetted runs in the box by default, and the person
# may choose to run it open -- after a notice, on their own responsibility, recorded with its date.
# The consent lives in the panel's settings (section `box`, key `open`), where no minion can write it;
# broker_policy reads it from there when a session starts.

BOX_SECTION = "box"


def box_state(skill: str, meta: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """What the skill page says about a downloaded skill's programs. Counts, never file names."""
    kind, _, name = skill.partition(":")
    if kind != "store":
        return None
    meta = _meta_of(STORE / name) if meta is None else meta
    need = meta.get("box") if meta.get("boxed") else None
    if not isinstance(need, dict):
        return None
    consent = (app_settings.section(BOX_SECTION, {}) or {}).get("open") or {}
    held = consent.get(skill) if isinstance(consent.get(skill), dict) else None
    return {"programs": len(need.get("runnable") or []) + len(need.get("other") or []),
            "boxable": len(need.get("runnable") or []), "net": bool(need.get("net")),
            "missing": len(need.get("missing") or []), "open": bool(held), "since": (held or {}).get("at", "")}


def set_open(skill: str, wanted: bool) -> dict[str, Any]:
    """Record (or take back) the person's consent to run one downloaded skill's programs open."""
    if not isinstance(skill, str) or box_state(skill) is None:
        return {"error": i18n.t("server.skills.error.no-box-programs")}
    consent = dict((app_settings.section(BOX_SECTION, {}) or {}).get("open") or {})
    if wanted:
        consent[skill] = {"at": time.strftime("%Y-%m-%d %H:%M"), "by": "person"}
    else:
        consent.pop(skill, None)
    app_settings.remember(BOX_SECTION, "open", consent)
    return {"ok": True, "box": box_state(skill)}


# ---------------------------------------------------------------- what a project already grants


def inherited(family: dict[str, Any]) -> dict[str, Any]:
    """Skills a minion already works by, before this page ever assigned anything.

    Two kinds, and the difference matters (a family rule belongs to no one minion):

      * `everyone` -- named in the vault's own CLAUDE.md, the constitution every minion reads each
        session. A rule for the whole family, not for one project.
      * `by_minion` -- named in a project's CLAUDE.md, so it belongs to the minion working there.

    Neither is ours to take away: both live in files the panel does not own.
    """
    root = vault.root()
    if not root:
        return {"everyone": [], "by_minion": {}}
    folder = root / VAULT_FOLDER
    stems = {path.stem for path in folder.glob("*.md")} if folder.is_dir() else set()
    if not stems:
        return {"everyone": [], "by_minion": {}}

    def named_in(rules: Path) -> set[str]:
        try:
            text = rules.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return set()
        return {stem for stem in stems if f"{VAULT_FOLDER}/{stem}.md" in text}

    # A skill named by a project belongs to that project's minion. What the constitution names and no
    # project claims is the family's: a rule for everyone, written in the constitution itself.
    by_minion: dict[str, list[str]] = {}
    for who, minion in family.items():
        home = Path(vault.resolve(getattr(minion, "cwd", "")))
        if home.resolve() == root.resolve():
            continue                      # this minion works in the vault itself; that file is the constitution
        for stem in named_in(home / "CLAUDE.md"):
            by_minion.setdefault(f"vault:{stem}", []).append(who)

    claimed = set(by_minion)
    everyone = sorted(f"vault:{stem}" for stem in named_in(root / "CLAUDE.md")
                      if f"vault:{stem}" not in claimed)
    return {"everyone": everyone, "by_minion": by_minion}


# ---------------------------------------------------------------- a repository the user names

COMMUNITY_DEPTH = 2          # root, and one folder down: where a SKILL.md is kept in practice
COMMUNITY_MOST = 60          # a shelf, not a crawl


def _repo_from(said: str) -> dict[str, str] | None:
    """`owner/repo`, a GitHub URL, or a URL pointing into a folder inside one.

    Only github.com. A skill is instructions a model will follow, so has to be a place
    this program can name, not any address that happens to end in SKILL.md.
    """
    text = " ".join(str(said or "").split()).strip().rstrip("/")
    if not text:
        return None
    text = re.sub(r"^https?://(www\.)?github\.com/", "", text, flags=re.I)
    if "://" in text or text.startswith("git@"):
        return None
    bits = [bit for bit in text.split("/") if bit]
    if len(bits) < 2:
        return None
    owner, repo = bits[0], bits[1].removesuffix(".git")
    # A GitHub account name carries no dot, so is another site rather than an owner
    # (a test caught it). Repository names may carry one.
    if not re.match(r"^[A-Za-z0-9-]+$", owner) or not re.match(r"^[A-Za-z0-9._-]+$", repo):
        return None
    branch, inside = "", ""
    if len(bits) > 3 and bits[2] in ("tree", "blob"):
        branch = bits[3]
        inside = "/".join(bits[4:])
    elif len(bits) > 2:
        inside = "/".join(bits[2:])
    if inside.endswith("/SKILL.md"):
        inside = inside[: -len("/SKILL.md")]
    if any(bit in ("..", ".") for bit in inside.split("/") if bit):
        return None
    return {"owner": owner, "repo": repo, "branch": branch, "path": inside}


def _listing_of(where: dict[str, str], inside: str) -> list[dict[str, Any]]:
    url = f"https://{API_HOST}/repos/{where['owner']}/{where['repo']}/contents"
    if inside:
        url += "/" + inside
    if where.get("branch"):
        url += f"?ref={where['branch']}"
    rows = json.loads(_get(url, API_HOST).decode("utf-8"))
    return rows if isinstance(rows, list) else []


def explore(said: str) -> dict[str, Any]:
    """The skills a repository holds: a SKILL.md at its root, or one in any folder just below it."""
    where = _repo_from(said)
    if not where:
        return {"error": "\u0627\u0643\u062a\u0628 \u0639\u0646\u0648\u0627\u0646 \u0645\u0633\u062a\u0648\u062f\u0639 GitHub (owner/repo)"}
    found: list[dict[str, Any]] = []
    try:
        top = _listing_of(where, where["path"])
        if any(row.get("name") == "SKILL.md" and row.get("type") == "file" for row in top):
            found.append({"path": where["path"], "name": (where["path"] or where["repo"]).split("/")[-1]})
        folders = [row["name"] for row in top if row.get("type") == "dir"
                   and not str(row.get("name", "")).startswith(".")][:COMMUNITY_MOST]
        # A repository either keeps its skills at the top or gathers them under one folder. Both are
        # common, so a folder that holds no SKILL.md but is named for skills is opened once more.
        NESTS = {"skills", "skill", "plugins", "agents", "agent-skills"}
        for folder in folders:
            inside = f"{where['path']}/{folder}" if where["path"] else folder
            try:
                rows = _listing_of(where, inside)
            except (urllib.error.URLError, ValueError, OSError, TimeoutError):
                continue
            if any(row.get("name") == "SKILL.md" and row.get("type") == "file" for row in rows):
                found.append({"path": inside, "name": folder})
                continue
            if folder.lower() not in NESTS:
                continue
            for row in rows[:COMMUNITY_MOST]:
                if row.get("type") != "dir" or str(row.get("name", "")).startswith("."):
                    continue
                deeper = f"{inside}/{row['name']}"
                try:
                    kids = _listing_of(where, deeper)
                except (urllib.error.URLError, ValueError, OSError, TimeoutError):
                    continue
                if any(kid.get("name") == "SKILL.md" and kid.get("type") == "file" for kid in kids):
                    found.append({"path": deeper, "name": row["name"]})
    except urllib.error.HTTPError as why:
        said_back = "\u0627\u0644\u0645\u0633\u062a\u0648\u062f\u0639 \u0645\u0634 \u0645\u0648\u062c\u0648\u062f \u0623\u0648 \u062e\u0627\u0635" if why.code == 404 else str(why)
        return {"error": said_back}
    except (urllib.error.URLError, ValueError, OSError, TimeoutError) as why:
        return {"error": _error_said(why, "\u0645\u0627 \u0642\u062f\u0631\u062a \u0623\u0648\u0635\u0644")}
    if not found:
        return {"error": "\u0645\u0627 \u0644\u0642\u064a\u062a SKILL.md \u0628\u0647\u0627\u0644\u0645\u0633\u062a\u0648\u062f\u0639"}
    where_said = f"GitHub \u00b7 {where['owner']}/{where['repo']}"
    return {"repo": where, "label": where_said,
            "skills": [{"id": f"github:{where['owner']}/{where['repo']}:{row['path']}",
                        "name": row["name"], "folder": row["name"], "path": row["path"],
                        "source": "community", "where": where_said, "description": ""}
                       for row in found]}


def _raw_url(where: dict[str, str], inside: str) -> str:
    branch = where.get("branch") or "HEAD"
    tail_path = f"{inside}/SKILL.md" if inside else "SKILL.md"
    return f"https://{RAW_HOST}/{where['owner']}/{where['repo']}/{branch}/{tail_path}"


def read_github(said: str, inside: str) -> dict[str, Any]:
    """One community skill's words, without saving it: looking is not taking."""
    where = _repo_from(said)
    if not where:
        return {"error": "\u0639\u0646\u0648\u0627\u0646 \u063a\u064a\u0631 \u0635\u0627\u0644\u062d"}
    try:
        text = _get(_raw_url(where, inside), RAW_HOST).decode("utf-8", errors="replace")
    except (urllib.error.URLError, ValueError, OSError, TimeoutError) as why:
        return {"error": _error_said(why, "\u0645\u0627 \u0642\u062f\u0631\u062a \u0623\u0642\u0631\u0627\u0647\u0627")}
    front = _front_matter(text)
    name = (inside or where["repo"]).split("/")[-1]
    return {"id": f"github:{where['owner']}/{where['repo']}:{inside}",
            "name": front.get("name") or name, "description": front.get("description", ""),
            "license": front.get("license", ""), "where": f"GitHub \u00b7 {where['owner']}/{where['repo']}",
            "from": _raw_url(where, inside), "bytes": len(text.encode("utf-8")), "text": text[:120_000],
            "downloaded": (STORE / _safe_name(name)).is_dir(), "community": True,
            "ratings": None, "reviews": []}


def _safe_name(name: str) -> str:
    out = re.sub(r"[^A-Za-z0-9._-]", "-", str(name or "")).strip("-.")
    return out[:60] or "skill"


def bring_github(said: str, inside: str) -> dict[str, Any]:
    """Download a community skill into the store, with where it came from written beside it.

    Marked `community` on purpose: nobody vetted it, and the page says so before the user hands it to a
    minion.
    """
    where = _repo_from(said)
    if not where:
        return {"error": "\u0639\u0646\u0648\u0627\u0646 \u063a\u064a\u0631 \u0635\u0627\u0644\u062d"}
    try:
        body = _get(_raw_url(where, inside), RAW_HOST)
    except (urllib.error.URLError, ValueError, OSError, TimeoutError) as why:
        return {"error": _error_said(why, "\u0645\u0627 \u0642\u062f\u0631\u062a \u0623\u0646\u0632\u0651\u0644\u0647\u0627")}
    if len(body) > MAX_BYTES:
        return {"error": "\u0627\u0644\u0645\u0644\u0641 \u0623\u0643\u0628\u0631 \u0645\u0646 \u0627\u0644\u0645\u0633\u0645\u0648\u062d"}
    text = body.decode("utf-8", errors="replace")
    front = _front_matter(text)
    name = _safe_name(front.get("name") or (inside or where["repo"]).split("/")[-1])
    folder = STORE / name
    try:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "SKILL.md").write_text(text, encoding="utf-8")
        (folder / "source.json").write_text(json.dumps(
            {"url": _raw_url(where, inside), "label": f"GitHub \u00b7 {where['owner']}/{where['repo']}",
             "community": True, "at": time.strftime("%Y-%m-%d %H:%M"), "bytes": len(body)},
            ensure_ascii=False), encoding="utf-8")
    except OSError as why:
        return {"error": _error_said(why, "\u0645\u0627 \u0642\u062f\u0631\u062a \u0623\u062d\u0641\u0638\u0647\u0627")}
    return {"ok": True, "id": f"store:{name}", "name": front.get("name") or name}


