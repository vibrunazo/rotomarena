"""Opponent action sampling and behavior modeling for Minimax lookahead search."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Tuple
from poke_env.battle import Battle, Pokemon
from rotomarena.search.heuristics import get_type_effectiveness


@dataclass(frozen=True)
class TeamSheetEntry:
    """Immutable snapshot of one Pokémon's initial built set for symmetric mirror matches."""

    species: Optional[str]
    base_species: Optional[str]
    moves: Dict[str, Any]
    ability: Optional[str]
    item: Optional[str]
    stats: Dict[str, Any]
    max_hp: Optional[int]
    base_stats: Dict[str, Any]


def snapshot_team_sheet(team: Iterable[Pokemon]) -> List[TeamSheetEntry]:
    """Snapshot the initial built sets of `team` before battle mutations (Mega Evolution, Knock Off, consumables)."""
    out: List[TeamSheetEntry] = []
    for m in team:
        out.append(TeamSheetEntry(
            species=getattr(m, "species", None),
            base_species=getattr(m, "base_species", None) or getattr(m, "species", None),
            moves=dict(getattr(m, "moves", None) or {}),
            ability=getattr(m, "ability", None),
            item=getattr(m, "item", None),
            stats=dict(getattr(m, "stats", None) or {}),
            max_hp=getattr(m, "max_hp", None),
            base_stats=dict(getattr(m, "base_stats", None) or {}),
        ))
    return out


class _MirrorOpponent:
    """Read-only overlay of an opponent Pokémon in a mirror match using its immutable initial team-sheet snapshot.

    Preserves all live battle state from `opp` (HP, status, boosts, types, Mega base_stats/ability, fainted), while
    filling in unrevealed moves, pre-Mega ability, unrevealed item (`unknown_item` only) and pre-Mega level-50 stats.
    """

    def __init__(self, opp: Pokemon, snap: TeamSheetEntry):
        self._opp = opp
        self._snap = snap
        # poke-env's mega_evolve() updates base_stats while passing store_species=False, so compare base_stats too
        opp_base_stats = getattr(opp, "base_stats", None) or {}
        self._same_form = (
            getattr(opp, "species", None) == snap.species
            and (not snap.base_stats or not opp_base_stats or opp_base_stats == snap.base_stats)
        )

    @property
    def moves(self):
        return {**self._snap.moves, **(self._opp.moves or {})}

    @property
    def ability(self):
        return self._opp.ability or (self._snap.ability if self._same_form else None)

    @property
    def item(self):
        opp_item = getattr(self._opp, "item", None)
        # Only fill when poke-env explicitly reports the item is still unrevealed; never resurrect None/consumed items
        if opp_item == "unknown_item":
            return self._snap.item
        return opp_item

    @property
    def stats(self):
        return self._snap.stats if self._same_form and self._snap.stats else self._opp.stats

    @property
    def max_hp(self):
        return self._snap.max_hp if self._same_form and self._snap.max_hp else self._opp.max_hp

    def __getattr__(self, name: str):
        return getattr(self._opp, name)


def known_opponent(
    opp: Optional[Pokemon],
    my_team: Iterable[Pokemon],
    sheet: Optional[List[TeamSheetEntry]] = None,
) -> Optional[Pokemon]:
    """Return a read-only overlay of `opp` backed by its matching entry in `sheet` (or snapshot of `my_team`)."""
    if opp is None:
        return None
    entries = sheet if sheet is not None else snapshot_team_sheet(my_team)
    opp_species = getattr(opp, "species", None)
    snap = next((e for e in entries if e.species == opp_species), None)
    if snap is None:
        opp_base = getattr(opp, "base_species", None) or opp_species
        snap = next((e for e in entries if (e.base_species or e.species) == opp_base), None)
    return _MirrorOpponent(opp, snap) if snap is not None else opp


def sample_opponent_actions(
    battle: Battle,
    top_k: int = 3,
    open_sheet: bool = False,
    mirror_sheet: Optional[List[TeamSheetEntry]] = None,
) -> List[Tuple[str, str, float]]:
    """
    Samples candidate actions for the opponent during lookahead tree search.
    When `open_sheet` is True (symmetric mirror match), the opponent's full moveset from the shared team is known.
    
    Returns:
        List of tuples: (action_type, action_target, prior_probability)
        where action_type is 'MOVE' or 'SWITCH'.
    """
    candidates: List[Tuple[str, str, float]] = []

    raw_opp_active = battle.opponent_active_pokemon
    opp_active = (
        known_opponent(raw_opp_active, battle.team.values(), sheet=mirror_sheet)
        if open_sheet else raw_opp_active
    )
    if not opp_active:
        return [("MOVE", "default", 1.0)]

    # 1. Known opponent moves
    if opp_active.moves:
        for m_id, move in opp_active.moves.items():
            eff = 1.0
            if move.type and battle.active_pokemon:
                player_types = [t.name for t in battle.active_pokemon.types if t]
                eff = get_type_effectiveness(move.type.name, player_types)
            weight = (move.base_power or 50.0) * eff
            candidates.append(("MOVE", m_id, weight))
    else:
        # Generate representative offensive options based on opponent types
        for t in opp_active.types:
            if t:
                candidates.append(("MOVE", f"attack_{t.name.lower()}", 80.0))
        if not candidates:
            candidates.append(("MOVE", "attack_neutral", 80.0))

    # 2. Candidate switches if active opponent is at disadvantage
    opp_types = [t.name for t in opp_active.types if t]
    player_active = battle.active_pokemon
    threatened = False
    if player_active:
        for m in player_active.moves.values():
            if m.type and get_type_effectiveness(m.type.name, opp_types) >= 2.0:
                threatened = True
                break

    if threatened:
        for mon in battle.opponent_team.values():
            if mon is not raw_opp_active and mon != raw_opp_active and not mon.fainted:
                candidates.append(("SWITCH", mon.species, 40.0))

    # Sort by weight descending and normalize top_k
    candidates.sort(key=lambda x: x[2], reverse=True)
    selected = candidates[:top_k]
    total_w = sum(w for _, _, w in selected) or 1.0
    return [(act, tgt, w / total_w) for act, tgt, w in selected]
