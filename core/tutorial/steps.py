"""
Les étapes du tutoriel, dans l'ordre : c'est ici que l'on change un texte ou l'ordre.

Les mots entre accolades viennent du jeu : noms (stage.py) et chiffres (ui/rule_values.py, qui les
tire de config.py et des classes). Ne jamais écrire un chiffre de règle à la main.

Ce que peut contenir une étape :
    goals    objectifs (condition de goals.py, libellé), tous à remplir ; aucun : un bouton suffit
    need     ce que la partie doit préparer pour que l'étape soit faisable, voir stage.py
    target   ce qu'il faut montrer, voir stage.py (tuiles) et ui/tutorial_guide.py (boutons)
    menu     entrée à montrer dans le menu du clic droit
    panel    panneau où l'étape se passe (plusieurs, séparés par des espaces), et panel_text ce
             que l'on en dit une fois ouvert
    praise   félicitation, affichée un instant quand l'étape est réussie
    brief    étape de simple manipulation : passée sans un mot si elle est déjà faite
"""

from typing import NamedTuple, Optional, Tuple


class Step(NamedTuple):
    """Une étape : une leçon, et ce qu'il faut faire pour la valider."""

    id: str
    title: str
    text: str
    goals: Tuple[Tuple[str, str], ...] = ()
    need: Optional[str] = None
    target: Optional[str] = None
    menu: Optional[str] = None
    panel: Optional[str] = None
    panel_text: str = ""
    praise: str = "Bien joué !"
    brief: bool = False


