"""
Pages de l'aide : une par thème, faites de paragraphes et de tableaux.

Les chiffres entre accolades viennent de ui/rule_values.py, et les tableaux des classes du jeu :
rien n'est recopié à la main.
"""

from typing import List, NamedTuple, Tuple

from core.game_engine import GameEngine
from core.game_state import GameState
from core.map_size import MapSize
from ui.labels import resource_label, unit_label
from ui.rule_values import TROOPS, cost_label, rule_values
from ui.status_bar import status_hints
from ui.view_mode import ViewMode
from world.biome import Biome
from world.construction import CONSTRUCTION_CLASSES
from world.resources import Resource
from world.tile import Tile
from world.unit import UNIT_CLASS_MAP


class Table(NamedTuple):
    """Tableau : la première ligne donne les intitulés, `widths` la part de chaque colonne."""

    widths: Tuple[float, ...]
    rows: Tuple[Tuple[str, ...], ...]


class Keys(NamedTuple):
    """Raccourcis « touche : action »."""

    hints: Tuple[str, ...]


class Page(NamedTuple):
    title: str
    blocks: tuple  # textes, Table ou Keys


MOUSE_HINTS = (
    "Clic gauche : choisir, déplacer, attaquer",
    "Glisser : choisir plusieurs unités",
    "Maj + clic : ajouter ou retirer une unité",
    "X : annuler un ordre de marche",
    "G : repartir après une halte",
    "ZQSD : déplacer la vue",
    "Ctrl + glisser : déplacer la carte",
    "Molette : zoomer",
    "N : minicarte",
    "Suppr : démobiliser la sélection",
    "B : bilan, une fois la partie finie",
    "C : centres des tuiles",
)

