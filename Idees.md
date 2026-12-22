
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
