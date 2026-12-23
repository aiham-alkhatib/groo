r"""Layer two: a card for every ready-made minion.

A card per template lists the skills it needs, the plugins it needs, the advised model on Codex
and on Claude, the effort, and connectors as suggestions. Each card rests on a detailed study.

THE FOUR CONDITIONS, and where each one is enforced here:

  1. A LEVEL, NOT A MODEL NAME (`LEVELS`). Models come from the engine and retire; a card
     that names one is stale on the day a new one lands. The program turns the level into the
     newest model of that tier at creation time.
  2. TWO SIDES, CLAUDE AND CODEX (`ENGINES`). Their plugins and connectors are not the same.
  3. "ACCURATE" IS MEASURED. A card carries 3-5 test tasks from its field and stays a `draft` until
     they have been run on a minion built from it. Every claim carries a source and a date.
  4. A CARD POINTS ONLY AT A CHECKED SKILL. `skills` must be in the index with status `ok`. A skill
     the minion would want but that carries a program, or waits for the user's review, goes to
     `skills_later` with the index's own verdict -- written down, not installed.

A SKILL THAT CARRIES PROGRAMS (official source only) makes the card say so:
`needs` holds "commands", because its programs run only on a minion that may run commands -- the
programmer's plan, or their own machine. So such a card is offered on the programmer's plan alone
(`plans_for`) -- not to a free or ordinary minion with half its skill. The generated
index no longer repeats this: the open program has no plans, and nothing reads them from it.

Cards are JSON under catalog/cards/, one file each. `python model_cards.py` checks every card and
writes the generated index (catalog/cards-index.json); `--vault-copy FILE` also writes a readable
page. It returns 1 when any card breaks a rule -- the guard.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

import model_choices
import model_list
import skill_check
import skill_catalog
import instance

ROOT = Path(__file__).resolve().parent
CARDS = ROOT / "catalog" / "cards"
CARDS_INDEX = ROOT / "catalog" / "cards-index.json"

LEVELS = ("strong", "balanced", "fast")
ENGINES = ("claude", "codex")
STATUSES = ("draft", "tested")
ID = re.compile(r"^[a-z][a-z0-9-]{1,40}$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TESTS = (3, 5)
NEEDS = ("commands",)
SETUP_ID = re.compile(r"^[a-z][a-z_]{1,40}$")

#: The plans: free, three ordinary subscriptions, and the programmer's plan -- each
#: its own plan. Ids only; prices and names live with the plans, not here.
PLANS = ("free", "plan10", "plan20", "plan50", "developer")
#: A card that needs anything outside the lock (commands, and with them its skills' programs) is
#: offered on the programmer's plan alone. A connector leaves the lock too, so it is
#: suggested there alone.
UNLOCKED_PLANS = ("developer",)

#: Which model family each level means, per engine. Read off the engines' own lists: Claude -- Opus "best for everyday, complex tasks", Sonnet "efficient for routine
#: tasks", Haiku "fastest"; Codex -- Astra "frontier intelligence", Sol "workhorse... everyday work",
#: Luna "fast and affordable". Fable is not "strong": on most plans it is paid from usage credits
#: (model_list.CREDIT_FAMILIES), and a card must not walk a customer into a bill.
#: Claude has no Haiku level. Measured on the service calls, warm cache: Sonnet 5
#: 4.4 s / $0.0043 against Haiku 4.5 8.9 s / $0.0077. So "fast" on Claude is Sonnet too.
FAMILIES = {"claude": {"strong": "opus", "balanced": "sonnet", "fast": "sonnet"},
            "codex": {"strong": "astra", "balanced": "sol", "fast": "luna"}}


def problems(card: dict[str, Any], index: dict[str, dict[str, Any]], name: str = "") -> list[str]:
    """Every rule this card breaks, in words. Empty means it may be listed."""
    out: list[str] = []
    cid = card.get("id")
    if not isinstance(cid, str) or not ID.match(cid):
        out.append("id must be lower-case latin letters, digits and dashes")
    elif name and name != cid:
        out.append(f"the file is named {name}, the card says {cid}")
    for field in ("name", "purpose"):
        said = card.get(field)
        if not (isinstance(said, dict) and str(said.get("en") or "").strip() and str(said.get("ar") or "").strip()):
            out.append(f"{field} needs both en and ar")
    if card.get("status") not in STATUSES:
        out.append(f"status must be one of {STATUSES}")
    # The minion's briefing (English, the product's first language) and the facts creation asks for.
    if "instructions" in card and not (isinstance(card["instructions"], str) and card["instructions"].strip()):
        out.append("instructions must be text")
    for ask in card.get("setup") or []:
        if not (isinstance(ask, dict) and SETUP_ID.match(str(ask.get("id") or ""))
                and str(ask.get("en") or "").strip() and str(ask.get("ar") or "").strip()):
            out.append(f"setup {ask!r} needs a snake_case id, en and ar")

    needs = card.get("needs") or []
    for sid in card.get("skills") or []:
        entry = index.get(sid)
        if entry is None:
            out.append(f"skill {sid} is not in the index")
        elif entry["check"]["status"] != skill_check.OK:
            out.append(f"skill {sid} is {entry['check']['status']} in the index -- it belongs in skills_later")
        elif entry["check"].get("programs") and "commands" not in needs:
            out.append(f"skill {sid} carries programs -- the card must list \"commands\" under needs")
    for need in needs:
        if need not in NEEDS:
            out.append(f"unknown need {need!r}")
    for later in card.get("skills_later") or []:
        sid = (later or {}).get("id")
        entry = index.get(sid)
        if entry is None:
            out.append(f"skill_later {sid} is not in the index")
        elif entry["check"]["status"] == skill_check.OK:
            out.append(f"skill_later {sid} passed the check -- it belongs in skills")
        elif (later or {}).get("why") != entry["check"]["status"]:
            out.append(f"skill_later {sid} says {later.get('why')}, the index says {entry['check']['status']}")

    engines = card.get("engines") or {}
    for engine in ENGINES:
        side = engines.get(engine)
        if not isinstance(side, dict):
            out.append(f"no {engine} side")
            continue
        if side.get("level") not in LEVELS:
            out.append(f"{engine}: level must be one of {LEVELS}")
        if not side.get("effort") or not model_choices.effort_ok(side.get("effort")):
            out.append(f"{engine}: effort {side.get('effort')!r} is not a known level")
        if not isinstance(side.get("plugins"), list):
            out.append(f"{engine}: plugins must be a list (empty is an answer)")
        if engine == "codex" and side.get("plugins"):
            # plugin_store: Codex has no per-session way that has been checked.
            out.append("codex: no plugins until Codex has a checked way to load them per minion")
    for extra in set(engines) - set(ENGINES):
        out.append(f"unknown engine {extra}")

    for connector in card.get("connectors") or []:
        if not (isinstance(connector, dict) and connector.get("name") and connector.get("source")):
            out.append("each connector needs a name and a source")

    tests = card.get("tests") or []
    if not TESTS[0] <= len(tests) <= TESTS[1]:
        out.append(f"{len(tests)} test tasks -- a card needs {TESTS[0]} to {TESTS[1]}")
    for test in tests:
        if not (isinstance(test, dict) and str(test.get("task") or "").strip() and str(test.get("pass_if") or "").strip()):
            out.append("each test needs a task and what passing looks like")

    # A source backs a claim about something outside the card: a skill, a plugin, a connector. A card
    # that names none of them (the factory's plain cards) claims nothing to back -- and a source
    # written only to satisfy this line would be the guess the rule is against.
    sources = card.get("sources") or []
    outside = (card.get("skills") or card.get("skills_later") or card.get("connectors")
               or any((card.get("engines") or {}).get(engine, {}).get("plugins") for engine in ENGINES))
    if not sources and outside:
        out.append("no sources -- a card without them is a guess")
    for source in sources:
        if not (isinstance(source, dict) and source.get("claim") and source.get("url")
                and DATE.match(str(source.get("checked") or ""))):
            out.append("each source needs a claim, a url and the date it was checked")
    keys = card.get("answer_keys")
    if keys is not None and not in_card_tests(keys):
        out.append("answer_keys must name an existing file under catalog/card-tests/")
    if card.get("status") == "tested":
        runs = card.get("tested_on")
        if not runs:
            out.append("tested, but no record of the run")
        elif not isinstance(runs, list):
            out.append("tested_on must be a list of the setups the tests passed on")
        else:
            out += [f"tested_on: {said}" for run in runs
                    for said in (setup_problems(run) or approval_problems(card, run))]
    return out


CARD_TESTS = ROOT / "catalog" / "card-tests"


def in_card_tests(rel: Any) -> bool:
    """`rel` names an existing file that is really inside catalog/card-tests/ once resolved -- not
    one that only starts with the folder's name. A bare prefix + is_file check accepts
    `catalog/card-tests/../../model_cards.py`. Resolving follows links too, so a link
    in the folder that points outside it is outside."""
    if not isinstance(rel, str) or not rel.startswith("catalog/card-tests/") or "\\" in rel:
        return False
    try:
        path = (ROOT / rel).resolve(strict=True)
        path.relative_to(CARD_TESTS.resolve(strict=True))
    except (OSError, ValueError):
        return False
    return path.is_file()


#: The SHAPE of each engine's model ids, as their own lists give them (models-last.json,
#: claude-opus-5-5 · claude-haiku-4-5-20251001 · gpt-6-astra · gpt-5.6-sol · gpt-5.5). A shape, not a
#: proof: a mere "has a digit" rule would pass `invented-123-latest`. What this
#: holds is the engine's pattern, a version number, and no alias -- a family name ("opus") or a moving
#: word ("latest") would let a setup pass for a model its tests never ran on. Whether the id is one the
#: engine really serves is the approval record's job, not a pattern's.
MODEL_IDS = {"claude": re.compile(r"^claude-[a-z]+-\d+(?:-\d+)*$"),
             "codex": re.compile(r"^gpt-\d+(?:\.\d+)*(?:-[a-z]+)?$")}
MOVING = ("latest", "preview", "current", "default", "stable")


def setup_problems(run: Any) -> list[str]:
    """What is wrong with one setup a card's tests passed on (card_ceiling.py reads these as the
    ceiling of a minion made from the card). Empty means it is well formed.

    Every field is exact -- engine, a pinned model, a named level, the tools -- because approval
    belongs to the setup, and the date and the report make it traceable.

    The shape only. Whether the report really holds passing results for this card and this setup is
    `approval_problems`, which needs the card as well."""
    if not isinstance(run, dict):
        return ["a setup must be an object"]
    out = []
    if run.get("engine") not in ENGINES:
        out.append(f"engine must be one of {ENGINES}")
    model, shape = run.get("model"), MODEL_IDS.get(run.get("engine"))
    if not (isinstance(model, str) and shape and shape.match(model)
            and not any(word in model.split("-") for word in MOVING)):
        out.append("model must be the engine's own versioned id, not a family name or a moving alias")
    if not run.get("effort") or not model_choices.effort_ok(run.get("effort")):
        out.append("effort must be a named level (the engine's default moves)")
    tools = run.get("tools")
    if not (isinstance(tools, list) and all(isinstance(t, str) and t.strip() for t in tools)):
        out.append("tools must be a list of tool names (empty is an answer)")
    if not DATE.match(str(run.get("date") or "")):
        out.append("date must be YYYY-MM-DD")
    if not in_card_tests(run.get("report")):
        out.append("report must name an existing file under catalog/card-tests/")
    return out


# ---------------------------------------------------------------- the approval record
#
# `status: tested` and a file that exists are not enough to approve a card: nothing would tie the
# file to passing results, or the results to this card as it is today. So a report
# carries two prints of the card, and a setup is approved only by results that match both:
#
# ANSWERED -- what the minion answering the tests was: the fields card_tests.note_for briefs it with,
# its engines' levels, its skills and needs, and the prompts it was asked (with the
# setup answers the prompt file gives). Changing any of it makes the old answers answers
# of another minion. Stamped once on the run; a regrade keeps it.
# JUDGED -- what the answers were judged against: the tasks and their pass conditions, the red
# lines, the number of runs, and the answer keys. Stamped on each grade, so fixing a key
# and regrading approves again without asking the minion again.
#
# WHAT IT DOES NOT BIND (said, not hidden): the test tool's own code (the account rule, the judge's
# wording) and the engine's code. A model alias is resolved from the engine's saved list at run time;
# if that list was stale, the recorded id can be wrong -- the record is as good as that list.

ANSWERED_FIELDS = ("id", "name", "purpose", "instructions", "setup", "skills", "needs", "engines",
                   "connectors")
JUDGED_FIELDS = ("tests", "red_lines", "runs")


def _digest(value: Any) -> str:
    text = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _card_tests_file(rel: Any) -> Any:
    """A file under catalog/card-tests/, parsed when it is JSON; None when it is not there."""
    if not in_card_tests(rel):
        return None
    text = (ROOT / rel).read_text(encoding="utf-8")
    try:
        return json.loads(text)
    except ValueError:
        return text


def prompts_file(card: dict[str, Any]) -> str:
    return f"catalog/card-tests/{card.get('id')}.prompts.json"


def answered_print(card: dict[str, Any]) -> str:
    return _digest({"card": {k: card.get(k) for k in ANSWERED_FIELDS},
                    "prompts": _card_tests_file(prompts_file(card))})


def judged_print(card: dict[str, Any]) -> str:
    return _digest({"card": {k: card.get(k) for k in JUDGED_FIELDS},
                    "keys": _card_tests_file(card.get("answer_keys"))})


def approval_problems(card: dict[str, Any], run: dict[str, Any]) -> list[str]:
    """What keeps `run` (a well-formed setup, see setup_problems) from being approved for `card` by
    its report. Empty means approved: the report is this card's, its answers came from the card as it
    is today, and on exactly this engine, model and level every prompt passed in every run the card
    asks for, judged under today's tasks, red lines and keys -- with no tool the tests did not have."""
    got = _card_tests_file(run.get("report"))
    if not isinstance(got, dict):
        return ["report is not a results file"]
    out = []
    if got.get("card") != card.get("id"):
        out.append("report is about another card")
    if got.get("answered") != answered_print(card):
        out.append("report's answers came from another version of the card or its prompts")
    engine = run.get("engine")
    had = (got.get("tools") or {}).get(engine) if isinstance(got.get("tools"), dict) else None
    if not isinstance(had, list) or not set(run.get("tools") or []) <= set(had):
        out.append("tools beyond what the tests ran with")
    prompts = _card_tests_file(prompts_file(card))
    rows = prompts.get("prompts") if isinstance(prompts, dict) else None
    if not rows:
        return out + ["no test prompts for this card"]
    times = int(card.get("runs") or 1)
    judged = judged_print(card)
    mine = [r for r in got.get("results") or []
            if isinstance(r, dict) and r.get("engine") == engine and r.get("resolved") == run.get("model")
            and r.get("effort") == run.get("effort")]
    for row in rows:
        task, part = row.get("task"), row.get("part") or ""
        ran = [r for r in mine if (r.get("task"), r.get("part") or "") == (task, part)]
        passed = [r for r in ran if (r.get("grade") or {}).get("verdict") == "pass"
                  and (r.get("grade") or {}).get("judged_with") == judged]
        if len(ran) < times or len(passed) != len(ran):
            out.append(f"task {task}{part}: {len(passed)} of {max(len(ran), times)} runs passed on this "
                       f"setup under today's keys")
    return out


