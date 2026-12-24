Projet informatique UE 2.1 V.Cachau et X.Capdeville

===

Idée : jeu 4X (xplore, xpand, xterminate, xploit)

---

IHM avec pygame-ce

## Installation

Le jeu est testé avec Python 3.11. À la racine du projet, créez un environnement virtuel, activez-le et installez les dépendances :

```
python -m venv .venv
.venv\Scripts\activate           # Windows
source .venv/bin/activate        # Linux et macOS
python -m pip install -r requirements.txt
```

Lancez ensuite le jeu avec `python run_project.py`, et les tests avec `python -m pytest`.

Le jeu utilise pygame-ce, qui s'importe sous le même nom que pygame : n'installez pas les deux dans le même environnement.

## Tutoriel

**T**, ou le bouton « Tutoriel » de l'écran de départ, ouvre le choix des chapitres (touches 1 à 5, ou flèches et Entrée). Chacun est une partie guidée, indépendante des autres : toujours la même carte, des voisins qui dorment et aucun événement.

| Chapitre | Ce qu'on y fait |
| --- | --- |
| Les bases | fonder, bâtir, chercher, recruter, se battre, gérer ses réserves |
| Armées et conquête | groupes, marches, ruines, attaque à deux, occupation, délivrance, phalange |
| Diplomatie et commerce | les cinq relations, commerce, achat de la carte et de la vision, guerre et paix |
| Personnages | recruter, nommer, régler, consigne d'urgence, reprendre la main |
| Gouverner | révolte, soins, démobilisation, file de recherches, minicarte, victoires |

Une étape est validée quand vous faites vraiment ce qu'elle demande ; ce qui manque pour la réussir (unité, or, ville perdue) est remis. « Passer l'étape » et « Quitter le tutoriel » sont toujours proposés. L'étape atteinte est retenue : on reprend un chapitre où on l'avait laissé, ou depuis le début. La situation est alors préparée à neuf, la partie elle-même n'est pas gardée. À la fin d'un chapitre, vous pouvez continuer la partie (les voisins se réveillent) ou en choisir un autre.

