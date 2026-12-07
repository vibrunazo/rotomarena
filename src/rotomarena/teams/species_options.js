// Prints {species name: {name, types, abilities, moves, items, megas}} as JSON: what each Pokémon may have in the format,
// read from the local Showdown (run with cwd = its directory). Drafting stage 2 gives these to the model for the six
// Pokémon it picked (decision models choose from them): the rules for those six, not advice.
//
// Abilities and items are tested on a witness set: a whole legal set for the species with only that option changed,
// cloned for each test (validateSet changes the set it is given). So an option the format refuses through another
// rule is not offered: Battle Bond turns Greninja into Greninja-Bond, which Flat Rules bans, though no rule bans the
// ability itself. Items held by one species only (Light Ball) and Mega Stones are offered to their own species alone.
// megas: each Mega Evolution the species can reach in the format, with its stone, types, base stats and ability.
// Usage: node species_options.js <format> "Greninja" "Lucario" ...
'use strict';
const path = require('path');
const {Dex, TeamValidator} = require(path.join(process.cwd(), 'dist', 'sim'));

const formatId = process.argv[2] || 'gen9ou';
const format = Dex.formats.get(formatId);
const dex = Dex.forFormat(format);
const validator = TeamValidator.get(formatId);
const ruleTable = Dex.formats.getRuleTable(format);
const champions = dex.currentMod.startsWith('champions');
const level = champions ? 50 : 100;
const moves = dex.moves.all().filter((m) => !m.isNonstandard);
const items = dex.items.all().filter((i) => !i.isNonstandard && !ruleTable.has(`-item:${i.id}`));
const SOME_EVS = {hp: 4, atk: 0, def: 0, spa: 0, spd: 0, spe: 0};  // a set with none is refused as a likely mistake
const IVS = {hp: 31, atk: 31, def: 31, spa: 31, spd: 31, spe: 31};
const problems = (set) => validator.validateSet(JSON.parse(JSON.stringify(set)), {}) || [];
// a species' own items: no item locked to other species, and no other species' Mega Stone
const ownItem = (item, species) => !(item.itemUser || []).length || item.itemUser.includes(species.name) ||
  item.itemUser.includes(species.baseSpecies);

const out = {};
for (const name of process.argv.slice(3)) {
  const species = dex.species.get(name);
  if (!species.exists) { out[name] = null; continue; }
  const learnable = moves.filter((m) => !validator.checkCanLearn(m, species) && !ruleTable.has(`-move:${m.id}`))
    .map((m) => m.name).sort();
  const witness = {
    name: species.name, species: species.name, item: '', ability: Object.values(species.abilities)[0],
    moves: [], nature: 'Serious', gender: '', level, evs: {...SOME_EVS}, ivs: {...IVS},
  };
  // Moves too: "can learn" passes some moves the format's game doesn't have (Absorb in Champions), which the validator
  // then refuses. Each move alone on the witness set; the first legal one stays on it for the other tests.
  const legalMoves = learnable.filter((m) => !problems({...witness, moves: [m]}).length);
  witness.moves = legalMoves.slice(0, 1);
  const abilities = [...new Set(Object.values(species.abilities))]
    .filter((a) => !ruleTable.has(`-ability:${dex.abilities.get(a).id}`) && !problems({...witness, ability: a}).length);
  if (abilities.length) witness.ability = abilities[0];
  const held = items.filter((i) => ownItem(i, species) && !problems({...witness, item: i.name}).length);
  const megas = held.filter((i) => i.megaStone).flatMap((i) => Object.entries(i.megaStone)
    .filter(([from]) => from === species.name || from === species.baseSpecies)
    .map(([, forme]) => dex.species.get(forme))
    .filter((mega) => mega.exists)
    .map((mega) => ({forme: mega.name, stone: i.name, types: mega.types, baseStats: mega.baseStats,
      ability: Object.values(mega.abilities)[0]})));
  out[name] = {
    name: species.name,
    types: species.types,
    abilities,
    moves: legalMoves,
    items: held.filter((i) => !i.megaStone).map((i) => i.name).sort(),
    megas,
  };
}
process.stdout.write(JSON.stringify(out));
