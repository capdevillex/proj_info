
# Game Design Document : Projet 4X

Ce document détaille les spécifications techniques et de gameplay pour notre 4X au tour par tour.

## 1. Identité et Univers
### Propositions de nom
**Imperium Novum**

### Lore
Vous êtes le suzerain exilé d'un royaume lointain. Vous arrivez dans un monde barbares, en des terres jusque là jamais explorées avancée. Votre objectif est de reconstruire votre empire à travers l'exploration, la conquête, la diplomatie et la science. Chaque décision façonne le destin de votre peuple et l'équilibre du pouvoir mondial.


---

## 2. Génération de la Carte
Le monde est généré de manière entièrement **déterministe** via une graine (seed).

* **Géométrie :** Grille rectangulaire basée sur un algorithme de **Voronoï** combiné à un **Poisson Disk Sampling** pour une répartition organique des cellules.
* **Biomes :** Distribution via un **Bruit de Perlin**. Chaque biome influence les ressources et le gameplay :
    * **Plaine :** Bonus nourriture.
    * **Eau :** Obstacle ou transport.
    * **Montagne :** Bonus pierre/fer, bloque la vision.
    * **Forêt :** Bonus bois, modificateur de défense.
    * **Désert :** Malus de déplacement/survie.

---

## 3. Mécaniques de Combat et Unités

### Formule de Dégâts
Les dégâts sont calculés selon la formule suivante :

`damage =(attack - defense * terrain_modifier) * type_modifier * hp_ratio`

### Types d'Unités & Équilibre (Triangle d'Acier)
* **Soldat (Infanterie) :** Efficace contre la Cavalerie.
* **Archer :** Efficace contre l'Infanterie.
* **Cavalier :** Efficace contre les Archers.
* **Colon :** Expansion territoriale.
* **Artillerie :** Siège et dégâts de zone.
* **Avion :** (Optionnel) Unité de fin de jeu, équilibrage complexe.

### Systèmes de Déplacement
* **Pathfinding :** Algorithme A\*.
* **Zone de Contrôle (ZoC) :** Les unités ennemies ralentissent ou bloquent le passage adjacent.
* **Logistique :** Système d'attrition si l'unité dépasse sa portée de ravitaillement (extensible via les routes, dépend des villes).

---

## 4. Économie et Infrastructures

### Ressources
1.  **Or :** Entretien des unités et financement de la science.
2.  **Nourriture :** Croissance de la population.
3.  **Matériaux :** Bois, Pierre, Fer (peuvent être simplifiés en un score unique de **Production** en phase alpha).

### Aménagements de Province (1 slot par case + routes)
* **Ferme :** Boost de nourriture.
* **Mine :** Extraction d'or, pierre ou fer.
* **Caserne :** Production d'unités militaires.
* **Route :** Divise le coût de déplacement par 2, bonus économique vers la capitale.
* **Fort :** Bloque le mouvement ennemi dans les cases adjacentes (mécanique type *Europa Universalis*).

### Croissance et Population
* **Calcul :** Si `FoodSurplus / Population > Seuil`, alors la population augmente.
* **Effets :** Augmente la production et les revenus fiscaux.

---

## 5. Arbre de Technologies
La science est générée par des **Universités** financées par l'or.
* **Branches :** Militaire, Économie (ressources/terrain), Exploration & Diplomatie.
* **Paramètres :** Coût croissant, temps de recherche en tours, prérequis de dépendance.

---

## 6. Intelligence Artificielle
L'IA suit un cycle de vie adaptatif :
* **Early Game :** Focus expansion.
* **Mid Game :** Focus optimisation économique.
* **Late Game :** Focus militaire et victoire.
* **Logique :** Arbre de décision avec pondération dynamique selon l'état du royaume (avantage militaire → agression).

---

## 7. Interface et UX
* **Fog of War (FOW) :** Brouillard de guerre classique.
* **Terra Incognita (TI) :** Zones non explorées.
* **Zone d'Influence :** Rayon de visibilité autour des villes qui croît avec leur développement.
* **HUD :** Panneau de ressources permanent, infobulles (tooltips) au survol des cases, statistiques détaillées à la sélection.

---

