"""Checks the published data on its own: every game is accounted for, every count adds up, and every leaderboard's
ratings come out of the published games again, fitted by a solver written here (not the one that made them).

    uv run python scripts/verify_audit.py [data dir]      (default: site/src/data)

Reads only the export: outcomes.json, matches/, retracted/, reasoning/, models.json and meta.json. Exits 1 and lists
what failed if anything doesn't check out. Also reports, without failing: each board refitted with another anchor
(ranks must not move) and refitted on language models' games alone. From c6 it recomputes each model's thinking tag
from the match files' attempt records and the exploratory refit without the tagged models (failing on a mismatch)."""

from __future__ import annotations

import json
import math
import sys
from collections import Counter
from pathlib import Path

DATA = Path(sys.argv[1] if len(sys.argv) > 1 else "site/src/data")
TOLERANCE = 0.1  # Elo points between a published rating and its refit
failures: list[str] = []


def check(ok: bool, message: str) -> None:
    if not ok:
        failures.append(message)


def read(name: str):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def bradley_terry(games, prior_draws=1.0, iterations=20000):
    """Strengths by the minorise-maximise iteration (Hunter 2004), with `prior_draws` virtual draws per player
    against a fixed opponent of strength 1: games are (player a, player b, a's score). The method differs from the
    site's (Newton's) on purpose; the maximum is the same."""
    players = sorted({p for a, b, _ in games for p in (a, b)})
    won = {p: prior_draws / 2 for p in players}
    met = {p: Counter() for p in players}
    for a, b, score in games:
        won[a] += score
        won[b] += 1 - score
        met[a][b] += 1
        met[b][a] += 1
    s = {p: 1.0 for p in players}
    for _ in range(iterations):
        new = {p: won[p] / (sum(n / (s[p] + s[q]) for q, n in met[p].items()) + prior_draws / (s[p] + 1)) for p in players}
        change = max(abs(math.log(new[p] / s[p])) for p in players)
        s = new
        if change < 1e-12:
            break
    return s


def connected(anchor, games):
    links = {}
    for a, b, _ in games:
        links.setdefault(a, set()).add(b)
        links.setdefault(b, set()).add(a)
    seen, todo = {anchor}, [anchor]
    while todo:
        for q in links.get(todo.pop(), ()):
            if q not in seen:
                seen.add(q)
                todo.append(q)
    return seen


def elo(strengths, anchor, rating):
    return {p: rating + 400 / math.log(10) * math.log(v / strengths[anchor]) for p, v in strengths.items()}


def fit(games, anchor, rating):
    if anchor not in {p for g in games for p in g[:2]}:
        return {}
    ranked = connected(anchor, games)
    return elo(bradley_terry([g for g in games if g[0] in ranked and g[1] in ranked]), anchor, rating)


def spearman(x, y):
    keys = sorted(set(x) & set(y))
    if len(keys) < 3:
        return None
    rank = lambda d: {k: i for i, k in enumerate(sorted(keys, key=lambda k: d[k]))}
    rx, ry = rank(x), rank(y)
    n = len(keys)
    return 1 - 6 * sum((rx[k] - ry[k]) ** 2 for k in keys) / (n * (n * n - 1))


meta, models, ledger = read("meta.json"), read("models.json"), read("outcomes.json")
by_id = {row["id"]: row for row in ledger}
check(len(by_id) == len(ledger), f"outcomes.json lists {len(ledger) - len(by_id)} game(s) twice")

