"""tools/popularity.py — how many cards will have each side? (Eric 12/9/26)

    python tools/popularity.py            build data/popularity_model.json from every locked week in data/
    python tools/popularity.py --test     leave-one-week-out check: how close the guesses come

WHY
The weekly pot is split among every 5-0 card, so of two picks with about the same cover %,
the one fewer cards have is worth more. Splash hides everyone's picks until lock, so this
guesses the crowd from how the pool has picked all season.

MODEL (a lookup table, on purpose)
Every side gets a "pull": how many picks sides like it have drawn, relative to the average side
on that week's board. Sides are grouped by league, favorite or underdog, and the market's cover %
at the pool number (the pool chases favorites, and chases value mostly when it is on a favorite).
Expected share of cards on a side = 5 picks x its pull / the sum of pulls on the whole board.
A fitted regression with team "brand" effects was tried first and tested worse than this table
(12/10/26: mean miss 3.4 points of cards vs 3.1 here; a flat guess misses 3.6).
It is a rough guide: it ranks sides well, but one-off pile-ons (Denver on 49% of cards in Wk 12)
are not predictable from these inputs.
"""
import argparse, collections, datetime, glob, json, math, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data")
MODEL = os.path.join(DATA, "popularity_model.json")
PICKS = 5
SHRINK = 8            # pseudo-sides at pull 1.0 added to every cell, so thin cells stay near average


def cell(lg, spread, cover):
    """spread = the side's own pool number (negative = favorite); cover = market P(side covers) or None."""
    if cover is None:
        band = "na"
    else:
        c = cover * 100
        band = next((l for hi, l in ((47, "<47"), (50, "47-50"), (53, "50-53"), (56, "53-56"), (60, "56-60"))
                     if c < hi), "60+")
    return f"{lg}|{'fav' if spread < 0 else 'dog'}|{band}"


def shares(model, sides):
    """sides: list of (lg, spread, cover) for EVERY side on the week's board. Expected share of cards each."""
    w = [model["pull"].get(cell(*s), 1.0) for s in sides]
    tot = sum(w) or 1.0
    return [min(0.95, PICKS * v / tot) for v in w]


def load_weeks():
    cov = json.load(open(os.path.join(DATA, "covers.json"), encoding="utf-8"))
    now = datetime.datetime.now(datetime.timezone.utc)
    weeks = {}
    for f in glob.glob(os.path.join(DATA, "wk*.json")):
        n = int(re.search(r"wk(\d+)\.json$", f).group(1))
        d = json.load(open(f, encoding="utf-8"))
        cards = [e for e in d["entries"] if e["picks"]]
        if not cards or not d.get("lockedAt"):
            continue
        if datetime.datetime.fromisoformat(d["lockedAt"].replace("Z", "+00:00")) > now:
            continue                                   # week still open: picks are incomplete
        cnt = collections.Counter((p[0], p[1]) for e in cards for p in e["picks"])
        sides = []
        for gid, g in d["games"].items():
            c = cov.get(gid)
            for is_home in (True, False):
                team = g["home"] if is_home else g["away"]
                sides.append({"team": team, "key": (g["lg"], g["hsp"] if is_home else -g["hsp"],
                                                    None if c is None else (c if is_home else 1 - c)),
                              "n": cnt.get((gid, team), 0)})
        weeks[n] = {"cards": len(cards), "sides": sides}
    return weeks


def build(weeks):
    num, den = collections.Counter(), collections.Counter()
    for w in weeks.values():
        avg = sum(s["n"] for s in w["sides"]) / len(w["sides"])
        for s in w["sides"]:
            k = cell(*s["key"])
            num[k] += s["n"] / avg
            den[k] += 1
    return {"pull": {k: round((num[k] + SHRINK) / (den[k] + SHRINK), 3) for k in sorted(den)},
            "sides": dict(den), "weeks": sorted(weeks)}


def test(weeks):
    pairs, errs, base = [], [], []
    for hold in sorted(weeks):
        m = build({k: v for k, v in weeks.items() if k != hold})
        w = weeks[hold]
        pred = shares(m, [s["key"] for s in w["sides"]])
        act = [s["n"] / w["cards"] for s in w["sides"]]
        errs += [abs(p - a) for p, a in zip(pred, act)]
        base += [abs(PICKS / len(act) - a) for a in act]
        pairs += list(zip(pred, act))
        top = sorted(zip(pred, act, w["sides"]), key=lambda t: -t[1])[:3]
        print(f"wk{hold:>2} {len(act)//2:>2} games  top sides actual/guess: " +
              ", ".join(f"{s['team']} {a*100:.0f}%/{p*100:.0f}%" for p, a, s in top))
    n = len(pairs)
    mp, ma = sum(p for p, _ in pairs) / n, sum(a for _, a in pairs) / n
    r = (sum((p - mp) * (a - ma) for p, a in pairs) /
         math.sqrt(sum((p - mp) ** 2 for p, _ in pairs) * sum((a - ma) ** 2 for _, a in pairs)))
    print(f"\nmean miss {sum(errs)/n*100:.1f} pts of cards (a flat guess misses {sum(base)/n*100:.1f}); correlation {r:.2f}")
    for lo, hi in ((0, .03), (.03, .06), (.06, .10), (.10, .20), (.20, 1)):
        b = [a for p, a in pairs if lo <= p < hi]
        if b:
            print(f"  guessed {lo*100:.0f}-{hi*100:.0f}% of cards: n={len(b):4}  actual average {sum(b)/len(b)*100:.1f}%")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    weeks = load_weeks()
    if a.test:
        return test(weeks)
    m = build(weeks)
    json.dump(m, open(MODEL, "w", encoding="utf-8"), indent=1)
    print("built from weeks", m["weeks"])
    for k, v in sorted(m["pull"].items(), key=lambda t: -t[1]):
        print(f"  {k:22} pull {v:4.2f}  ({m['sides'][k]} sides)")


if __name__ == "__main__":
    sys.exit(main())
