r"""Routes for the stores and for making a minion.

These are handlers kept outside server.Handler; `self` is still the request's handler. run.py hands
ROUTES to the Panel, and the server refuses a route that would take a core path over.
"""
from __future__ import annotations

import json
import traceback

import conceive
import charts
import connectors
import drivers
import hermes_import
import homefolder
import i18n
import keystore
import local_check
import newborn
import plugin_store
import powers
import profile_memory
import rail
import skills
import uploads
import vault
from hub import hub
import routes_eye
from server import Ask, Route


def _api_skills(self, ask: Ask) -> None:
    # What is already on this machine. Nothing is fetched: a skill is instructions a model
    # follows, so anything from outside needs its own design and a decision from them.
    data = skills.listing()
    data["minions"] = [{"id": m.id, "name": m.name, "color": getattr(m, "color", "")}
                       for m in hub.minions.values()]
    # Held already: the constitution gives some to everyone, a project gives others to its
    # own minion. Neither came from this page, so neither is taken back from it.
    held = skills.inherited(dict(hub.minions))
    data["inherited"] = held["by_minion"]
    data["everyone"] = held["everyone"]
    return self._json(data)

def _api_official_skills(self, ask: Ask) -> None:
    # The one shelf this program will fetch from, named in skills.py. Cached, and asked again
    # only when the user presses for it.
    return self._json(skills.catalog(fresh=ask.at("fresh") == "1"))

def _api_skill(self, ask: Ask) -> None:
    # A community skill is addressed by repository and folder rather than by a stored id.
    if ask.at("repo"):
        out = skills.read_github(ask.at("repo"), ask.at("path"))
    else:
        out = skills.read_one(ask.at("id"))
    return self._json(out, 200 if not out.get("error") else 404)

def _api_github_skills(self, ask: Ask) -> None:
    # A repository the user typed. Nothing is fetched until the user asks, and only github.com is read.
    return self._json(skills.explore(ask.body.get("repo")))

def _api_give_skill(self, ask: Ask) -> None:
    # Downloading and handing over are one route on purpose: the page asks for a skill by name
    # and says who gets it, and nothing is fetched by merely opening a tab.
    if ask.body.get("bring"):
        repo = ask.body.get("repo")
        out = (skills.bring_github(repo, ask.body.get("path") or "") if repo
               else skills.bring(ask.body.get("bring")))
        return self._json(out, 200 if out.get("ok") else 400)
    out = skills.give(ask.body.get("skill"), ask.body.get("minions") or [],
                      known=set(hub.minions), family=dict(hub.minions))
    return self._json(out, 200 if out.get("ok") else 400)

def _api_skill_open(self, ask: Ask) -> None:
    # The notice's answer: run a skill's programs open, on the person's own
    # responsibility -- or back into the box. Takes effect from the minion's next session.
    out = skills.set_open(ask.body.get("skill"), ask.body.get("open") is True)
    return self._json(out, 200 if out.get("ok") else 400)

def _family() -> list[dict]:
    locked = connectors.blocked(hub.minions.values())
    return [{"id": m.id, "name": m.name, "color": getattr(m, "color", ""), "emoji": getattr(m, "emoji", ""),
             "blocked": m.id in locked}
            for m in hub.minions.values()]

def _api_connectors(self, ask: Ask) -> None:
    # What is given, to whom. Nothing is fetched.
    data = connectors.listing(dict(hub.minions))
    data["minions"] = _family()
    data["checked"] = list(local_check.reports().values())
    return self._json(data)

def _api_check_local(self, ask: Ask) -> None:
    # Download and check a local connector. Kept, never unpacked or run.
    try:
        return self._json(local_check.check(ask.body.get("name")))
    except (local_check.CheckError, connectors.RegistryError) as exc:
        return self._json({"error": str(exc)}, 400)

def _api_connector_search(self, ask: Ask) -> None:
    # The registry, searched there, one page at a time. Only its host is ever read.
    return self._json(connectors.search(ask.at("q") or "", ask.at("cursor") or ""))

def _api_give_connector(self, ask: Ask) -> None:
    out = connectors.give(ask.body.get("name"), ask.body.get("minions") or [], dict(hub.minions))
    return self._json(out, 200 if out.get("ok") else 400)


def _api_connector_icon(self, ask: Ask) -> None:
    # The panel's own copy of a connector's picture (connectors.icon checks what and where),
    # sandboxed like any file from outside: it renders as a picture and never as a page.
    got = connectors.icon(ask.at("id") or "")
    if not got:
        return self._json({"error": i18n.t("server.error.no-icon")}, 404)
    self._extra = [("Content-Security-Policy", "sandbox; default-src 'none'")]
    try:
        return self._send(200, got[0], got[1])
    finally:
        self._extra = []

