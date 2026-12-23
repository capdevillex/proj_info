"""
Les personnages pour le moteur : recruter, nommer, régler, puis les faire agir en fin de tour.

Comme pour le reste du jeu, chaque action refusable a sa question (*_error) qui en donne la
raison. L'interface n'agit sur eux que par ce service, GameEngine.characters.
"""

import traceback
from typing import List, Optional

from config import GameConfig as gc
from core.ai.utility.economy import Economy
from core.ai.utility.military import ENGAGE_RADIUS, Military
from core.ai.utility.weights import resolve
from core.characters import general, governor
from core.characters.hand import Hand, KingdomView
from core.characters.model import (
    DEFENSE, EXPLORE, MISSIONS, PAUSE, PRESETS, Character, Roster, candidates, default_settings,
)
from world.construction import CONSTRUCTION_CLASSES
from world.unit import UnitType

EMERGENCIES = {"defend": "Tous en défense", "no_spend": "Plus aucune dépense"}
_HELP = "help"


class Turn:
    """Ce que partagent les personnages d'un royaume pendant un tour, et l'un d'eux."""

    def __init__(self, engine, owner: int, requests: list):
        self.engine, self.state, self.owner = engine, engine.state, owner
        self.requests = requests  # demandes de renforts : (gouverneur, ville, tuile menacée)

    def start(self, character: Character, proposing: Optional[bool] = None) -> None:
        """Prépare la connaissance et la main d'un personnage."""
        self.character = character
        self.hand = Hand(self.engine, character, proposing)
        self.view = KingdomView(character.owner)
        self.view.begin_turn(self.state, self.hand)
        weights = resolve({})
        self.economy = Economy(self.view, weights)
        self.economy.begin_turn()
        self.military = Military(self.view, self.economy, weights)
        self.military._claimed = set()
        self.military._engaged = []
        self.military._combat_zone = self.view.hops(self.view.enemies, ENGAGE_RADIUS)
        self.tried = set()

    @staticmethod
    def cost_of(name: str) -> dict:
        return CONSTRUCTION_CLASSES[name].COST

    # ---------- Coopération ----------

    def ask_help(self, governor, city, threats) -> None:
        self.requests.append((governor, city, threats[0].tile_id))
        self.hand.say(_HELP, f"Demande des renforts pour {city.name}", city.center_tile_id)

    def answer_help(self, leader, group) -> Optional[int]:
        """Ville proche qu'un gouverneur demande de secourir, ou None."""
        if leader.settings["posture"] == "flee":
            return None
        dist = self.state.map.dist
        for index, (asker, city, _) in enumerate(self.requests):
            center = city.center_tile_id
            gap = min(dist(u.tile_id, center) for u in group)
            if gap <= gc.CHARACTER_HELP_RANGE:
                self.requests.pop(index)
                self.hand.say(_HELP, f"Répond à {asker.name} : renforts vers {city.name}", center)
                asker.report(self.state.turn, _HELP,
                             f"{leader.name} envoie des renforts", group[0].tile_id)
                return center
        return None


