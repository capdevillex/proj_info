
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
    * **Eau :** Obstacle ou transport. Les troupes embarquent, lentement et à demi-force : sans cela, environ 60 % des villes ennemies étaient hors d'atteinte et la domination impossible.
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
* **Phalange :** *Réalisé.* Trois soldats réunis en une unité lente et solide, qui ne frappe qu'une fois. Efficace contre la Cavalerie, vulnérable aux Archers et à l'Artillerie.
* **Archer :** Efficace contre l'Infanterie.
* **Cavalier :** Efficace contre les Archers.
* **Colon :** Expansion territoriale.
* **Artillerie :** Siège et dégâts de zone.
* **Avion :** (Optionnel) Unité de fin de jeu, équilibrage complexe.

### Systèmes de Déplacement
* **Pathfinding :** Algorithme A\*.
* **Zone de Contrôle (ZoC) :** En temps de guerre, une unité armée arrête l'ennemi sur les tuiles voisines. Un fort fait de même, même vide, et interdit de longer son enceinte. En paix, chacun passe librement.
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
* **Technologies qui ouvrent une possibilité :** *Réalisé.* Phalange, Urbanisme (villes plus étendues), Médecine (soins hors des villes) et Ambassades (vue sur les villes des partenaires).

---

## 6. Intelligence Artificielle
L'IA suit un cycle de vie adaptatif :
* **Early Game :** Focus expansion.
* **Mid Game :** Focus optimisation économique.
* **Late Game :** Focus militaire et victoire.
* **Logique :** Arbre de décision avec pondération dynamique selon l'état du royaume (avantage militaire → agression).

### Diplomatie
* **Départ :** Tous les royaumes sont neutres, cités-états comprises. Les IA déclarent leurs guerres quand elles y ont intérêt.
* **Relations :** Neutre, guerre, trêve, alliance et protecteur. Déclarer une guerre ou rompre une alliance coûte de la réputation, et les délais empêchent d'alterner guerre et paix.
* **Commerce :** Accord qui rapporte de l'or aux deux signataires, et échange de matériaux contre de l'or, à un prix qui dépend des stocks et des besoins de l'IA.
* **Cités-états :** Leur influence se gagne par des dons, du commerce ou une aide militaire ; elle mène au protectorat. Les prendre fâche les autres.
* **Domination :** Il faut éliminer tout le monde, alliés compris. Une alliance peut toujours être rompue après son engagement.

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
* **Événements Dynamiques :** *Réalisé.* Âges d'or, révoltes, famines, tempêtes et incendies de forêt.
* **Biomes Évolutifs :** La forêt peut brûler et devient plaine (réalisé). Reste : le désert s'étend avec le vent. (on verra)
* **Multijoueur :** Mode LAN. Seul le jeu à plusieurs sur le même écran existe.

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
    * Depuis la diplomatie, il en reste environ 2 sur 3 au tour 80 (120 parties entre IA). L'échange de matériaux contre de l'or, par lots depuis l'écran de diplomatie, tient en partie ce rôle.

## 11. Propositions prioritaires

Les propositions réalisées gardent leur numéro, ici comme dans les parties 12 et 13.

1. **Reprendre une partie.** *Réalisé.* Trois sauvegardes automatiques en plus de celles du joueur, écrites dans un fichier temporaire avant de remplacer l’ancienne. L’accueil reprend la dernière partie ou ouvre la liste, qui montre le tour, la carte et les joueurs.
2. **Minicarte cliquable.** *Réalisé.* Côtes explorées, territoires et villes connus, avec un cadre autour de la vue. Un clic y amène la caméra ; N la masque.
3. **Calque de ravitaillement.** Montrer les tuiles desservies par les villes et les routes en reprenant le calcul de `Logistics.get_supplied_tiles`. Pour chaque unité isolée, indiquer le nombre de tours avant la première perte de PV. Tenir compte d’Intendance et des unités autonomes. Déjà en place : une icône sur l’unité hors ravitaillement et, dans son infobulle, le nombre de tours écoulés.
4. **Suivi des victoires.** *Réalisé.* Le panneau (V) montre les rivaux restants, les technologies acquises et la tenue du seuil d’or. Les chiffres des autres royaumes restent cachés.
5. **Grands travaux municipaux.** Tester la transformation d’une ferme en exploitation irriguée contre du bois et de la pierre du réseau local. Montrer le coût et le gain alimentaire avant confirmation. Mesurer les achats en fin de partie et leur effet sur la croissance, notamment pour les IA.

