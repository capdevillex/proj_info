"""
Author : Victor (whole file), completed by Xavier
"""

from world.biome import Biome


class GameConfig:
    CELL_SIZE = 2
    TILE_AVG_AREA = 35
    HEIGHT = 250
    WIDTH = (HEIGHT * 16) // 9
    # Dimensions de la carte « Moyenne » ; celles de la « Grande » sont HEIGHT et WIDTH, qui
    # fixent aussi la taille minimale de la fenêtre. En cours de partie, seules comptent celles
    # de la carte jouée (GameState.map).
    MEDIUM_HEIGHT = 200
    MEDIUM_WIDTH = (MEDIUM_HEIGHT * 16) // 9
    MEDIUM_MAX_CITY_STATES = 2

    FPS = 60

    SCREEN_WIDTH = WIDTH * CELL_SIZE
    SCREEN_HEIGHT = HEIGHT * CELL_SIZE

    LOG_MAP_GENERATION = True
    BORDER_STRENGTH = 2.75
    OCEANIC_COEFF = 1.5  # /!\ ++ = - d'eau
    OCEANIC_OFFSET = 0.1
    DESERT_HEAT_THRESHOLD = 0.15
    # Taille minimale d'un cluster d'eau (en nombre de tuiles) pour être conservé. Les groupes connexes
    # de tuiles d'eau dont la taille est <= à cette valeur seront convertis en biome terrestre.
    MIN_WATER_CLUSTER_SIZE = 2
    # Taille minimale d'une masse d'eau pour tenter de la relier à une voisine.
    WATER_CONNECT_MIN_SIZE = 8
    # Distance maximale (en sauts de tuile) entre deux masses d'eau pour les relier.
    WATER_BRIDGE_MAX_HOPS = 3
    # Coefficient de fusion des tuiles d'eau proches en super-tuiles plus grandes pour améliorer la jouabilité.
    WATER_TILE_SIZE_COEFF = 8

    BIOME_COLORS = {
        Biome.BLANK: (0, 0, 0),
        Biome.WATER: (50, 80, 200),
        Biome.PLAIN: (120, 200, 100),
        Biome.FOREST: (30, 120, 30),
        Biome.MOUNTAIN: (120, 120, 120),
        Biome.DESERT: (194, 178, 128),
    }

    BUTTON_WIDTH = 150
    BUTTON_HEIGHT = 40
    BUTTON_X = 10
    BUTTON_Y = 50
    BUTTON_COLOR = (100, 100, 200)
    BUTTON_HOVER_COLOR = (150, 150, 255)
    BUTTON_ACTIVE_COLOR = (255, 100, 100)

    SIDEBAR_WIDTH = 210  # largeur de la barre latérale gauche
    STATUS_H = 34  # hauteur barre de statut bas
    CONSTRUCTION_MENU_WIDTH = 200
    CONSTRUCTION_MENU_ITEM_H = 40
    CONSTRUCTION_MENU_PADDING = 10

    RESOURCE_BASE_SCALE = 3

    CITY_MIN_TURN_EXTENTION_AVAILABLE = [3, 5, 8, 13, 21, 34, 53, 89]
    CITY_EXTENSION_RADIUS = 3  # max de distance entre la province fondatrice et la nouvelle province pour pouvoir l'étendre, hors technologies
    # Distance minimale, en tuiles et par la terre, entre les centres de deux villes : l'eau
    # les sépare, pour qu'un littoral ou une île puisse en accueillir plusieurs. Sans elle, aligner des
    # villes collées (or de base, tuiles gratuites) rapporte plus que toute autre dépense.
    CITY_MIN_SPACING = 5
    TILE_BUY_COST = {"gold": 15}  # annexion d'une tuile par une ville

    # Production d'une ville avant ses tuiles. L'or doit payer un premier soldat ou une tuile
    # en quelques tours, même quand le site de départ est pauvre.
    CITY_BASE_PRODUCTION = {"food": 1, "wood": 0, "stone": 0, "iron": 0, "gold": 3}
    # Stock de départ d'un grand royaume : de quoi bâtir et acheter dès la première ville
    START_RESOURCES = {"wood": 15, "stone": 5, "iron": 8, "gold": 30}

    # Place qu'apporte chaque ville à l'inventaire de son réseau, et à l'or du royaume (voir
    # core/systems/networks.py) : ce qui dépasse le total à la fin du tour est perdu
    CITY_STORAGE = 20  # de chaque ressource, sauf l'or
    CITY_GOLD_STORAGE = 100
    # Entrepôt d'une ville : supplément de stockage total à chaque niveau (0 = sans entrepôt)
    WAREHOUSE_STORAGE = [0, 10, 20, 35]
    WAREHOUSE_GOLD_STORAGE = [0, 25, 50, 75]
    # Prix pour atteindre les niveaux 1, 2 et 3. Chacun doit tenir dans l'inventaire du niveau
    # précédent, sans quoi il serait impossible à réunir.
    WAREHOUSE_COSTS = [
        {"wood": 15, "stone": 15},
        {"wood": 25, "stone": 25, "iron": 10},
        {"wood": 35, "stone": 35, "iron": 20, "gold": 50},
    ]
    # À chaque tour, un réseau transforme en or ses ressources au-delà du minimum à garder
    CITY_CONVERSION_PER_INHABITANT = 2  # unités transformées par habitant
    CITY_CONVERSION_RATE = 10  # unités de ressource pour une pièce d'or

    # Zones de contrôle : ce qui arrête un ennemi sur les tuiles voisines (voir
    # core/systems/control_zone.py)
    UNIT_CONTROL_ZONE = True  # les unités armées, hors avions
    FORT_CONTROL_ZONE = True  # les forts, même sans garnison

    # Démobilisation (voir core/systems/disband.py)
    DISBAND_MATERIAL_SHARE = 0.5  # part des matériaux d'une unité indemne rendue à son royaume

    # Soins en ville et réparations au port (voir core/systems/healing.py)
    HEALING_RATIO = 0.15  # part des PV maximums rendue par tour

    # Routes maritimes (voir core/systems/sea_routes.py)
    SEA_ROUTE_RANGE = 3  # tuiles d'eau au plus entre deux ports qui se relient

    # Ordres de marche (voir core/systems/orders.py) ; distances en tuiles
    ORDER_ALERT_RANGE = 4  # un ennemi armé qui apparaît à cette distance fait faire halte
    ORDER_SPREAD_RADIUS = 8  # un groupe se répartit à cette distance au plus de sa destination
    ORDER_PATIENCE = 3  # tours sans avancer avant de prévenir le joueur
    ORDER_SUPPLY_DETOUR = 2  # et s'en éloigne d'autant pour rester ravitaillé

    # Population des villes
    CITY_FOOD_PER_INHABITANT = 1  # nourriture consommée par habitant et par tour
    # Une ville croît si (production - consommation) / population dépasse ce seuil,
    # c'est-à-dire si elle produit plus de 1.25 nourriture par habitant.
    CITY_GROWTH_SURPLUS_THRESHOLD = 0.25
    CITY_GROWTH_TURNS = 4  # tours d'excédent nécessaires pour gagner un habitant
    CITY_INHABITANTS_PER_TAX_GOLD = 4  # nombre d'habitants supplémentaires par or d'impôt
    CITY_MATERIALS_PER_INHABITANT = 0.1  # bonus de bois/pierre/fer par habitant supplémentaire

    # Conditions de victoire (voir core/systems/victory.py)
    # Trésor à atteindre : il faut au moins 29 villes aux entrepôts pleins pour le garder
    VICTORY_WEALTH_GOLD = 5000
    MEDIUM_VICTORY_WEALTH_GOLD = 4000  # sur la carte « Moyenne », où les villes sont moins nombreuses
    VICTORY_WEALTH_TURNS = 10  # tours consécutifs pendant lesquels le conserver
    VICTORY_RUMOR_SHARE = 0.75  # part des technologies ou de l'or visé qui fait parler d'un rival

    # Diplomatie (voir core/systems/diplomacy.py) ; durées en tours
    WAR_MIN_TURNS = 8  # guerre avant de pouvoir négocier la paix
    TRUCE_TURNS = 10  # trêve qui suit une paix
    # Agressivité des IA de royaume (voir core/ai/diplomat.py et core/ai/utility/military.py)
    AI_STALEMATE_TURNS = 20  # tours sans ville prise après lesquels une guerre s'enlise ; 0 : jamais
    AI_OPPORTUNITY_RATIO = 3.0  # rapport de force qui justifie un second front ; 0 : jamais
    AI_OPPORTUNITY_TURN = 30  # pas de second front avant ce tour
    AI_OPPORTUNITY_REACH = 12  # trajet maximal jusqu'à la proie d'un second front
    # Unités au plus pour l'IA difficile. Trop bas, l'or dort et fait gagner par la richesse.
    AI_MAX_ARMY_LARGE = 100
    AI_MAX_ARMY_MEDIUM = 46
    AI_ARMY_CAP_BELLIGERENCE = 0.4  # plafond relevé de cette part, fois le bellicisme (0 à 1)
    ALLIANCE_PEACE_TURNS = 10  # paix avant de pouvoir s'allier
    ALLIANCE_MIN_TURNS = 10  # engagement minimal d'une alliance
    BREAK_TRUCE_TURNS = 5  # trêve qui suit la rupture d'une alliance
    PROPOSAL_COOLDOWN = 10  # attente après un refus sur le même sujet
    PEACE_GOLD = 50  # or que l'interface propose de joindre à une offre de paix
    # Réputation : 0 au mieux, elle regagne 1 par tour
    REPUTATION_MIN = -100
    REPUTATION_WAR = 15  # perte pour une guerre déclarée à un royaume en paix
    REPUTATION_BETRAYAL = 30  # pour la rupture d'une alliance
    REPUTATION_CITY_STATE = 15  # pour la prise d'une cité-état, en plus de la guerre
    DIPLOMACY_DISTRUST = -25  # à partir de là, les IA refusent alliances et accords
    # Commerce
    TRADE_OPENING_GOLD = 20  # frais d'ouverture d'un accord, payés par chaque grand royaume
    TRADE_BASE_GOLD = 2  # or par tour pour chacun
    TRADE_CITIES_PER_GOLD = 4  # villes du plus petit signataire qui rapportent 1 or de plus
    EXCHANGE_LOT = 10  # unités d'un matériau par échange
    EXCHANGE_PRICES = {"food": 5, "wood": 5, "stone": 5, "iron": 10}  # or de référence par lot
    EXCHANGE_COOLDOWN = 3
    # Cartes et vision (voir core/systems/intel.py)
    VISION_TURNS = 10  # durée d'une vision achetée
    MAP_TILE_PRICE = 0.06  # or par tuile nouvelle pour l'acheteur
    VISION_BASE_PRICE = 10
    VISION_TILE_PRICE = 0.08  # or par tuile que voit le vendeur
    INTEL_MIN_PRICE = 5
    INTEL_ALLY_PRICE = 0.6  # rabais entre alliés, ou pour un protecteur
    INTEL_DISTRUST_PRICE = 1.5  # supplément pour qui a trop trahi
    MARKET_MARGIN = 0.2  # une IA vend ce prix plus cher que sa valeur, et l'achète d'autant moins
    MARKET_RESALE_TURNS = 5  # délai avant de revendre un matériau acheté, et inversement
    MARKET_NEEDS = {"food": 20, "wood": 25, "stone": 25, "iron": 15}  # réserve que veut une IA
    MARKET_PLANNED_MAX = 40  # part des bâtiments à venir qui compte dans ses besoins
    MARKET_FOOD_HORIZON = 8  # tours de déficit de nourriture qu'elle veut couvrir
    MARKET_FAMINE_TURNS = 4  # en deçà de cette autonomie, un royaume est affamé
    MARKET_UPKEEP_TURNS = 3  # trésor sous ce nombre de tours d'entretien : il manque d'or
    # Cités-états : influence d'un royaume sur chacune, de -INFLUENCE_MAX à INFLUENCE_MAX. Elle
    # tend vers 0 d'un point par tour, ou augmente d'autant avec un accord commercial.
    INFLUENCE_MAX = 100
    INFLUENCE_TRADE = 20  # nécessaire pour commercer
    INFLUENCE_PROTECTOR = 60  # nécessaire pour devenir protecteur
    INFLUENCE_KEEP = 30  # en dessous, la cité-état quitte son protecteur
    INFLUENCE_TAKEOVER = 10  # avance nécessaire pour remplacer un protecteur
    INFLUENCE_AGGRESSION_LOSS = 25  # perte auprès des autres quand on attaque ou prend l'une d'elles
    GIFT_GOLD = 25
    GIFT_INFLUENCE = 20
    GIFT_COOLDOWN = 3
    RESCUE_RADIUS = 5  # tuiles autour de la cité-état où abattre son ennemi compte
    RESCUE_INFLUENCE = 10
    CITY_STATE_TRIBUTE = 4  # or par tour versé au protecteur

    # Événements aléatoires (voir core/systems/events.py)
    EVENT_GRACE_TURNS = 15  # tours sans événement en début de partie

    JOURNAL_MAX_ENTRIES = 80  # entrées gardées au journal de chaque joueur humain
    EVENT_CHANCE = 0.04  # probabilité par royaume et par tour
    EVENT_WEIGHTS = {"golden_age": 3, "famine": 2, "revolt": 2, "storm": 2, "fire": 1}
    EVENT_DURATIONS = {"golden_age": 5, "famine": 4, "revolt": 3, "unrest": 1}  # en tours
    # Or pour apaiser une ville, par tour de révolte évité (voir core/systems/unrest.py)
    APPEASE_BASE_GOLD = 6
    APPEASE_INHABITANTS_PER_GOLD = 2  # habitants qui ajoutent 1 or
    EVENT_GOLDEN_AGE_FACTOR = 1.5  # production de toutes les villes
    EVENT_FAMINE_FOOD_FACTOR = 0.5  # nourriture produite par toutes les villes
    EVENT_REVOLT_FACTOR = 0.0  # or et matériaux produits par la ville révoltée
    EVENT_STORM_RADIUS = 2  # rayon en tuiles
    EVENT_STORM_DAMAGE_RATIO = 0.25  # part des PV maximums perdue
    EVENT_STORM_MIN_HP = 1  # une tempête ne tue pas

    # Personnages (voir core/characters/) : gouverneurs, généraux et explorateurs
    CHARACTER_BASE_PRICE = 15  # or pour recruter le plus modeste
    CHARACTER_STAR_PRICE = 10  # or par étoile de capacité ou de réactivité en plus
    CHARACTER_CANDIDATES = 6  # proposés à la fois, deux par affinité
    CHARACTER_PERIOD = 10  # tours avant que de nouveaux candidats se présentent
    CHARACTER_GROUP_BASE = 2  # unités menées : base + pas x capacité, soit 4, 6 ou 8
    CHARACTER_GROUP_STEP = 2
    CHARACTER_ALERT_BASE = 2  # distance d'alerte : base + pas x réactivité, soit 4, 6 ou 8 tuiles
    CHARACTER_ALERT_STEP = 2
    CHARACTER_TURN_XP = 10  # par tour où il agit
    CHARACTER_KILL_XP = 10  # par unité ennemie abattue par son groupe
    CHARACTER_OFF_AFFINITY_XP = 0.5  # part gagnée à un poste qui n'est pas son affinité
    CHARACTER_LEVELS = (80, 200, 400)  # expérience des niveaux 1, 2 et 3 d'un domaine
    CHARACTER_DEATH_CAPTURE = 0.3  # mort d'un gouverneur dont la ville est prise
    CHARACTER_DEATH_DEFEAT = 0.35  # mort d'un chef dont le groupe est détruit
    CHARACTER_HELP_RANGE = 12  # tuiles : un général répond à un gouverneur menacé
    CHARACTER_PEACE_TURNS = 5  # tours de calme avant qu'un général ne renvoie des unités
    CHARACTER_EXPLORE_SUPPLY = 3  # tours loin du ravitaillement d'un explorateur préréglé
    CHARACTER_REPORTS = 30  # lignes de compte rendu gardées

    # Placement initial des royaumes
    # Taille minimale, en tuiles, de la masse terrestre de départ. Assez grande pour que des
    # royaumes partagent un continent : sur des îles séparées, il n'y a ni guerre ni Domination.
    START_MIN_LANDMASS = 300
    MEDIUM_START_MIN_LANDMASS = 200  # même part des terres, sur la carte « Moyenne »
    START_LAND_RADIUS = 2  # rayon autour du départ dans lequel on compte les terres
    START_MIN_LAND_AROUND = 12  # nombre minimal de tuiles terrestres dans ce rayon
    START_MIN_SPACING = 20  # distance minimale souhaitée entre deux départs
    CITY_STATE_MIN_DISTANCE = 10  # distance visée entre une cité-état et tout autre royaume

    # Ruines à explorer (voir core/systems/ruins.py) ; distances en tuiles
    RUIN_COUNT = 15  # sur la carte « Grande »
    MEDIUM_RUIN_COUNT = 10  # sur la carte « Moyenne »
    RUIN_MIN_START_DISTANCE = 6  # d'aucun départ plus près
    RUIN_MAX_START_DISTANCE = 18  # distance visée au plus loin du départ de sa région
    RUIN_SPACING = 5  # entre deux ruines
    RUIN_REWARD_WEIGHTS = {
        "gold": 25, "materials": 25, "science": 20, "map": 15, "recruit": 7, "heal": 9,
        "collapse": 3,
    }
    RUIN_GOLD = (25, 45)
    RUIN_MATERIALS = (8, 12)  # de chacun des deux matériaux trouvés
    RUIN_SCIENCE = (20, 40)
    RUIN_MAP_RADIUS = 7  # tuiles découvertes autour de la ruine
    RUIN_COLLAPSE_DAMAGE = 0.3  # part des PV maximums perdue, sans jamais tuer
    RUIN_COLLAPSE_GOLD = 10

    # Couleurs des royaumes : source unique de l'affichage, toutes bien distinctes entre
    # elles (voir test/core/test_new_game.py) et des biomes.

    # Joueurs humains, dans l'ordre du tour : nom et couleur
    HUMAN_KINGDOMS = [
        ("Joueur 1", (80, 130, 210)),
        ("Joueur 2", (235, 70, 170)),
        ("Joueur 3", (245, 235, 80)),
        ("Joueur 4", (230, 240, 245)),
    ]

    # Royaumes IA, piochés dans l'ordre : nom, couleur, puis IA ("strategy", voir
    # core/ai/factory.py) et son style de jeu ("profile", voir core/ai/utility/profiles.json).
    # Les autres poids ne servent qu'à BasicAI et AdvancedAI.
    AI_KINGDOM_COUNT = 2  # nombre par défaut dans une nouvelle partie
    AI_KINGDOMS = [
        (
            "Barbares",
            (190, 70, 60),
            {
                "strategy": "utility", "profile": "agressif",
                "aggression": 0.8, "exploration": 0.5, "expansion": 0.3, "defense": 0.2,
            },
        ),
        (
            "Marchands",
            (60, 170, 90),
            {
                "strategy": "utility", "profile": "batisseur",
                "aggression": 0.2, "exploration": 0.7, "expansion": 0.9, "defense": 0.5,
            },
        ),
        (
            "Corsaires",
            (140, 45, 245),
            {
                "strategy": "utility", "profile": "agressif",
                "aggression": 0.6, "exploration": 0.9, "expansion": 0.5, "defense": 0.3,
            },
        ),
        (
            "Nomades",
            (150, 240, 50),
            {
                "strategy": "utility", "profile": "equilibre",
                "aggression": 0.4, "exploration": 0.8, "expansion": 0.7, "defense": 0.4,
            },
        ),
    ]

    # Cités-états : noms et couleurs piochés dans l'ordre
    CITY_STATE_COUNT = 3
    CITY_STATE_IDENTITIES = [
        ("Raguse", (200, 160, 60)),
        ("Samarcande", (150, 90, 190)),
        ("Tyr", (70, 170, 180)),
        ("Lhassa", (255, 130, 40)),
        ("Zanzibar", (255, 180, 200)),
        ("Novgorod", (130, 85, 60)),
    ]
    CITY_STATE_AI_PARAMS = {"aggression": 0.3, "exploration": 0.0, "expansion": 0.0, "defense": 1.0}
