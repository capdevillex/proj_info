"""
Module de gestion des unités dans le jeu.

Les unités sont des entités placées sur les provinces de la carte.
Elles représentent des éléments du gameplay (soldats, villes, etc.)

Author : Xavier (whole file)
"""

import pygame
from enum import Enum

from config import GameConfig as gc


pygame.init()

font = pygame.font.SysFont(None, 20)
button_font = pygame.font.SysFont(None, 18)


class UnitType(Enum):
    """Types d'unités disponibles"""
    SOLDIER = 1
    CAVALRY = 2
    ARCHER  = 3
    COLON   = 4
    BABY    = 5
    PLANE   = 6
    BOAT    = 7
    ARTILLERY = 8
    PHALANX = 9


class Unit:
    """Classe de base — ne pas instancier directement."""

    #Attention à bein le redéfinir dans chaque type d'unités
    UNIT_TYPE:      UnitType
    MAX_DISTANCE:   int
    ATTACK_RANGE:   int
    BASE_ATTACK:    int
    BASE_DEFENSE:   int
    BASE_HP:        int
    WATER_AFFINITY: bool = False  # chez elle sur l'eau : on peut l'y recruter
    EMBARKS:        bool = True   # peut traverser l'eau, même sans y être chez elle
    SIZE:           int
    BASE_COST :     int
    UPKEEP_COST:    int
    DASH:           bool = False
    FLY :           bool = False
    CARRY:          bool = False
    ESCAPE:         bool = False
    SCOUT:          bool = False
    PERSIST:        bool = False
    LAND_AFFINITY:  bool = True
    SELF_SUPPLIED:  bool = False  # échappe à l'attrition loin des villes
    SIEGE:          bool = False  # ignore la protection des forts
    SPLASH_RADIUS:  int = 0       # rayon (en tuiles) des dégâts de zone autour de la cible
    RANKS:          int = 1       # unités réunies en une seule ; au-delà d'une, elle ne s'achète pas
    MEMBER:         type = None   # leur classe



    _unit_counter = 0

    def __init__(self, tile_id, owner=0, x=0.0, y=0.0):
        Unit._unit_counter += 1
        self.id             = Unit._unit_counter
        self.tile_id        = tile_id
        self.owner          = owner
        self.x              = x
        self.y              = y
        self.hp             = self.BASE_HP
        self.unit_type      = self.UNIT_TYPE
        self.has_moved      = False
        self.has_attacked   = False
        self.has_fought     = False  # a donné ou reçu un coup depuis la fin du tour précédent
        self.unit_type      = self.UNIT_TYPE
        self.max_distance   = self.MAX_DISTANCE
        self.attack_range   = self.ATTACK_RANGE
        self.water_affinity = self.WATER_AFFINITY or self.EMBARKS
        self.land_affinity  = self.LAND_AFFINITY
        self.upkeep_cost    = self.UPKEEP_COST
        self.can_dash       = self.DASH
        self.base_cost      = self.BASE_COST
        self.turns_without_supply = 0  # tours consécutifs hors ravitaillement


    def __repr__(self):
        return f"{self.__class__.__name__}(id={self.id}, tile={self.tile_id}, owner={self.owner})"

    @property
    def is_boat(self) -> bool:
        """Vrai navire : ni avion, ni troupe embarquée."""
        return not self.LAND_AFFINITY and not self.FLY

    @property
    def ranks_attack(self) -> float:
        """Attaque des troupes qui composent l'unité, réduite par ses blessures."""
        return self.RANKS * (self.MEMBER or self).BASE_ATTACK * max(0, self.hp) / self.BASE_HP

    def get_size(self):
        """Retourne la taille pour dessiner l'unité."""
        return self.SIZE

    def get_opacity(self):
        """Retourne l'opacité : 0.5 si a bougé, 1.0 sinon."""
        return 0.5 if self.has_moved else 1.0

    def can_move(self):
        """Vérifie si l'unité peut encore se déplacer ce tour."""
        if self.has_attacked and not self.has_moved and self.ESCAPE:
            return True
        else:
            return not self.has_moved

    def unit_can_attack(self):
        """Vérifie si l'unité peut encore se déplacer ce tour."""
        return not self.has_attacked


    def move_to_tile(self, new_tile_id):
        """Déplace simplement l'unité vers une nouvelle tuile."""
        self.tile_id = new_tile_id
        self.has_moved = True

    def reset_turn(self):
        """Appelé au début de chaque nouveau tour."""
        self.has_moved = False
        self.has_attacked = False
        self.has_fought = False




    def get_visibility_mask(self, map_):
        """Calcule le bitmask de visibilité pour cette unité."""
        visible_tiles = set()
        visible_tiles.add(self.tile_id)
        if self.SCOUT:
                for neighbor_id in map_.tiles[self.tile_id].neighbors:
                    visible_tiles.add(neighbor_id)
                    for neigh_of_neigh in map_.tiles[neighbor_id].neighbors:
                        visible_tiles.add(neigh_of_neigh)

        else:
            for neighbor_id in map_.tiles[self.tile_id].neighbors:
                visible_tiles.add(neighbor_id)

        mask = 0
        for tile_id in visible_tiles:
            mask |= 1 << tile_id
        return mask