def _api_plugins(self, ask: Ask) -> None:
    # The two markets the tools keep on this machine, and which of them are installed here.
    data = connectors.plugins()
    data.update(plugin_store.listing(dict(hub.minions)))
    data["minions"] = _family()
    return self._json(data)

def _api_give_plugin(self, ask: Ask) -> None:
    # {"bring": id} downloads and checks one (words only); {"id", "minions"} hands it over.
    try:
        if ask.body.get("bring"):
            out = plugin_store.bring(ask.body.get("bring"))
            return self._json(out, 200)
        out = plugin_store.give(ask.body.get("id"), ask.body.get("minions") or [], dict(hub.minions))
    except plugin_store.PluginError as exc:
        return self._json({"error": str(exc)}, 400)
    return self._json(out, 200 if out.get("ok") else 400)

def _api_proposal(self, ask: Ask) -> None:
    # A new minion being asked for, if any. A question waiting for an
    # answer, not a change to anything.
    home = vault.home()
    if home is None:
        return self._json({"proposal": None})
    known = {i: vars(m) for i, m in hub.minions.items()}
    return self._json({"proposal": newborn.waiting(str(home), known)})

def _api_home(self, ask: Ask) -> None:
    # Where the minions live: set or not, where, and what to offer on first run.
    return self._json(homefolder.state())

def _api_home_set(self, ask: Ask) -> None:
    # {"pick": true} opens the system's folder dialog and comes back with what the user chose -- nothing
    # is kept yet, the page shows it for them to confirm. {"folder": path} keeps it as the home.
    if ask.body.get("pick"):
        picked = homefolder.pick()
        return self._json({"picked": str(picked) if picked else ""})
    # A second choice swaps the whole family for the one the new home holds. Not under a turn:
    # the agent working would lose its row, and its folder with it.
    if vault.home() and any(hub._working_on(m) for m in list(hub.minions)):
        return self._json({"error": i18n.t(homefolder.BUSY)}, 409)
    try:
        homefolder.choose(str(ask.body.get("folder") or ""))
    except ValueError as why:
        return self._json({"error": i18n.t(str(why))}, 400)
    # The family the new home holds, straight away: a home chosen a second time may already
    # have minions in it.
    before = set(hub.minions)
    hub._load_family()
    added = sorted(set(hub.minions) - before)
    if added:
        hub.publish("family", added=added)
    return self._json(homefolder.state())

def _api_newborn_blank(self, ask: Ask) -> None:
    # Where the menu's button starts: a minion with a free colour and
    # a free voice and nothing else, plus the ids already taken. It
    # reads the family the panel already holds and writes nothing --
    # the only thing that writes is the button at the foot of the page.
    #
    # The switches ride along so the page can SAY what a minion was given,
    # in the same words its settings screen uses, without keeping a second
    # copy of them. `quiet` is what it gets when nothing was designed.
    known = {i: vars(m) for i, m in hub.minions.items()}
    return self._json({"entry": newborn.blank(known),
                       "groups": powers.groups(),
                       "always": powers.always(),
                       "quiet": powers.QUIET})

def _api_conceive(self, ask: Ask) -> None:
    # One paid call, made because the user pressed "جهّزلي ياه" ("prepare it for me"). It is handed their description, the skills this machine already has, the
    # five switches and the project names -- and hands back a suggestion. Nothing is
    # created, and nothing of their is read: both shelves are the panel's own listings,
    # and the call itself still carries no tools and no folder.
    want = str(ask.body.get("want") or "")
    if not want.strip():
        return self._json({"error": i18n.t("server.newborn.error.no-description")}, 400)
    shelf = skills.listing().get("skills") or []
    try:
        return self._json(conceive.design(want, shelf, list(hub.minions),
                                          powers.groups(), powers.projects()))
    except conceive.Cannot as why:
        return self._json({"error": str(why)}, 502)

def plant_tracks(convos, minion_id: str, tracks) -> None:
    """A ready agent is born with its tracks (ui/starters.js): planted once, beside any it
    already has -- a draft finished twice, or a name the user added themselves, is not planted again."""
    for track in tracks or []:
        try:
            convos.add_track(minion_id, track["name"], track.get("note", ""))
        except ValueError:
            pass


def _api_charts(self, ask: Ask) -> None:
    # The charts the agent asked for on its board, every number computed from their files (charts.py) --
    # read off disk each time, so a file it just wrote shows at once.
    return self._json({"minion": ask.who, **charts.read(ask.minion.cwd)})


