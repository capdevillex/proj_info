import random
from enum import Enum, auto
from typing import Dict, List, Optional, Set, Tuple

from config import GameConfig as gc
from core.characters.model import Roster
from core.history import History
from core.journal import Journal
from core import memory
from core.relations import DiplomacyState, partners_of
from core.ruins import observe
from core.treasury import TreasuryHolder
from world.biome import Biome
from world.map import Map
from world.resources import Resource
from world.unit import Unit
from world.city import City
from world.kingdom import Kingdom
from world.technology import kingdom_effect


class TurnPhase(Enum):
    """Phase active dans le cycle de tour.
    Author : Victor"""
    PLAYER_TURN = auto()  # le joueur humain peut interagir
    AI_TURN = auto()      # une IA est en train de jouer, input verrouillé


class GameState(TreasuryHolder):
    def __init__(self, width, height, seed, tile_area, log):
        """Author : Victor"""
        self.map = Map(width, height, seed, avg_cells_per_tile=tile_area, log=log)
        self.units: List[Unit] = []
        self.cities: List[City] = []

        # Joueur humain qui a la main, et dont l'interface montre le point de vue
        self.current_player = 0

        self.turn = 0

        # Hasard de la partie (événements, extension et noms des villes, IA), à part de celui
        # de la génération de la carte et sauvegardé : recharger ne le remet pas au début
        self.rng = random.Random(f"partie/{seed}")

        # Tuiles modifiées depuis la génération : {tile_id: (biome, ressource)}. La carte
        # étant régénérée depuis la seed au chargement, ces écarts doivent être sauvegardés.
        self.tile_changes: Dict[int, Tuple[Biome, Resource]] = {}

        # Royaumes
        # Créer le royaume joueur par défaut
        name, color = gc.HUMAN_KINGDOMS[0]
        player_kingdom = Kingdom(
            kingdom_id=0,
            name=name,
            color=color,
            is_ai=False,
        )
        self.kingdoms: List[Kingdom] = [player_kingdom]

        # Ordre de jeu : liste d'IDs de royaumes, dans l'ordre du tour.
        # Le joueur (0) joue en premier, puis les IA dans l'ordre d'ajout.
        self.turn_order: List[int] = [0]

        # Index courant dans turn_order (utilisé pendant la phase IA)
        self.current_kingdom_idx: int = 0

        # Phase du tour en cours
        self.phase: TurnPhase = TurnPhase.PLAYER_TURN

        # Ressources par royaume (clé = kingdom_id) : total des inventaires de ses villes
        self.player_resources = {0: {}}

        # Bitmasks pour la gestion de visibilité des tuiles
        # Ces deux masques sont ceux du joueur courant (voir set_current_player)
        self.discovered = 0  # Terra Incognita
        self.visibility = 0  # Fog of war
        # Tuiles découvertes par les autres royaumes, humains en attente compris
        # (kingdom_id -> bitmask)
        self.kingdom_discovered: Dict[int, int] = {}
        self.use_ti = False
        self.use_fow = False

        # Ruines à explorer : {tile_id: Ruin}, voir core/ruins.py
        self.ruins: dict = {}

        # Dernier état vu par chaque royaume des tuiles qu'il ne voit plus, voir core/memory.py
        self.memories: Dict[int, memory.Memory] = {}

        # Fin de partie (voir core/systems/victory.py)
        self.winner: Optional[int] = None  # royaume vainqueur, None si personne
        self.victory_type: Optional[str] = None  # None tant que la partie n'est pas finie
        self.victory_turn: Optional[int] = None
        self.end_acknowledged = False  # le joueur a choisi de continuer malgré la fin
        self.wealth_streaks: Dict[int, int] = {}  # tours consécutifs au-dessus du seuil d'or
        self.settled_kingdoms: Set[int] = set()  # royaumes ayant déjà eu une ville ou un colon

        # Relations entre royaumes (voir core/systems/diplomacy.py)
        self.diplomacy = DiplomacyState()

        # Liaisons maritimes coupées : ports -> royaumes prévenus (voir core/systems/blockade.py)
        self.blockades = {}

        # Personnages : gouverneurs, généraux et explorateurs (voir core/characters/)
        self.roster = Roster()

        # Ordres de marche : {identifiant d'unité: MarchOrder}, voir core/systems/orders.py
        self.orders: dict = {}

        # Événements à durée en cours (ActiveEvent, voir core/systems/events.py)
        self.active_events: list = []

        # Chiffres de chaque tour, pour les graphiques de fin de partie
        self.history = History()

        # Ce que chaque joueur humain a appris, voir core/journal.py
        self.journal = Journal()

        # Ce que retient chaque contrôleur IA d'un tour à l'autre, voir core/ai/recall.py
        self.ai_memory: Dict[int, dict] = {}

        # Sélection actuelle (joueur humain)
        self.selected_unit_id = None
        self.selected_city_id = None

    # Carte
    def change_tile(self, tile_id: int, biome: Biome, resource: Resource) -> None:
        """Change durablement le biome et la ressource d'une tuile.

        À l'appelant d'invalider le rendu (GameEngine.needs_ui_update).
        """
        tile = self.map.tiles[tile_id]
        tile.biome = biome
        tile.resource = resource
        grid = getattr(self.map, "biomes", None)  # biome par cellule, absent des cartes de test
        if grid is not None:
            for x, y in tile.cells:
                grid[y][x] = biome
        self.tile_changes[tile_id] = (biome, resource)

    # Propriétés de tour
    @property
    def active_kingdom_id(self) -> int:
        """ID du royaume dont c'est le tour (joueur ou IA).
        Author : Victor"""
        if not self.turn_order:
            return self.current_player
        return self.turn_order[self.current_kingdom_idx]

    @property
    def is_player_turn(self) -> bool:
        """True si le joueur humain peut interagir.
        Author : Victor"""
        return self.phase == TurnPhase.PLAYER_TURN

    # Gestion des royaumes
    def add_kingdom(self, kingdom: Kingdom) -> None:
        """Enregistre un nouveau royaume et initialise ses ressources.
        Author : Victor"""
        if any(k.kingdom_id == kingdom.kingdom_id for k in self.kingdoms):
            raise ValueError(f"Le royaume {kingdom.kingdom_id} est déjà enregistré")
        self.kingdoms.append(kingdom)
        if kingdom.kingdom_id not in self.turn_order:
            self.turn_order.append(kingdom.kingdom_id)
        if kingdom.kingdom_id not in self.player_resources:
            self.player_resources[kingdom.kingdom_id] = {}

    def get_kingdom(self, kingdom_id: int) -> Optional[Kingdom]:
        """Retourne le Kingdom correspondant à l'ID, ou None.
        Author : Victor"""
        for k in self.kingdoms:
            if k.kingdom_id == kingdom_id:
                return k
        return None

    @property
    def human_ids(self) -> List[int]:
        """IDs des royaumes joués par des humains, dans l'ordre du tour."""
        humans = {k.kingdom_id for k in self.kingdoms if not k.is_ai}
        return [kingdom_id for kingdom_id in self.turn_order if kingdom_id in humans]

    def set_current_player(self, kingdom_id: int) -> None:
        """Donne la main à un royaume humain, avec sa propre terra incognita et son brouillard."""
        if kingdom_id == self.current_player:
            return
        self.kingdom_discovered[self.current_player] = self.discovered
        self.current_player = kingdom_id
        self.discovered = self.kingdom_discovered.pop(kingdom_id, 0)
        self.update_fow()

    # Visibilité
    def _unit_vision(self, unit: Unit) -> int:
        """Bitmask vu par une unité, élargi d'un anneau de tuiles par point de "vision_bonus"."""
        mask = unit.get_visibility_mask(self.map)
        ring = mask  # dernières tuiles ajoutées : les seules dont les voisines restent à voir
        rings = kingdom_effect(self, unit.owner, "vision_bonus")
        rings += self.roster.unit_bonus(unit, "vision")
        for _ in range(int(rings)):
            reached = mask
            while ring:
                lowest = ring & -ring
                for neighbor_id in self.map.tiles[lowest.bit_length() - 1].neighbors:
                    reached |= 1 << neighbor_id
                ring ^= lowest
            ring = reached & ~mask
            mask = reached
        return mask

    def update_fow(self):
        """Met à jour les bitmasks de visibilité pour le joueur humain (current_player).
        Author : Victor"""
        self.visibility = self.get_kingdom_visibility(self.current_player)
        self.update_discovered()
        observe(self, self.current_player, self.visibility)
        memory.observe(self, self.current_player, self.visibility)

    def update_discovered(self):
        """Met à jour le bitmask de découverte en ajoutant les tuiles actuellement visibles.
        Author : Victor"""
        self.discovered |= self.visibility

    def get_kingdom_visibility(self, kingdom_id: int) -> int:
        """Calcule le bitmask de visibilité d'un royaume quelconque (lecture seule).

        Utile pour les IA qui ont besoin de savoir ce qu'elles voient
        sans affecter la visibilité affichée au joueur humain. La vision achetée en fait partie.
        Author : Victor
        """
        return self.own_visibility(kingdom_id) | self.bought_vision(kingdom_id)

    def bought_vision(self, kingdom_id: int) -> int:
        """Bitmask de ce que voient ceux à qui un royaume a acheté la vision."""
        vis = 0
        for seller in self.diplomacy.sellers(kingdom_id, self.turn):
            vis |= self.own_visibility(seller)
        return vis

    def own_visibility(self, kingdom_id: int) -> int:
        """Bitmask de ce que voient les unités et les villes d'un royaume."""
        vis = 0
        for unit in self.units:
            if unit.owner == kingdom_id:
                vis |= self._unit_vision(unit)
        for city in self.cities:
            if city.owner == kingdom_id:
                vis |= city.get_visibility_mask(self.map)
        return vis | self.partner_vision(kingdom_id)

    def partner_vision(self, kingdom_id: int) -> int:
        """Bitmask des villes que montrent à un royaume ses partenaires, s'il a des ambassades."""
        vis = 0
        if kingdom_effect(self, kingdom_id, "partner_vision"):
            partners = partners_of(self, kingdom_id)
            for city in self.cities:
                if city.owner in partners:
                    vis |= city.get_visibility_mask(self.map)
        return vis

    # Villes

    def add_city(self, city: City):
        """
        Ajoute une ville au jeu.

        Args:
            city (City): La ville à ajouter

        Author : Victor
        """
        self.cities.append(city)

        # Initialiser les ressources du joueur si nécessaire
        if city.owner not in self.player_resources:
            self.player_resources[city.owner] = {}
        self.player_resources[city.owner].settle()

    def get_city_by_id(self, city_id: int):
        """
        Trouve une ville par son ID.

        Args:
            city_id (int): ID de la ville

        Returns:
            City: La ville trouvée, ou None

        Author : Victor
        """
        for city in self.cities:
            if city.id == city_id:
                return city
        return None

    def get_city_at_tile(self, tile_id: int):
        """
        Trouve la ville située sur une tuile donnée (tuile centrale).

        Args:
            tile_id (int): ID de la tuile

        Returns:
            City: La ville trouvée, ou None

        Author : Victor
        """
        for city in self.cities:
            if city.center_tile_id == tile_id:
                return city
        return None

    def get_cities_by_owner(self, owner: int):
        """
        Récupère toutes les villes d'un joueur.

        Args:
            owner (int): ID du joueur

        Returns:
            List[City]: Liste des villes du joueur

        Author : Victor
        """
        return [city for city in self.cities if city.owner == owner]
