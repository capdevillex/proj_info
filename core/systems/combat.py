from world.unit import UnitType, UNIT_CLASS_MAP
from world.biome import Biome
from core.relations import are_hostile, friends_of
from core.systems import control_zone
from core.systems.movement import Movement
from world.technology import kingdom_effect


class Combat:
    """Système de gestion des combats entre unités."""

    # Triangle d'acier : efficacité des unités les unes contre les autres
    EFFECTIVENESS = {
        UnitType.SOLDIER: {UnitType.CAVALRY: 1.5, UnitType.ARCHER: 0.6},  # Soldat > Cavalerie
        UnitType.ARCHER: {  # Archer > Soldat, Phalange
            UnitType.SOLDIER: 1.5, UnitType.CAVALRY: 0.7, UnitType.PHALANX: 1.5,
        },
        UnitType.CAVALRY: {  # Cavalerie > Archer, Artillerie
            UnitType.ARCHER: 1.5, UnitType.SOLDIER: 0.7, UnitType.ARTILLERY: 1.5,
            UnitType.PHALANX: 0.5,
        },
        UnitType.PHALANX: {UnitType.CAVALRY: 1.5, UnitType.ARCHER: 0.6},  # Comme les soldats
        UnitType.ARTILLERY: {UnitType.PHALANX: 1.5},  # Artillerie > Phalange, trop serrée
        UnitType.BABY: {UnitType.ARCHER: 1.5, UnitType.SOLDIER: 1},
    }

    # Stats de base des unités
    BASE_STATS = {
        unit_type: {"attack": cls.BASE_ATTACK, "defense": cls.BASE_DEFENSE, "hp": cls.BASE_HP}
        for unit_type, cls in UNIT_CLASS_MAP.items()
    }

    # Modificateurs de terrain pour la défense
    TERRAIN_DEFENSE_MODIFIER = {
        Biome.FOREST: 1.5,  # +50% défense en forêt
        Biome.MOUNTAIN: 2.0,  # Défense doublée en montagne
        Biome.PLAIN: 1.0,  # Neutre
        Biome.WATER: 0.8,  # -20% défense sur l'eau
        Biome.DESERT: 0.9,  # -10% défense dans le désert
    }

    # Spécialisation : bonus d'attaque selon le terrain de la CIBLE
    TARGET_TERRAIN_BONUS = {
        UnitType.CAVALRY: {Biome.PLAIN: 1.25, Biome.DESERT: 1.25},  # Charge à découvert
        UnitType.SOLDIER: {Biome.FOREST: 1.1, Biome.MOUNTAIN: 1.1},  # Combat rapproché
        UnitType.BOAT: {Biome.WATER: 1.25},  # Bataille navale
    }

    # Depuis une barque, les troupes frappent et ripostent mal : la mer reste aux bateaux
    EMBARKED_ATTACK = {Biome.WATER: 0.5}
    # Spécialisation : bonus d'attaque selon le terrain de l'ATTAQUANT
    POSITION_TERRAIN_BONUS = {
        UnitType.SOLDIER: EMBARKED_ATTACK,
        UnitType.PHALANX: EMBARKED_ATTACK,
        UnitType.CAVALRY: EMBARKED_ATTACK,
        UnitType.ARCHER: {Biome.MOUNTAIN: 1.25, **EMBARKED_ATTACK},  # Tir en hauteur
        UnitType.ARTILLERY: EMBARKED_ATTACK,
        UnitType.BABY: EMBARKED_ATTACK,
    }

    # Part des dégâts qui traverse un fort construit sur la tuile du défenseur.
    # Appliquée après le plancher, pour protéger même une unité déjà bien défendue.
    FORT_NAME = control_zone.FORT_NAME
    FORT_DAMAGE_MODIFIER = 0.5

    # Part des dégâts normaux infligée par un défenseur qui riposte
    COUNTER_DAMAGE_RATIO = 0.5

    # Part des dégâts normaux infligée aux unités voisines de la cible
    SPLASH_DAMAGE_RATIO = 0.5

    # Part de l'attaque toujours infligée, même contre une défense supérieure :
    # sans ce plancher, une unité très bien protégée serait invulnérable.
    MIN_DAMAGE_RATIO = 0.25

    def resolve(self, state, attacker, defender):
        """
        Résout un combat entre deux unités.

        La formule des dégâts est décrite dans compute_damage.

        Args:
            state: L'état du jeu
            attacker: L'unité attaquante
            defender: L'unité défenseur

        Returns:
            Dictionnaire avec les résultats du combat

        Author : Victor, multiple changes by Xavier
        """
        # Calculer les dégâts et la riposte
        preview = self.preview_damage(state, attacker, defender)
        damage = preview["damage"]
        counter_damage = preview["counter_damage"]

        # Calculée avant la riposte, qui affaiblit l'attaquant
        splash = self.compute_splash(state, attacker, defender)

        # Appliquer les dégâts
        print(f"⚔️ Combat : {attacker.unit_type.name} attaque {defender.unit_type.name}")
        print(f"avant :{defender.hp}")
        print(f"   Dégâts infligés : {damage:.1f}")
        defender.hp -= damage
        print(f"apres :{defender.hp}")
        if counter_damage > 0:
            attacker.hp -= counter_damage
            print(f"   Riposte de {defender.unit_type.name} : {counter_damage:.1f}")
        for victim, victim_damage in splash:
            victim.hp -= victim_damage
            print(f"   Dégâts de zone sur {victim.unit_type.name} : {victim_damage:.1f}")
        for unit in (attacker, defender, *(victim for victim, _ in splash)):
            unit.has_fought = True
        result = {
            "damage": damage,
            "defender_killed": defender.hp <= 0,
            "counter_damage": counter_damage,
            "attacker_killed": attacker.hp <= 0,
            "splash": [(victim, dmg, victim.hp <= 0) for victim, dmg in splash],
        }
        if not attacker.PERSIST:
            attacker.has_attacked = True
        if not attacker.ESCAPE:
            attacker.has_moved = True


        if defender.hp <= 0:
            print(f"{defender.unit_type.name} est détruit !")
        if attacker.hp <= 0:
            print(f"{attacker.unit_type.name} succombe à la riposte !")

        return result

    @staticmethod
    def has_fort(tile):
        """Indique si un fort est construit sur la tuile."""
        return control_zone.has_fort(tile)

    @staticmethod
    def compute_damage(state, attacker, defender, attacker_hp=None):
        """
        Calcule les dégâts infligés, sans effet de bord.

        attacker_hp remplace les PV courants de l'attaquant (pour prévoir une riposte).

        Formule : damage = max(attack - defense * terrain, attack * MIN_DAMAGE_RATIO)
                           * type_modifier * unit_terrain_modifier
                           * fort_modifier * hp_ratio

        Author : Victor, multiple changes by Xavier
        """

        # Stats directement depuis les classes d'unités
        attack  = attacker.BASE_ATTACK
        defense = defender.BASE_DEFENSE

        # Bonus technologiques
        attack_factor = kingdom_effect(state, attacker.owner, "attack_bonus", 1.0)
        if attacker.unit_type == UnitType.BOAT:
            attack_factor += kingdom_effect(state, attacker.owner, "naval_attack_bonus")
        defense_factor = kingdom_effect(state, defender.owner, "defense_bonus", 1.0)
        roster = getattr(state, "roster", None)  # bonus des généraux
        if roster:
            attack_factor += roster.unit_bonus(attacker, "attack")
            defense_factor += roster.unit_bonus(defender, "defense")
        attack *= attack_factor
        defense *= defense_factor

        # Modificateur de type (triangle d'or (non))
        type_modifier = Combat.EFFECTIVENESS.get(attacker.unit_type, {}).get(defender.unit_type, 1.0)

        # Modificateur de terrain (défenseur)
        defender_tile = state.map.tiles.get(defender.tile_id)
        terrain_modifier = Combat.TERRAIN_DEFENSE_MODIFIER.get(defender_tile.biome, 1.0) if defender_tile else 1.0

        # Spécialisation de l'attaquant selon le terrain
        attacker_tile = state.map.tiles.get(attacker.tile_id)
        unit_terrain_modifier = 1.0
        if defender_tile:
            bonus = Combat.TARGET_TERRAIN_BONUS.get(attacker.unit_type, {})
            unit_terrain_modifier *= bonus.get(defender_tile.biome, 1.0)
        if attacker_tile:
            bonus = Combat.POSITION_TERRAIN_BONUS.get(attacker.unit_type, {})
            unit_terrain_modifier *= bonus.get(attacker_tile.biome, 1.0)

        # Protection d'un fort sur la tuile du défenseur (sans effet contre un siège)
        fort_modifier = 1.0
        if defender_tile and not attacker.SIEGE and Combat.has_fort(defender_tile):
            fort_modifier = Combat.FORT_DAMAGE_MODIFIER

        # Modificateur de santé
        if attacker_hp is None:
            attacker_hp = attacker.hp
        hp_ratio = attacker_hp / attacker.BASE_HP

        # Formule finale
        raw_damage = max(attack - defense * terrain_modifier, attack * Combat.MIN_DAMAGE_RATIO)
        return raw_damage * type_modifier * unit_terrain_modifier * fort_modifier * hp_ratio

    @staticmethod
    def compute_splash(state, attacker, defender) -> list:
        """
        Calcule les dégâts de zone autour de la cible, sans effet de bord.

        Seuls les ennemis de l'attaquant sont touchés, jamais un royaume avec qui il est en paix.

        Returns:
            list: [(unité, dégâts)], vide si l'attaquant n'a pas de dégâts de zone
        """
        if attacker.SPLASH_RADIUS == 0:
            return []

        tile_ids = Movement.get_tiles_in_range(
            state.map, defender.tile_id, attacker.SPLASH_RADIUS
        )
        return [
            (unit, Combat.SPLASH_DAMAGE_RATIO * Combat.compute_damage(state, attacker, unit))
            for tile_id in sorted(tile_ids)
            for unit in state.map.tiles[tile_id].units
            if are_hostile(state, attacker.owner, unit.owner)
        ]

    @staticmethod
    def preview_damage(state, attacker, defender) -> dict:
        """
        Prévoit l'issue d'une attaque depuis les positions actuelles, sans effet de bord.

        Ne vérifie pas que l'attaque est permise (voir can_attack).

        Returns:
            dict avec :
                - "damage": dégâts infligés au défenseur
                - "counter_damage": dégâts de sa riposte (0 s'il meurt ou si
                  l'attaquant est hors de sa portée)
        """
        damage = Combat.compute_damage(state, attacker, defender)
        remaining_hp = defender.hp - damage

        counter_damage = 0
        if remaining_hp > 0:
            in_range = Movement.get_tiles_in_range(
                state.map, defender.tile_id, defender.ATTACK_RANGE
            )
            if attacker.tile_id in in_range:
                counter_damage = Combat.COUNTER_DAMAGE_RATIO * Combat.compute_damage(
                    state, defender, attacker, attacker_hp=remaining_hp
                )

        return {"damage": damage, "counter_damage": counter_damage}

    def execute_dash(self, state, unit, target_tile_id):
        """
        Author : Xavier
        """
        # 1. Vérifier si l'unité peut dasher (c'est une Cavalerie, etc.)
        if not unit.DASH or unit.has_moved or unit.has_attacked:
            return False

        # 2. Vérifier si la cible est à portée de dash (ici on réutilise la portée de mouvement)
        reachable = Movement.get_reachable_tiles(state, unit)
        if target_tile_id not in reachable:
            return False

        # 3. Exécuter le mouvement
        Movement.execute_move(state, unit, target_tile_id)

        # 4. Consommer l'attaque en plus du mouvement
        unit.has_attacked = True
        return True

    def can_attack(self, state, attacker, defender):
        """
        Vérifie si une unité peut attaquer une autre.

        Args:
            state: L'état du jeu
            attacker: L'unité attaquante
            defender: L'unité défenseur

        Returns:
            bool: True si l'attaque est possible

        Author : Xavier, multiple changes by Victor
        """
        # Vérifier que les unités sont ennemies
        if not are_hostile(state, attacker.owner, defender.owner):
            print(f"Impossible d'attaquer une unité alliée ou d'un royaume en paix")
            return False

        # Vérifier que l'attaquant attaquer
        if not attacker.unit_can_attack():
            print(f"L'unité {attacker.id} ne peut pas attaquer ce tour")
            return False

        # Vérifier que les unités sont adjacentes (TODO: implémenter portée d'attaque)
        attacker_tile = state.map.tiles.get(attacker.tile_id)
        if attacker_tile and defender.tile_id not in Movement.get_attackable_tiles(
            state.map, attacker, friends_of(state, attacker.owner)
        ):
            print(f"La cible est trop loin")
            return False

        return True


    def perform_dash(self, state, attacker, target_tile_id):
        """
        Author : Xavier
        """
        # 1. Valider que le mouvement est possible
        if Movement.execute_move(state, attacker, target_tile_id):
            # 2. Consommer l'attaque immédiatement car le Dash est une action complète
            attacker.has_attacked = True
            attacker.has_moved = True
            return True
        return False
    # Constante à mettre ici, pas dans game_engine
    #mzethode de merde pour la vie du truc

    @staticmethod
    def _failed_attack():
        """Résultat d'une attaque refusée : mêmes clés qu'une attaque réussie."""
        return {
            "success": False,
            "defender": None,
            "defender_killed": False,
            "damage": 0,
            "counter_damage": 0,
            "attacker_killed": False,
            "splash": [],
        }

    def execute_attack(self, state, attacker, target_tile_id):
        """
        Point d'entrée principal du combat.
        Trouve la cible, vérifie les conditions, calcule les dégâts,
        détermine si le défenseur est tué.

        Returns:
            dict avec :
                - "success": bool (l'attaque a eu lieu)
                - "defender": Unit | None
                - "defender_killed": bool
                - "damage": float
                - "counter_damage": float, dégâts de la riposte
                - "attacker_killed": bool, l'attaquant est mort de la riposte
                - "splash": [(Unit, float, bool)], victimes des dégâts de zone
                  hors cible principale : (unité, dégâts, tuée)

        Author : Xavier
        """
        # Trouver le défenseur sur la tuile
        target_tile = state.map.tiles.get(target_tile_id)
        if not target_tile or not target_tile.has_units():
            print(f"Aucune unité sur la tuile {target_tile_id}")
            return self._failed_attack()

        defender = target_tile.units[0]

        # Vérifier la portée via Movement (import local pour éviter le circulaire)
        from core.systems.movement import Movement
        attackable_tiles = Movement.get_attackable_tiles(
            state.map, attacker, friends_of(state, attacker.owner)
        )
        if target_tile_id not in attackable_tiles:
            print(f"La cible n'est pas à portée d'attaque")
            return self._failed_attack()

        # Vérifier les conditions d'attaque
        if not self.can_attack(state, attacker, defender):
            return self._failed_attack()

        # Résoudre le combat
        result = self.resolve(state, attacker, defender)
        damage = result.get("damage", 0)

        # Décider du sort du défenseur
        defender_killed = result["defender_killed"]

        if defender_killed:
            print(f"L'unité ennemie {defender.unit_type.name} est détruite !")
        else:
            print(f"L'unité ennemie {defender.unit_type.name} résiste à l'attaque !")

        return {
            "success": True,
            "defender": defender,
            "defender_killed": defender_killed,
            "damage": damage,
            "counter_damage": result["counter_damage"],
            "attacker_killed": result["attacker_killed"],
            "splash": result["splash"],
        }