## 8. Conditions de Victoire
* **Domination :** Élimination militaire des rivaux.
* **Richesse :** Atteindre un seuil critique de trésorerie/PIB.
* **Technologie :** Compléter l'arbre de recherche.

---

## 9. Objectifs Secondaires ("Si on se chauffe")
* **Événements Dynamiques :** Âges d'or, révoltes, famines, tempêtes.
* **Biomes Évolutifs :** La forêt peut brûler (devient plaine), le désert s'étend avec le vent. (on verra)
* **Multijoueur :** Mode LAN.

---

## 10. Idées écartées

### Le marchand
* **Ce que c'était :** Une unité civile qui prenait seule les surplus d'une ville pour les livrer à une autre ville du même royaume.
* **Pourquoi on l'avait ajouté :** Chaque ville avait son propre inventaire, plafonné à 20 par ressource. L'une pouvait déborder de bois pendant qu'une autre en manquait, et rien ne permettait de déplacer les stocks.
* **Pourquoi il n'est plus intéressant :**
    * Les villes reliées par la route, puis par des ports (3 tuiles d'eau au plus), partagent maintenant un inventaire, et l'or est commun à tout le royaume. Il ne servait plus qu'aux villes non reliées, or 91 % des réseaux séparés sont à 10 tuiles de route au plus d'un autre : autant construire la route.
    * Il n'aidait pas les IA : au tour 80, 101 habitants par royaume avec marchands contre 110 sans (320 parties, écart de −9 ± 4), et aucun effet démontré sur les victoires. Même gratuit, aucun gain mesurable (160 parties).
    * Il ignorait les minimums réglés par le joueur, n'aidait pas une ville affamée pour moins de 5 unités et ne pouvait pas être congédié.
* **Comment il pourrait revenir :** En caravane qui vend les surplus aux cités-états, 2 unités pour 1 or, avec des trajets à protéger.
    * Un prototype donnait 112 habitants au tour 80, contre 101 avec le marchand de l'époque (160 parties, écart de +11 ± 8), sans gain net de victoires.
    * Le problème : au tour 80, il ne reste en moyenne que 0,9 cité-état sur 3, donc presque plus de clients. L'idée redeviendrait intéressante si les cités-états survivaient plus longtemps, ou avec une vraie diplomatie.

## 11. Propositions prioritaires

1. **Reprendre une partie.** Garder les trois derniers tours complets en plus de la sauvegarde manuelle. Écrire chaque sauvegarde dans un fichier temporaire avant de la remplacer. À l’accueil, afficher le tour, la carte et les joueurs pour choisir la partie à reprendre.
2. **Minicarte cliquable.** Dessiner le littoral exploré, les territoires et les villes connus, avec un rectangle indiquant la vue actuelle. Un clic recentre la caméra. Au passage de main, reconstruire la vue selon les découvertes du nouveau joueur.
3. **Calque de ravitaillement.** Montrer les tuiles desservies par les villes et les routes en reprenant le calcul de `Logistics.get_supplied_tiles`. Pour chaque unité isolée, indiquer le nombre de tours avant la première perte de PV. Tenir compte d’Intendance et des unités autonomes.
4. **Suivi des victoires.** Réunir les résultats de `Victory.progress` dans un panneau accessible pendant la partie. Afficher les rivaux restant à éliminer, les technologies acquises et la durée de maintien de l’or au-dessus du seuil de la carte. Respecter les informations cachées des autres royaumes.
5. **Grands travaux municipaux.** Tester la transformation d’une ferme en exploitation irriguée contre du bois et de la pierre du réseau local. Montrer le coût et le gain alimentaire avant confirmation. Mesurer les achats en fin de partie et leur effet sur la croissance, notamment pour les IA.

## 12. Vingt pistes à étudier

### Comprendre la carte et retrouver une information

1. **Mémoire du brouillard de guerre.** Sur une tuile explorée puis perdue de vue, conserver le propriétaire, les bâtiments et les ports observés en dernier. Afficher « Vu au tour 18 » au survol. Une conquête survenue depuis doit rester secrète jusqu’au retour d’un éclaireur.
2. **Journal de tour privé.** Conserver les événements visibles de chaque joueur après la disparition des notifications. Filtrer par combat, ville ou recherche et cliquer sur un événement pour retrouver sa position connue.
3. **Registre des unités.** Retrouver les troupes blessées ou encore disponibles en filtrant par type, PV et actions restantes. Sélectionner une ligne pour centrer la caméra sur l’unité.
4. **Relevé du trésor.** Expliquer la différence entre le solde de début et de fin de tour en détaillant impôts, conversions, achats, entretien et pertes. Permettre de remonter d’une dépense à la ville concernée.
5. **Emblèmes de royaume.** Attribuer une forme distincte à chaque royaume, reprise sur les villes, les unités et les frontières. Vérifier que les propriétaires restent identifiables en niveaux de gris.
6. **Navigation au clavier.** Étendre les commandes de l’accueil aux panneaux de gestion. Tab et Maj+Tab changent de groupe, les flèches déplacent la sélection visible et Entrée valide. À la fermeture, rendre la sélection à la commande d’origine.
7. **Renommage des villes.** Permettre au propriétaire de nommer ses villes depuis leur panneau, par exemple pour repérer les ports ou les garnisons. Vérifier la largeur du nom et répercuter le changement dans les inventaires et la sauvegarde.

### Donner au joueur des choix de gestion

8. **File de recherches.** Programmer jusqu’à trois technologies en tenant compte des prérequis que la file débloquera. Afficher la date estimée de chaque découverte et signaler les dépendances cassées si le joueur change l’ordre.
9. **Démobilisation.** Permettre de dissoudre une unité devenue trop coûteuse. Afficher l’économie d’entretien par tour et demander confirmation avant de retirer l’unité.
10. **Soins et réparations.** Proposer à une troupe blessée de rester un tour dans une ville alliée pour récupérer des PV contre des ressources. Pour un navire, exiger un port. Afficher le coût et les PV récupérés avant de choisir.
11. **Reconversion d’une tuile.** Autoriser la démolition d’un bâtiment pour libérer son emplacement. Prévisualiser les changements de production et d’entretien. Commencer par les fermes, mines et scieries pour limiter les effets sur les réseaux.
12. **Prochaine extension de ville.** Laisser le joueur désigner une tuile parmi les candidates à la prochaine expansion gratuite. Conserver le tirage pondéré si le joueur s’abstient ou si une autre ville s’empare de la cible.
13. **Réponse aux révoltes.** Permettre de financer des secours pour raccourcir une révolte. Comparer le coût immédiat en or à la production que la ville retrouverait pendant les tours gagnés.
14. **Remise en activité après conquête.** Tester une baisse temporaire de production dans une ville capturée. Afficher sa durée avant l’assaut et mesurer l’effet sur la fréquence des victoires par domination, déjà rares sur grande carte.
15. **Blocus naval.** En cas de guerre, permettre à un navire ennemi de suspendre une liaison en occupant son chenal. Montrer les villes qui perdraient l’accès au stock commun, en tenant compte des routes de secours. Rétablir la liaison à la levée du blocus.

### Préparer, comparer et reproduire des parties

16. **Continents ou archipels.** Choisir la répartition des terres indépendamment de la taille de carte. Vérifier sur plusieurs graines que chaque royaume dispose d’un site de départ viable et de possibilités d’expansion.
17. **Code de partie à partager.** Copier depuis l’accueil ou la partie en cours un code contenant la graine effective, la taille et les réglages des royaumes. À l’import, présenter les paramètres avant de générer la même carte de départ.
18. **Difficulté par adversaire.** Garder un niveau commun puis autoriser une exception pour chaque grand royaume. Permettre par exemple d’affronter des Barbares difficiles et des Marchands moyens dans la même partie.
19. **Bilan de fin de partie.** Relever à chaque tour la population, l’or, le nombre de villes et les technologies acquises. Sur les courbes finales, repérer les conquêtes et les découvertes qui ont changé le classement.
20. **Reprise reproductible.** Sauvegarder l’état des tirages aléatoires de la partie, y compris ceux des événements, des extensions et des IA. Tester deux parties avec les mêmes décisions sur vingt tours, dont une rechargée à mi-parcours, et comparer leurs résultats.