def load_cards(folder: Path = CARDS) -> dict[str, dict[str, Any]]:
    cards = {}
    for path in sorted(folder.glob("*.json")):
        cards[path.stem] = json.loads(path.read_text(encoding="utf-8"))
    return cards


def plans_for(card: dict[str, Any]) -> tuple[str, ...]:
    """The plans this card is offered on: every plan, or the programmer's alone when it needs
    anything outside the lock."""
    return UNLOCKED_PLANS if card.get("needs") else PLANS


def offered(cards: dict[str, dict[str, Any]], plan: str) -> list[str]:
    """The cards a customer on `plan` may create a minion from. An unknown plan gets nothing: a
    missing answer is not a key."""
    if plan not in PLANS:
        return []
    return [card["id"] for card in cards.values() if plan in plans_for(card)]


def model_for(engine: str, side: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, str]:
    """A card side's level turned into a model at creation time, from the engine's own list.

    The newest open model of the level's family; when that family has none (locked, retired, not
    listed), the next level down, and the answer says which level it used. The effort is kept only
    when that model offers it; otherwise the engine's default. {} when nothing
    fits: the caller says so instead of guessing a model."""
    levels = LEVELS[LEVELS.index(side["level"]):] if side.get("level") in LEVELS else ()
    for level in levels:
        family = FAMILIES.get(engine, {}).get(level)
        fits = [row for row in rows or []
                if row.get("newest", True) and not row.get("locked") and not row.get("upgrade")
                and family in re.findall(r"[a-z]+", str(row.get("label") or row.get("value") or "").lower())]
        if fits:
            row = max(fits, key=lambda r: model_list._family(r.get("label") or r["value"])[1])
            effort = side.get("effort", "") if side.get("effort") in (row.get("efforts") or []) else ""
            return {"model": row["value"], "effort": effort, "level": level}
    return {}