# 1. Every match file has its line in the ledger, with the same status, and the other way round; every reasoning
#    trace a record counts is in its reasoning file
files = {}
for sub in ("matches", "retracted"):
    for path in sorted((DATA / sub).glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        files[record["id"]] = record
        row = by_id.get(record["id"])
        check(row is not None, f"{sub}/{path.name} has no line in outcomes.json")
        if row:
            check(row["status"] == record["status"], f"{record['id']}: status {record['status']} in its file, {row['status']} in the ledger")
            check(row["winner_role"] == record["winner_role"], f"{record['id']}: the winner differs between its file and the ledger")
        traces_file = DATA / "reasoning" / f"{record['id']}.json"
        traces = json.loads(traces_file.read_text(encoding="utf-8")) if traces_file.exists() else {}
        check(len(traces) == record.get("reasoning_traces", 0),
              f"{record['id']}: {record.get('reasoning_traces', 0)} reasoning traces counted, {len(traces)} in its reasoning file")
        check(all(0 <= int(k) < len(record["decisions"]) for k in traces), f"{record['id']}: a trace points past its decisions")
for game_id in by_id:
    check(game_id in files, f"outcomes.json lists {game_id}, which has no match file")
orphan_traces = [p.stem for p in (DATA / "reasoning").glob("*.json") if p.stem not in files] if (DATA / "reasoning").exists() else []
check(not orphan_traces, f"{len(orphan_traces)} reasoning file(s) belong to no game, e.g. {orphan_traces[:2]}")

# 2. The counts meta.json publishes
status = Counter(row["status"] for row in ledger)
check(status["rated"] == meta["rated_matches"], f"{status['rated']} rated games in the ledger, meta says {meta['rated_matches']}")
check(status["void"] == meta["void_matches"], f"{status['void']} void games in the ledger, meta says {meta['void_matches']}")
excluded = status["excluded_rules"] + status["excluded_settings"] + status["excluded_withdrawn"]
check(excluded == meta["excluded_matches"], f"{excluded} excluded games in the ledger, meta says {meta['excluded_matches']}")
check(status["retracted"] == meta["retracted_matches"], f"{status['retracted']} retracted in the ledger, meta says {meta['retracted_matches']}")

# 3. Every board: its rated games, each model's record, and its ratings refitted here
kinds = {m["config_id"]: m["type"] for m in models}
print(f"{len(ledger)} games: " + ", ".join(f"{n} {s}" for s, n in sorted(status.items())))
for board in meta["leaderboards"]:
    rows = [row for row in ledger if row["status"] == "rated" and row["version"] in board["versions"]]
    as_game = lambda row: (
        row["players"][0]["config_id"] if row["players"][0]["role"] == "p1" else row["players"][1]["config_id"],
        row["players"][1]["config_id"] if row["players"][0]["role"] == "p1" else row["players"][0]["config_id"],
        1.0 if row["winner_role"] == "p1" else 0.0 if row["winner_role"] == "p2" else 0.5)
    games = [as_game(row) for row in rows]
    two = any(row.get("match_kind") for row in rows)  # c6: two ladders, fitted apart, and Main their mean
    fits = {kind: fit([as_game(r) for r in rows if r.get("match_kind") == kind], board["anchor"],
                      meta["ladder"]["anchor_rating"]) for kind in ("own_team", "mirror")} if two else {}
    check(len(games) == board["rated_matches"], f"{board['id']}: {len(games)} rated games in the ledger, meta says {board['rated_matches']}")
    record = Counter()
    for a, b, score in games:
        record[(a, "games")] += 1
        record[(b, "games")] += 1
        record[(a, "wins")] += score == 1.0
        record[(b, "wins")] += score == 0.0
    ratings = fit(games, board["anchor"], meta["ladder"]["anchor_rating"]) if not two else {
        k: (fits["own_team"][k] + fits["mirror"][k]) / 2 for k in set(fits["own_team"]) & set(fits["mirror"])}
    worst = 0.0
    for m in models:
        entry = m["boards"].get(board["id"])
        if not entry:
            continue
        cid = m["config_id"]
        check(entry["games"] == record[(cid, "games")], f"{board['id']} {cid}: {entry['games']} games published, {record[(cid, 'games')]} in the ledger")
        check(entry["wins"] == record[(cid, "wins")], f"{board['id']} {cid}: {entry['wins']} wins published, {record[(cid, 'wins')]} in the ledger")
        if entry["rating"] is None:
            check(cid not in ratings or not entry["games"], f"{board['id']} {cid}: unrated, but connected to the anchor")
            continue
        mine = ratings.get(cid)
        check(mine is not None, f"{board['id']} {cid}: rated {entry['rating']}, but not connected to the anchor here")
        if mine is not None:
            worst = max(worst, abs(mine - entry["rating"]))
            check(abs(mine - entry["rating"]) <= TOLERANCE, f"{board['id']} {cid}: published {entry['rating']}, refit {mine:.1f}")
        # c6's two ladders: each refitted on its own games; Main is the mean of the two, and its interval (each
        # bootstrap replicate's mean) contains it and lies within the span of the two ladders' intervals
        for kind in ("mirror", "own_team") if two else ():
            published = (entry.get(kind) or {}).get("rating")
            mine_k = fits[kind].get(cid)
            if published is not None:
                check(mine_k is not None and abs(mine_k - published) <= TOLERANCE,
                      f"{board['id']} {cid}: {kind} published {published}, refit {mine_k}")
        if two and m["type"] in ("pokechamp", "max_damage", "random", "heuristic"):
            check(not entry.get("main") and not entry.get("own_team"), f"{board['id']} {cid}: a bot has a Main or Own-Team rating")
        if entry.get("main") and entry.get("mirror") and entry.get("own_team") and None not in (
                entry["mirror"]["rating"], entry["own_team"]["rating"], entry["main"]["rating"]):
            main, own, mir = entry["main"], entry["own_team"], entry["mirror"]
            mean = (mir["rating"] + own["rating"]) / 2
            check(abs(main["rating"] - mean) <= TOLERANCE, f"{board['id']} {cid}: Main {main['rating']} is not the mean {mean:.1f}")
            if None not in (main["ci_low"], main["ci_high"], own["ci_low"], mir["ci_low"], own["ci_high"], mir["ci_high"]):
                check(main["ci_low"] - TOLERANCE <= main["rating"] <= main["ci_high"] + TOLERANCE,
                      f"{board['id']} {cid}: Main's interval doesn't contain Main")
                check(min(own["ci_low"], mir["ci_low"]) - TOLERANCE <= main["ci_low"]
                      and main["ci_high"] <= max(own["ci_high"], mir["ci_high"]) + TOLERANCE,
                      f"{board['id']} {cid}: Main's interval lies outside its two ladders' intervals")

    # c6's thinking tag, recomputed from the match files: each non-forced battle attempt once, with its own reasoning
    # tokens (null: no count); then the exploratory refit without the tagged models (the anchor is never left out)
    tag_rules = next((((meta["rulesets"].get(v) or {}).get("thinking_tag")) for v in reversed(board["versions"])
                      if (meta["rulesets"].get(v) or {}).get("thinking_tag")), None)
    if tag_rules:
        line, share, least = tag_rules["line_tokens"], tag_rules["share"], tag_rules["min_attempts"]
        counted = {}  # config id -> [N, H, U, above the cap]
        for row in rows:
            record_ = files[row["id"]]
            for p in record_["players"]:
                if p.get("agent_type") != "direct_llm":
                    continue
                c = counted.setdefault(p["config_id"], [0, 0, 0, 0])
                for d in record_["decisions"]:
                    if d["role"] != p["role"] or d["source"] == "forced":
                        continue
                    for a in d.get("attempt_records", []):
                        t = a.get("reasoning_tokens")
                        c[0] += 1
                        c[1] += t is not None and t >= line
                        c[2] += t is None
                        c[3] += t is not None and t > tag_rules["cap_tokens"]

        def tag_state(n, h, u):
            if n == 0 or n == u:
                return "not reported"
            if n - u < least:
                return "too few turns"
            return "tagged" if h / n >= share else "not tagged" if (h + u) / n < share else "insufficient telemetry"

        tagged_here = sorted(k for k, (n, h, u, _) in counted.items() if tag_state(n, h, u) == "tagged")
        check(tagged_here == board.get("thinking_tagged", []),
              f"{board['id']}: tagged {tagged_here} here, {board.get('thinking_tagged', [])} published")
        for m in models:
            entry = m["boards"].get(board["id"]) or {}
            if m["config_id"] not in counted:
                continue
            n, h, u, above = counted[m["config_id"]]
            tag = entry.get("thinking_tag") or {}
            check((tag.get("state"), tag.get("attempts"), tag.get("at_or_over"), tag.get("no_count"), len(tag.get("above_cap", [])))
                  == (tag_state(n, h, u), n, h, u, above),
                  f"{board['id']} {m['config_id']}: thinking tag {tag.get('state')} ({tag.get('at_or_over')}/{tag.get('attempts')}, "
                  f"{tag.get('no_count')} without a count) published, {tag_state(n, h, u)} ({h}/{n}, {u}) here")
        out = set(tagged_here) - {board["anchor"]}
        if out and two:
            refit = {k: fit([as_game(r) for r in rows if r.get("match_kind") == k and not {as_game(r)[0], as_game(r)[1]} & out],
                            board["anchor"], meta["ladder"]["anchor_rating"]) for k in ("own_team", "mirror")}
            for m in models:
                published = (m["boards"].get(board["id"]) or {}).get("untagged_refit")
                cid = m["config_id"]
                mine_r = {"own_team": refit["own_team"].get(cid), "mirror": refit["mirror"].get(cid)}
                mine_r["main"] = ((mine_r["own_team"] + mine_r["mirror"]) / 2
                                  if None not in (mine_r["own_team"], mine_r["mirror"]) else None)
                if cid in out:
                    check(published is None, f"{board['id']} {cid}: tagged, yet in the exploratory refit")
                    continue
                for k, v in mine_r.items():
                    pub = (published or {}).get(k)
                    check((v is None) == (pub is None) and (v is None or abs(v - pub) <= TOLERANCE),
                          f"{board['id']} {cid}: exploratory refit without the tagged models, {k} published {pub}, here {v}")
            print(f"{board['id']}: thinking tag on {', '.join(tagged_here)}; exploratory refit without them checked")

    # Reported, not failed: another anchor must leave the order alone; and how language models rank among themselves
    order = sorted(ratings, key=ratings.get)
    others = [p for p in order if p != board["anchor"]]
    other = others[len(others) // 2] if others else None
    if other and two:  # Main: both ladders refitted on the other anchor, then their mean
        swapped = {k: fit([as_game(r) for r in rows if r.get("match_kind") == k], other, meta["ladder"]["anchor_rating"])
                   for k in ("own_team", "mirror")}
        swap = {k: (swapped["own_team"][k] + swapped["mirror"][k]) / 2
                for k in set(swapped["own_team"]) & set(swapped["mirror"])}
    else:
        swap = fit(games, other, meta["ladder"]["anchor_rating"]) if other else {}
    same_order = sorted(swap, key=swap.get) == order
    check(same_order, f"{board['id']}: refitting with another anchor changes the order")
    llm_games = [g for g in games if kinds.get(g[0]) == "direct_llm" and kinds.get(g[1]) == "direct_llm"]
    llm = fit(llm_games, board["anchor"], meta["ladder"]["anchor_rating"]) if kinds.get(board["anchor"]) == "direct_llm" else {}
    rho = spearman({k: v for k, v in ratings.items() if kinds.get(k) == "direct_llm"}, llm)
    print(f"{board['id']}: {len(games)} rated games, {len(ratings)} rated players, largest refit difference "
          f"{worst:.3f} Elo; another anchor keeps the order: {'yes' if same_order else 'NO'}; language models alone "
          f"({len(llm_games)} games): rank correlation with the full fit {('%.3f' % rho) if rho is not None else 'n/a'}")

if failures:
    print(f"\n{len(failures)} check(s) failed:")
    for f in failures[:50]:
        print(f"  {f}")
    sys.exit(1)
print("\nEvery check passed.")
