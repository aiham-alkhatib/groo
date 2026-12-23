"""Keep model selections in their provider namespace."""
import re


#: A variant the engine hangs on a model id in square brackets -- `opus[1m]`, `claude-fable-5-1[1m]`
#: (Opus 5.5 "with 1M context", as Claude Code's own list gives it; models-last.json).
#: The hub already reads it that way (hub._levels, hub._locked_model: `row["value"] + "["`); this
#: check did not, so the picker offered `opus[1m]` and the server refused it as "not Claude's" --

VARIANT = re.compile(r'\[[A-Za-z0-9]+\]$')


def bare(model):
    """`model` without the engine's bracketed variant: opus[1m] -> opus."""
    return VARIANT.sub('', model) if isinstance(model, str) else model


def compatible(driver, model):
    if not isinstance(model, str):
        return False
    if not model:
        return True
    if driver == 'claude':
        plain = bare(model)
        return plain.startswith('claude-') or plain in {'opus', 'sonnet', 'haiku'}
    if driver == 'codex':
        return bool(re.fullmatch(r'(?:gpt-|o[1-9](?:-|$))[A-Za-z0-9._-]*', model))
    if driver == 'antigravity':
        # As `agy models` listed them on a paid plan, gemini-3.8-flash-high, claude-sonnet-4-6, gpt-oss-120b-medium...
        return bool(re.fullmatch(r'(?:gemini|claude|gpt-oss)-[a-z0-9][a-z0-9.-]*', model))
    return False


def selected(driver, legacy, models):
    value = models.get(driver, legacy) if isinstance(models, dict) else legacy
    return value if compatible(driver, value) else ''


#: Every thinking level either engine has named, measured Claude's bundled CLI takes
#: `--effort low|medium|high|xhigh|max` (its own --help), and Codex's `model/list` names the same
#: five plus "ultra". A closed set on purpose: the value lands on a command line, and the locked
#: session's allow list checks it against this and nothing wider. A new level is one word here.
EFFORTS = ("minimal", "low", "medium", "high", "xhigh", "max", "ultra")


def effort_ok(level):
    """Empty means the engine's own default; anything else must be a level we know by name."""
    return level == "" or level in EFFORTS


def effort_for(driver, efforts):
    """The level stored for this engine, or '' -- per engine, like the model, because the two
    engines' lists are not the same list ("ultra" is Codex's alone)."""
    value = efforts.get(driver, "") if isinstance(efforts, dict) else ""
    return value if isinstance(value, str) and effort_ok(value) else ""
