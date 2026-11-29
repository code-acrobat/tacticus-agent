#!/usr/bin/env python3
"""Build the browser bundle for the Pyodide-hosted reports.

Everything the witness CLIs open at runtime, mirrored at repo-root layout so
BASE = Path(__file__).parent keeps working after extraction:

    *.py, event-config.js, tacticus-drop-rates.json,
    tacticus-shop-prices.json, lres-bile.json,
    research/tacticus-planner-api/.../Data/**, research/datamine/gameconfig144.json,
    research/misc/bundle.js  (the liveEventConfig blocks home_screen_event reads)

Deliberately EXCLUDED: tacticus-player.json (roster - the visitor fetches
their own through the Worker) and .tacticus_api_key (never leaves this box).
"""
import io
import pathlib
import tarfile

BASE = pathlib.Path(__file__).resolve().parent
OUT = BASE / "dist" / "bundle.tar.gz"

# roster/credentials must never enter the bundle
FORBIDDEN = {"tacticus-player.json", ".tacticus_api_key", "swagger-ui.html"}

# home_screen_event slices its event config out of the shipped client bundle.
# The source is 7 MB of minified JS; the blocks it reads are ~6 KB, so the
# bundle carries only the blocks — same filename and path, so the tool has no
# second code path and local runs still read the real file.
BUNDLE_JS = BASE / "research" / "misc" / "bundle.js"
# The 7 MB SPA bundle is a build artifact nobody can pin a URL to, so CI cannot
# fetch it. event-config.js is those same two blocks, committed (6 KB, AGPL
# planner web-app asset) so the browser build has no unpinnable dependency.
SLIM_JS = BASE / "event-config.js"


def event_block_slice(src, tier):
    """The `liveEventConfig:{...}` block for one client tier config, verbatim.

    Same bounds home_screen_event.event_block() uses, so both agree on what
    "the block" is: end at the offers object that follows the reward track.
    """
    i = src.find(f'eventName:"{tier}"')
    if i < 0:
        return ""
    start = src.rindex("liveEventConfig:{", 0, i)   # eventName is a field of it
    end = src.find(",offers:{", i)
    return src[start:end if end > 0 else len(src)]


def slim_bundle_js():
    """(bytes, [tier,...]) of the event blocks, read from EVENTS so a third
    home-screen event ships without touching this file.

    Slices the 7 MB client bundle when research/ has it, else falls back to the
    committed event-config.js — which is already the two blocks, so it only has
    to contain them.
    """
    import home_screen_event
    tiers = [v["tier"] for v in home_screen_event.EVENTS.values()]
    if BUNDLE_JS.exists():
        src = BUNDLE_JS.read_text(encoding="utf8", errors="replace")
        out = "\n".join(event_block_slice(src, t) for t in tiers)
    else:
        out = SLIM_JS.read_text(encoding="utf8")
    missing = [t for t in tiers if f'eventName:"{t}"' not in out]
    assert not missing, f"tier config not found in {BUNDLE_JS.name}/{SLIM_JS.name}: {missing}"
    return out.encode("utf8"), tiers


def members():
    for p in sorted(BASE.glob("*.py")):
        if p.name not in FORBIDDEN:
            yield p
    for name in ("tacticus-drop-rates.json", "tacticus-shop-prices.json",
                 "lres-bile.json"):
        yield BASE / name
    data = (BASE / "research" / "tacticus-planner-api" / "src" /
            "TacticusPlanner.GameCatalog.Compiler" / "Data")
    yield from sorted(data.rglob("*"))
    yield BASE / "research" / "datamine" / "gameconfig144.json"


def main():
    OUT.parent.mkdir(exist_ok=True)
    files = [p for p in members() if p.is_file()]
    slim, tiers = slim_bundle_js()
    arc = str(BUNDLE_JS.relative_to(BASE))
    with tarfile.open(OUT, "w:gz") as tf:
        for p in files:
            tf.add(p, arcname=str(p.relative_to(BASE)))
        info = tarfile.TarInfo(arc)
        info.size = len(slim)
        tf.addfile(info, io.BytesIO(slim))
    # self-check: no forbidden name inside, extraction set is complete
    with tarfile.open(OUT, "r:gz") as tf:
        names = tf.getnames()
        assert tf.extractfile(arc).read() == slim
    bad = [n for n in names if pathlib.Path(n).name in FORBIDDEN]
    assert not bad, f"forbidden files leaked: {bad}"
    assert "research/datamine/gameconfig144.json" in names
    assert "lres-bile.json" in names, "LRES snapshot missing - lres_report dies in-browser"
    assert arc in names, "slim bundle.js missing - home_screen_event dies in-browser"
    assert any(n.startswith("research/tacticus-planner-api/") for n in names), (
        "planner Data missing - research/ not fetched?")
    # the raw datamine is what the witnesses open at runtime; a stale
    # PLANNER_SHA ships a pre-restructure layout that dies in-browser.
    import home_screen_event
    raw = str(home_screen_event.DATA.relative_to(BASE) / "datamine" / "raw")
    assert any(n.startswith(raw + "/") for n in names), (
        f"{raw} missing - is PLANNER_SHA in pages.yml pre-restructure?")
    assert any(n.endswith("rank_up_report.py") for n in names)
    print(f"{OUT}: {OUT.stat().st_size / 1e6:.1f} MB gz, {len(names)} files, "
          f"bundle.js {len(slim) / 1e3:.0f} KB ({len(tiers)} events: {', '.join(tiers)})")


if __name__ == "__main__":
    main()
