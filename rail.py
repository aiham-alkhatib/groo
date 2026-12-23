"""An agent's side panel: which pages it has. The drawing and the developer switch are
ui/rail.js; this keeps the names a card may carry and the switch itself.

A rail comes from the browser at a birth (the starter the agent was made from), so it is held to the
page names the panel knows -- anything else is dropped, never stored."""
import settings

#: The same list as ui/rail.js PAGES (tests/test_rail.py holds them together).
PAGES = ("plugins", "connectors", "skills", "work", "files", "profile")
#: Pages every agent has whatever its card says, before Files (ui/rail.js ALWAYS).
ALWAYS = ()


def checked(sent) -> list[str]:
    """The rail as it may be stored: known page names, each once, in the order sent."""
    out: list[str] = []
    for page in sent if isinstance(sent, list) else []:
        if isinstance(page, str) and page in PAGES and page not in out:
            out.append(page)
    return out


def developer() -> bool:
    """The developer mode in the settings: off unless the user turned it on."""
    return settings.section("ui").get("developer") is True


def set_developer(on: bool) -> bool:
    settings.remember("ui", "developer", bool(on))
    return bool(on)
