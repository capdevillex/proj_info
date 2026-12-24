"""
Module de persistance : sauvegarde et chargement d'une partie au format JSON.

Choix du format
---------------
Nous utilisons le JSON (et non `pickle`), pour trois raisons :
    1. lisibilité : un fichier de sauvegarde est inspectable et éditable à la main ;
    2. portabilité : indépendant de la version de Python et des classes internes ;
    3. sûreté : `pickle` exécute du code arbitraire à la lecture, pas le JSON.

Astuce de conception
---------------------
La génération de la carte est purement déterministe (pilotée par une seed).
Une sauvegarde n'a donc PAS besoin de stocker les ~110 000 cellules de la carte :
il suffit de stocker les paramètres de génération (seed, dimensions, taille de
tuile). Au chargement, on régénère la carte à l'identique, puis on y replace
l'état dynamique (unités, villes, ressources, tour, brouillard de guerre).
Le fichier de sauvegarde reste ainsi très léger (quelques Ko).

Author : Victor
"""

import base64
import json
import math
import os
import random
import struct
from dataclasses import asdict
from pathlib import Path

from core.game_state import GameState, TurnPhase
from core.characters.model import Roster
from core.history import History
from core.journal import Journal
from core import memory
from core.memory import Memory
from core.occupation import Occupation
from core.placement import hop_distances
from core.relations import DiplomacyState
from core.ruins import Ruin
from core.systems.events import ActiveEvent
from core.systems.networks import network_of
from core.systems.orders import MarchOrder
from world.biome import Biome
from world.kingdom import Kingdom
from world.resources import Resource
from world.unit import Unit, UnitType, UNIT_CLASS_MAP
from world.city import City
from world.construction import CONSTRUCTION_CLASSES

# Version du format : permet de rejeter (ou migrer) une sauvegarde incompatible.
SAVE_FORMAT_VERSION = 1

# Unité retirée du jeu (voir Idees.md), que des sauvegardes antérieures contiennent encore
_OLD_MERCHANT = "MERCHANT"


