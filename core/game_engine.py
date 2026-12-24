from random import Random
from typing import Callable, Dict, Iterable, List, Optional

from core.actions import (
    CityCaptured, CityFounded, RuinExplored, SoldiersGathered, UnitAttacked, UnitDisbanded, UnitMoved,
    UnitRemoved, UnitSpawned, UnitsHealed,
)
from core.game_state import GameState, TurnPhase
from core.history import CAPTURE
from core import journal, memory
from core.occupation import Occupation, can_occupy, holder, occupier, war_start
from core.ruins import known_intact, observe
from core.systems import Movement, Combat, Economy, Visibility, Research, Logistics, Victory, Events
from core.systems.blockade import update_blockades
from core.systems.control_zone import ControlZone
from core.systems.diplomacy import Diplomacy, name_of
from core.systems.events import visible_events
from core.systems.disband import DisbandPlan, disband_plan, materials_back
from core.systems.forecast import warehouse_plan
from core.systems.formation import FormationPlan, plan_among, plan_around
from core.systems.healing import heal_units
from core.systems.networks import Network, city_networks, network_of
from core.systems.orders import Orders
from core.systems.ruins import claim, place_ruins
from core.systems.unrest import appease_cost, unrest_in
from core.relations import can_capture
from core.treasury import MATERIALS
from core.ai import recall
from core.ai.base_ai import BaseAI
from core.characters.service import Characters
from core.placement import hop_distances, pick_city_state_tile, too_close_tiles, viable_start_tiles
from world.unit import Phalanx, Unit, UnitType, UNIT_CLASS_MAP
from world.construction import CONSTRUCTION_CLASSES, available_constructions, is_coastal
from world.city import City, extension_radius
from world.biome import Biome
from world.kingdom import Kingdom
from config import GameConfig as gc
import traceback


UNIT_MATERIALS = {
    UnitType.SOLDIER: {"iron": 4},
    UnitType.ARCHER: {"wood": 10},
    UnitType.CAVALRY: {"iron": 8},
    UnitType.ARTILLERY: {"wood": 20, "iron": 12},
    UnitType.BOAT: {"wood": 20},
    UnitType.PLANE: {"iron": 20},
}
# Une phalange vaut ses soldats, pour ce que rend sa démobilisation
UNIT_MATERIALS[UnitType.PHALANX] = {
    name: Phalanx.RANKS * amount for name, amount in UNIT_MATERIALS[UnitType.SOLDIER].items()
}