def _api_charts_pin(self, ask: Ask) -> None:
    # The user's pin from under an answer, or their unpin from the board: only the chart's `pinned` in the agent's
    # request, and only when the file is still the one the page read (`seen`).
    try:
        out = charts.set_pinned(ask.minion.cwd, str(ask.body.get("id") or ""), bool(ask.body.get("on")),
                                str(ask.body.get("seen") or ""))
    except charts.Refused as why:
        return self._json({"error": why.code}, 409)
    except OSError:
        return self._json({"error": "unreadable"}, 500)
    return self._json({"ok": True, "minion": ask.who, **out})


def _api_profile(self, ask: Ask) -> None:
    # "My profile" (profile_memory): what this agent keeps of the user, and the last it dropped.
    return self._json({"minion": ask.who, "entries": profile_memory.entries(ask.who),
                       "dropped": profile_memory.dropped(ask.who)[-5:][::-1]})


def _api_profile_set(self, ask: Ask) -> None:
    # The user's own change: write one (a new one, or over a label), take one off, or bring a dropped one back.
    # What the user writes on their page needs no check of where it came from; the shape still holds.
    act, key = str(ask.body.get("act") or ""), str(ask.body.get("key") or "")
    try:
        if act == "put":
            out = profile_memory.put(ask.who, str(ask.body.get("kind") or ""), key,
                                     str(ask.body.get("words") or ""), by="user")
        elif act == "drop":
            out = profile_memory.drop(ask.who, key)
        elif act == "back":
            out = profile_memory.restore(ask.who, key)
        else:
            return self._json({"error": i18n.t("server.error.what-exactly")}, 400)
    except OSError as why:
        return self._json({"error": uploads.plain(why, i18n.t("server.files.error.write"))}, 500)
    if not out.get("ok"):
        return self._json({"error": i18n.t(profile_memory.WHY_KEYS.get(out.get("why", ""),
                                                                        profile_memory.WHY_KEYS["malformed"]))}, 409)
    hub.publish("profile", minion=ask.who)
    return self._json({"ok": True, "entries": profile_memory.entries(ask.who),
                       "dropped": profile_memory.dropped(ask.who)[-5:][::-1]})


def _api_newborn(self, ask: Ask) -> None:
    # The button. This is the only place in the program that makes a
    # minion, and it makes one only because a person pressed it.
    chosen = vault.home()
    if chosen is None:
        return self._json({"error": i18n.t("server.error.no-home")}, 409)
    home = str(chosen)
    act = str(ask.body.get("act") or "")
    if act == "dismiss":
        newborn.clear_proposal(home)
        return self._json({"dismissed": True})
    if act not in ("create", "draft"):
        return self._json({"error": i18n.t("server.error.what-exactly")}, 400)
    entry = ask.body.get("entry")
    if not isinstance(entry, dict):
        return self._json({"error": i18n.t("server.error.no-data")}, 400)
    # The per-turn note rides the engine's command line: the page never writes it (newborn.create does).
    entry = {k: v for k, v in entry.items() if k != "note"}
    known = {i: vars(m) for i, m in hub.minions.items()}
    # An engine name nothing knows is refused here: it was written into the registry as it came,
    # and it is also asked for below, outside the try -- a crash, not a 400.
    try:
        engine = drivers.get(entry.get("driver") or None).name
    except ValueError:
        return self._json({"error": i18n.t("server.newborn.error.driver")}, 400)
    # Born with no model named: the engine's own everyday one, not the CLI's default.
    if not str(entry.get("model") or "").strip():
        picked = newborn.default_model(engine, hub.models_view().get(engine))
        if picked:
            entry = {**entry, "model": picked}
    # The whole birth under the family gate, through to its grant: a watcher tick in
    # the middle saw the folder before the agent and offered it as "found in your home", or reloaded
    # the family before the grant and handed it back holding nothing.
    with hub.family_gate:
        return _born(self, hub, home, entry, known, act)


def _born(self, hub, home, entry, known, act):
    try:
        made = newborn.create(home, entry, known, draft=act == "draft")
    except ValueError as why:
        return self._json({"error": str(why)}, 400)
    except OSError as why:
        return self._json({"error": uploads.plain(why, i18n.t("server.files.error.write"))}, 500)
    plant_tracks(hub.convos, made["id"], made.pop("tracks", None))
    # Straight away rather than waiting for the watcher: the user pressed a
    # button and the face should be in the row before the user looks up.
    hub._load_family()
    # What it was designed with, written where grants are kept: the births file is not believed
    # about tools when it is read back (hub.keep_birth_grant).
    hub.keep_birth_grant(made["id"], made.get("allowed_tools") or [], made.get("add_dirs") or [])
    hub.publish("family", added=[made["id"]])
    return self._json(made)


def _api_keys(self, ask: Ask) -> None:
    # Which voice services have the user's key: yes or no for each, and never the key.
    try:
        return self._json({"held": keystore.held()})
    except keystore.KeyStoreError:
        return self._json({"error": "the key store could not be read"}, 500)