_TEXTS = {
    "Sauvegardes": (
        "Échap ferme le panneau ouvert, puis annule la sélection, puis ouvre le menu pause : "
        "sauvegarder, charger, paramètres, retour à l'accueil, quitter. La partie y est figée.",
        "Sauvegarder propose un nom ; reprendre celui d'une sauvegarde la remplace, après "
        "confirmation.",
        "F5 fait une sauvegarde rapide, toujours la même, et F9 la recharge.",
        "Le jeu sauvegarde aussi tout seul à la fin des tours et garde les {autosaves} dernières. "
        "Le rythme se choisit dans les paramètres.",
        "À l'accueil, « Continuer » reprend la plus récente de toutes.",
        "À l'accueil, « Tutoriel » (T) propose des chapitres guidés, courts et indépendants. Ils ne "
        "se sauvegardent pas : seule l'étape atteinte est retenue.",
        "Une question n'est posée que si vous alliez perdre ce qui n'est pas sauvegardé.",
    ),
    "Journal": (
        "Touche J : les annonces passées, les plus récentes en haut, les vôtres seulement. "
        "Cliquez une ligne en relief pour y amener la vue.",
        "Vos pertes (combat, ravitaillement, famine) sont annoncées, regroupées si elles sont "
        "nombreuses, puis gardées une par une. Le journal garde {journal_entries} entrées.",
    ),
    "Déplacements": (
        "Minicarte : cliquez, ou glissez, pour y amener la vue. Elle ne montre que ce que vous "
        "connaissez, plus sombre hors de vue ; le cadre clair est ce que montre l'écran.",
        "Hors de vue, une tuile montre ce que vous y avez vu en dernier : propriétaire, ville, "
        "bâtiments, routes et ports. Alliés et protégés n'y font pas exception.",
        "Clic gauche sur une unité, puis sur une tuile bleue. Une unité agit une fois par tour ; "
        "pâle, elle a déjà agi.",
        "Coût d'entrée par terrain : {terrain_costs}. Une route le divise par {road_divisor}.",
        "Toute troupe traverse l'eau, sans port ni bateau, à {water_cost} par tuile. Y passent "
        "tout leur tour : {slow_sailors}.",
        "Zone de contrôle : en guerre, une unité armée arrête l'ennemi qui entre sur une tuile "
        "voisine. Il repart au tour suivant. La terre et l'eau ne se contrôlent pas l'une l'autre.",
        "Un fort fait de même, sans garnison, et interdit en plus de longer son enceinte. Il faut "
        "le contourner, ou l'occuper s'il est vide.",
        "Les avions ignorent ces zones ; ni eux ni les colons n'en ont. Hors guerre, chacun passe.",
    ),
    "Manœuvres": (
        "Plus loin que les tuiles bleues, le clic donne un ordre de marche : l'unité avance aussitôt, "
        "puis à la fin de chaque tour. Un groupe se répartit autour de la tuile.",
        "Ennemi proche, attaque ou guerre : une unité en marche fait halte et attend votre avis "
        "(G ou X).",
        "Un groupe attaque l'ennemi sur lequel vous cliquez : après confirmation, les unités à portée "
        "frappent tour à tour jusqu'à sa chute, celles sans riposte d'abord. Les autres ne bougent pas.",
        "Ruines : la première unité d'un grand royaume qui y entre, même en passant, la fouille : or, "
        "matériaux, science, carte, recrue ou soins, rarement un éboulement. Une récompense que vos "
        "entrepôts ne pourraient garder est remplacée. Bâtir dessus, hors route, la fouille aussi.",
    ),
    "Villes": (
        "Un colon fonde une ville par le clic droit, à {city_spacing} au moins de toute autre par "
        "la terre. Avec un colon sélectionné, les terres interdites sont hachurées. Il ne coûte aucun "
        "entretien.",
        "Une ville récolte les ressources de ses tuiles. Chacune fournit aussi {city_gold} or par "
        "tour, et au moins 1 de chaque : {crafted}.",
        "Son territoire grandit seul avec l'âge. Annexer une tuile voisine coûte {tile_cost}, à "
        "{city_radius} du centre au plus, un peu plus loin avec Urbanisme.",
        "Un habitant mange {food_per_inhabitant} par tour. La ville grandit après {growth_turns} "
        "où elle produit plus de {growth_food} nourriture par habitant, et rétrécit si elle a faim.",
        "Un impôt de 1 or s'ajoute tous les {tax_inhabitants}, et la récolte de matériaux augmente.",
        "Une unité terrestre armée qui entre au centre d'une ville ennemie sans défense l'occupe. "
        "Si elle y tient jusqu'à votre tour suivant, la ville est à vous.",
        "Pour délivrer une ville occupée, abattez l'occupant pendant votre tour. La paix met aussi "
        "fin à l'occupation. D'ici là, la ville reste à son propriétaire.",
    ),
    "Réserves": (
        "Chaque ville garde {city_storage} de chaque matériau et {city_gold_storage} or. Ce qui "
        "dépasse en fin de tour est perdu.",
        "Les villes reliées par une route continue partagent nourriture, bois, pierre et fer. "
        "L'or est commun à tout le royaume.",
        "Un port se bâtit au bord de l'eau. Deux ports à {sea_range} au plus se relient seuls, "
        "comme par une route ; chacun coûte {port_upkeep} or par tour.",
        "Un navire ennemi sur le trajet le coupe tant qu'il y reste, sauf détour libre à la même "
        "portée. Postez-y le vôtre pour garder la place, ou coulez l'intrus.",
        "L'entrepôt a {warehouse_levels} niveaux, jusqu'à +{warehouse_max} par matériau et "
        "+{warehouse_max_gold} or. Le premier coûte {warehouse_cost}.",
        "Au-delà du minimum à garder, chaque habitant change {conversion_speed} par tour en or, "
        "à {conversion_rate} pour 1. Réglez ce minimum dans les inventaires (I).",
        "Une dépense est payée par le réseau de la ville la plus proche.",
    ),
    "Recherche": (
        "Touche T, puis une carte disponible. Une technologie en demande parfois d'autres avant "
        "elle ; survolez-la pour les voir.",
        "Un royaume qui a une ville produit {base_science} de science par tour. Une université en "
        "ajoute {university_science}, pour {university_upkeep} or par tour, tant qu'il reste de l'or.",
        "Cliquer une technologie verrouillée la met en file, après ses prérequis. Maj + clic, ou le "
        "bouton « + » d'une carte, ajoute à la fin de la file. Les numéros donnent l'ordre ; "
        "survolez une carte pour l'avancer, la reculer ou la retirer.",
        "À la fin d'une recherche, la suivante démarre seule et reçoit la science en trop. Sans "
        "recherche en cours, la science du tour est perdue. Changer de recherche garde les points "
        "acquis.",
    ),
    "Combat": (
        "Unité sélectionnée, clic gauche sur une cible rouge. L'infobulle annonce l'issue.",
        "En bref : {strengths}.",
        "Le défenseur riposte à {counter} s'il est à portée. Un blessé frappe moins fort.",
        "Défense selon le terrain : {terrain_defense}. Un fort réduit les dégâts de {fort_cut}, "
        "sauf ceux de l'artillerie, qui blesse aussi les voisins de sa cible ({splash}).",
        "Sur l'eau, une troupe attaque et riposte à {embarked} de sa force, sauf un bateau.",
        "Attaquer un royaume neutre lui déclare la guerre, après confirmation.",
    ),
    "Intendance": (
        "Une unité est ravitaillée à {supply_range} au plus de vos villes, de celles de vos "
        "alliés, et des routes qui en partent.",
        "Au-delà, elle tient {supply_grace}, puis perd {attrition} de sa vie à chaque tour. Une "
        "icône la signale. Colons et avions s'en passent.",
        "Unités, universités et ports coûtent de l'or à chaque tour. Le trésor ne devient jamais "
        "négatif, mais des troupes impayées perdent jusqu'à {unpaid} de leur vie par tour.",
        "Démobiliser (Suppr, ou clic droit) supprime l'entretien d'une unité qui n'a pas agi et ne touche "
        "aucun ennemi. Chez vous, elle rend {disband_share} de ses matériaux, moins si elle est blessée.",
        "Une unité blessée récupère {healing} de sa vie en fin de tour chez vous ou chez un allié ; un "
        "navire, contre un port. Avec Médecine, partout à terre où elle est ravitaillée. Pas si elle a combattu, si la ville n'a plus de nourriture ou si "
        "l'entretien reste impayé.",
    ),
    "Personnages": (
        "Touche O. Des gouverneurs, généraux et explorateurs agissent pour vous à la fin de votre "
        "tour. Recrutement : de {character_price_min} à {character_price_max} or selon leurs "
        "capacités, puis 1 à 3 or de solde par tour en poste. D'autres candidats tous les "
        "{character_period}.",
        "Nommez un gouverneur depuis le panneau d'une ville, un chef depuis une sélection "
        "d'unités. Un par ville et par groupe ; un groupe compte {group_min} à {group_max} unités.",
        "Préréglages Prudent, Équilibré, Offensif, puis tous les réglages : budget, réserves, "
        "recrutement, bâtiments, posture. « Propose seulement » attend votre accord.",
        "Ils ne déclarent jamais de guerre, ne fondent pas de ville, ne voient que ce que vous "
        "voyez. Vos ordres priment ; reprenez une unité depuis sa sélection.",
        "En haut de leur écran : « Tous en défense » et « Plus aucune dépense », en un clic.",
        "Ils gagnent de l'expérience, moins hors de leur affinité. Un gouverneur dont la ville "
        "tombe meurt {death_capture} du temps ; un chef dont le groupe est détruit, "
        "{death_defeat}. Sinon ils attendent un nouveau poste.",
    ),
    "Diplomatie": (
        "Touche P. Tous commencent neutres. La paix se négocie après {war_turns} de guerre et ouvre "
        "une trêve de {truce_turns}, sans guerre possible, puis on redevient neutre.",
        "Une alliance demande {alliance_turns} de paix. Attaquer l'un, c'est attaquer l'autre.",
        "Déclarer une guerre coûte {war_reputation} de réputation, trahir un allié {betrayal}. À "
        "{distrust}, les IA ne s'engagent plus avec vous.",
        "Un accord commercial coûte {trade_cost} or, puis rapporte à chaque tour.",
        "Les matériaux s'échangent par {exchange_lot}, au prix que leurs stocks et leurs besoins "
        "dictent ; l'IA peut refuser. Acheté, un matériau ne se revend pas avant {resale_turns}, et "
        "inversement.",
        "Hors guerre, la carte d'un royaume s'achète : son terrain est découvert, sans villes ni "
        "bâtiments. Sa vision s'achète pour {vision_turns}, et s'arrête en cas de guerre.",
        "Cités-états : {gift_gold} or offerts donnent {gift_influence} d'influence. "
        "{influence_trade} ouvrent le commerce, {influence_protector} la protection : {tribute} or "
        "par tour, tant que l'influence reste à {influence_keep}.",
    ),
    "Victoires": (
        "Touche V : où vous en êtes de chacune, et ce que vous savez de vos rivaux.",
        "Domination : tous les autres grands royaumes sont éliminés, alliés compris. Un royaume "
        "sans ville ni colon est éliminé. La victoire est déclarée dès que le dernier tombe.",
        "Technologie : les {tech_count} technologies sont acquises.",
        "Richesse : {wealth_gold} or gardés {wealth_turns} de suite. Seuls beaucoup de villes et "
        "d'entrepôts peuvent les contenir.",
        "Une fois la partie finie, l'écran de fin classe les royaumes : vous pouvez regarder la "
        "carte (Échap) puis y revenir, ou continuer à jouer (Entrée). Touche B : le bilan, avec "
        "les courbes de tous les royaumes et les moments marquants, d'où l'écran de fin se rouvre.",
        "Après {event_grace}, des événements peuvent survenir : âge d'or, famine, "
        "révolte, tempête ou incendie. Aucun ne détruit un royaume à lui seul. Ils se voient sur la "
        "carte ; sans animations (F6), une pastille les signale.",
        "Une révolte s'annonce un tour avant. Elle coûte un habitant, puis l'or et les matériaux de "
        "la ville pendant {revolt_turns}. Payer l'évite ou y met fin : {appease_base} or par tour "
        "évité, plus 1 or tous les {appease_inhabitants}. Une ville pauvre n'en vaut pas la peine.",
    ),
}