#  Sous-classes

class Soldier(Unit):
    UNIT_TYPE    = UnitType.SOLDIER
    MAX_DISTANCE = 3
    ATTACK_RANGE = 1
    BASE_ATTACK  = 32
    BASE_DEFENSE = 8
    BASE_HP      = 100
    SIZE         = 4
    BASE_COST    = 20
    UPKEEP_COST  = 1

class Phalanx(Unit):
    """Trois soldats réunis (voir core/systems/formation.py) : un mur lent, qui ne frappe qu'une fois."""
    UNIT_TYPE    = UnitType.PHALANX
    RANKS        = 3
    MEMBER       = Soldier
    MAX_DISTANCE = 2
    ATTACK_RANGE = 1
    BASE_ATTACK  = 48
    BASE_DEFENSE = 14
    BASE_HP      = RANKS * Soldier.BASE_HP
    SIZE         = 4
    BASE_COST    = RANKS * Soldier.BASE_COST
    UPKEEP_COST  = RANKS * Soldier.UPKEEP_COST

class Cavalry(Unit):
    UNIT_TYPE    = UnitType.CAVALRY
    MAX_DISTANCE = 5
    ATTACK_RANGE = 1
    BASE_ATTACK  = 36
    BASE_DEFENSE = 5
    BASE_HP      = 80
    SIZE         = 4
    UPKEEP_COST  = 1
    BASE_COST    = 30
    DASH         = True
    ESCAPE       = True

class Archer(Unit):
    UNIT_TYPE    = UnitType.ARCHER
    MAX_DISTANCE = 2
    ATTACK_RANGE = 2
    BASE_ATTACK  = 28
    BASE_DEFENSE = 3
    BASE_HP      = 60
    SIZE         = 4
    UPKEEP_COST  = 1
    BASE_COST    = 24
    SCOUT        = True

class Colon(Unit):
    UNIT_TYPE      = UnitType.COLON
    SELF_SUPPLIED  = True
    MAX_DISTANCE   = 1
    ATTACK_RANGE   = 0
    BASE_ATTACK    = 0
    BASE_DEFENSE   = 3
    BASE_HP        = 100
    WATER_AFFINITY = True
    SIZE           = 4
    BASE_COST      = 25
    UPKEEP_COST    = 0  # seul son prix compte : il ne coûte rien ensuite

class Plane(Unit):
    UNIT_TYPE      = UnitType.PLANE
    MAX_DISTANCE   = 10
    ATTACK_RANGE   = MAX_DISTANCE
    BASE_ATTACK    = 40
    BASE_DEFENSE   = 5
    BASE_HP        = 50
    WATER_AFFINITY = True
    SIZE           = 4
    BASE_COST      = 150
    UPKEEP_COST    = 10
    FLY            = True
    SCOUT          = True


class Baby(Unit):
    UNIT_TYPE      = UnitType.BABY
    MAX_DISTANCE   = 3
    ATTACK_RANGE   = 1
    BASE_ATTACK    = 50
    BASE_DEFENSE   = 3
    BASE_HP        = 50
    SIZE           = 4
    UPKEEP_COST    = 1
    BASE_COST      = 30

class Boat(Unit):
    UNIT_TYPE      = UnitType.BOAT
    MAX_DISTANCE   = 3
    ATTACK_RANGE   = 1
    BASE_ATTACK    = 36
    BASE_DEFENSE   = 8
    BASE_HP        = 120
    SIZE           = 4
    UPKEEP_COST    = 1
    BASE_COST      = 40
    WATER_AFFINITY = True
    LAND_AFFINITY  = False

class Artillery(Unit):
    """Arme de siège : longue portée et dégâts de zone, mais lente et fragile."""
    UNIT_TYPE      = UnitType.ARTILLERY
    MAX_DISTANCE   = 2
    ATTACK_RANGE   = 3
    BASE_ATTACK    = 45
    BASE_DEFENSE   = 2
    BASE_HP        = 50
    SIZE           = 4
    UPKEEP_COST    = 2
    BASE_COST      = 60
    SIEGE          = True
    SPLASH_RADIUS  = 1


#  Factory

UNIT_CLASS_MAP = {
    UnitType.SOLDIER: Soldier,
    UnitType.CAVALRY: Cavalry,
    UnitType.ARCHER:  Archer,
    UnitType.COLON:   Colon,
    UnitType.BABY:    Baby,
    UnitType.PLANE:   Plane,
    UnitType.BOAT:    Boat,
    UnitType.ARTILLERY: Artillery,
    UnitType.PHALANX: Phalanx,
}

def create_unit(unit_type, tile_id, owner=0, x=0.0, y=0.0):
    """
    Factory : instancie la sous-classe d'Unit correspondant au type.
    Author : Xavier
    """
    return UNIT_CLASS_MAP[unit_type](tile_id, owner, x, y)