def _api_keys_set(self, ask: Ask) -> None:
    # {"service", "key"} keeps the key in Windows' store; {"service", "forget": true} removes it.
    # The answer is the same yes-or-no list: a key goes in and nothing of it comes back out, and a
    # refusal names what was wrong with it without repeating it.
    service = str(ask.body.get("service") or "")
    if service not in keystore.SERVICES:
        return self._json({"error": "unknown service"}, 400)
    try:
        if ask.body.get("forget"):
            keystore.forget(service)
        else:
            keystore.put(service, str(ask.body.get("key") or ""))
        return self._json({"held": keystore.held()})
    except keystore.KeyStoreError as why:
        return self._json({"error": str(why)}, 400)


def _api_hermes(self, ask: Ask) -> None:
    # The preview: what a Hermes folder holds and what would come over. Reads only. No folder
    # named means the place Hermes uses by default.
    folder = ask.at("folder") or str(hermes_import.default_folder())
    seen = hermes_import.look(folder)
    if not seen.get("found"):
        return self._json({"found": False, "folder": folder, "error": i18n.t(seen["error"])})
    return self._json({**seen, "folder": folder})

def _api_hermes_bring(self, ask: Ask) -> None:
    # {"pick": true} opens the folder dialog. Otherwise: bring what the preview's ticks say --
    # {"folder", "soul", "memory", "name", "skills": [...]}. An agent made here is made by the one
    # function that makes agents, and gets what a born one gets.
    if ask.body.get("pick"):
        picked = homefolder.pick()
        return self._json({"picked": str(picked) if picked else ""})
    chosen = vault.home()
    if chosen is None:
        return self._json({"error": i18n.t("server.error.no-home")}, 409)
    known = {i: vars(m) for i, m in hub.minions.items()}
    engine = drivers.get(None).name
    wanted = {"soul": bool(ask.body.get("soul")), "memory": bool(ask.body.get("memory")),
              "name": str(ask.body.get("name") or ""),
              "skills": ask.body.get("skills") if isinstance(ask.body.get("skills"), list) else [],
              "entry": {"model": newborn.default_model(engine, hub.models_view().get(engine)) or ""}}
    folder = str(ask.body.get("folder") or "") or str(hermes_import.default_folder())
    try:
        done = hermes_import.carry(folder, str(chosen), wanted, known, newborn.create)
    except ValueError as why:
        said = str(why)
        return self._json({"error": i18n.t(said) if said.startswith("server.hermes.") else said}, 400)
    except OSError as why:
        return self._json({"error": uploads.plain(why, i18n.t("server.files.error.write"))}, 500)
    made = done.get("agent")
    if made:
        hub._load_family()
        hub.keep_birth_grant(made["id"], made.get("allowed_tools") or [], made.get("add_dirs") or [])
        hub.publish("family", added=[made["id"]])
        done["agent"] = {"id": made["id"], "name": made["name"]}
    return self._json(done)


#: Added to the core's tables by the Panel (server._with_edition). Same Route as before each.
ROUTES: dict[str, dict[str, Route]] = {
    "GET": {
        "/api/skills": Route(_api_skills),
        "/api/skills-official": Route(_api_official_skills),
        "/api/skill": Route(_api_skill),
        "/api/connectors": Route(_api_connectors),
        "/api/connectors-search": Route(_api_connector_search),
        "/api/connector-icon": Route(_api_connector_icon),
        "/api/plugins": Route(_api_plugins),
        "/api/proposal": Route(_api_proposal),
        "/api/newborn-blank": Route(_api_newborn_blank),
        "/api/home": Route(_api_home),
        "/api/keys": Route(_api_keys),
        "/api/hermes": Route(_api_hermes),
        "/api/charts": Route(_api_charts, minion=True),
        "/api/profile": Route(_api_profile, minion=True),
    },
    "POST": {
        "/api/skills": Route(_api_give_skill),
        "/api/skill-open": Route(_api_skill_open),
        "/api/skills-github": Route(_api_github_skills),
        "/api/connectors": Route(_api_give_connector),
        "/api/plugins": Route(_api_give_plugin),
        "/api/connectors-local": Route(_api_check_local),
        "/api/newborn": Route(_api_newborn),
        "/api/charts": Route(_api_charts_pin, minion=True),
        "/api/profile": Route(_api_profile_set, minion=True),
        "/api/conceive": Route(_api_conceive),
        "/api/home": Route(_api_home_set),
        "/api/keys": Route(_api_keys_set),
        "/api/hermes": Route(_api_hermes_bring),
    },
}

for method, additions in routes_eye.ROUTES.items():
    ROUTES[method].update(additions)