## 12. Vingt pistes à étudier

Réalisées : 8, 9, 10, 13 et 15. En partie : 19.

### Comprendre la carte et retrouver une information

1. **Mémoire du brouillard de guerre.** Sur une tuile explorée puis perdue de vue, conserver le propriétaire, les bâtiments et les ports observés en dernier. Afficher « Vu au tour 18 » au survol. Une conquête survenue depuis doit rester secrète jusqu’au retour d’un éclaireur.
2. **Journal de tour privé.** Conserver les événements visibles de chaque joueur après la disparition des notifications. Filtrer par combat, ville ou recherche et cliquer sur un événement pour retrouver sa position connue.
3. **Registre des unités.** Retrouver les troupes blessées ou encore disponibles en filtrant par type, PV et actions restantes. Sélectionner une ligne pour centrer la caméra sur l’unité.
4. **Relevé du trésor.** Expliquer la différence entre le solde de début et de fin de tour en détaillant impôts, conversions, achats, entretien et pertes. Permettre de remonter d’une dépense à la ville concernée.
5. **Emblèmes de royaume.** Attribuer une forme distincte à chaque royaume, reprise sur les villes, les unités et les frontières. Vérifier que les propriétaires restent identifiables en niveaux de gris.
6. **Navigation au clavier.** Étendre les commandes de l’accueil aux panneaux de gestion. Tab et Maj+Tab changent de groupe, les flèches déplacent la sélection visible et Entrée valide. À la fermeture, rendre la sélection à la commande d’origine.
7. **Renommage des villes.** Permettre au propriétaire de nommer ses villes depuis leur panneau, par exemple pour repérer les ports ou les garnisons. Vérifier la largeur du nom et répercuter le changement dans les inventaires et la sauvegarde.

### Donner au joueur des choix de gestion

8. **File de recherches.** *Réalisé.* File sans limite de longueur, qui ajoute d’elle-même les prérequis manquants et reste toujours dans un ordre réalisable. Chaque carte montre son rang et sa durée estimée.
9. **Démobilisation.** *Réalisé.* Une unité ou un groupe se renvoie par le clic droit ou la touche Suppr. La confirmation annonce l’entretien économisé et les matériaux rendus.
10. **Soins et réparations.** *Réalisé autrement.* Les soins sont automatiques et gratuits en fin de tour, sur le territoire d’une ville du royaume ou d’un allié, et près d’un port pour un navire. Il faut ne pas avoir combattu et que la ville ait de la nourriture. L’infobulle annonce les PV à venir.
11. **Reconversion d’une tuile.** Autoriser la démolition d’un bâtiment pour libérer son emplacement. Prévisualiser les changements de production et d’entretien. Commencer par les fermes, mines et scieries pour limiter les effets sur les réseaux.
12. **Prochaine extension de ville.** Laisser le joueur désigner une tuile parmi les candidates à la prochaine expansion gratuite. Conserver le tirage pondéré si le joueur s’abstient ou si une autre ville s’empare de la cible.
13. **Réponse aux révoltes.** *Réalisé.* Une révolte s’annonce un tour avant. Payer l’évite ou y met fin, et la perte attendue est affichée à côté du prix.
14. **Remise en activité après conquête.** Tester une baisse temporaire de production dans une ville capturée. Afficher sa durée avant l’assaut et mesurer l’effet sur la fréquence des victoires par domination, déjà rares sur grande carte.
15. **Blocus naval.** *Réalisé.* Un navire de guerre ennemi coupe une liaison tant qu’il occupe son trajet et qu’aucun détour n’est possible. L’annonce et l’infobulle nomment les villes touchées et disent si elles restent reliées autrement.

### Préparer, comparer et reproduire des parties