Pendant le tutoriel, **R** recommence le chapitre, **F9** le quitte pour la sauvegarde rapide, **F5** et **F1** sont refusées (l'ancienne sauvegarde reste intacte). Il ne se sauvegarde jamais, même automatiquement, tant qu'il n'est pas fini ou quitté.

Les textes et l'ordre des étapes des bases sont dans [core/tutorial/steps.py](core/tutorial/steps.py), la liste des chapitres dans [core/tutorial/chapters.py](core/tutorial/chapters.py), et chaque chapitre dans son fichier à côté. Les chiffres entre accolades viennent des règles du jeu.

## Nouvelle partie

L'écran de départ règle les royaumes, la difficulté, les cités-états, la seed et la taille de la carte :

- **Grande** (par défaut) : jusqu'à 6 cités-états, 3 par défaut.
- **Moyenne** : environ deux tiers des tuiles de la grande, et 2 cités-états au plus.

La difficulté choisit l'IA des royaumes adverses. « Neurones » en confie les décisions à un petit réseau de neurones entraîné par algorithme génétique : voir [docs/IA_neuronale.md](docs/IA_neuronale.md).

La touche **R** relance une carte de la même taille. Une partie chargée garde la sienne.

## Raccourcis

| Touche | Effet |
| --- | --- |
| **Espace** | finir le tour |
| **Échap** | fermer, annuler, puis menu pause |
| **T**, **I**, **P**, **H** | recherche, inventaires, diplomatie, aide |
| **V** | suivi des victoires |
| **J** | journal de tour (pertes, villes, diplomatie, événements) |
| **O** | personnages |
| **X**, **G** | annuler un ordre de marche, repartir après une halte |
| **Suppr** | démobiliser la sélection |
| **B** | bilan, une fois la partie finie |
| **Z**, **Q**, **S**, **D**, molette | déplacer la vue, zoomer |
| **N** | montrer ou masquer la minicarte |
| **R** | nouvelle carte |
| **F5**, **F9** | sauvegarde rapide, la recharger |
| **F2**, **M** | réglage du son, muet |
| **F6**, **F7**, **F8** | animations, échelle suivante, échelle automatique |
| **F1** | mode Admin, où **1** à **7** choisissent l'unité à placer |
| **C** | centres des tuiles |

Pas de touche pour le reste : clic gauche pour choisir, déplacer et attaquer, clic droit pour agir sur une tuile. À l'accueil, **C** continue, **L** charge, **P** ouvre les paramètres et **T** les chapitres du tutoriel.

## Brouillard

- Hors de vue, une tuile découverte montre ce que vous y avez vu en dernier : propriétaire, ville (nom et taille), bâtiments, routes, ports, liaisons maritimes et ruines. La carte, la minicarte, les infobulles, les hachures du colon, les zones de fort et les trajets proposés s'en tiennent à ce souvenir. Ce qu'on y a bâti depuis ne se découvre qu'en retournant voir.
- Vos alliés et protégés ne font pas exception. La vision achetée et les Ambassades montrent en direct ce qu'elles couvrent, et vous en gardez le souvenir ensuite.
- Chaque joueur a ses propres souvenirs, sauvegardés avec la partie. Une partie d'avant cette règle reprend avec l'état de toutes les tuiles découvertes au moment du chargement, tel qu'elle les affichait.
- Le mode Admin et les parties sans brouillard montrent tout en direct.

## Souris et caméra

- **Z**, **Q**, **S**, **D** déplacent la vue, la molette zoome vers le curseur.
- **Ctrl + clic gauche maintenu** fait glisser la carte : le point saisi reste sous le curseur. Relâcher ne fait rien d'autre.
- **Clic gauche maintenu et déplacé** trace un rectangle : vos unités qu'il touche sont sélectionnées ensemble, encadrées et comptées. **Maj** ajoute à la sélection, **Maj + clic** ajoute ou retire une unité, **Échap** désélectionne tout. Un clic sans mouvement garde ses usages.

- **Minicarte**, au-dessus du bouton « Menu » : un clic y amène la vue, glisser la promène. Elle montre les côtes explorées, les territoires et les villes que vous connaissez, plus sombres hors de vue, et un cadre autour de ce que l'écran affiche. Si presque toute la carte est déjà à l'écran, le clic zoome aussi. **N** la masque ou la rétablit, et le jeu mémorise ce choix.

## Ordres de marche

- **Une unité** : sélectionnez-la, puis cliquez sur une tuile découverte hors de sa portée. Au survol, le trajet prévu s'affiche avec la fin de chaque tour et la durée. C'est celui qui demande le moins de tours, sans passer par la terra incognita. À durée égale, il évite de finir un tour en mer ou sans ravitaillement.
- **Un groupe** : sélectionnez plusieurs unités, puis cliquez sur la tuile visée. Elles se répartissent autour, une par tuile. Si la destination est à terre, aucune ne reste sur l'eau, qu'elles peuvent traverser. Elles préfèrent les tuiles ravitaillées. Le jeu dit combien ne peuvent pas y aller. Un horaire commun leur évite de se gêner : certaines attendent leur tour, et la durée annoncée est celle de la dernière arrivée, sauf imprévu.
- L'unité avance aussitôt, puis à la **fin** de chacun de vos tours : vous gardez la main pendant tout le tour pour la déplacer, la faire attaquer ou changer d'avis. Une unité en marche porte deux chevrons, une unité arrêtée deux barres.
- Elle n'attaque jamais d'elle-même, ne déclare pas de guerre et n'occupe une ville que si c'est sa destination.
- Elle fait halte, avec une annonce, si un ennemi armé apparaît à 4 tuiles, si elle est attaquée, si une nouvelle guerre menace son trajet ou si une présence cachée l'arrête. **G** la remet en marche. Si le chemin est coupé, elle attend et repart seule quand il rouvre.
- **X** annule l'ordre. Un déplacement à la main, une attaque ou un nouvel ordre le remplacent.

## Attaque de groupe

- Avec plusieurs unités sélectionnées, un clic gauche sur une unité étrangère visible prépare une attaque. Au survol : l'ordre des coups, l'état de la cible après eux, la riposte, les pertes prévues et les unités hors de portée.
- Après **une seule confirmation**, les unités à portée frappent l'une après l'autre : d'abord celles qui ne subiront pas de riposte, puis les moins exposées, enfin celles qui en mourraient, toujours annoncées. Pour en épargner une, retirez-la d'abord avec **Maj + clic**.
- Les coups cessent dès que la cible tombe, et les autres unités gardent leur attaque. Aucune ne se déplace pour frapper.
- Contre un neutre, la confirmation est celle de la déclaration de guerre. Ni un allié ni un royaume en trêve ne s'attaquent.

## Personnages

Des **gouverneurs**, **généraux** et **explorateurs** à qui confier une ville ou un groupe d'unités. Écran : touche **O** ou bouton « Personnages ».

- **Recruter** : six candidats tous les 10 tours, avec portrait, nom, affinité, capacité, réactivité et un trait. De 15 à 55 or, puis 1 à 3 or de solde par tour, due seulement en poste.
- **Nommer** : « Nommer un gouverneur » dans le panneau d'une ville, « Confier à un personnage » sur une sélection d'unités. Un par ville et par groupe, sans limite au nombre recruté.
- **Gouverneur** : bâtiments, entrepôt, routes, achat de terres, garnison (selon ses besoins, avec des limites, ou interdite). Il ne fonde pas de ville.
- **Général** : combat (ville ennemie, seulement en guerre), défense ou patrouille ; il recrute, soigne ses unités, et peut en renvoyer après la guerre.
- **Explorateur** : découvre la carte, fouille les ruines, revient se ravitailler et fuit le danger.
- **Ville occupée** : le gouverneur et les généraux proches attaquent l'occupant, même à perte ; un général qui occupe une ville ennemie y laisse son unité jusqu'à la prise.
- **Régler** : préréglages Prudent, Équilibré, Offensif, puis chaque réglage ; « Propose seulement » attend votre accord. Budget et réserves ne sont jamais dépassés.
- **Urgence** : « Tous en défense », « Plus aucune dépense », « Retour à la normale ».
- **Vos ordres priment** : une unité en marche sur votre ordre ne leur obéit pas, et « Reprendre au personnage » la leur retire.
- Ils gagnent de l'expérience (moins hors de leur affinité) et peuvent mourir : 30 % à la prise de leur ville, 35 % à la perte de leur groupe. Les IA adverses n'en ont pas.

## Phalange

- La technologie **Phalange** (après Forge) permet de réunir trois soldats en une seule unité : clic droit sur un soldat qui en touche deux autres, ou bouton « Former une phalange » du panneau quand trois soldats sont sélectionnés. Une demande annonce le résultat ; si c'est impossible, l'infobulle dit pourquoi.
- Aucun des trois ne doit avoir agi, suivre un ordre de marche ou être sur l'eau. La phalange prend la tuile du soldat cliqué ; avec une sélection, celle de l'un des trois qui touche les deux autres.
- Elle additionne leurs PV, sans les soigner, et leur entretien. Son tour est alors fini, et elle ne se sépare plus.
- Elle résiste mieux qu'un soldat, surtout à la cavalerie, et frappe plus fort, mais une seule fois par tour. Lente, elle craint les archers et l'artillerie, et ne garde qu'une tuile.
- Elle ne se recrute pas. Démobilisée, elle rend autant que ses soldats, à l'arrondi près.

## Ruines à explorer

- La carte porte des ruines : 15 sur la grande, 10 sur la moyenne, loin des départs et également réparties entre les royaumes. Le chapitre « Les bases » du tutoriel n'en a pas.
- La première unité d'un grand royaume qui y entre la fouille, même en passant au cours d'une marche. Une ruine ne sert qu'une fois ; les cités-états n'y touchent pas.
- On y trouve de l'or, des matériaux, de la science, une carte des environs, un soldat rescapé ou des soins, rarement un éboulement qui blesse sans tuer. Seul celui qui fouille apprend le résultat. Une récompense que ses villes ne pourraient pas garder est remplacée par une autre.
- Elle ne gêne ni le passage ni la construction. Bâtir dessus (hors route) la fouille d'abord, au profit du bâtisseur.
- Une ruine fouillée par un autre hors de votre vue vous paraît intacte jusqu'à ce que vous revoyiez sa tuile.

## Journal de tour

Les pertes (unité tuée, morte faute de ravitaillement, habitant perdu par famine) sont annoncées à leur propriétaire seul, regroupées quand elles sont nombreuses. **J** ouvre le journal : les annonces passées, gardées avec la partie, les plus récentes en haut. Cliquer une ligne en relief centre la carte sur le lieu.

## Menu pause et sauvegardes

**Échap** fait un pas à la fois : arrêter un geste de la souris, fermer ce qui est ouvert (son, bilan, confirmation, panneau, menu du clic droit), puis annuler la sélection, puis ouvrir le menu pause, que propose aussi le bouton « Menu » en bas à droite. On y reprend, sauvegarde, charge, règle les paramètres, lit l'aide, revient à l'accueil ou quitte. La partie est figée pendant ce temps.

- Les sauvegardes sont dans le dossier `saves/`, une par fichier, ignoré par git. La liste montre royaume, tour, carte, joueurs et date, de la plus récente à la plus ancienne. Un fichier abîmé ou d'une version inconnue y reste, avec la raison.
- **F5** écrit la sauvegarde rapide (`saves/autosave.json`), **F9** la recharge.
- Une sauvegarde garde l'état du hasard (événements, extension et noms des villes) : recharger n'en rejoue pas les premiers tirages.
- La sauvegarde automatique a lieu à chaque fin de tour, tous les 5 tours ou jamais, au choix dans les paramètres. Les trois dernières sont gardées, à part des vôtres (`saves/auto-1.json`...). Fermer la fenêtre sauvegarde aussi le tour en cours, sauf si elle est sur « Jamais ».
- À l'accueil, **C** ou « Continuer » reprend la plus récente de toutes, **L** ou « Charger » permet de choisir.
- Quitter, charger, **R** et **F9** ne demandent confirmation que si quelque chose de joué n'est pas sauvegardé.

## Paramètres

Depuis l'accueil (**P**) ou le menu pause : volumes, son, animations, minicarte, taille de l'interface et sauvegarde automatique. Ce sont les mêmes réglages que ceux des raccourcis ci-dessous, mémorisés d'une partie à l'autre.

## Affichage et recherche

- **F6** coupe ou rétablit les animations des unités et les effets des événements, remplacés par une pastille fixe. Le jeu mémorise le choix.
- **F7** fait défiler les échelles 100 %, 150 %, 200 % et 300 %. Le jeu mémorise le choix.
- **F8** rétablit l’échelle automatique selon la hauteur du bureau.
- **F2**, ou le haut-parleur en bas à droite, ouvre le réglage du son : volume de la musique et des sons. **M** coupe ou rétablit tout. Le jeu mémorise ces choix.
- **H**, ou le bouton « ? » en bas à droite, ouvre l'aide : commandes, sauvegardes, déplacements, manœuvres, villes, bâtiments, réserves, recherche, unités, combat, intendance, diplomatie et victoires. Ses chiffres sont ceux du jeu.
- **T** ouvre l’arbre des technologies. Survolez une carte pour voir les prérequis et les recherches qu’elle débloque.
  - Un clic lance une technologie disponible. Un clic sur une technologie verrouillée la met en file, après ses prérequis manquants ; **Maj + clic**, ou le bouton « + » d'une carte, ajoute à la fin de la file.
  - Chaque carte de la file porte son numéro d'ordre et sa durée estimée. Au survol, ses boutons l'avancent, la reculent ou la retirent, avec ce qui en dépend.
  - La recherche suivante démarre seule et reçoit la science en trop. Un royaume termine une technologie par tour au plus.
  - Certaines technologies ouvrent une possibilité plutôt qu'un bonus : **Phalange** réunit des soldats, **Urbanisme** laisse les villes s'étendre une tuile plus loin, **Médecine** soigne les troupes hors des villes, **Ambassades** montre les villes de vos partenaires.

La barre latérale affiche le stock et la capacité de collecte du bois, de la pierre et du fer.
Les prix des unités incluent désormais des matériaux. Une quantité rouge signale une ressource insuffisante.

## Musique et sons

Six morceaux d'orchestre originaux s'enchaînent dans un ordre varié. Le thème de guerre arrive quand une guerre est déclarée par vous ou contre vous, ou si vous échangez plusieurs coups en peu de tours. Les sons accompagnent ce que vous voyez, jamais ce que cache le brouillard, et restent actifs sans les animations (F6). Sans carte son, le jeu se joue en silence.

Les morceaux pèsent 15 Mo et restent hors du dépôt : copiez-les dans `audio/music/`, ou mettez-y les vôtres au format OGG. Sans eux, il reste les sons courts.

Partitions, crédits, licences et façon de refaire les fichiers : [audio/README.md](audio/README.md).

## Fin du tour

1. Vos unités en marche avancent, et peuvent occuper une ville. Les blocus qu'elles posent ou lèvent comptent aussitôt.
2. Les autres joueurs, puis les IA, jouent.
3. Revenus de la diplomatie, puis récolte et entretien, réseau par réseau, selon les blocus du moment.
4. Attrition, puis soins et réparations, là où chaque unité se trouve alors.
5. Recherche, puis événements et révoltes.
6. Les unités peuvent de nouveau agir ; victoire et statistiques sont relevées. Seule la domination qu'un joueur obtient pendant son tour, ou en le commençant, est déclarée aussitôt, dès la chute du dernier rival.
7. La sauvegarde automatique se fait en dernier : elle contient toujours un tour entier.

Chaque royaume, au début de son tour, prend les villes qu'il occupe depuis un tour.

## Prendre une ville

- Une unité terrestre armée qui entre au centre d'une ville ennemie sans défense l'**occupe**. Si elle y est encore au début du tour suivant de son royaume, la ville est prise, dernière ville comprise. Le tour de la déclaration de guerre, on ne peut pas encore y entrer.
- Son propriétaire a donc toujours un tour pour la délivrer en abattant l'occupant. L'occupation cesse aussi si l'unité s'en va, meurt, ou si la guerre prend fin.
- Jusque-là la ville reste à lui sans restriction : récolte, achats sur ses tuiles libres, soins, ravitaillement. La tuile centrale, tenue par l'ennemi, ne peut rien recevoir.
- La ville porte « OCCUPÉE » entre deux épées, son infobulle dit par qui, et les deux camps sont prévenus. Les mêmes règles valent pour les cités-états et les IA.

## Suivi des victoires

**V**, ou le bouton sous celui de la diplomatie, montre où vous en êtes de chaque victoire.

- **Domination** : rivaux éliminés et à éliminer, alliés compris, avec votre relation. Un rival proche de la richesse ou de la technologie est signalé, comme dans l'écran de diplomatie, sans ses chiffres.
- **Technologie** : technologies acquises sur le total de l'arbre.
- **Richesse** : or par rapport au seuil de la carte, et tours déjà tenus au-dessus. Le panneau prévient si vos villes ne peuvent pas garder autant d'or.
- Les rivaux jamais rencontrés sont comptés, sans être nommés, et leur chute éventuelle n'est pas révélée.

## Fin de partie

Un écran plein donne le résultat, le type de victoire, le classement des royaumes et un aperçu du bilan. Il ignore les touches et les clics pendant un court instant, pour ne pas disparaître avant d'être lu.

- **Échap** montre la carte, que l'on peut parcourir (glisser, ZQSD, molette) sans rien y changer, puis revient au résultat.
- **Entrée** continue à jouer, si un joueur a encore une ville ou un colon.
- **B** ouvre le bilan complet ; son bouton « Voir le résultat » rouvre l'écran de fin, même après avoir continué.
- **R** lance une nouvelle partie, et le bouton « Accueil » y ramène.

## Fonder une ville

- Un clic droit sur la tuile d'un colon ouvre son menu, dont le bouton « Fonder une ville » est le seul moyen de fonder. Il est grisé si l'emplacement est interdit, et son infobulle dit pourquoi.
- Quand un colon est sélectionné, les terres interdites sont hachurées : en gris (traits montants) à cause d'une de vos villes, en rouge (traits descendants) à cause d'une ville étrangère connue.
- Finir le tour (bouton ou Espace) demande confirmation si un colon peut encore bouger et n'a pas bougé, ou si aucune recherche n'est en cours. Toute autre action annule la demande.

## Zones de contrôle

- Une unité armée contrôle les tuiles voisines : la terre depuis la terre, l'eau depuis l'eau. Un ennemi qui y entre s'arrête pour ce tour. Il peut attaquer, et repartir au tour suivant.
- Un fort fait de même sur les terres voisines, même sans garnison, pour le royaume qui possède le territoire. De plus, une unité armée ne passe pas d'une tuile qu'il contrôle à une autre : elle contourne la zone, ou entre dans le fort s'il est vide. Tant qu'elle l'occupe, le fort est neutralisé. Une unité sans autre issue passe quand même.
- Les avions ignorent ces zones. Ni eux ni les colons n'en exercent.
- Quand une unité est sélectionnée, les tuiles contrôlées par les ennemis visibles portent des points (unité) ou de petites croix (fort), et leur infobulle dit qui les contrôle. Un ennemi caché par le brouillard n'est pas annoncé : il arrête l'unité en chemin.
- Seuls les royaumes avec qui vous êtes en guerre exercent une zone de contrôle contre vous. Hors guerre, unités et forts se laissent traverser ; une déclaration de guerre rétablit leurs zones aussitôt.

## Traverser la mer

- Toute unité terrestre peut embarquer, sans port ni bateau. Entrer sur une tuile d'eau coûte 2 points de mouvement : un archer ou une artillerie y passe son tour.
- Une troupe embarquée attaque et riposte à moitié de sa force, et se défend moins bien. Les bateaux, seuls à combattre normalement sur l'eau, gardent donc les côtes.
- On ne recrute sur l'eau que des bateaux, des avions et des colons.

## Entretien et démobilisation

- Les colons ne coûtent aucun entretien : seul leur prix d'achat compte, y compris pour ceux des anciennes parties.
- **Suppr** renvoie l'unité ou le groupe sélectionné, comme « Démobiliser » dans le menu du clic droit. Une confirmation annonce l'or économisé par tour, ce qui est rendu et la ville laissée sans garnison.
- Sur votre territoire, une unité indemne rend la moitié de ses matériaux, une blessée moins ; ailleurs, rien. L'or du recrutement est toujours perdu.
- Une unité qui a déjà agi ce tour-ci, ou qui touche un ennemi, ne peut pas être renvoyée. Sans ville, le dernier colon non plus.

## Soins et réparations

- En fin de tour, une unité terrestre ou aérienne blessée récupère 15 % de ses PV sur le territoire d'une de vos villes ou de celles d'un allié. Un navire fait de même sur l'eau qui touche un port. Avec la technologie Médecine, les troupes se soignent partout à terre où elles sont ravitaillées, avec la nourriture de la ville qui les ravitaille. Une unité en marche est soignée là où elle s'arrête à la fin du tour.
- Pas de soins pour une unité qui a donné ou reçu un coup dans le tour, si la ville n'a plus de nourriture, ou si le royaume n'a pas pu payer son entretien. Une garnison attaquée à chaque tour ne récupère donc rien.
- L'infobulle d'un blessé annonce les PV à venir, ou ce qui les empêche. Les PV rendus s'affichent en vert au-dessus de l'unité.

## Économie

- Un clic droit sur une tuile ouvre le menu de ce qu'on peut y faire (construire, gérer la ville, recruter, annexer), même si une unité s'y trouve. On ne recrute pas sur une tuile occupée. Déplacer et attaquer se font au clic gauche, qui demande confirmation si l'attaque déclare une guerre.
- **I**, ou le bouton de la barre latérale, ouvre les inventaires de toutes vos villes : stocks et variation par tour, minimum à garder avant conversion en or (par inventaire ou partout à la fois), entrepôts à améliorer. Les pénuries à venir, les surplus perdus et les villes isolées y sont signalés.
- Les villes d'un royaume reliées par une route continue partagent un même inventaire de nourriture, de bois, de pierre et de fer, dont la capacité est la somme des leurs. La route doit entrer dans le territoire de chacune, sans traverser celui d'un autre royaume.
- Un port se bâtit sur une tuile terrestre au bord de l'eau, dans le territoire d'une ville. Comme une route, il ne prend pas la place d'un bâtiment. Deux ports d'un même royaume séparés par 3 tuiles d'eau au plus se relient d'eux-mêmes : la route maritime, tracée en pointillé, partage les inventaires comme une route. Elle ne change ni les déplacements ni le ravitaillement des unités.
- **Blocus** : un navire de guerre d'un royaume avec qui vous êtes en guerre ferme la tuile d'eau où il se trouve. Vos ports passent par un autre trajet libre de 3 tuiles au plus ; s'il n'y en a pas, leur liaison est coupée tant que le navire y reste. Chaque ville garde sa part des stocks, remise en commun au retour de la liaison. Une tuile n'accueille qu'une unité : un de vos navires posté sur le trajet empêche donc le blocus. Avions et troupes embarquées ne bloquent rien, et les accords commerciaux n'en dépendent pas.
- Une liaison coupée est tracée en points avec une croix ; l'infobulle du port, ou de l'eau traversée, dit par qui. Vous êtes prévenu du début et de la fin, même si le navire est caché par le brouillard, qui n'est alors ni montré ni nommé.
- L'or est commun à tout le royaume, même sans route.
- Une dépense est payée par l'inventaire de la ville la plus proche, donc celui de son réseau, et par l'or du royaume.
- Une ville prise emporte sa part des inventaires communs, proportionnelle à sa capacité.

## Bilan de la partie

- À la fin de la partie, **B** ou le bouton « Bilan de la partie » montre les courbes de tous les royaumes, tour par tour : or, population, villes, armée, technologies et territoire. Guerres, prises de villes et éliminations sont placées au-dessus du tracé.
- Survolez le tracé pour lire les valeurs d'un tour. Les cités-états sont masquées ; un bouton ajoute leur moyenne.
- Si vous continuez à jouer, le bilan reste accessible et ses courbes se prolongent. Avant la fin, rien n'en est montré.
- Une partie reprise d'une ancienne sauvegarde commence ses courbes au tour du chargement.

## Révoltes

- Une révolte s'annonce un tour avant d'éclater. Seul le royaume concerné est prévenu, par une annonce et par un bouton d'alerte sous la diplomatie, qui mène à la ville.
- Elle fait perdre un habitant (jamais le dernier), puis l'or et les matériaux que produit la ville pendant 3 tours.
- Payer pendant l'alerte l'évite ; payer ensuite y met fin sur-le-champ. Le prix est de 6 or par tour de révolte évité, plus 1 or tous les 2 habitants. Il est proche de la perte moyenne : comparez-le à la perte affichée avant de payer.
- Le bouton « Apaiser » est dans le panneau de la ville et dans le menu du clic droit. Les IA paient quand la perte dépasse le prix.

## Événements sur la carte

Chaque événement annoncé se voit aussi sur la carte, là où votre royaume peut le voir : la tempête assombrit sa zone, avec pluie et foudre ; la forêt incendiée flambe avant de laisser la plaine. Les événements qui durent marquent vos villes jusqu'à leur fin : fourche et grommellements avant une révolte, pancartes et torches pendant (visibles aussi chez un voisin que vous observez), terres ternies et épis fanés en famine, couronne et scintillements pendant un âge d'or. Un effet bref qui a lieu hors de l'écran attend que vous y alliez, jusqu'à la fin de votre tour ; la caméra ne bouge pas. Sans animations (**F6**), une pastille fixe les signale.

`python tools/demo_events.py` ouvre une partie où les touches **1** à **6** déclenchent les événements et **0** les termine.

## Explorer au hasard

Deux explorateurs jouent sans écran et cherchent les plantages ; tout leur hasard vient de la seed, donc une panne se rejoue avec la même commande. La suite de tests en lance une version courte.

```
python tools/fuzz_engine.py --seeds 0-399 --turns 90 --jobs 5   # actions au hasard et invariants du moteur
python tools/fuzz_ui.py --seeds 0-99 --frames 3000 --jobs 5     # clics et touches dans la vraie boucle
```

## Diplomatie

**P**, ou le bouton sous l'indicateur de tour, ouvre l'écran de diplomatie : les royaumes que vous avez rencontrés, votre relation, ce que vous pouvez faire et, sinon, pourquoi.

Deux royaumes sont dans un des cinq états suivants, affiché partout avec son pictogramme ; une trêve dit aussi le nombre de tours restants.

- **Neutre** : l'état de départ de tous. Chacun traverse les unités, les forts et le territoire de l'autre, sans s'arrêter au centre de ses villes ni y bâtir. Les dégâts de zone épargnent ceux avec qui vous n'êtes pas en guerre. Attaquer un neutre demande d'abord confirmation.
- **Guerre** : la déclarer coûte 15 de réputation, et aucune ville de la victime ne peut être occupée ce tour-là. La paix se négocie après 8 tours ; 50 or peuvent aider.
- **Trêve** : ouverte par une paix, pour 10 tours pendant lesquels la guerre ne peut pas être déclarée ; puis les deux royaumes redeviennent neutres.
- **Alliance** : possible après 10 tours de paix, pour 10 tours au moins. Attaquer l'un, c'est attaquer l'autre, et chacun ravitaille les unités de l'autre. La vue n'est pas partagée ; la technologie Ambassades montre seulement les villes des alliés, des cités-états protégées et des partenaires commerciaux. La rompre coûte 30 de réputation et ouvre une trêve de 5 tours. À -25, plus aucune IA ne s'engage avec vous ; la réputation remonte de 1 par tour.
- **Protecteur** : propre aux cités-états. Dons, commerce et ennemis abattus près d'elles donnent de l'influence : 20 ouvrent le commerce, 60 permettent de les protéger. Le protecteur touche 4 or par tour et se ravitaille chez elles, mais doit les défendre et garder 30 d'influence, faute de quoi elles redeviennent neutres. En prendre une coûte cher en réputation et fâche les autres.

Les IA déclarent la guerre quand elles y ont intérêt : une armée plus forte, une proie voisine, ou un rival proche de la victoire. L'écran de diplomatie signale un rival qui approche des trois quarts de l'or ou des technologies requis.

**Commerce** : hors guerre, un accord rapporte de l'or à chaque tour aux deux royaumes, contre 20 or perdus si la guerre éclate. Les matériaux s'échangent aussi contre de l'or, par lots de 10 (voir ci-dessous).

**Prix des matériaux** : une IA estime chaque matériau d'après ses réserves et ses besoins (famine, bâtiments et entrepôts à venir, or et entretien). Un royaume qui déborde de bois le vend peu cher et n'en achète pas ; un royaume affamé paie la nourriture au prix fort et refuse d'en vendre. Le bouton montre le prix avant de proposer. Une IA vend toujours plus cher qu'elle n'achète, et un matériau acheté ne se revend pas avant 5 tours (et inversement). Entre deux joueurs, le prix de référence s'applique (5 or, 10 pour le fer).

**Cartes** : dans la même partie « commerce », hors guerre, on peut acheter la carte d'un royaume ou d'une cité-état rencontrés. Les tuiles qu'il connaît sont alors découvertes : leur terrain seulement, sans propriétaires, villes ni bâtiments. Le prix ne dépend que du nombre de tuiles nouvelles pour l'acheteur, moins cher entre alliés, plus cher après trop de trahisons ; le contenu n'est pas montré avant l'achat. L'IA peut refuser à qui la trahit, la convoite ou approche de la victoire. Les IA achètent aussi des cartes, entre elles ou à un joueur, qui accepte ou refuse.

**Vision** : on peut aussi acheter, pour 10 tours, la vue en direct de tout ce que voit un royaume ou une cité-état ; ses unités et ses villes vous montrent alors le monde comme les vôtres. Le prix suit l'étendue de sa vue et votre relation. La vision s'arrête à l'échéance ou dès qu'une guerre éclate entre vous ; l'écran de diplomatie indique le temps restant, à l'acheteur comme au vendeur. Un royaume peut refuser de montrer ce qu'il voit à qui le menace.

La victoire par domination exige d'éliminer aussi ses alliés. À plusieurs joueurs, une offre attend le tour de l'autre ; sans réponse, elle est refusée. Une partie sauvegardée avant l'état neutre garde ses guerres ; une paix devient une trêve si sa durée court encore, sinon une neutralité.

## Crédits graphiques

Les sprites de la carte sont adaptés du pack [Free 16x16 Mini World Sprites](https://merchant-shade.itch.io/16x16-mini-world-sprites) de Shade et octoshrimpy, publié sous CC0 1.0, et complétés par des dessins originaux. Le script `python tools/build_sprites.py` les régénère depuis l'archive du dépôt.

Les polices de l'interface, Jersey et Jacquard de Sarah Cadigan-Fried, sont livrées dans `fonts/` sous licence SIL Open Font License 1.1.
