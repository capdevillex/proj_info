# IA neuronale

Difficulté « Neurones » à l'écran d'accueil (stratégie `neural`). Ce n'est pas l'IA par défaut.

## Principe

Le réseau ne choisit pas directement parmi des milliers d'actions. Le code énumère quelques actions
possibles, décrit chacune par des nombres (situation du royaume + action), et le réseau les note :
la mieux notée est jouée.

| Décidé par le réseau | Actions proposées |
| --- | --- |
| Diplomatie, pour chaque royaume connu | rien, guerre, paix, alliance, commerce, don |
| Recherche | les technologies disponibles |
| Dépenses | recrue (soldat, archer, cavalerie, artillerie), colon, tuile, bâtiment, ou s'arrêter |
| Colons | les 5 meilleurs emplacements |
| Unités | attendre, frapper, attaquer une ville, la garder, approcher un ennemi, explorer, ruine, abri, front |

**Écrit à la main** : quels candidats sont proposés (avec les outils de l'IA par utilité), les
trajets, la case d'où frapper, la ville qui recrute, les réponses aux offres, les achats de cartes
et de matériaux, les routes, ports et entrepôts, les révoltes, les phalanges et la marine.

- Code : `core/ai/neural/` (`features.py` : les entrées ; `network.py` : le réseau ;
  `neural_ai.py` : les actions et le tour).
- Réseau : un perceptron à une couche cachée de 16 neurones par famille de décisions, environ
  4 000 poids, en numpy.
- Entrées : uniquement ce que le royaume voit ou a vu. Décisions déterministes.
- Poids : `core/ai/neural/weights.npz` (sans pickle), marqué de la version des entrées. Fichier
  absent, abîmé ou d'une autre version : le royaume joue l'IA par utilité.
- Sauvegarde : la stratégie suit le royaume ; la mémoire propre à l'IA (emplacement visé par un
  colon, unités aperçues) se reconstitue au fil des tours.

## Relancer l'entraînement

Les longs calculs se font sur une autre machine que celle où l'on joue.

```
python tools/ai_evolve.py imiter  --out DOSSIER --parties 120
python tools/ai_evolve.py evoluer --out DOSSIER/evolution --depart DOSSIER/imitation.npz \
       --minutes 100 --population 24 --parties 12 --tours 110
# choisir le champion sur les seeds de validation
python tools/ai_evolve.py mesurer --modeles DOSSIER/evolution/champion_00*.npz \
       --seed 500000 --parties 40 --tailles medium --adversaires utility advanced
python tools/ai_evolve.py mesurer --modeles CHAMPION.npz aleatoire --parties 100
cp CHAMPION.npz core/ai/neural/weights.npz
```

- `imiter` observe des parties de l'IA par utilité et apprend à choisir comme elle. Les exemples
  restent dans `DOSSIER/exemples.npz` (hors du dépôt) ; `--reprendre` réapprend dessus.
- `evoluer` : population, mêmes parties pour tous les individus d'une génération, cartes
  renouvelées, élites conservées, tournois, croisement par neurones entiers, mutations gaussiennes
  dont l'amplitude est un gène de chaque individu. Adversaires : IA par utilité (trois profils),
  `advanced`, `basic` et d'anciens champions. État enregistré à chaque génération : la même
  commande reprend. Sans `--depart`, les réseaux partent du hasard.
- Aptitude d'une partie : 1 à 1,2 pour une victoire (plus si elle est rapide) ; sinon 0,1 plus
  jusqu'à 0,7 selon la part des points (villes, population, technologies, armée) ; 0,1 au plus
  si éliminé. Une victoire vaut donc toujours plus qu'une partie non gagnée.
- Toute modification des entrées (`features.py`) impose d'augmenter `FEATURE_VERSION` et de
  réentraîner. Un changement de règles ou d'équilibrage le recommande.

## Résultats

Mesure du 24/12/2026. Duels, 300 tours au plus, chaque seed jouée des deux places. Seeds 900000 et
suivantes, jamais vues à l'entraînement ni au choix du champion. Pourcentage de victoires,
intervalle à 95 %, 100 parties par case.