class GameEngine:
    """
    Moteur de jeu central pour le 4X.

    Gère toutes les interactions entre les systèmes (mouvement, combat, économie, visibilité)
    et maintient la cohérence de l'état du jeu.

    Fin d'un tour, dans l'ordre :
        1. Chaque joueur humain, quand il appelle end_turn() :
           a. ses unités en marche avancent, et peuvent occuper une ville (core/systems/orders.py) ;
           b. les blocus que ces marches posent ou lèvent sont annoncés, puis ses offres closes.
        2. Les IA jouent l'une après l'autre (_run_ai_turns), chacune après avoir pris les villes
           qu'elle occupe depuis un tour (core/occupation.py).
        3. Le round est clos (_end_round) :
           a. revenus et délais de la diplomatie ;
           b. blocus : bilan de ce que les IA ont changé. Les réseaux, eux, suivent toujours la
              position des navires ;
           c. économie par réseau : récolte, conversion, entretien ;
           d. attrition, puis soins et réparations, qui demandent donc un entretien payé, de la
              nourriture restante et un tour sans combat, là où la marche a mené l'unité ;
           e. recherche, avec sa file ;
           f. événements et révoltes ;
           g. unités de nouveau disponibles, tour suivant, croissance des territoires, vision ;
           h. victoire et éliminations, puis relevé des statistiques de ce tour.
        4. Le premier joueur reprend la main : il prend les villes qu'il occupe depuis un tour, et
           une domination ainsi acquise est déclarée aussitôt ; puis ses unités menacées font halte.
           Les joueurs suivants font de même quand la main leur vient.
    L'interface sauvegarde ensuite : une sauvegarde automatique contient donc un tour entier, jamais
    des marches à moitié faites (ui/save_session.py).
    """

    def __init__(self, game_state: GameState, event_rng: Optional[Random] = None):
        """
        Args:
            event_rng: générateur des événements aléatoires, celui de la partie par défaut

        Author : Victor
        """
        self.state = game_state

        # Systèmes de jeu
        self.movement = Movement  # Utiliser le système centralisé
        self.combat = Combat()
        self.economy = Economy()
        self.visibility = Visibility(self.state)
        self.research = Research()
        self.events = Events(event_rng or getattr(game_state, "rng", None))
        self.diplomacy = Diplomacy(self)  # guerre, paix, commerce et cités-états
        self.orders = Orders(self)  # marches de plusieurs tours
        self.characters = Characters(self)  # gouverneurs, généraux et explorateurs

        # Événements du dernier round (GameEvent), à filtrer par visible_events() pour l'UI
        self.last_events: list = []

        # Technologies terminées au dernier tour : [(kingdom_id, tech_id), ...]
        self.last_completed_research = []

        # Joueurs humains éliminés au cours du dernier round
        self.last_eliminated: List[int] = []
        self._eliminated = Victory.eliminated_humans(self.state)  # déjà signalés

        # Contrôleurs IA enregistrés : kingdom_id → BaseAI
        self._ai_controllers: Dict[int, BaseAI] = {}

        # True pendant que les contrôleurs IA jouent (console muette, pas de réentrance)
        self._ai_playing = False

        # True pendant les marches de fin de tour, dont les blocus sont annoncés en une fois
        self._marching = False

        # Flag pour forcer une mise à jour UI après certaines actions
        self.needs_ui_update = False

        # Abonné prévenu de chaque action (voir core/actions.py), None si personne n'écoute
        self.on_action: Optional[Callable] = None

    def _announce(self, action_type, *details) -> None:
        """Décrit une action à l'abonné. Son échec ne doit jamais interrompre la partie."""
        if self.on_action is None:
            return
        try:
            self.on_action(action_type(*details))
        except Exception:
            print("Abonné aux actions en erreur, il ne sera plus prévenu")
            traceback.print_exc()
            self.on_action = None

    @property
    def input_locked(self) -> bool:
        """True pendant les tours IA : l'UI doit ignorer toute entrée joueur.
        Author : Victor"""
        return self.state.phase == TurnPhase.AI_TURN

    @property
    def game_over_pending(self) -> bool:
        """True si la partie est finie et que le joueur n'a pas encore choisi de continuer."""
        return self.state.victory_type is not None and not self.state.end_acknowledged

    def continue_after_end(self) -> None:
        """Poursuit la partie après sa fin, qui ne sera plus signalée."""
        self.state.end_acknowledged = True

    def _check_conquest(self) -> None:
        """Un joueur qui abat son dernier rival gagne aussitôt, sans avoir à finir son tour.

        Pendant les tours des IA et les marches de fin de tour, c'est la clôture du round qui juge.
        """
        if not (self._ai_playing or self._marching):
            Victory.conquer(self.state)

    def _log(self, message: str) -> None:
        """Trace console d'une action, muette pendant les tours IA pour ne pas l'inonder."""
        if not self._ai_playing:
            print(message)

    # Gestion des royaumes / IA
    def register_ai(self, ai: BaseAI) -> None:
        """Associe un contrôleur IA à un royaume.

        Doit être appelé avant la boucle de jeu. Le royaume correspondant doit
        déjà exister dans state.kingdoms.

        Args:
            ai: Instance concrète de BaseAI pour le royaume ai.kingdom_id.

        Author : Victor, 5 lines modified by Xavier
        """
        kingdom = self.state.get_kingdom(ai.kingdom_id)
        if kingdom is None:
            raise ValueError(f"Royaume {ai.kingdom_id} inconnu — ajouter via state.add_kingdom() d'abord")
        if not kingdom.is_ai:
            raise ValueError(f"Le royaume {ai.kingdom_id} n'est pas marqué is_ai=True")
        recall.restore(ai, self.state.ai_memory.get(ai.kingdom_id))  # partie chargée
        self._ai_controllers[ai.kingdom_id] = ai
        print(f"[IA] Contrôleur enregistré pour '{kingdom.name}' (id={ai.kingdom_id})")

    def controller_of(self, kingdom_id: int) -> Optional[BaseAI]:
        """Contrôleur IA d'un royaume, None s'il est humain ou inactif."""
        return self._ai_controllers.get(kingdom_id)

    def refresh_discovery(self, kingdom_id: int) -> int:
        """Ajoute ce qu'un royaume voit actuellement à ce qu'il a déjà découvert.

        Returns:
            Le bitmask des tuiles découvertes par ce royaume. Celui du joueur courant,
            state.discovered, est tenu à part par update_fow().
        """
        discovered = self.state.kingdom_discovered.get(kingdom_id, 0)
        visible = self.state.get_kingdom_visibility(kingdom_id)
        self.diplomacy.look(kingdom_id, visible)
        observe(self.state, kingdom_id, visible)
        discovered |= visible
        self.state.kingdom_discovered[kingdom_id] = discovered
        return discovered

    def reveal(self, kingdom_id: int, mask: int) -> None:
        """Ajoute des tuiles à ce qu'un royaume a découvert, sans qu'il les voie."""
        if kingdom_id == self.state.current_player:
            self.state.discovered |= mask
        else:
            known = self.state.kingdom_discovered.get(kingdom_id, 0)
            self.state.kingdom_discovered[kingdom_id] = known | mask
        self.needs_ui_update = True

    # ========== RUINES ==========

    def setup_ruins(self) -> None:
        """Place les ruines d'une partie neuve, loin des départs.

        À appeler après setup_start_units() et setup_city_states().
        """
        starts = [
            unit.tile_id for unit in self.state.units
            if unit.unit_type is UnitType.COLON
            and not self.state.get_kingdom(unit.owner).is_city_state
        ]
        occupied = {u.tile_id for u in self.state.units}
        occupied |= {t for city in self.state.cities for t in city.tile_ids}
        self.state.ruins = place_ruins(self.state.map, starts, occupied)

    def ruin_error(self, tile_id: int, kingdom_id: int) -> Optional[str]:
        """Raison pour laquelle un royaume ne peut pas fouiller une tuile, ou None."""
        ruin = self.state.ruins.get(tile_id)
        kingdom = self.state.get_kingdom(kingdom_id)
        if ruin is None:
            return "Il n'y a pas de ruine ici"
        if ruin.explored:
            return "Cette ruine a déjà été fouillée"
        if kingdom is None or kingdom.is_city_state:
            return "Les cités-états ne fouillent pas les ruines"
        return None

    def known_ruins(self, kingdom_id: int, known) -> list:
        """Ruines que ce royaume croit à fouiller, parmi les tuiles qu'il connaît."""
        return known_intact(self.state, kingdom_id, known)

    def remember(self, kingdom_id: int, visible: int) -> None:
        """Retient ce qu'un royaume a sous les yeux : ruines fouillées et état des tuiles."""
        observe(self.state, kingdom_id, visible)
        memory.observe(self.state, kingdom_id, visible)

    def _explore(self, tile_id: int, kingdom_id: int, unit: Optional[Unit] = None) -> None:
        """Fouille la ruine d'une tuile, s'il y en a une à fouiller."""
        if tile_id not in getattr(self.state, "ruins", {}):
            return
        kind = claim(self, kingdom_id, tile_id, unit)
        if kind is None:
            return
        for human in self.state.human_ids:  # ceux qui la regardent le voient aussitôt
            seen = (
                self.state.visibility if human == self.state.current_player
                else self.state.get_kingdom_visibility(human)
            )
            observe(self.state, human, seen)
        self.needs_ui_update = True
        self._announce(RuinExplored, kingdom_id, kind)

    #  Gestion des unités
    def spawn_unit(self, unit_type: UnitType, tile_id: int, owner: int = 0) -> Optional[Unit]:
        """Place une nouvelle unité du type spécifié sur la tuile donnée.
        Author : Victor"""
        tile = self.state.map.tiles.get(tile_id)

        if not tile:
            print(f"❌ Tuile {tile_id} inexistante")
            return None

        if tile.has_units():
            print(f"❌ La tuile {tile_id} a déjà une unité")
            return None

        unit_class = UNIT_CLASS_MAP.get(unit_type)
        if not unit_class:
            print(f"❌ Type d'unité inconnu : {unit_type}")
            return None

        if tile.biome == Biome.WATER and not unit_class.WATER_AFFINITY:
            print(f"❌ Impossible de placer une unité terrestre sur l'eau (tuile {tile_id})")
            return None

        if not tile.biome == Biome.WATER and not unit_class.LAND_AFFINITY:
            print(f"❌ Impossible de placer une unité aquatique sur la terre (tuile {tile_id})")
            return None

        new_unit = unit_class(tile_id=tile_id, owner=owner)
        tile.add_unit(new_unit)
        self.state.units.append(new_unit)

        self.visibility.update(self.state)
        self.state.update_fow()

        self._announce(UnitSpawned, new_unit)
        if new_unit.is_boat:
            self._check_blockades()
        self._log(f"✅ Unité {unit_type.name} numéro {new_unit.id} créée sur tuile {tile_id} (owner={owner})")
        return new_unit

    def move_unit(
        self, unit: Unit, target_tile_id: int, zone: Optional[ControlZone] = None,
        path: Optional[Iterable[int]] = None,
    ) -> bool:
        """Déplace une unité vers une tuile cible.

        Un ennemi que son royaume ne voyait pas peut l'arrêter en chemin (voir
        core/systems/control_zone.py) : unit.tile_id dit alors où elle se trouve.

        Args:
            unit: L'unité à déplacer
            target_tile_id: ID de la tuile de destination
            zone: ce que son royaume sait des zones de contrôle, si c'est déjà calculé
            path: trajet qu'impose un ordre de marche. Sans lui, le joueur ou l'IA déplace l'unité
                de son propre chef, ce qui annule l'ordre qu'elle suivait.

        Returns:
            True si le mouvement a réussi, False sinon

        Author : Victor
        """
        # Utiliser le système centralisé
        origin = unit.tile_id
        ordered = path is not None
        path = self.movement.follow_path(self.state, unit, target_tile_id, zone, path)
        if len(path) > 1:
            self._leave_city(origin, unit.owner)
        if path and not ordered:
            self.orders.leave(unit)
        if len(path) > 1:
            self._try_occupy(unit)
            # Mettre à jour la visibilité après le mouvement
            self.visibility.update(self.state)
            if not self._ai_playing:
                self.diplomacy.look(self.state.current_player, self.state.visibility)
            self._announce(UnitMoved, unit, origin, tuple(path))
            for tile_id in path[1:]:  # même en passant
                self._explore(tile_id, unit.owner, unit)
            if unit.is_boat:
                self._check_blockades()
            self._check_conquest()
        return bool(path)

    def remove_unit(self, unit: Unit) -> bool:
        """
        Retire une unité du jeu (mort, destruction, etc.).

        Args:
            unit: L'unité à retirer

        Returns:
            True si l'unité a été retirée, False sinon

        Author : Victor
        """
        if unit in self.state.units:
            self._announce(UnitRemoved, unit)

        self._leave_city(unit.tile_id, unit.owner)

        # Retirer de la tuile
        tile = self.state.map.tiles.get(unit.tile_id)
        if tile:
            tile.remove_unit(unit)

        # Retirer de la liste des unités
        if unit in self.state.units:
            self.state.units.remove(unit)
            self.orders.leave(unit)
            self.characters.unit_gone(unit)
            self.visibility.update(self.state)
            self.state.update_fow()
            if unit.is_boat:
                self._check_blockades()
            self._log(f"✅ Unité {unit.id} retirée du jeu")
            return True
        return False

    def disband_plan(self, units: Iterable[Unit], owner: int) -> DisbandPlan:
        """Ce que donnerait le renvoi de ces unités : or économisé, matériaux rendus et refus."""
        return disband_plan(self, units, owner)

    def disband_units(self, units: Iterable[Unit], owner: int) -> DisbandPlan:
        """Renvoie les unités d'une liste qui peuvent l'être (voir core/systems/disband.py).

        Les matériaux rendus vont au réseau de la ville la plus proche de chacune.

        Returns:
            Ce qui a été fait : unités parties, or économisé par tour, matériaux et refus.
        """
        plan = self.disband_plan(units, owner)
        for unit in plan.units:
            back = materials_back(self, unit)
            if back:
                network = self.paying_network(unit.tile_id, owner)
                for resource, amount in back.items():
                    network.deposit(resource, amount)
            self._announce(UnitDisbanded, unit)
            self.remove_unit(unit)
        return plan

    def phalanx_plan(self, units: Iterable[Unit], owner: int,
                     pivot: Optional[Unit] = None) -> FormationPlan:
        """Phalange que formeraient ces soldats, ou un seul avec ses voisins, et sinon pourquoi."""
        units = list(units)
        if len(units) == 1:
            return plan_around(self.state, units[0], owner)
        return plan_among(self.state, units, owner, pivot)

    def form_phalanx(self, units: Iterable[Unit], owner: int,
                     pivot: Optional[Unit] = None) -> Optional[Unit]:
        """Réunit trois soldats en une phalange (voir core/systems/formation.py).

        Args:
            units: les trois soldats, ou celui qui appelle deux de ses voisins
            pivot: soldat dont la phalange prend la tuile, s'il touche les deux autres

        Returns:
            La phalange, qui a fini son tour, ou None si c'est refusé (rien ne change alors).
        """
        plan = self.phalanx_plan(units, owner, pivot)
        if plan.error is not None:
            return None
        self._announce(SoldiersGathered, plan.soldiers)
        leaders = (self.state.roster.of_unit(s.id) for s in plan.soldiers)
        leader = next((c for c in leaders if c is not None), None)
        place = plan.soldiers[0].tile_id
        # La phalange reprend l'occupation que tenait le soldat dont elle prend la tuile
        held = [(c, c.occupation) for c in self.state.cities if c.center_tile_id == place]
        for soldier in plan.soldiers:
            self.remove_unit(soldier)
        phalanx = self.spawn_unit(UnitType.PHALANX, place, owner)
        for city, occupation in held:
            city.occupation = occupation
        phalanx.hp, phalanx.upkeep_cost = plan.hp, plan.upkeep
        phalanx.has_moved = phalanx.has_attacked = True
        if leader is not None:  # la phalange reste sous les ordres de ses soldats
            leader.units.append(phalanx.id)
        phalanx.has_fought = any(soldier.has_fought for soldier in plan.soldiers)
        phalanx.turns_without_supply = max(s.turns_without_supply for s in plan.soldiers)
        return phalanx

    #  Gestion du combat
    def attack_unit(self, attacker: Unit, target_tile_id: int) -> dict:
        """
        Attaque une unité sur une tuile cible.
        Délègue toute la logique à Combat, ne gère que les effets de bord.
        Retourne le dict complet : success, damage, defender, defender_killed,
        counter_damage, attacker_killed, splash.
        Author : Victor et Xavier
        """
        result = self.combat.execute_attack(self.state, attacker, target_tile_id)
        if result["success"]:
            self.orders.leave(attacker)
            self.orders.on_attack([result["defender"], *(u for u, _, _ in result["splash"])])
            self._announce(
                UnitAttacked, attacker, result["defender"], result["damage"],
                result["counter_damage"], result["splash"],
            )

        if result["defender_killed"]:
            self.diplomacy.on_kill(attacker.owner, result["defender"])
            self._mourn(result["defender"], journal.COMBAT)
            self.characters.unit_killed(result["defender"], attacker)
            self.remove_unit(result["defender"])  # Effet de bord : retirer l'unité du jeu
            # (remove_unit met déjà à jour la visibilité)
        if result["attacker_killed"]:
            self._mourn(attacker, journal.COMBAT)
            self.characters.unit_killed(attacker, result["defender"])
            self.remove_unit(attacker)  # Tué par la riposte
        for victim, _, killed in result["splash"]:
            if killed:
                self.diplomacy.on_kill(attacker.owner, victim)
                self._mourn(victim, journal.COMBAT)
                self.characters.unit_killed(victim, attacker)
                self.remove_unit(victim)  # Tué par les dégâts de zone

        self._check_conquest()
        return result

    # ========== JOURNAL ==========

    def note(self, kingdom_id: int, kind: str, level: str, subject: str,
             tile_id: Optional[int] = None, seen: bool = True) -> None:
        """Inscrit au journal d'un joueur humain ; les IA n'en ont pas."""
        if kingdom_id in self.state.human_ids:
            self.state.journal.add(
                kingdom_id, journal.Entry(self.state.turn, kind, level, subject, tile_id, seen)
            )

    def take_losses(self, kingdom_id: int) -> list:
        """Pertes à annoncer à un joueur (voir core/journal.py), une seule fois."""
        return self.state.journal.take_unseen(kingdom_id)

    def _mourn(self, unit: Unit, cause: str) -> None:
        """Une unité est morte : son propriétaire l'apprend, et lui seul."""
        self.note(unit.owner, cause, "danger", unit.unit_type.name, unit.tile_id, seen=False)

    # ========== ACHATS ==========

    @staticmethod
    def unit_cost(unit_type: UnitType) -> Dict[str, int]:
        """Coût d'achat d'une unité, par ressource (source unique pour l'UI et les IA)."""
        return {"gold": UNIT_CLASS_MAP[unit_type].BASE_COST, **UNIT_MATERIALS.get(unit_type, {})}

    def paying_city(self, tile_id: int, owner: int) -> Optional[City]:
        """Ville dont le réseau paie ce qui se fait sur une tuile : la plus proche du royaume.

        À égale distance, celle qui possède la tuile, puis la plus ancienne. None si le
        royaume n'a aucune ville : c'est alors sa bourse de départ qui paie.
        """
        cities = self.state.get_cities_by_owner(owner)
        if len(cities) <= 1 or tile_id not in self.state.map.tiles:
            return cities[0] if cities else None
        centers = {city.center_tile_id: city for city in reversed(cities)}
        tiles, seen, ring = self.state.map.tiles, {tile_id}, {tile_id}
        while ring:
            nearest = [centers[t] for t in ring if t in centers]
            if nearest:
                return min(nearest, key=lambda c: (tile_id not in c.tile_ids, c.id))
            ring = {n for t in ring for n in tiles[t].neighbors} - seen
            seen |= ring
        return cities[0]  # tuile isolée de toute ville

    def paying_network(self, tile_id: int, owner: int) -> Optional[Network]:
        """Inventaire commun qui paie ce qui se fait sur une tuile, None sans ville."""
        city = self.paying_city(tile_id, owner)
        return None if city is None else network_of(self.state, city)

    def can_afford(
        self, owner: int, cost: Dict[str, int], tile_id: Optional[int] = None
    ) -> bool:
        """Indique si un coût peut être payé sur une tuile, ou à défaut par un réseau au moins."""
        if not self.state.get_cities_by_owner(owner):
            resources = self.state.player_resources.get(owner, {})
            return all(resources.get(res, 0) >= amount for res, amount in cost.items())
        if tile_id is not None:
            return self.paying_network(tile_id, owner).can_pay(cost)
        return any(network.can_pay(cost) for network in city_networks(self.state, owner))

    def _pay(self, owner: int, cost: Dict[str, int], tile_id: int) -> None:
        """Débite un coût déjà validé par can_afford() pour cette tuile."""
        network = self.paying_network(tile_id, owner)
        if network is not None:
            network.pay(cost)
            return
        resources = self.state.player_resources[owner]
        for res, amount in cost.items():
            resources[res] -= amount

    def can_recruit_at(self, tile_id: int, owner: int) -> bool:
        """Tuile du territoire, ou eau qui le borde : une ville ne possède jamais d'eau."""
        tile = self.state.map.tiles.get(tile_id)
        if tile is None:
            return False
        cities = self.state.get_cities_by_owner(owner)
        if any(tile_id in city.tile_ids for city in cities):
            return True
        return tile.is_water() and any(tile.neighbors & city.tile_ids for city in cities)

    def buy_unit(self, unit_type: UnitType, tile_id: int, owner: int) -> Optional[Unit]:
        """Achète une unité et la place sur une tuile où le royaume peut recruter.

        Le réseau de la ville la plus proche paie (voir paying_city).

        Returns:
            L'unité créée, ou None si l'achat est refusé (rien n'est alors débité).
        """
        if UNIT_CLASS_MAP[unit_type].RANKS > 1 or not self.can_recruit_at(tile_id, owner):
            return None
        cost = self.unit_cost(unit_type)
        if not self.can_afford(owner, cost, tile_id):
            return None

        unit = self.spawn_unit(unit_type, tile_id, owner)
        if unit is not None:
            self._pay(owner, cost, tile_id)
            self._explore(tile_id, owner, unit)
        return unit

    def can_buy_tile(self, tile_id: int, city: City, owner: int) -> bool:
        """Vérifie qu'une ville peut annexer une tuile, ressources comprises.

        La tuile doit être terrestre, libre de toute ville, adjacente au territoire
        et assez proche du centre (voir extension_radius).
        """
        tile = self.state.map.tiles.get(tile_id)
        if city.owner != owner or tile is None or tile.is_water():
            return False
        if not tile.neighbors & city.tile_ids:
            return False
        if any(tile_id in other.tile_ids for other in self.state.cities):
            return False
        if not network_of(self.state, city).can_pay(gc.TILE_BUY_COST):
            return False
        return self.state.map.dist(city.center_tile_id, tile_id) <= extension_radius(self.state, owner)

    def buy_tile(self, tile_id: int, city: City, owner: int) -> bool:
        """Annexe une tuile au territoire d'une ville du royaume, dont le réseau la paie.

        Returns:
            True si la tuile a été achetée, False si l'achat est refusé (rien n'est débité).
        """
        if not self.can_buy_tile(tile_id, city, owner):
            return False
        network_of(self.state, city).pay(gc.TILE_BUY_COST)
        city.tile_ids.add(tile_id)
        self.visibility.update(self.state)
        return True

    # ========== INVENTAIRE DES VILLES ==========

    def upgrade_warehouse(self, city: City, owner: int) -> bool:
        """Bâtit l'entrepôt d'une ville ou l'améliore d'un niveau, aux frais de son réseau.

        Returns:
            False si c'est refusé (rien n'est alors débité).
        """
        cost = city.warehouse_cost
        if city.owner != owner or cost is None:
            return False
        network = network_of(self.state, city)
        if not network.can_pay(cost):
            return False
        network.pay(cost)
        city.warehouse += 1
        self._log(f"Entrepôt de '{city.name}' : niveau {city.warehouse}")
        return True

    def set_reserve(self, city: City, resource: str, amount: int, owner: int) -> bool:
        """Choisit la quantité que le réseau d'une ville garde sans la convertir en or."""
        if city.owner != owner or resource == "gold" or resource not in city.stock:
            return False
        network_of(self.state, city).set_reserve(resource, amount)
        return True

    def set_all_reserves(self, resource: str, share: float, owner: int) -> bool:
        """Fait garder à chaque réseau du royaume la même part (0 à 1) de sa capacité."""
        if resource not in MATERIALS:
            return False
        for network in city_networks(self.state, owner):
            network.set_reserve(resource, int(network.capacity(resource) * share))
        return True

    def upgrade_all_warehouses(self, owner: int) -> int:
        """Améliore d'un niveau tous les entrepôts que warehouse_plan() retient.

        Returns:
            Le nombre d'entrepôts améliorés.
        """
        cities, _ = warehouse_plan(self.state, owner)
        return sum(self.upgrade_warehouse(city, owner) for city in cities)

    # ========== RÉVOLTES ==========

    def appease_error(self, city: City, owner: int) -> Optional[str]:
        """Raison pour laquelle un royaume ne peut pas apaiser une ville, ou None."""
        if city.owner != owner or city not in self.state.cities:
            return "Cette ville n'est pas à vous"
        cost = appease_cost(self.state, city)
        if cost is None:
            return f"{city.name} est calme"
        gold = self.state.player_resources[owner]["gold"]
        if gold < cost["gold"]:
            return f"Il faut {cost['gold']} or pour apaiser {city.name}, le trésor en a {gold:g}"
        return None

    def appease_city(self, city: City, owner: int) -> bool:
        """Paie pour mettre fin à la révolte d'une ville, ou pour l'éviter pendant l'alerte.

        Returns:
            False si c'est refusé (rien n'est alors débité, voir appease_error).
        """
        if self.appease_error(city, owner) is not None:
            return False
        network_of(self.state, city).pay(appease_cost(self.state, city))
        self.state.active_events.remove(unrest_in(self.state, city))
        self._log(f"La ville '{city.name}' est apaisée")
        return True

    # ========== GESTION DES TOURS ==========

    def end_turn(self):
        """
        Termine le tour du joueur courant et passe la main au joueur humain suivant.

        Après le dernier, fait jouer les IA, clôt le round et rend la main au premier.
        Les joueurs éliminés sont sautés. state.current_player désigne ensuite celui
        qui a la main.

        L'appel est synchrone. Quoi qu'il arrive, la main est rendue à un joueur :
        la partie ne peut pas rester verrouillée en AI_TURN.

        Author : Victor
        """
        if self._ai_playing:
            return  # une IA ne peut pas terminer le round elle-même
        self._march(self.state.current_player)
        self._play_characters(self.state.current_player)
        self.diplomacy.close_turn(self.state.current_player)

        next_player = self._next_human()
        if next_player is not None:
            self._start_human_turn(next_player)
            return

        try:
            self._run_ai_turns()
            self._end_round()
        finally:
            self._start_human_turn(self._first_human())

    def _march(self, kingdom_id: int) -> None:
        """Fait avancer les unités en marche d'un joueur, puis annonce les blocus qui en résultent."""
        if not self.orders.followers(kingdom_id):
            return
        self._marching = True
        try:
            self.orders.end_turn(kingdom_id)
        finally:
            self._marching = False
        self._check_blockades()

    def _play_characters(self, kingdom_id: int) -> None:
        """Fait agir les personnages d'un joueur, après ses propres ordres de marche."""
        if not self.characters.of(kingdom_id):
            return
        self._marching = True  # les blocus qu'ils posent sont annoncés en une fois
        try:
            self.characters.end_turn(kingdom_id)
        finally:
            self._marching = False
        self._check_blockades()

    def _playing_humans(self) -> List[int]:
        """Joueurs humains encore en jeu, dans l'ordre du tour."""
        eliminated = Victory.eliminated_humans(self.state)
        return [kid for kid in self.state.human_ids if kid not in eliminated]

    def _next_human(self) -> Optional[int]:
        """Joueur humain qui doit encore jouer ce round, None si tous ont joué."""
        order, current = self.state.turn_order, self.state.current_player
        if current not in order:
            return None
        waiting = set(order[order.index(current) + 1:])
        return next((kid for kid in self._playing_humans() if kid in waiting), None)

    def _first_human(self) -> int:
        """Joueur humain qui ouvre un round. S'ils sont tous éliminés, la main ne change pas."""
        return next(iter(self._playing_humans()), self.state.current_player)

    def _start_human_turn(self, kingdom_id: int) -> None:
        """Rend la main à un joueur humain, avec son propre point de vue."""
        state = self.state
        state.phase = TurnPhase.PLAYER_TURN
        state.current_kingdom_idx = (
            state.turn_order.index(kingdom_id) if kingdom_id in state.turn_order else 0
        )
        state.set_current_player(kingdom_id)
        self._settle_occupations(kingdom_id)
        if state.get_kingdom(kingdom_id) is not None:
            self.diplomacy.look(kingdom_id, state.visibility)
        self.orders.start_turn(kingdom_id)

    def _run_ai_turns(self) -> None:
        """Fait jouer chaque contrôleur IA enregistré, dans l'ordre de turn_order.

        Une exception dans une IA est tracée puis ignorée : son tour s'arrête là,
        les royaumes suivants jouent normalement.
        """
        self.state.phase = TurnPhase.AI_TURN
        self._ai_playing = True
        try:
            for idx, kingdom_id in enumerate(self.state.turn_order):
                if kingdom_id not in self.state.human_ids:
                    self._settle_occupations(kingdom_id)
                controller = self._ai_controllers.get(kingdom_id)
                if controller is None:
                    continue
                self.state.current_kingdom_idx = idx
                try:
                    controller.play_turn(self.state, self)
                except Exception:
                    print(f"[IA] Erreur pendant le tour du royaume {kingdom_id}, tour abandonné")
                    traceback.print_exc()
                self.state.ai_memory[kingdom_id] = recall.snapshot(controller)
        finally:
            self._ai_playing = False
        self.needs_ui_update = True

    def _end_round(self) -> None:
        """
        Clôt le round une fois que tous les royaumes ont joué.

        Actions effectuées :
        - Mise à jour de l'économie (ressources, entretien)
        - Réinitialisation des mouvements des unités
        - Incrémentation du compteur de tours
        - Mise à jour de la visibilité

        Author : Victor
        """
        print(f"\n{'='*50}")
        print(f"Fin du tour {self.state.turn}")
        print(f"{'='*50}")

        if not self.state.history.curves:
            self._record_history()  # point de départ des courbes : début de partie ou chargement

        # Revenus de la diplomatie, avant l'entretien qu'ils peuvent payer
        self.diplomacy.update()

        self._check_blockades(round_over=True)

        # Mettre à jour l'économie
        self.economy.update(self.state)
        for city in self.economy.starved:
            self.note(city.owner, journal.FAMINE, "danger", city.name, city.center_tile_id, seen=False)
        self._apply_attrition()
        self._heal_units()

        # Faire avancer la recherche (après l'économie : les Universités dépendent du trésor)
        self.last_completed_research = self.research.update(self.state)

        # Événements aléatoires (après l'économie, qui applique ceux déjà en cours)
        self.last_events = self.events.update(self.state)
        if self.last_events:
            self.needs_ui_update = True  # un incendie change la carte
        for human in self.state.human_ids:
            for event in visible_events(self.state, self.last_events, human):
                self.note(human, journal.NEWS, event.level,
                          f"{event.title} : {event.description}", event.tile_id)

        # Réinitialiser le mouvement de toutes les unités
        for unit in self.state.units:
            unit.reset_turn()

        # Incrémenter le tour
        self.state.turn += 1

        # update des villes
        for city in self.state.cities:
            city.age += 1
            if city.age in gc.CITY_MIN_TURN_EXTENTION_AVAILABLE:
                print(f"La ville '{city.name}' peut être étendue (âge {city.age})")
                city.expend_territory(self.state)
                self.needs_ui_update = True

        # Mettre à jour la visibilité
        self.visibility.update(self.state)
        self.state.update_fow()

        # Une victoire ou l'élimination de tous les joueurs humains termine la partie
        Victory.update(self.state)
        eliminated = Victory.eliminated_humans(self.state)
        self.last_eliminated = [kid for kid in eliminated if kid not in self._eliminated]
        self._eliminated = eliminated
        self._record_history()

        print(f"\n{'='*50}")
        print(f"Début du tour {self.state.turn}")
        print(f"{'='*50}\n")

    def _record_history(self) -> None:
        """Relève les chiffres du tour, pour les graphiques de fin de partie."""
        state = self.state
        state.history.record(
            state, [k.kingdom_id for k in state.kingdoms if Victory.is_eliminated(state, k.kingdom_id)]
        )

    def _apply_attrition(self) -> None:
        """Applique l'attrition logistique et retire les unités qui en meurent."""
        for unit in Logistics.update(self.state):
            print(f"💀 {unit.unit_type.name} {unit.id} succombe au manque de ravitaillement")
            self._mourn(unit, journal.SUPPLY)
            self.characters.unit_killed(unit)
            self.remove_unit(unit)

    def _check_blockades(self, round_over: bool = False) -> None:
        """Annonce les blocus commencés ou levés, une seule fois pour les IA ou pour des marches."""
        if round_over or not (self._ai_playing or self._marching):
            update_blockades(self.state, self.diplomacy.tell)

    def _heal_units(self) -> None:
        """Soigne les blessés abrités par une ville et répare les navires près d'un port."""
        healed = heal_units(self.state, self.economy.unpaid)
        if healed:
            self._announce(UnitsHealed, healed)

    # Gestion des villes

    def _try_occupy(self, unit: Unit) -> None:
        """Commence l'occupation de la ville ennemie au centre de laquelle l'unité vient d'entrer.

        Une ville défendue ne peut pas l'être : une tuile occupée est inaccessible au mouvement.
        """
        if not can_occupy(unit):
            return
        for city in self.state.cities:
            if city.center_tile_id == unit.tile_id and can_capture(self.state, unit.owner, city.owner):
                self._occupy(city, unit.owner)

    def _occupy(self, city: City, kingdom_id: int) -> None:
        city.occupation = Occupation(
            kingdom_id, self.state.turn, war_start(self.state, kingdom_id, city.owner)
        )
        self.needs_ui_update = True
        self.diplomacy.tell(
            city.owner, f"{city.name} est occupée par {name_of(self.state, kingdom_id)} : délogez "
            "l'unité avant son prochain tour, sinon la ville est prise", "danger",
            city.center_tile_id,
        )
        self.diplomacy.tell(
            kingdom_id, f"Vous occupez {city.name} : restez-y, elle sera à vous à votre prochain "
            "tour", "info", city.center_tile_id,
        )

    def _leave_city(self, tile_id: int, kingdom_id: int) -> None:
        """Une unité quitte une tuile : l'occupation qu'elle y tenait cesse."""
        for city in self.state.cities:
            if city.center_tile_id == tile_id and city.occupation is not None \
                    and city.occupation.kingdom == kingdom_id:
                city.occupation = None
                self.needs_ui_update = True

    def _settle_occupations(self, kingdom_id: int) -> None:
        """Début du tour d'un royaume : prend les villes qu'il occupe depuis un tour.

        Une de ses unités restée au centre d'une ville redevenue ennemie, après une paix, se met
        à l'occuper.
        """
        for city in list(self.state.cities):
            unit = holder(self.state, city)
            if unit is None or unit.owner != kingdom_id:
                continue
            if occupier(self.state, city) is None:
                if can_capture(self.state, kingdom_id, city.owner):
                    self._occupy(city, kingdom_id)
            elif city.occupation.turn < self.state.turn:
                self._take(city, unit)

    def _take(self, city: City, unit: Unit) -> None:
        """L'occupation aboutit : la ville change de mains."""
        loser = city.owner
        self.capture_city(city, unit.owner)
        self.state.update_fow()
        self.diplomacy.tell(
            loser, f"{city.name} est tombée aux mains de {name_of(self.state, unit.owner)}", "danger",
            city.center_tile_id,
        )
        self.diplomacy.tell(unit.owner, f"{city.name} est à vous", "success", city.center_tile_id)
        self._announce(CityCaptured, unit)
        self._check_conquest()

    def capture_city(self, city: City, new_owner: int) -> None:
        """Transfère une ville à un autre royaume, avec son territoire et ses bâtiments.

        Le vainqueur prend aussi sa part de l'inventaire de son réseau et de l'or du royaume,
        selon ses capacités de stockage.
        """
        self.characters.city_lost(city)
        old_owner = city.owner
        self.state.history.note(self.state.turn, CAPTURE, new_owner, old_owner, city.name)
        self.diplomacy.on_capture(old_owner, new_owner)
        network_of(self.state, city).balance()
        city.reserves = {}  # les minimums choisis par le perdant n'engagent pas le vainqueur
        city.owner = new_owner
        city.occupation = None
        self.state.memories.setdefault(old_owner, memory.Memory()).learn_capture(city)
        if new_owner in self.state.player_resources:
            self.state.player_resources[new_owner].settle()
        self.visibility.update(self.state)
        self.needs_ui_update = True
        print(f"🏰 La ville '{city.name}' passe du royaume {old_owner} au royaume {new_owner}")

    def found_city_error(self, tile_id: int) -> Optional[str]:
        """Raison pour laquelle aucune ville ne peut être fondée sur une tuile, ou None.

        Une ville se fonde sur une terre libre de tout territoire, à CITY_MIN_SPACING tuiles
        au moins de tout autre centre, allié ou étranger : le nombre de villes est borné par
        la place. La distance se mesure par la terre ; une ville sur l'autre rive ne gêne pas.
        """
        tile = self.state.map.tiles.get(tile_id)
        if tile is None:
            return f"Tuile {tile_id} inexistante"
        if tile.is_water():
            return "Impossible de fonder une ville sur l'eau"
        if any(tile_id in city.tile_ids for city in self.state.cities):
            return "Cette tuile appartient déjà à une ville"
        too_close = too_close_tiles(self.state.map, tile_id)
        if any(city.center_tile_id in too_close for city in self.state.cities):
            return f"Une autre ville est à moins de {gc.CITY_MIN_SPACING} tuiles par la terre"
        return None

    def can_found_city(self, tile_id: int) -> bool:
        """Indique si un colon peut fonder une ville sur cette tuile (voir found_city_error)."""
        return self.found_city_error(tile_id) is None

    def found_city(self, colon_unit: Unit, city_name: Optional[str] = None) -> bool:
        """
        Fonde une ville à l'emplacement d'un colon.

        Args:
            colon_unit: L'unité colon qui fonde la ville
            city_name: Nom de la ville (optionnel, généré automatiquement si None)

        Returns:
            True si la ville a été fondée, False sinon

        Author : Victor
        """
        # Vérifier que c'est bien un colon
        if colon_unit.unit_type != UnitType.COLON:
            print(f"❌ Seul un colon peut fonder une ville")
            return False

        # Vérifier que l'emplacement est permis
        error = self.found_city_error(colon_unit.tile_id)
        if error is not None:
            self._log(f"❌ {error}")
            return False

        self._create_city(colon_unit, city_name)
        return True

    def _create_city(self, colon_unit: Unit, city_name: Optional[str] = None) -> None:
        """Remplace un colon par une ville, sans vérifier l'emplacement."""
        # Générer un nom de ville si non fourni
        if city_name is None:
            city_name = self._generate_city_name(colon_unit.owner)

        new_city = City(
            name=city_name,
            owner=colon_unit.owner,
            center_tile_id=colon_unit.tile_id,
            state=self.state,
        )
        self.state.add_city(new_city)

        # Calculer la production initiale
        new_city.calculate_production(self.state.map)

        self._explore(colon_unit.tile_id, colon_unit.owner)

        # Retirer le colon du jeu
        self._announce(CityFounded, colon_unit)
        self.remove_unit(colon_unit)

        print(f"✅ Ville '{city_name}' fondée sur la tuile {colon_unit.tile_id} par le royaume {colon_unit.owner}")

    def _generate_city_name(self, owner: int) -> str:
        """
        Génère un nom de ville automatiquement.

        Args:
            owner: ID du joueur propriétaire

        Returns:
            Nom de la ville

        Author : Victor, modifié par Xavier
        """
        # Listes de noms de villes, je dois avouer avoir une inspiration limitée
        city_names = [
            "Nova", "Bourg Palette", "Arcadia", "Zenith", "Aurora",
            "Elysium", "Olympus", "Volucité", "Atlantis", "Avalon",
            "Carmin-sur-mer", "Kaamelott", "Eden", "Relifac-le-Haut",
            "Utopia", "Paradis", "Lavanville", "Harmonie", "Prospérité",
            "Liberté", "Féli-Cité", "Espoir", "Lumière",
            "Auffrac-les-Congères", "Victorville", "Cap-de-ville",
            "Gloire", "Honneur",
        ]
        # Récupérer les noms déjà utilisés
        used_names = {city.name for city in self.state.cities if city.owner == owner}
        # Trouver les noms disponibles
        available_names = [name for name in city_names if name not in used_names]

        if available_names:                # Piocher un nom aléatoire parmi les disponibles
            return self.state.rng.choice(available_names)

        # Si tous les noms sont pris, ajouter un numéro
        base_name = city_names[0]
        counter = 1
        while f"{base_name} {counter}" in used_names:
            counter += 1
        return f"{base_name} {counter}"

    # Gestion du terrain / placement initial
    def get_corner_tile(
        self, corner: str, candidates: Optional[Iterable[int]] = None
    ) -> Optional[int]:
        """Retourne l'ID de la tuile non-occupée la plus proche d'un coin.

        Coins acceptés : "top_left", "bottom_right", "top_right", "bottom_left".
        Si candidates est fourni, seules ces tuiles sont considérées.

        Author : Xavier, modifié par Victor
        """
        if candidates is None:
            candidates = self.state.map.tiles
        tiles = [self.state.map.tiles[tile_id] for tile_id in candidates]
        corner_keys = {
            "top_left":     (lambda t: t.center[0] + t.center[1], False),
            "bottom_right": (lambda t: t.center[0] + t.center[1], True),
            "top_right":    (lambda t: t.center[0] - t.center[1], True),
            "bottom_left":  (lambda t: t.center[0] - t.center[1], False),
        }
        key_fn, reverse = corner_keys.get(corner, corner_keys["top_left"])
        for tile in sorted(tiles, key=key_fn, reverse=reverse):
            if not tile.has_units():
                return tile.id

        return None

    def setup_start_units(self) -> None:
        """Donne à chaque grand royaume son stock (START_RESOURCES) et son colon de départ.

        L'ordre des coins suit l'ordre dans turn_order :
          index 0 → top_left, 1 → bottom_right, 2 → top_right, 3 → bottom_left, ...
        Le départ est la tuile viable la plus proche du coin (voir viable_start_tiles),
        à START_MIN_SPACING tuiles au moins des autres départs, ou à défaut le plus loin
        possible d'eux.

        Author : Victor
        """
        corners = ["top_left", "bottom_right", "top_right", "bottom_left"]
        viable = viable_start_tiles(self.state.map)
        starts = []
        kingdom_ids = [
            kid for kid in self.state.turn_order if not self.state.get_kingdom(kid).is_city_state
        ]
        for i, kingdom_id in enumerate(kingdom_ids):
            corner = corners[i % len(corners)]
            distances = hop_distances(self.state.map, starts)
            farthest = max((distances.get(t, gc.START_MIN_SPACING) for t in viable), default=0)
            spacing = min(gc.START_MIN_SPACING, farthest)
            spaced = [t for t in viable if distances.get(t, spacing) >= spacing]
            tile_id = self.get_corner_tile(corner, spaced)
            if tile_id is not None:
                unit = self.spawn_unit(UnitType.COLON, tile_id, owner=kingdom_id)
                starts.append(tile_id)
                self.state.player_resources[kingdom_id].update(gc.START_RESOURCES)
            else:
                print(f"⚠️ Impossible de trouver une tuile de départ pour le royaume {kingdom_id}")

    def start_research(self, kingdom_id: int, tech_id: str) -> bool:
        """Choisit la recherche en cours d'un royaume. Retourne False si elle est impossible."""
        kingdom = self.state.get_kingdom(kingdom_id)
        return kingdom is not None and self.research.start(kingdom, tech_id)

    def queue_research(self, kingdom_id: int, tech_id: str) -> bool:
        """Ajoute une technologie et ses prérequis manquants à la fin de la file de recherches."""
        kingdom = self.state.get_kingdom(kingdom_id)
        return kingdom is not None and self.research.enqueue(kingdom, tech_id)

    def unqueue_research(self, kingdom_id: int, tech_id: str) -> bool:
        """Retire de la file une technologie et celles qui en dépendent."""
        kingdom = self.state.get_kingdom(kingdom_id)
        return kingdom is not None and self.research.dequeue(kingdom, tech_id)

    def move_research(self, kingdom_id: int, tech_id: str, step: int) -> bool:
        """Avance (-1) ou recule (1) une technologie dans la file ; voir Research.move_error()."""
        kingdom = self.state.get_kingdom(kingdom_id)
        return kingdom is not None and self.research.move(kingdom, tech_id, step)

    def setup_city_states(self, count: int) -> List[Kingdom]:
        """Crée des cités-états : royaumes IA dont l'unique ville est déjà fondée et gardée.

        Comme tous les royaumes, elles commencent neutres.

        À appeler après setup_start_units(), car elles sont placées loin des unités et
        des villes existantes. Les contrôleurs sont enregistrés à part.

        Returns:
            Les royaumes créés, moins de count si la carte ou les identités manquent.
        """
        viable = viable_start_tiles(self.state.map)
        created = []
        for name, color in gc.CITY_STATE_IDENTITIES[:count]:
            occupied = [u.tile_id for u in self.state.units]
            occupied += [tile_id for city in self.state.cities for tile_id in city.tile_ids]
            tile_id = pick_city_state_tile(self.state.map, viable, occupied)
            if tile_id is None:
                break

            kingdom = Kingdom(
                kingdom_id=max(k.kingdom_id for k in self.state.kingdoms) + 1,
                name=name,
                color=color,
                is_ai=True,
                is_city_state=True,
                ai_params=dict(gc.CITY_STATE_AI_PARAMS),
            )
            self.state.add_kingdom(kingdom)
            # Sans contrôle : sur une carte exiguë, la place manque pour l'écart entre villes
            self._create_city(self.spawn_unit(UnitType.COLON, tile_id, kingdom.kingdom_id), name)
            self.spawn_unit(UnitType.SOLDIER, tile_id, kingdom.kingdom_id)
            created.append(kingdom)
        return created

    def build_construction(self, tile, construction_name: str, player: int) -> bool:
        """Construit un bâtiment sur la tuile si le joueur a les ressources nécessaires.

        Règles : voir available_constructions() ; de plus, on ne construit pas
        sur le territoire d'un autre royaume. Le réseau de la ville la plus proche paie.

        Author : Victor
        """
        cls = CONSTRUCTION_CLASSES.get(construction_name)
        if cls is None:
            return False

        owning_city = next((c for c in self.state.cities if tile.id in c.tile_ids), None)
        if owning_city is not None and owning_city.owner != player:
            return False
        if cls not in available_constructions(tile, owning_city, is_coastal(tile, self.state.map.tiles)):
            return False

        if not self.can_afford(player, cls.COST, tile.id):
            return False
        self._pay(player, cls.COST, tile.id)

        tile.constructions.append(cls(tile))
        self._log(f"Construction '{construction_name}' bâtie sur tuile {tile.id} par joueur {player}")
        if construction_name != "Route":  # une route passe à côté, un bâtiment la recouvre
            self._explore(tile.id, player)
        return True