16. **Continents ou archipels.** Choisir la répartition des terres indépendamment de la taille de carte. Vérifier sur plusieurs graines que chaque royaume dispose d’un site de départ viable et de possibilités d’expansion.
17. **Code de partie à partager.** Copier depuis l’accueil ou la partie en cours un code contenant la graine effective, la taille et les réglages des royaumes. À l’import, présenter les paramètres avant de générer la même carte de départ.
18. **Difficulté par adversaire.** Garder un niveau commun puis autoriser une exception pour chaque grand royaume. Permettre par exemple d’affronter des Barbares difficiles et des Marchands moyens dans la même partie.
19. **Bilan de fin de partie.** *Réalisé en partie.* Les courbes montrent l’or, la population, les villes, l’armée, les technologies et le territoire, avec les guerres, les prises de villes et les éliminations. Reste à y repérer les découvertes qui ont changé le classement.
20. **Reprise reproductible.** Sauvegarder l’état des tirages aléatoires de la partie, y compris ceux des événements, des extensions et des IA. Tester deux parties avec les mêmes décisions sur vingt tours, dont une rechargée à mi-parcours, et comparer leurs résultats.

## 13. Trente-six nouvelles pistes inspirées des forums 4X

Les discussions citées donnent des exemples de ce que certains joueurs apprécient ou trouvent frustrant. Les règles et les valeurs ci-dessous sont des propositions pour Imperium Novum, à tester. Les pistes 19 à 24 s’appuient sur la diplomatie, désormais intégrée. La piste 1 est réalisée, la 13 l’est en partie.

### Exploration et géographie