| Carte | Adversaire | Réseau entraîné | Imitation seule | Poids aléatoires |
| --- | --- | --- | --- | --- |
| Moyenne | par utilité | 33 ± 10 % | 22 ± 8 % | 0 % |
| Moyenne | advanced | 30 ± 10 % | 23 ± 9 % | 0 % |
| Moyenne | basic | 92 ± 5 % | non mesuré | 85 ± 7 % |
| Grande | par utilité | 23 ± 9 % | 15 ± 7 % | 0 % |
| Grande | advanced | 51 ± 10 % | 26 ± 8 % | 0 % |
| Grande | basic | 91 ± 6 % | non mesuré | 74 ± 9 % |

**L'IA neuronale reste nettement plus faible que l'IA par utilité** : elle gagne un duel sur quatre
à un sur trois. L'apprentissage compte (un réseau aléatoire ne gagne jamais contre elle ni contre
`advanced`), mais battre `basic` ne prouve rien : un réseau aléatoire y arrive aussi.

L'évolution améliore l'imitation (34 % contre 22 % de victoires en moyenne sur les quatre duels
contre par utilité et `advanced`), mais l'écart n'est net à lui seul que sur grande carte contre
`advanced`.

### Progression

Victoires sur carte moyenne, 40 parties par case (± 15 points environ), seeds de validation.

| Réseau | contre par utilité | contre advanced |
| --- | --- | --- |
| Imitation | 12 % | 20 % |
| Évolution depuis l'imitation, génération 0 | 30 % | 50 % |
| génération 2 (retenu) | 48 % | 42 % |
| génération 5 | 22 % | 22 % |
| génération 6 | 22 % | 35 % |
| Évolution depuis le hasard, génération 0 | 0 % | 0 % |
| génération 3 | 5 % | 8 % |

La courbe n'est pas régulière : le champion d'une génération est choisi sur 12 parties, donc en
partie à la chance, et les parties s'allongent d'une génération à l'autre. Le champion retenu est le
meilleur en validation ; sur les seeds neuves il fait moins bien qu'en validation, comme attendu.
L'évolution depuis le hasard a eu moins de calcul (4 générations contre 7).

Durée : imitation 8 min (dont 6 s d'apprentissage, le reste à jouer les parties observées), sept
générations 1 h 35, avec 5 processus sur une machine partagée.

### Temps de tour

Temps de réflexion par tour de jeu pour quatre royaumes tenus par la même IA, 120 tours, sur la
machine de calcul (moyenne / 95e centile).

| Carte | IA neuronale | IA par utilité |
| --- | --- | --- |
| Moyenne | 106 / 297 ms | 61 / 141 ms |
| Grande | 207 / 469 ms | 106 / 281 ms |

Le réseau lui-même compte pour moins de 0,1 % d'une partie : le temps passe à décrire les actions
(trajets, emplacements) et dans le moteur.

## Limites

- Plus faible que l'IA par utilité, et plus lente (voir ci-dessous).
- Peu de générations : la sélection est bruitée.
- Les candidats sont choisis par du code : le réseau ne peut pas faire ce qu'on ne lui propose pas.
- Il ne voit pas la carte, seulement des résumés chiffrés.
- Les profils des royaumes (agressif, bâtisseur) n'ont pas d'effet sur elle.

## Pistes

- **Entraîner plus longtemps** : 40 à 100 générations avec 40 parties par individu réduiraient le
  bruit ; départager les élites sur des parties supplémentaires éviterait les champions chanceux.
- **Lire la carte** : un réseau de graphe sur les tuiles (qui sont irrégulières, ce qu'un CNN sur
  les cellules gère mal), appris par imitation sur carte graphique, puis seule la tête de décision
  affinée par évolution. Il faudrait réenregistrer les parties avec l'état des tuiles : les
  exemples actuels ne contiennent que les résumés. Ordre de grandeur mesuré en numpy pour 4 couches
  de 64 canaux : 2 ms par passage sur carte moyenne (968 tuiles), 4 ms sur grande (1 653 tuiles),
  soit peu devant le temps de tour. Un CNN sur la grille de 444 × 250 cellules demanderait de
  l'ordre de quelques milliards d'opérations par passage : trop sans carte graphique, à moins de
  réduire la grille.