def _building_effect(cls) -> str:
    """Ce qu'apporte un bâtiment, lu dans la classe sur une tuile sans ressource."""
    tile = Tile(0, [(0, 0)], Biome.PLAIN, Resource.NONE)
    boost = {name: amount for name, amount in cls(tile).boost.items() if amount}
    boost.pop("movement", None)
    gains = ", ".join(f"+{amount} {resource_label(name).lower()}" for name, amount in boost.items())
    special = {
        "Route": "Accélère, relie et ravitaille",
        "Port": "Relie les villes par la mer",
        "Fort": "Protège et arrête l'ennemi",
    }
    effect = special.get(cls(tile).name, f"{gains}, ou selon la tuile")
    if cls(tile).name == "Université":
        effect = gains
    return f"{effect} ; {cls.UPKEEP} or par tour" if cls.UPKEEP else effect


def _buildings() -> Table:
    rows = tuple(
        (name, cost_label(cls.COST), _building_effect(cls))
        for name, cls in CONSTRUCTION_CLASSES.items()
    )
    return Table((0.18, 0.28, 0.54), (("Nom", "Prix", "Effet"), *rows))


def _units() -> Table:
    rows = []
    for unit_type in TROOPS:
        cls = UNIT_CLASS_MAP[unit_type]
        rows.append((
            unit_label(unit_type),
            f"{cls.RANKS} soldats réunis" if cls.RANKS > 1 else cost_label(GameEngine.unit_cost(unit_type)),
            str(cls.UPKEEP_COST), str(cls.BASE_HP), str(cls.BASE_ATTACK), str(cls.BASE_DEFENSE),
            str(cls.MAX_DISTANCE), str(cls.ATTACK_RANGE),
        ))
    head = ("Unité", "Prix", "Solde", "Vie", "Att.", "Déf.", "Pas", "Tir")
    return Table((0.17, 0.33, 0.1, 0.08, 0.08, 0.08, 0.08, 0.08), (head, *rows))