class Characters:
    """Recrute, nomme et fait agir les personnages d'une partie."""

    def __init__(self, engine):
        self.engine = engine

    @property
    def state(self):
        return self.engine.state

    @property
    def roster(self) -> Roster:
        roster = getattr(self.state, "roster", None)  # absent des états de test
        return Roster() if roster is None else roster

    def get(self, character_id: int) -> Optional[Character]:
        return self.roster.characters.get(character_id)

    def of(self, owner: int) -> List[Character]:
        return self.roster.of(owner)

    def _tell(self, owner: int, text: str, level: str = "info") -> None:
        self.engine.diplomacy.tell(owner, text, level)

    # ---------- Recrutement ----------

    def candidates(self, owner: int) -> list:
        """Candidats du moment qui ne sont pas déjà recrutés : [(numéro, personnage)]."""
        batch = self.state.turn // gc.CHARACTER_PERIOD
        names = {c.name for c in self.roster.characters.values()}
        hired = self.roster.hired.get(owner, [])
        return [(index, c) for index, c in
                enumerate(candidates(getattr(self.state.map, "seed", 0), owner, batch))
                if [batch, index] not in hired and c.name not in names]

    def next_candidates_in(self) -> int:
        """Tours avant que d'autres candidats se présentent."""
        return gc.CHARACTER_PERIOD - self.state.turn % gc.CHARACTER_PERIOD

    def recruit_error(self, owner: int, index: int) -> Optional[str]:
        kingdom = self.state.get_kingdom(owner)
        if kingdom is None or kingdom.is_ai:
            return "Seuls les joueurs recrutent des personnages"
        candidate = dict(self.candidates(owner)).get(index)
        if candidate is None:
            return "Ce candidat ne se présente plus"
        if not self.state.get_cities_by_owner(owner):
            return "Fondez d'abord une ville"
        gold = self.state.player_resources[owner]["gold"]
        if gold < candidate.price:
            return f"Il faut {candidate.price} or, le trésor en a {gold:g}"
        return None

    def recruit(self, owner: int, index: int) -> Optional[Character]:
        if self.recruit_error(owner, index) is not None:
            return None
        character = dict(self.candidates(owner))[index]
        self.state.player_resources[owner]["gold"] -= character.price
        character.id = self.roster.next_id
        self.roster.next_id += 1
        self.roster.hired.setdefault(owner, []).append(
            [self.state.turn // gc.CHARACTER_PERIOD, index])
        self.roster.characters[character.id] = character
        return character

    def _own(self, character_id: int, owner: int) -> Optional[Character]:
        character = self.get(character_id)
        return character if character is not None and character.owner == owner else None

    def dismiss(self, character_id: int, owner: int) -> bool:
        """Congédie un personnage, sans frais. Ses unités vous restent."""
        character = self._own(character_id, owner)
        if character is None:
            return False
        del self.roster.characters[character_id]
        self._refresh_cities()
        return True

    def relieve(self, character_id: int, owner: int) -> bool:
        """Retire un personnage de son poste, sans le congédier."""
        character = self._own(character_id, owner)
        if character is None:
            return False
        character.city, character.units, character.recruits = None, [], []
        character.target, character.patrol, character.proposals = None, [], []
        self._refresh_cities()
        return True

    # ---------- Nominations ----------

    def appoint_city_error(self, character_id: int, city, owner: int) -> Optional[str]:
        character = self._own(character_id, owner)
        if character is None:
            return "Ce personnage n'est pas à vous"
        if city.owner != owner or city not in self.state.cities:
            return "Cette ville n'est pas à vous"
        if character.city == city.id:
            return f"{character.name} gouverne déjà {city.name}"
        return None

    def appoint_city(self, character_id: int, city, owner: int) -> bool:
        """Nomme un personnage à la tête d'une ville, à la place de celui qui l'avait."""
        if self.appoint_city_error(character_id, city, owner) is not None:
            return False
        previous = self.roster.of_city(city.id)
        if previous is not None:
            self.relieve(previous.id, previous.owner)
        self.relieve(character_id, owner)
        self.get(character_id).city = city.id
        self._refresh_cities()
        return True

    def appoint_group_error(self, character_id: int, units, owner: int) -> Optional[str]:
        character = self._own(character_id, owner)
        if character is None:
            return "Ce personnage n'est pas à vous"
        if not units:
            return "Sélectionnez d'abord des unités"
        if any(u.owner != owner or u not in self.state.units for u in units):
            return "Seules vos unités lui obéissent"
        if any(u.unit_type is UnitType.COLON for u in units):
            return "Un colon ne se confie pas : il reste à vos ordres"
        if len(units) > character.group_size:
            return f"{character.name} mène {character.group_size} unités au plus"
        return None

    def appoint_group(self, character_id: int, units, owner: int,
                      mission: Optional[str] = None) -> bool:
        """Confie un groupe d'unités à un personnage ; elles quittent leur ancien chef."""
        if self.appoint_group_error(character_id, units, owner) is not None:
            return False
        ids = [u.id for u in units]
        for other in self.of(owner):
            if other.id != character_id:
                other.units = [i for i in other.units if i not in ids]
                other.recruits = [i for i in other.recruits if i not in ids]
        character = self.get(character_id)
        recruits = [i for i in character.recruits if i in ids]
        self.relieve(character_id, owner)
        character.units, character.recruits = ids, recruits
        character.mission = mission or (EXPLORE if character.affinity == "explorer" else DEFENSE)
        self._fit_supply(character)
        character.peace_turns = 0
        return True

    @staticmethod
    def _fit_supply(character: Character) -> None:
        """Un explorateur laissé à un préréglage s'éloigne davantage du ravitaillement."""
        preset = character.settings["preset"]
        if preset in PRESETS:
            wanted = default_settings(preset)["supply_turns"]
            if character.mission == EXPLORE:
                wanted = gc.CHARACTER_EXPLORE_SUPPLY
            character.settings["supply_turns"] = wanted

    def remove_units(self, units, owner: int) -> int:
        """Le joueur reprend ces unités à leurs chefs. Retourne combien l'étaient."""
        count = 0
        for unit in units:
            leader = self.roster.of_unit(unit.id)
            if leader is not None and leader.owner == owner:
                leader.units.remove(unit.id)
                if unit.id in leader.recruits:
                    leader.recruits.remove(unit.id)
                count += 1
        return count

    # ---------- Réglages ----------

    def set_setting(self, character_id: int, key: str, value, owner: int) -> bool:
        character = self._own(character_id, owner)
        if character is None or key not in character.settings:
            return False
        character.settings[key] = value
        if key != "activity":
            character.settings["preset"] = "custom"
        elif value != "propose":
            character.proposals = []
        return True

    def apply_preset(self, character_id: int, preset: str, owner: int) -> bool:
        character = self._own(character_id, owner)
        if character is None or preset not in PRESETS:
            return False
        activity = character.settings["activity"]
        character.settings = {**default_settings(preset), "activity": activity}
        return True

    def set_mission(self, character_id: int, mission: str, owner: int) -> bool:
        character = self._own(character_id, owner)
        if character is None or mission not in MISSIONS or not character.units:
            return False
        character.mission = mission
        self._fit_supply(character)
        character.target, character.patrol, character.patrol_index = None, [], 0
        character.proposals = []
        return True

    def set_target(self, character_id: int, tile_id: int, owner: int) -> bool:
        """Désigne la ville à prendre, la position à tenir, le secteur à explorer ou, en
        patrouille, un point de plus du parcours."""
        character = self._own(character_id, owner)
        if character is None or not character.units or tile_id not in self.state.map.tiles:
            return False
        if character.mission == "patrol":
            if tile_id not in character.patrol:
                character.patrol.append(tile_id)
        else:
            character.target = tile_id
        return True

    def clear_target(self, character_id: int, owner: int) -> bool:
        character = self._own(character_id, owner)
        if character is None:
            return False
        character.target, character.patrol, character.patrol_index = None, [], 0
        return True

    def emergency(self, owner: int, order: Optional[str]) -> None:
        """Ajoute ou retire une consigne d'urgence ; None revient à la normale."""
        if order is None:
            self.roster.orders.pop(owner, None)
            return
        orders = self.roster.orders.setdefault(owner, [])
        if order in orders:
            orders.remove(order)
        elif order in EMERGENCIES:
            orders.append(order)

    # ---------- Fin de tour ----------

    def end_turn(self, owner: int) -> None:
        """Fait payer puis agir les personnages d'un joueur qui finit son tour."""
        characters = self.of(owner)
        if not characters:
            return
        self._prune(owner)
        requests: list = []
        turn = Turn(self.engine, owner, requests)
        for character in sorted(characters, key=lambda c: (
                {"governor": 0, "general": 1, "explorer": 2, None: 3}[c.post], c.id)):
            character.proposals = []
            if character.post is None or character.settings["activity"] == PAUSE:
                continue
            if not self._pay(character):
                continue
            try:
                self._play(turn, character)
            except Exception:
                print(f"[Personnages] Erreur pendant le tour de {character.name}")
                traceback.print_exc()
        self._refresh_cities()

    def _pay(self, character: Character) -> bool:
        stock = self.state.player_resources[character.owner]
        if stock["gold"] < character.salary:
            character.report(self.state.turn, "blocked",
                             f"Solde impayée ({character.salary} or) : je n'agis pas")
            return False
        if character.paid_turn != self.state.turn:
            stock["gold"] -= character.salary
            character.paid_turn = self.state.turn
        return True

    def _play(self, turn: Turn, character: Character) -> None:
        before = self.state.kingdom_discovered.get(character.owner, 0), self.state.discovered
        turn.start(character)
        if character.city is not None:
            city = self.state.get_city_by_id(character.city)
            governor.play(turn, character, city)
        else:
            general.play(turn, character)
        turn.hand.sum_up()
        explored = before != (self.state.kingdom_discovered.get(character.owner, 0),
                              self.state.discovered)
        if turn.hand.acted or (character.post == "explorer" and explored):
            self._reward(character, gc.CHARACTER_TURN_XP)

    def _reward(self, character: Character, amount: int) -> None:
        if character.gain(amount):
            text = (f"{character.name} passe au niveau {character.level(character.post)} "
                    f"({character.title.lower()})")
            character.report(self.state.turn, "info", text)
            self._tell(character.owner, text, "success")

    def accept(self, character_id: int, index: int, owner: int) -> bool:
        """Mène une action proposée."""
        character = self._own(character_id, owner)
        if character is None or not 0 <= index < len(character.proposals):
            return False
        proposal = character.proposals.pop(index)
        hand = Hand(self.engine, character, proposing=False)
        done = bool(hand.perform(proposal))
        hand.sum_up()
        if not done:
            character.report(self.state.turn, "blocked",
                             f"Plus possible : {proposal['text']}", proposal["tile"])
        self._refresh_cities()
        return done

    def reject(self, character_id: int, index: int, owner: int) -> bool:
        character = self._own(character_id, owner)
        if character is None or not 0 <= index < len(character.proposals):
            return False
        del character.proposals[index]
        return True

    def _refresh_cities(self) -> None:
        """Les bonus des gouverneurs se voient tout de suite dans la production des villes."""
        for city in self.state.cities:
            kingdom = self.state.get_kingdom(city.owner)
            if kingdom is not None and not kingdom.is_ai:
                city.calculate_production(self.state.map)

    def _prune(self, owner: int) -> None:
        """Oublie les unités et les villes qui ne sont plus au royaume."""
        alive = {u.id for u in self.state.units if u.owner == owner}
        cities = {c.id for c in self.state.cities if c.owner == owner}
        for character in self.of(owner):
            character.units = [i for i in character.units if i in alive]
            character.recruits = [i for i in character.recruits if i in alive]
            if character.city is not None and character.city not in cities:
                character.city = None

    # ---------- Ce qui arrive aux personnages ----------

    def city_lost(self, city) -> None:
        """Une ville va changer de mains : son gouverneur peut y mourir."""
        leader = self.roster.of_city(city.id)
        if leader is not None:
            leader.city, leader.units, leader.recruits, leader.proposals = None, [], [], []
            self._fate(leader, gc.CHARACTER_DEATH_CAPTURE, f"à la prise de {city.name}")

    def unit_killed(self, unit, killer=None) -> None:
        """Une unité meurt au combat ou d'épuisement ; un groupe détruit expose son chef."""
        if not self.roster.characters:
            return
        if killer is not None:
            victor = self.roster.of_unit(killer.id)
            if victor is not None and victor.owner != unit.owner:
                self._reward(victor, gc.CHARACTER_KILL_XP)
        leader = self.roster.of_unit(unit.id)
        if leader is None:
            return
        leader.units.remove(unit.id)
        if unit.id in leader.recruits:
            leader.recruits.remove(unit.id)
        if not leader.units and leader.city is None:
            self._fate(leader, gc.CHARACTER_DEATH_DEFEAT, "avec son armée")

    def unit_gone(self, unit) -> None:
        """Une unité quitte le jeu autrement : démobilisée, fondue en phalange..."""
        if not self.roster.characters:
            return
        leader = self.roster.of_unit(unit.id)
        if leader is not None:
            leader.units.remove(unit.id)
            if unit.id in leader.recruits:
                leader.recruits.remove(unit.id)

    def _fate(self, character: Character, chance: float, where: str) -> None:
        if self.state.rng.random() < chance:
            del self.roster.characters[character.id]
            self._tell(character.owner,
                       f"{character.name} est {character.agree('mort', 'morte')} {where}", "danger")
            return
        text = (f"{character.name} a survécu {where} : {character.agree('il', 'elle')} attend "
                "un poste dans vos personnages (O)")
        character.report(self.state.turn, "danger", text)
        self._tell(character.owner, text, "info")