def save_game(state: GameState, path: str, **label) -> dict:
    """Écrit l'état complet d'une partie dans un fichier JSON.

    Le fichier est d'abord écrit à côté, puis mis en place d'un seul coup : si le jeu est
    interrompu, l'ancienne sauvegarde reste entière.

    Args:
        state: l'état de jeu courant à sauvegarder.
        path:  chemin du fichier de sauvegarde (ex. "saves/partie1.json").
        label: ce qui décrit la sauvegarde sans faire partie de l'état (nom, date).

    Returns:
        dict: le dictionnaire effectivement sérialisé (utile pour les tests).
    """
    data = {**label, **serialize(state)}
    text = json.dumps(data, indent=2, ensure_ascii=False)
    draft = f"{path}.tmp"
    try:
        with open(draft, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(draft, path)
    finally:
        Path(draft).unlink(missing_ok=True)
    return data


def _save_rng(rng: random.Random) -> list:
    """État du hasard : sa version, ses 625 mots de 32 bits en un seul texte et son reste gaussien."""
    version, words, gauss = rng.getstate()
    packed = struct.pack(f"<{len(words)}I", *words)
    return [version, base64.b85encode(packed).decode("ascii"), gauss]


def _load_rng(saved, seed, turn: int) -> random.Random:
    """Hasard de la partie tel qu'il a été sauvegardé.

    Les anciennes parties n'en ont pas : le leur part de la graine de la carte et du tour, si
    bien qu'il ne recommence pas au premier tour et reste le même à chaque chargement.
    """
    rng = random.Random(f"partie/{seed}/{turn}")
    if saved is not None:
        version, text, gauss = saved
        packed = base64.b85decode(text)
        rng.setstate((version, struct.unpack(f"<{len(packed) // 4}I", packed), gauss))
    return rng


def serialize(state: GameState) -> dict:
    """État complet d'une partie, fait de valeurs que le JSON sait écrire.

    Certaines appartiennent encore à la partie : à lire tout de suite, sans les modifier.
    """
    return {
        "version": SAVE_FORMAT_VERSION,
        # Carte : uniquement les paramètres de génération (déterministe)
        "map": state.map.serialize(),
        # Tuiles modifiées depuis la génération (forêts brûlées...)
        "tile_changes": {
            str(tid): {"biome": biome.name, "resource": resource.name}
            for tid, (biome, resource) in state.tile_changes.items()
        },
        # État global du tour
        "turn": state.turn,
        "rng": _save_rng(state.rng),
        "current_player": state.current_player,
        "current_kingdom_idx": state.current_kingdom_idx,
        "phase": state.phase.name,
        "turn_order": list(state.turn_order),
        # Brouillard de guerre / terra incognita
        "use_ti": state.use_ti,
        "use_fow": state.use_fow,
        "discovered": state.discovered,
        "visibility": state.visibility,
        "kingdom_discovered": {str(kid): m for kid, m in state.kingdom_discovered.items()},
        # Ce que chaque royaume garde des tuiles qu'il ne voit plus
        "memory": {str(kid): m.serialize() for kid, m in state.memories.items()},
        # Ruines : tuile, royaume qui l'a fouillée, royaumes qui le savent
        "ruins": [[tid, r.explorer, sorted(r.seen)] for tid, r in state.ruins.items()],
        # Fin de partie
        "winner": state.winner,
        "victory_type": state.victory_type,
        "victory_turn": state.victory_turn,
        "end_acknowledged": state.end_acknowledged,
        "wealth_streaks": {str(kid): n for kid, n in state.wealth_streaks.items()},
        "settled_kingdoms": sorted(state.settled_kingdoms),
        # Événements en cours
        "active_events": [asdict(event) for event in state.active_events],
        # Courbes et moments marquants
        "history": state.history.serialize(),
        # Journal de tour de chaque joueur humain
        "journal": state.journal.serialize(),
        # Mémoire des contrôleurs IA, et prochain numéro d'unité
        "ai_memory": {str(kid): data for kid, data in state.ai_memory.items()},
        "unit_counter": Unit._unit_counter,
        # Personnages
        "characters": state.roster.serialize(),
        # Ordres de marche, par unité
        "orders": {str(uid): order.serialize() for uid, order in state.orders.items()},
        # Relations entre royaumes
        "diplomacy": state.diplomacy.serialize(),
        "blockades": [[*ports, informed] for ports, informed in state.blockades.items()],
        # Royaumes (joueur + IA)
        "kingdoms": [
            {
                "kingdom_id": k.kingdom_id,
                "name": k.name,
                "color": list(k.color),
                "is_ai": k.is_ai,
                "cities": list(k.cities),
                "ai_params": k.ai_params,
                "researched": sorted(k.researched),
                "current_research": k.current_research,
                "research_progress": k.research_progress,
                "research_queue": k.research_queue,
                "is_city_state": k.is_city_state,
            }
            for k in state.kingdoms
        ],
        # Ressources (clés int -> str pour le JSON)
        # Totaux ; ils ne servent au chargement que pour un royaume sans ville, ou pour une
        # sauvegarde antérieure aux inventaires par ville
        "resources": {str(kid): dict(res) for kid, res in state.player_resources.items()},
        # Unités
        "units": [
            {
                "id": u.id,
                "type": u.unit_type.name,
                "tile_id": u.tile_id,
                "owner": u.owner,
                "x": u.x,
                "y": u.y,
                "hp": u.hp,
                "has_moved": u.has_moved,
                "has_attacked": u.has_attacked,
                "has_fought": u.has_fought,
                "upkeep_cost": u.upkeep_cost,
                "turns_without_supply": u.turns_without_supply,
            }
            for u in state.units
        ],
        # Villes
        "cities": [
            {
                "id": c.id,
                "name": c.name,
                "owner": c.owner,
                "center_tile_id": c.center_tile_id,
                "tile_ids": sorted(c.tile_ids),
                "population": c.population,
                "growth": c.growth,
                "age": c.age,
                "production": c.production,
                "stock": c.stock,
                "warehouse": c.warehouse,
                "reserves": c.reserves,
                "converted": c.converted,
                "occupation": list(c.occupation) if c.occupation else None,
            }
            for c in state.cities
        ],
        # Constructions, indexées par tuile (uniquement les tuiles bâties)
        "constructions": {
            str(tid): [cons.name for cons in tile.constructions]
            for tid, tile in state.map.tiles.items()
            if tile.constructions
        },
    }


def load_game(path: str) -> GameState:
    """Recharge une partie depuis un fichier JSON et reconstruit un GameState.

    La carte est régénérée à l'identique depuis la seed, puis l'état dynamique
    (unités, villes, constructions, ressources, tour) est restauré par-dessus.

    Args:
        path: chemin du fichier de sauvegarde.

    Returns:
        GameState: un état de jeu prêt à être repris.

    Raises:
        ValueError: si la version du format de sauvegarde est incompatible.
    """
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    version = data.get("version")
    if version != SAVE_FORMAT_VERSION:
        raise ValueError(
            f"Format de sauvegarde v{version} incompatible (attendu v{SAVE_FORMAT_VERSION})."
        )

    # Régénération déterministe de la carte depuis la seed.
    m = data["map"]
    state = GameState(
        m["width"], m["height"], m["seed"],
        tile_area=m["avg_cells_per_tile"], log=m.get("log", False),
    )

    for tid, change in data.get("tile_changes", {}).items():
        state.change_tile(int(tid), Biome[change["biome"]], Resource[change["resource"]])

    # État global du tour.
    state.turn = data["turn"]
    state.rng = _load_rng(data.get("rng"), m["seed"], state.turn)
    state.current_player = data["current_player"]
    state.current_kingdom_idx = data["current_kingdom_idx"]
    state.phase = TurnPhase[data["phase"]]
    state.turn_order = list(data["turn_order"])
    state.use_ti = data["use_ti"]
    state.use_fow = data["use_fow"]
    state.discovered = data["discovered"]
    state.visibility = data["visibility"]
    state.kingdom_discovered = {
        int(kid): mask for kid, mask in data.get("kingdom_discovered", {}).items()
    }

    # Ruines ; une sauvegarde plus ancienne n'en a pas
    state.ruins = {tid: Ruin(explorer, set(seen)) for tid, explorer, seen in data.get("ruins", ())}

    # Fin de partie
    state.winner = data.get("winner")
    state.victory_type = data.get("victory_type")
    state.victory_turn = data.get("victory_turn")
    state.end_acknowledged = data.get("end_acknowledged", False)
    state.wealth_streaks = {int(kid): n for kid, n in data.get("wealth_streaks", {}).items()}
    state.settled_kingdoms = set(data.get("settled_kingdoms", ()))

    # Événements en cours
    state.active_events = [ActiveEvent(**event) for event in data.get("active_events", ())]

    state.history = History.deserialize(data.get("history"))
    state.journal = Journal.deserialize(data.get("journal"))
    state.ai_memory = {int(kid): memo for kid, memo in data.get("ai_memory", {}).items()}

    # Relations ; une sauvegarde plus ancienne n'en a pas : tous les royaumes sont en guerre
    state.diplomacy = DiplomacyState.deserialize(data.get("diplomacy"))
    state.blockades = {(a, b): informed for a, b, informed in data.get("blockades", [])}

    # Royaumes (on remplace le royaume joueur créé par défaut).
    state.kingdoms = [
        Kingdom(
            kingdom_id=k["kingdom_id"],
            name=k["name"],
            color=tuple(k["color"]),
            is_ai=k["is_ai"],
            cities=list(k["cities"]),
            ai_params=k["ai_params"],
            researched=set(k.get("researched", ())),
            current_research=k.get("current_research"),
            research_progress=k.get("research_progress", 0.0),
            research_queue=list(k.get("research_queue", ())),
            is_city_state=k.get("is_city_state", False),
        )
        for k in data["kingdoms"]
    ]

    state.diplomacy.upgrade(state.turn, {k.kingdom_id for k in state.kingdoms if k.is_city_state})

    # Unités : on les recrée via la factory, en restaurant leur id exact.
    state.units = []
    for tile in state.map.tiles.values():
        tile.clear_units()
    max_uid = 0
    for ud in data["units"]:
        if ud["type"] == _OLD_MERCHANT:
            continue  # rendu à son royaume plus bas, une fois les villes restaurées
        cls = UNIT_CLASS_MAP[UnitType[ud["type"]]]
        u = cls(ud["tile_id"], owner=ud["owner"], x=ud["x"], y=ud["y"])
        u.id = ud["id"]
        u.hp = ud["hp"]
        u.has_moved = ud["has_moved"]
        u.has_attacked = ud["has_attacked"]
        u.has_fought = ud.get("has_fought", u.has_attacked)
        if u.UPKEEP_COST:  # les anciennes parties faisaient payer les colons, gratuits désormais
            u.upkeep_cost = ud.get("upkeep_cost", u.upkeep_cost)
        if not u.SELF_SUPPLIED:  # Les anciennes sauvegardes pouvaient compter les tours des colons.
            u.turns_without_supply = ud.get("turns_without_supply", 0)
        u.unit_type = UnitType[ud["type"]]
        state.units.append(u)
        if ud["tile_id"] in state.map.tiles:
            state.map.tiles[ud["tile_id"]].add_unit(u)
        max_uid = max(max_uid, u.id)

    # Ordres de marche, absents des anciennes sauvegardes
    units = {u.id for u in state.units}
    state.orders = {
        int(uid): MarchOrder.deserialize(order) for uid, order in data.get("orders", {}).items()
        if int(uid) in units
    }

    # Personnages ; une sauvegarde plus ancienne n'en a pas
    state.roster = Roster.deserialize(data.get("characters"))

    # Trésor des royaumes, vide : il est la somme des inventaires restaurés ensuite
    state.player_resources = {int(kid): {} for kid in data["resources"]}

    # Villes : on restaure l'id exact (référencé par kingdom.cities).
    state.cities = []
    max_cid = -1
    for cd in data["cities"]:
        c = City(cd["name"], cd["owner"], cd["center_tile_id"], state)
        c.id = cd["id"]
        c.tile_ids = set(cd["tile_ids"])
        c.population = cd["population"]
        c.growth = cd.get("growth", 0.0)
        c.age = cd["age"]
        c.production = cd["production"]
        c.stock.update(cd.get("stock", {}))
        c.warehouse = cd.get("warehouse", 0)
        c.reserves = dict(cd.get("reserves", {}))
        c.converted = cd.get("converted", 0)
        occupation = cd.get("occupation")
        c.occupation = Occupation(*occupation) if occupation else None
        state.cities.append(c)
        max_cid = max(max_cid, c.id)

    # Ressources qui ne sont dans l'inventaire d'aucune ville
    with_stock = {cd["owner"] for cd in data["cities"] if "stock" in cd}
    for kid, amounts in data["resources"].items():
        if int(kid) not in with_stock:
            _restore_stock(state, int(kid), amounts)

    # Constructions, replacées sur leurs tuiles.
    for tid_str, names in data["constructions"].items():
        tid = int(tid_str)
        if tid not in state.map.tiles:
            continue
        tile = state.map.tiles[tid]
        tile.constructions = [CONSTRUCTION_CLASSES[name](tile) for name in names]

    for ud in data["units"]:
        if ud["type"] == _OLD_MERCHANT:
            _return_cargo(state, ud)

    if "diplomacy" not in data:
        _recall_meetings(state)

    if "memory" in data:
        state.memories = {int(kid): Memory.deserialize(m) for kid, m in data["memory"].items()}
    else:
        _recall_tiles(state)

    # On réaligne les compteurs globaux pour éviter toute collision d'id
    #    sur les unités/villes créées APRÈS le chargement.
    # Le numéro sauvegardé évite de redonner celui d'une unité disparue
    Unit._unit_counter = max(max_uid, data.get("unit_counter", Unit._unit_counter))
    City._next_id = max_cid + 1

    return state


def _recall_tiles(state: GameState) -> None:
    """Partie d'avant la mémoire des tuiles : chaque royaume part de tout ce qu'il a découvert.

    Les anciennes versions montraient en direct les tuiles découvertes : c'est donc ce que le
    joueur avait à l'écran en sauvegardant, et il ne le reperd pas.
    """
    state.memories = {}
    for kingdom in state.kingdoms:
        kid = kingdom.kingdom_id
        known = state.discovered if kid == state.current_player else state.kingdom_discovered.get(kid, 0)
        memory.observe(state, kid, known)


def _recall_meetings(state: GameState) -> None:
    """Partie d'avant la diplomatie : un royaume connaît ceux dont il a découvert une ville."""
    for kingdom in state.kingdoms:
        kid = kingdom.kingdom_id
        known = state.kingdom_discovered.get(kid, 0)
        if kid == state.current_player:
            known |= state.discovered
        state.diplomacy.met[kid] = {
            c.owner for c in state.cities if c.owner != kid and known >> c.center_tile_id & 1
        }


def _restore_stock(state: GameState, kingdom_id: int, amounts: dict) -> None:
    """Rend son stock commun à un royaume : partagé entre ses villes, sinon dans sa bourse."""
    cities = state.get_cities_by_owner(kingdom_id)
    if not cities:
        state.player_resources[kingdom_id] = amounts
        return
    for resource, amount in amounts.items():
        for i, city in enumerate(cities):
            share = min(city.capacity(resource), math.ceil(amount / (len(cities) - i)))
            city.stock[resource] = share
            amount -= share


def _return_cargo(state: GameState, merchant: dict) -> None:
    """Rend à son royaume la cargaison d'un marchand d'une ancienne sauvegarde.

    Elle va au réseau de la ville visée, sinon de la plus proche, et ce qui dépasse sa capacité
    est perdu, comme en fin de tour. Un royaume sans ville la garde dans sa bourse.
    """
    owner = merchant["owner"]
    cities = state.get_cities_by_owner(owner)
    if not cities:
        for resource, amount in merchant["cargo"].items():
            state.player_resources[owner][resource] += amount
        return
    distances = hop_distances(state.map, [merchant["tile_id"]])
    city = min(cities, key=lambda c: (
        c.id != merchant["target_id"], distances.get(c.center_tile_id, math.inf), c.id
    ))
    network = network_of(state, city)
    for resource, amount in merchant["cargo"].items():
        room = max(0, network.capacity(resource) - network[resource])
        city.stock[resource] += min(amount, room)