def build_index(cards: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """What the program reads to offer templates: one line per card, the card itself read on choice."""
    return {"cards": [{"id": card["id"], "name": card["name"], "purpose": card["purpose"],
                       "status": card["status"], "skills": card.get("skills") or []}
                      for card in cards.values()]}


def readable(cards: dict[str, dict[str, Any]], index: dict[str, dict[str, Any]],
             models: dict[str, list[dict[str, Any]]] | None = None) -> str:
    """A readable page -- generated, so it cannot drift from the cards. `models` is the engines'
    last lists (models-last.json), to show what each level means today."""
    lines = ["# بطاقات النماذج", "", "> مولَّدة من `catalog/cards/` بـ`model_cards.py` — ما تتعدّل بالإيد.", ""]
    for card in cards.values():
        lines += [f"## {card['name']['ar']} · {card['name']['en']} — `{card['status']}`", "",
                  card["purpose"]["ar"], ""]
        if card.get("instructions"):
            lines.append(f"**التعليمات:** {len(card['instructions'].split())} كلمة (بالبطاقة، بالإنكليزي)")
        if card.get("setup"):
            lines.append("**بتنسأل وقت الإنشاء:** " + " · ".join(ask["ar"] for ask in card["setup"]))
        lines.append("**السكيلات:** " + (", ".join(
            f"`{s}`" + (" (فيه برامج)" if index.get(s, {}).get("check", {}).get("programs") else "")
            for s in card.get("skills") or []) or "—"))
        if "commands" in (card.get("needs") or []):
            lines.append("**بدّه:** تشغيل أوامر — طلعة من القفل.")
        lines.append("**متاحة لـ:** " + ("خطة المبرمج بس 🔒 (مقفولة للمجاني والاشتراك العادي)"
                                         if plans_for(card) == UNLOCKED_PLANS else "كل الخطط"))
        later = card.get("skills_later") or []
        if later:
            lines.append("**بعدين:** " + ", ".join(f"`{x['id']}` ({x['why']})" for x in later))
        for engine in ENGINES:
            side = card["engines"][engine]
            plugins = ", ".join(side.get("plugins") or []) or "—"
            today = model_for(engine, side, (models or {}).get(engine) or [])
            now = (f" · اليوم: `{today['model']}`" + (f" (نزل لمستوى `{today['level']}`)" if today["level"] != side["level"] else "")
                   if today else "")
            lines.append(f"**{engine}:** مستوى `{side['level']}` · إيفورت `{side['effort']}` · بلاغينز {plugins}{now}")
        for connector in card.get("connectors") or []:
            lines.append(f"**كونيكتور مقترح (خطة المبرمج بس):** {connector['name']} — {connector.get('why', '')}")
        lines += ["", "**مهام الاختبار:**"] + [f"{n}. {t['task']} ← {t['pass_if']}" for n, t in
                                               enumerate(card.get("tests") or [], 1)]
        if card.get("runs"):
            lines.append(f"_كل مهمة بتنشغّل {card['runs']} مرات، والنجاح لازم بالكل._")
        if card.get("red_lines"):
            lines += ["", "**خطوط حمرا (وحدة = البطاقة سقطت):**"] + [f"- {r}" for r in card["red_lines"]]
        for note in card.get("notes") or []:
            lines.append(f"> {note}")
        lines += ["", "**المصادر:**"] + [f"- {s['claim']} — {s['url']} ({s['checked']})" for s in card.get("sources") or []]
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    index = skill_catalog.by_id(skill_catalog.load())
    cards = load_cards()
    broken = {name: problems(card, index, name) for name, card in cards.items()}
    broken = {name: said for name, said in broken.items() if said}
    for name, said in broken.items():
        for line in said:
            print(f"✗ {name}: {line}")
    if broken:
        return 1
    CARDS_INDEX.write_text(json.dumps(build_index(cards), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if "--vault-copy" in argv:
        target = Path(argv[argv.index("--vault-copy") + 1])
        try:
            models = json.loads((instance.state_dir() / "models-last.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            models = {}
        target.write_text(readable(cards, index, models), encoding="utf-8")
    print(f"✓ {len(cards)} cards")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