def help_pages(state: GameState = None) -> List[Page]:
    """Toutes les pages, avec les chiffres de cette partie."""
    values = rule_values(None if state is None else MapSize.of(state.map).wealth_goal)
    pages = [Page("Commandes", (Keys((*MOUSE_HINTS, *status_hints(ViewMode.PLAYER, ""))),))]
    for title, texts in _TEXTS.items():
        pages.append(Page(title, tuple(text.format_map(values) for text in texts)))
    names = [page.title for page in pages]
    pages.insert(names.index("Réserves"), Page("Bâtiments", (
        "Un bâtiment par tuile, dans le territoire d'une ville ; une route se bâtit partout, et "
        "s'ajoute au bâtiment comme le port. Clic droit sur la tuile.",
        _buildings(),
        "Ferme en plaine ou en forêt, scierie en forêt, mine en montagne ou sur un gisement.",
    )))
    names = [page.title for page in pages]
    pages.insert(names.index("Combat"), Page("Unités", (
        "Clic droit sur une tuile libre de votre territoire, ou sur l'eau qui le borde pour un "
        "bateau ou un avion.",
        _units(),
        "Solde : or par tour. Pas : tuiles de plaine par tour. Tir : portée de l'attaque.",
        "Phalange, une fois sa technologie acquise : clic droit sur un soldat qui en touche deux "
        "autres, ou choisissez-en {phalanx_size}. Ils ne doivent pas avoir agi. Elle garde leurs PV, "
        "ne frappe qu'une fois par tour et ne se sépare plus.".format_map(values),
    )))
    return pages
