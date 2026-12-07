"""Random baseline player for sanity checking and calibration."""

from __future__ import annotations

import hashlib
import random
from types import SimpleNamespace
from typing import Optional
from poke_env.battle import Battle
from poke_env.player import BattleOrder

from rotomarena.agents.base import BaseBenchmarkPlayer


class RandomBenchmarkPlayer(BaseBenchmarkPlayer):
    """Random baseline player wrapping poke-env random move choice with telemetry."""

    def __init__(
        self,
        player_name: str = "RandomBot",
        battle_format: str = "gen9ou",
        team: Optional[str] = None,
        **kwargs,
    ):
        super().__init__(
            player_name=player_name,
            agent_type="random",
            battle_format=battle_format,
            team=team,
            **kwargs,
        )

    rng = random.Random(0)

    def start_match(self, match_id: str) -> None:
        """Each game's draws come from a generator seeded by its match id, so a game can be replayed choice for
        choice (poke-env's own random choice uses the process-wide generator, which parallel games share)."""
        self.rng = random.Random(int(hashlib.sha256(f"{match_id}:{self.agent_name}".encode()).hexdigest(), 16))

    def teampreview(self, battle: Battle) -> str:
        """A random order; recorded, so the site can show which ones it brought."""
        members = list(battle.team.values())
        order = list(range(len(members)))
        self.rng.shuffle(order)
        message = self.bring_order(battle, order)
        picked = [members[int(c) - 1].species for c in message.split()[1]]
        bring_n = self.pick and self.pick < len(members)
        self.record_turn_telemetry(
            battle=battle,
            chosen_order=SimpleNamespace(message=f"{message} bring={','.join(picked)}" if bring_n
                                         else f"{message} lead={picked[0]}"),
            reasoning="Randomly chosen team." if bring_n else "Randomly chosen lead.",
        )
        return message

    def choose_move(self, battle: Battle) -> BattleOrder:
        """A legal action drawn uniformly: each move (and each move with Mega Evolution or Terastallization where
        allowed), each switch."""
        options = []
        for move in battle.available_moves or []:
            options.append(self.create_order(move))
            if getattr(battle, "can_mega_evolve", False):
                options.append(self.create_order(move, mega=True))
            if getattr(battle, "can_tera", False):
                options.append(self.create_order(move, terastallize=True))
        options += [self.create_order(mon) for mon in battle.available_switches or []]
        order = self.rng.choice(options) if options else self.choose_default_order(battle)
        self.record_turn_telemetry(
            battle=battle,
            chosen_order=order,
            reasoning="Randomly sampled legal action.",
        )
        return order