STEPS = (
    Step(
        "bienvenue", "Bienvenue, Majesté",
        "Exil, naufrage, et un colon qui a emporté la tente : votre nouvel empire commence ici. "
        "Suivez les flèches dorées, rien ne presse.",
    ),
    Step(
        "camera", "Regarder autour de soi",
        "Un bon suzerain surveille ses terres, surtout quand il n'en a pas encore.",
        goals=(("panned", "Déplacer la vue : Z, Q, S, D, ou Ctrl + glisser"),
               ("zoomed", "Zoomer : molette de la souris")),
        praise="Belle vue. Il manque juste un palais.", brief=True,
    ),
    Step(
        "selection", "Votre premier sujet",
        "Voici votre colon. Il est tout votre peuple : soyez aimable.",
        goals=(("selected", "Clic gauche sur le colon"),),
        need="colon", target="unit",
        praise="Il est flatté.", brief=True,
    ),
    Step(
        "deplacement", "En marche",
        "Les tuiles bleues sont à sa portée. Un colon avance de {colon_move} par tour : il porte "
        "la tente. Comme toute troupe il traverse l'eau, mais en poussant de petits cris.",
        goals=(("moved", "Clic gauche sur une tuile bleue"),),
        need="colon", target="walk",
        praise="Un petit pas pour lui…", brief=True,
    ),
    Step(
        "ville", "Fonder une ville",
        "Le clic droit sur une tuile ouvre le menu de ce qu'on peut y faire. Deux villes doivent "
        "être à {city_spacing} d'écart au moins.",
        goals=(("city", "Clic droit sur le colon, puis « Fonder une ville »"),),
        need="colon", target="site", menu="found_city",
        praise="{capital} est née ! Les impôts aussi.",
    ),
    Step(
        "batiment", "Construire",
        "La ville récolte ses tuiles, et un bâtiment y ajoute sa part. Un seul par tuile. Son prix "
        "est écrit dessous, encadré de rouge s'il manque de quoi payer.",
        goals=(("building", "Clic droit sur {capital}, puis « {building} »"),),
        need="building", target="build", menu="build",
        praise="Ça sent déjà le progrès.",
    ),
    Step(
        "recherche", "Chercher",
        "Vos savants, deux personnes et une chèvre, attendent un sujet. Sans recherche en cours, "
        "leur travail du tour est perdu.",
        goals=(("research", "Touche T, puis un clic sur une technologie"),),
        need="city", target="research",
        panel="research",
        panel_text="Cliquez une carte disponible, par exemple « {tech} ».",
        praise="La chèvre est enthousiaste.",
    ),
    Step(
        "fin_du_tour", "Finir le tour",
        "Récoltes, recherche et déplacements reprennent à chaque tour. Si le jeu signale un oubli, "
        "appuyez une seconde fois pour confirmer.",
        goals=(("turn", "Espace, ou le bouton « Fin du tour »"),),
        target="end_turn",
        praise="Le temps passe, l'empire reste.", brief=True,
    ),
    Step(
        "recrutement", "Lever une armée",
        "On recrute sur une tuile libre de son territoire. Une troupe coûte ensuite de l'or à "
        "chaque tour : {soldier_upkeep} pour un soldat. Les colons, eux, ne coûtent rien.",
        goals=(("army", "Clic droit sur {capital}, puis « Soldat »"),),
        need="recruit", target="recruit", menu="recruit",
        praise="Garde-à-vous ! Enfin, presque.",
    ),
    Step(
        "route", "Relier deux villes",
        "Votre cousine a fondé {sister} et commencé une route, puis elle a eu faim. Une route "
        "divise le coût du trajet, et les villes reliées partagent leurs réserves. "
        "Par la mer, deux ports proches font pareil.",
        goals=(("linked", "Clic droit sur chaque tuile dorée, puis « Route »"),),
        need="link", target="roads", menu="road",
        praise="Reliées ! La cousine arrive pour dîner.",
    ),
    Step(
        "inventaires", "Vos réserves",
        "Nourriture, bois, pierre et fer sont communs aux villes reliées ; l'or, à tout le "
        "royaume. Chaque ville garde {city_storage} de chaque : le surplus est perdu.",
        goals=(("inventory", "Ouvrir les inventaires : touche I"),),
        need="city", target="inventory", panel="inventory",
        praise="Tout est compté. Même les navets.",
    ),
    Step(
        "entrepot", "Un entrepôt",
        "Un entrepôt agrandit les réserves : {warehouse_storage} de plus par matériau et "
        "{warehouse_gold} or au premier niveau.",
        goals=(("warehouse", "Dans les inventaires (I), améliorer un entrepôt"),),
        need="warehouse", target="inventory", panel="inventory",
        panel_text="Cliquez « Bâtir » sur la ligne d'une ville, ou le grand bouton du bas.",
        praise="De la place pour davantage de navets.",
    ),
    Step(
        "conversion", "Du surplus à l'or",
        "Au-delà du minimum que vous choisissez de garder, vos habitants changent les matériaux en "
        "or : {conversion_rate} unités pour 1 or.",
        goals=(("reserve", "Dans les inventaires (I), garder moins que tout"),),
        need="city", target="inventory", panel="inventory",
        panel_text="Choisissez « Moitié » sous le bois : le reste deviendra de l'or.",
        praise="Le navet devient or. L'alchimie, enfin.",
    ),
    Step(
        "zone", "La zone de contrôle",
        "Les {rival} vous déclarent la guerre : un maraudeur rôde ! Une unité armée contrôle les "
        "tuiles voisines : un ennemi qui y entre s'arrête là pour ce tour.",
        goals=(("zone", "Amener une unité armée à côté du maraudeur"),),
        need="zone", target="approach",
        praise="Halte ! Il vous a vu. Il a très peur.",
    ),
    Step(
        "combat", "Se battre",
        "Survolez une cible rouge pour lire l'issue du combat. Le défenseur riposte, le terrain "
        "protège, et {triangle}.",
        goals=(("attacked", "Attaquer le maraudeur : clic gauche dessus"),),
        need="marauder", target="attack",
        praise="Quel panache ! On en fera une tapisserie.",
    ),
    Step(
        "ravitaillement", "L'intendance suit",
        "Vos soldats mangent à {supply_range} au plus de vos villes et de leurs routes. Plus loin, "
        "après {supply_grace}, ils perdent {attrition} de leur vie par tour. Les colons ont leurs "
        "sandwichs.",
    ),
    Step(
        "diplomatie", "Se faire des amis",
        "{city_state} est une cité-état : neutre, comme tout le monde au début, et sensible aux "
        "cadeaux. Avec assez d'influence, elle commerce, puis accepte votre protection.",
        goals=(("diplomacy", "Ouvrir la diplomatie : touche P"),
               ("gift", "Faire un don à {city_state}")),
        need="envoy", target="diplomacy", panel="diplomacy",
        panel_text="Choisissez {city_state} à gauche, puis « Donner {gift_gold} or ».",
        praise="Ils adorent. Ils voulaient surtout l'or.",
    ),
    Step(
        "victoires", "Trois façons de gagner",
        "Domination : plus aucun grand royaume rival. Technologie : les {tech_count} "
        "technologies acquises. Richesse : {wealth_gold} or, gardés {wealth_turns} de suite.",
    ),
    Step(
        "aide", "En cas d'oubli",
        "Toutes les règles tiennent dans l'aide, avec les chiffres exacts.",
        goals=(("help", "Ouvrir l'aide : touche H"),),
        target="help", panel="help",
        panel_text="Un thème par onglet. Échap referme l'aide.",
        praise="Vous savez tout. Ou où le chercher.",
    ),
    Step(
        "fin", "À vous de régner",
        "Continuez cette partie : les {rival} se réveilleront. Les autres chapitres enseignent "
        "les armées, la diplomatie, les personnages et le gouvernement.",
    ),
)

# Quand l'étape ne peut pas avancer tout de suite, ce qu'il faut faire d'abord (voir stage.py)
HINTS = {
    "tired": "Il a déjà agi : finissez le tour (Espace), il repartira.",
    "bad_site": "On ne fonde pas ici. Menez le colon jusqu'à la tuile dorée, un pas par tour.",
    "crowded": "Une unité occupe la ville : déplacez-la d'abord.",
    "far": "Avancez vers le maraudeur, tour après tour.",
    "halted": "Une unité a fait halte : touche G pour repartir.",
    "spent": "Vos unités ont déjà agi : finissez le tour (Espace).",
    "deselect": "Échap d'abord, pour lâcher votre sélection actuelle.",
}
CLOSE_PANEL = "La suite est derrière ce panneau : fermez-le avec Échap."