Des joueurs apprécient les ruines, les quêtes et les découvertes qui changent leur manière de jouer. Les avis sur les canaux sont plus mitigés, surtout quand un port suffit déjà à desservir une ville. [Exploration dans Endless Legend](https://steamcommunity.com/app/289130/discussions/0/613936673347277098/) · [Utilité des canaux sur CivFanatics](https://forums.civfanatics.com/threads/do-you-use-canals.655115/page-2)

1. **Fouilles de ruines.** *Réalisé autrement.* La première unité d’un grand royaume qui entre dans une ruine la fouille aussitôt, sans s’immobiliser. Elle y trouve de l’or, des matériaux, de la science, une carte, une recrue ou des soins, parfois un éboulement.
2. **Pistes d’exploration.** Un relais abandonné donne un indice géographique, par exemple « au-delà du massif, sur la côte nord ». Retrouver la destination révèle un passage ou un mouillage utile tout en préservant le brouillard autour.
3. **Sauvetages en mer.** Un naufrage déclenche un appel de détresse temporaire. Un bateau qui ramène les rescapés à un port peut y installer des habitants. L’itinéraire de retour rend la mission risquée en temps de guerre.
4. **Sites naturels à préserver.** Une forêt ancienne procure de la science à une université voisine tant qu’elle reste intacte. La transformer en scierie donne un rendement immédiat en bois et fait perdre cet avantage.
5. **Expédition de naturalistes.** Faire visiter plusieurs biomes distincts à une même unité, puis la ramener en ville pour publier ses relevés. Récompenser une seule fois chaque collection pour éviter les trajets répétitifs.
6. **Canal sur un isthme.** Sur une terre large d’une tuile entre deux mers, construire un passage pour les bateaux. Afficher le détour évité avant de payer et conserver la tuile terrestre pour le calcul de distance entre villes.

### Urbanisme et gestion des villes

Sur CivFanatics, les repères servent à mémoriser les plans et à éviter de condamner un bon emplacement. D’autres joueurs apprécient les décisions qui personnalisent un bâtiment au fil de la partie. [Repères de carte](https://forums.civfanatics.com/threads/pinning-districts-on-map.686573/) · [Choix de construction dans Beyond Earth](https://forums.civfanatics.com/threads/mechanics-from-beyond-earth.569530/)

7. **Repères privés.** Poser sur une tuile connue une icône et une note, par exemple « futur port » ou « surveiller le col ». Les repères appartiennent au joueur et disparaissent au passage de main.
8. **Plan de travaux provisoire.** Placer deux ou trois constructions en aperçu, calculer leur coût cumulé par réseau et montrer les ressources manquantes avant de confirmer les chantiers un par un.
9. **Bonus de voisinage.** Une université à côté d’une mine peut étudier les minerais et produire davantage de science. Limiter le bonus à une mine par université et le montrer pendant le placement.
10. **Spécialistes urbains.** Affecter un habitant à la recherche ou à l’artisanat en renonçant à sa contribution fiscale. Afficher côte à côte le gain de production et le manque à gagner en or.
11. **Budget de construction délégué.** Autoriser une ville à construire automatiquement des fermes sur les gisements alimentaires, dans une enveloppe fixée par le joueur. Suspendre les achats dès qu’ils entameraient une réserve protégée.
12. **Choix d’orientation des bâtiments.** À la première construction d’un port, choisir pour le royaume entre des quais marchands qui valorisent les échanges et un arsenal qui réduit le coût des bateaux. Appliquer le choix aux ports suivants pour éviter de répéter la décision.

### Économie et recherche

Les discussions sur les économies détaillées valorisent les prix réactifs et la fiscalité tout en soulignant le risque d’opacité. Les avis sur les découvertes accélérées défendent surtout la possibilité de dévier d’un parcours de recherche habituel. [Économies 4X sur Reddit](https://www.reddit.com/r/4Xgaming/comments/18p7orw/4x_games_with_very_deep_economic_systems/) · [Débat sur les inspirations scientifiques](https://forums.civfanatics.com/threads/do-people-actually-like-eurekas-inspirations.632904/)

13. **Marché régional.** Acheter un matériau manquant dans une ville reliée à une cité-État. Son prix monte avec les achats successifs puis redescend progressivement. Afficher le prix total de la commande et limiter les volumes. Déjà en place : les échanges par lots de 10 dans l’écran de diplomatie, à un prix qui suit les stocks et les besoins de l’IA. Manquent le lien avec une ville reliée à la cité-État et les commandes de plusieurs lots.
14. **Outillage consommable.** Transformer du bois et du fer en outils pour accélérer une mine ou une ferme pendant une période courte. Montrer le rendement supplémentaire prévu, déduction faite des matériaux investis.
15. **Fiscalité modulable.** Choisir pour plusieurs tours un taux d’impôt faible, normal ou élevé. Une baisse favorise la croissance des villes, une hausse finance une dépense urgente. Prévoir l’effet sur le trésor et sur le prochain habitant.
16. **Contrats de livraison.** Négocier avec un partenaire commercial la livraison de quantités fixes pendant plusieurs tours. Prévoir une clause de suspension si une livraison ferait passer le fournisseur sous ses réserves.
17. **Bourses universitaires.** Financer une équipe de recherche pour quelques tours. Le joueur reçoit un apport de science à l’échéance si l’université reste ouverte. Une fermeture suspend le projet et sa date prévue se décale.
18. **Découvertes par la pratique.** Réduire une fois le coût de Navigation lors de l’ouverture de la première liaison maritime. Garder la recherche ordinaire accessible aux royaumes enclavés et signaler à l’avance les actions qui accélèrent une découverte.

### Diplomatie et cités-États

Sur CivFanatics, les joueurs citent des cités qu’ils cherchent à protéger pour leurs avantages spécifiques. Dans le débat sur les congrès, un reproche concerne les votes dont la cible se décide après le scrutin. [Services des cités-États](https://forums.civfanatics.com/threads/best-city-state-suzerain-bonus.629292/) · [Votes et résolutions](https://forums.civfanatics.com/threads/world-congress-civ5-vs-civ6.642506/)

19. **Commandes des cités-États.** Après un incendie, une cité propose de l’influence au premier royaume qui lui livre du bois avant la date limite. Ajuster les demandes aux besoins réels de la cité.
20. **Services régionaux.** Une cité maritime loue une escorte à son protecteur, une cité savante accueille des étudiants. Annoncer le service dès le premier contact pour donner un motif de défendre une cité précise.
21. **Libération d’une cité conquise.** À la reprise d’une ancienne cité-État, choisir entre l’annexion et le rétablissement de son indépendance. La libération restaure son territoire disponible et donne de l’influence au libérateur une seule fois.
22. **Sommet régional.** L’hôte propose une résolution précise, par exemple la neutralité d’un détroit pendant huit tours. Montrer la zone, la durée et les conséquences avant de recueillir le vote de chaque participant.
23. **Accord frontalier.** Deux voisins délimitent une zone où chacun s’engage à suspendre la fondation de villes. Le colon voit la limite et le coût en réputation d’une rupture avant de s’installer.
24. **Échange de cartes.** Négocier le relevé d’une portion de littoral contre de l’or ou un autre relevé. L’acheteur obtient le relief daté de la région et garde à sa charge la reconnaissance des troupes et des constructions.

### Combat et renseignement

Des joueurs décrivent comment des archers bon marché restent utiles derrière des troupes de première ligne. D’autres apprécient la possibilité de modifier l’équipement d’une unité existante ou d’affecter durablement un espion à une mission. [Formations dans Age of Wonders 4](https://steamcommunity.com/app/1669000/discussions/0/4293692546845209375/) · [Équipement dans Endless Legend](https://steamcommunity.com/app/289130/discussions/0/613936673347277098/) · [Espionnage sur CivFanatics](https://forums.civfanatics.com/threads/espionage-is-not-fun.604124/)

25. **Vétérans.** Après trois combats significatifs, choisir une spécialité permanente, par exemple la défense en forêt ou l’assaut des forts. Limiter chaque unité à une promotion pour contenir l’avantage des armées victorieuses.
26. **Rééquipement en ville.** Dépenser du fer pour équiper une troupe existante d’un bouclier lourd qui améliore sa défense au prix d’un point de mouvement. Autoriser une seule pièce et afficher les statistiques avant et après.
27. **Tenir la position.** Renoncer au déplacement restant pour réduire les dégâts de la première attaque subie avant le prochain tour. Montrer la posture à l’adversaire dans la prévision de combat.
28. **Protection des archers.** Un soldat adjacent peut absorber une partie du premier coup reçu par un archer allié. Afficher les pertes prévues des deux unités et limiter l’intervention à un seul protecteur.
29. **Repli préparé.** Une cavalerie désigne une tuile de retraite et renonce à attaquer. Si elle est engagée, elle cède sa position après le premier choc. Bloquer son issue annule le repli et donne une utilité à l’encerclement.
30. **Réseau d’informateurs.** Affecter un agent à une ville étrangère déjà rencontrée pour apprendre périodiquement quels types de troupes y sont recrutés. Le défenseur peut affecter le sien au contre-espionnage et réduire la précision des rapports.

### Identité des royaumes et rythme des parties

Les joueurs citent les peuples dont le style dépend du terrain et les histoires qui émergent de leurs décisions. Certains se lassent des événements répétitifs ou du nombre de villes à administrer. [Civilisations favorites sur CivFanatics](https://forums.civfanatics.com/threads/your-favorite-civilizations-to-play.665387/) · [Choix et événements dans Old World](https://www.reddit.com/r/4Xgaming/comments/1s9jcoi/thoughts_on_old_world/) · [Formats de partie sur r/4Xgaming](https://www.reddit.com/r/4Xgaming/comments/1f6thvn/hows_old_world_compared_to_civ_vi/)

31. **Tradition de départ.** Après avoir découvert les environs de sa capitale, choisir une tradition adaptée au relief. Les navigateurs obtiennent un premier port à coût réduit, les montagnards facilitent le franchissement des cols. Chaque royaume renonce aux autres traditions.
32. **Gouverneurs itinérants.** Donner au royaume deux spécialistes, l’un capable de limiter les pertes de stockage, l’autre de soutenir une université. Le transfert entre villes prend un tour, ce qui oblige à anticiper les pénuries.
33. **Conseil issu des décisions passées.** À quelques moments clés, proposer deux conseillers dont les candidatures découlent d’actions du joueur. Après plusieurs sauvetages, un capitaine peut offrir une flotte de secours en échange d’un entretien régulier pendant son mandat.
34. **Défi de trente tours.** Commencer avec deux villes isolées et une réserve limitée. Fonder une troisième ville puis maintenir les trois dans un même réseau pendant cinq tours consécutifs avant l’échéance.
35. **Coopération locale.** Deux joueurs humains conservent chacun leur royaume au passage de main. Ils remportent ensemble la partie si chacun protège une cité-État et si les deux cités survivent à une campagne commune.
36. **Défi de la ville unique.** Limiter le joueur à une ville et lui donner pour objectif de nouer des accords durables avec plusieurs voisins tout en atteignant un palier scientifique. Les conquêtes doivent être libérées ou cédées.

## 14. Gouverneurs et généraux

Des **semi-IA** capables de gérer une ville, une armée ou une exploration. Le joueur les nomme, règle leur conduite et leur laisse le travail répétitif. Il garde les grandes décisions. **Réalisé** (voir « Décisions et état » plus bas) ; les valeurs restent à tester en jeu.

Chaque personnage a **un nom** et **un portrait**, propres à lui. On les voit à la nomination, sur la ville ou le groupe qu’il dirige et dans ses comptes rendus.

### Les trois rôles

* **Gouverneur (ville).** Nommé à la tête d’une ville, il gère :
    * la **création de routes** ;
    * le **développement** de la ville : nourriture et croissance, production, or, science, entrepôt ;
    * l’**achat de terres** alentour ;
    * la **construction de bâtiments** ;
    * le **recrutement d’unités** pour protéger la ville.
* **Général (armée).** Nommé à la tête d’un groupement d’unités, il le dirige selon sa mission :
    * **Combat :** attaquer une cible désignée ou les ennemis d’une zone. Pour prendre une ville, il doit l’occuper pendant un tour.
    * **Défense :** tenir une ville, un col ou une frontière.
    * **Patrouille :** parcourir une boucle de points et réagir à ce qui approche.
    * D’autres missions pourront suivre : escorte d’un colon, garde d’une route…
* **Explorateur (exploration).** À la tête d’un groupement d’unités, il découvre la carte, visite les ruines et revient se ravitailler.

On change la mission d’un groupe à tout moment, sans changer de chef.

### Réglages

Chaque paramètre et chaque comportement s’ajuste à la volonté du joueur : **rien de ce que fait un personnage n’échappe à ses réglages**. Des préréglages (prudent, équilibré, offensif) évitent de tout régler à la main.

| Qui | Réglage | Choix possibles |
|---|---|---|
| Tous | Activité | Agit, propose seulement, en pause |
| Tous | Budget | Or et matériaux au plus par tour |
| Tous | Réserves protégées | Or, nourriture, bois, pierre et fer à ne jamais entamer |
| Gouverneur | Priorité de développement | Croissance, production, or, science, équilibre |
| Gouverneur | Routes | Aucune, vers les ressources, vers les villes voisines |
| Gouverneur | Achat de terres | Jamais, ou selon une ressource préférée, avec un prix total à ne pas dépasser |
| Gouverneur | Bâtiments | Chaque type autorisé ou interdit, ordre de préférence |
| Gouverneur | Garnison | Effectif voulu, types d’unités, rayon de défense |
| Général, explorateur | Mission et zone | Combat, défense, patrouille, exploration ; cible, secteur ou parcours |
| Général, explorateur | Posture | Fuir, se défendre, attaquer si l’avantage suffit (seuil réglable) |
| Général, explorateur | Pertes et soins | PV sous lesquels une unité se replie pour se soigner |
| Général, explorateur | Ravitaillement | Ne pas en sortir, ou s’en écarter d’un nombre de tours donné |
| Général, explorateur | Recrutement | **Selon ses besoins**, **avec des limites** (effectif, types, coût, entretien) ou **interdit** |

Le gouverneur a les mêmes trois modes pour sa garnison. « Selon ses besoins » respecte aussi le budget et les réserves.

### Règles de sécurité

* **Reprendre la main à tout moment.** Déplacer une unité à la main la retire des consignes pour ce tour. Congédier ou suspendre un personnage est immédiat et gratuit.
* **Agir en fin de tour**, comme les ordres de marche. Le joueur voit d’abord ce qui a changé et peut intervenir.
* **Budget et réserves respectés**, même en cas d’urgence. S’ils bloquent une action, le personnage le signale.
* **Aucune guerre déclarée ni alliance rompue** sans l’accord du joueur. Il demande, puis attend.
* **Aucune triche avec le brouillard.** Il ne sait que ce que sait son royaume.
* **Compte rendu** à chaque tour où il agit : ce qu’il a fait, ce que cela a coûté, ce qui l’a bloqué. Un clic montre l’endroit sur la carte.
* **Pas de conflit.** Une unité, une ville ou une tuile n’obéit qu’à un seul personnage.

### Ce qui peut déjà servir

* **IA par utilité** (`core/ai/utility/`) : bâtiments, achat de tuiles et recrutement (`economy.py`), garnisons, exploration et sièges (`military.py`), poids réglables et profils (`weights.py`, `profiles.json`).
* **Aides communes** (`core/ai/`) : liaison des villes (`local_economy.py`), choix des attaques (`tactics.py`), retour au ravitaillement (`march_planning.py`), navires (`navy.py`).
* **Ordres et groupes** (`orders.py`, `convoy.py`, `deployment.py`, `routes.py` dans `core/systems/`) : marche en plusieurs tours, haltes face au danger, placement d’un groupe.
* **Soins et démobilisation** (`healing.py`, `disband.py`) : repli des blessés ; renvoi d’unités, à laisser au joueur.
* **Interface** (`ui/`) : l’écran des inventaires règle déjà les minimums à garder ; le panneau de ville peut accueillir la nomination.

Le travail principal n’est pas d’écrire une nouvelle IA, mais de **la limiter à un périmètre**. Elle joue aujourd’hui tout un royaume et dépense tant qu’elle peut payer. Il faudra ajouter le budget, une réserve d’or (les minimums actuels ne portent que sur les matériaux) et des groupes durables : un groupe de marche n’est aujourd’hui que l’ensemble des unités qui vont au même endroit.

### Sauvegarde

Enregistrer pour chaque personnage son nom, son portrait, son rôle, sa ville ou ses unités, sa mission, ses réglages, ses dépenses et les demandes en attente. La mémoire des villes étrangères aperçues, que l’IA ne sauvegarde pas aujourd’hui, devra l’être aussi. Les parties existantes se chargent sans personnage. Une partie rechargée doit donner les mêmes décisions (voir la partie 12, piste 20).

### Décisions et état

Décisions prises à la réalisation, qui l'emportent sur ce qui précède :

* **Coût :** selon les capacités et la réactivité. Recrutement de 15 à 55 or, solde de 1 à 3 or par tour, due seulement en poste.
* **Nombre :** un par ville et un par groupe, sans limite au nombre de personnages recrutés.
* **Bonus :** léger et fixe, propre au personnage (trait), plus un par niveau d’expérience (80, 200 et 400 points), gagnés moitié moins vite hors de son affinité.
* **Mort :** 30 % à la prise de sa ville, 35 % à la destruction de son groupe. Sinon il reste recruté, sans poste, dans l’écran des personnages (O).
* **Guerre :** un général attaque seul un royaume déjà en guerre, et n’en déclare jamais.
* **Limites :** un gouverneur ne fonde pas de ville ; les colons ne se confient pas ; les IA adverses n’ont pas de personnages.
* **Portraits :** dessinés par le code à partir d’une graine (`ui/portraits.py`, planche par `tools/portraits_sheet.py`).
* **Consignes d’urgence :** « Tous en défense », « Plus aucune dépense », retour à la normale.
* **Coopération :** un gouverneur menacé demande des renforts au général voisin.
* **Démobilisation :** après la guerre, un général renvoie ses recrues en trop (réglable), puis ne recrute pas aussitôt.

Fait : les trois rôles, les réglages du tableau, les trois modes de recrutement, les préréglages, le mode « propose seulement », les comptes rendus, la sauvegarde. Mesure : `tools/sim_characters.py`.

Reste à faire ou à essayer :

* missions d’escorte d’un colon ou de garde d’une route ;
* réglage des priorités de recherche, qui reste au joueur ;
* demandes d’accord du général avant de rompre une paix (aujourd’hui il ne le propose jamais) ;
* équilibrage après essais en partie réelle.

### Liens avec les autres pistes

* **Partie 13, piste 11 (budget de construction délégué) :** englobée. Elle devient le réglage le plus simple du gouverneur, avec sa règle de réserve protégée. Elle peut servir de premier essai.
* **Partie 13, piste 32 (gouverneurs itinérants) :** idée différente, qui donne un bonus sans rien décider. Ses deux spécialités pourraient devenir des traits de personnages. Sinon, lui trouver un autre nom pour éviter la confusion.
* **Partie 13, piste 33 (conseil issu des décisions passées) :** non remplacée. Ses conseillers pourraient devenir une façon d’obtenir des gouverneurs ou des généraux.
* **Partie 12, piste 12 (prochaine extension de ville) :** complémentaire. Elle vise l’expansion gratuite, le gouverneur achète des terres. La tuile désignée par le joueur reste prioritaire et le gouverneur ne l’achète pas sans son accord.
