# Refonte graphique : état des lieux et suite

État au 22 décembre 2026, branche `todo/graphisme`. Le travail a été arrêté volontairement en cours de route : le rendu fonctionne, mais **la branche n'est pas prête à être fusionnée**.

Reste à faire, dans l'ordre conseillé :

1. [Terminer la refonte](#2-terminer-la-refonte) : adapter les tests, puis commiter.
2. [Mettre l'interface à l'échelle de l'écran](#3-mise-à-léchelle-selon-le-dpi) : trop petite sur un 13" 4K.
3. [Afficher les technologies comme un arbre](#4-arbre-des-technologies) : illisible aujourd'hui.
4. [Équilibrer les ressources](#5-équilibrage-des-ressources) : 500 bois au tour 30 ne servent à rien.

## 1. Ce qui a été fait

### Commité

| Commit | Contenu |
|---|---|
| `1ea2ff9` | `tools/bench_render.py` : mesure le temps des images et des tours, sans écran, à seed fixe |
| `97512f7` | Génération de carte accélérée : bruit de Perlin calculé avec numpy, voisinage et validation allégés. Ajoute `numpy` à `requirements.txt` |
| `969beff` | Recherche de chemin et vision étendue (Cartographie) allégées |

Les empreintes de six parties (seeds 1, 7, 13, 42, 100 et 256), relevées avant et après, sont identiques : ces optimisations ne changent pas les règles.

### Écrit, mais pas encore commité

| Fichier | Rôle |
|---|---|
| `ui/terrain.py` (nouveau) | Textures des biomes : quatre teintes, motifs, arbres, montagnes, plages, hauts-fonds, contours de tuiles arrondis |
| `ui/world_image.py` (nouveau) | Réunit tout ce qui est immobile (terrain, territoires, routes, ressources, bâtiments, villes, brouillard) en une image, refaite seulement là où elle change |
| `ui/renderer.py` | Presque entièrement réécrit : agrandit l'image du monde, puis dessine unités, noms de villes et surbrillances |
| `ui/sprites.py` | Réécrit : sprites pixel-art agrandis par facteurs entiers, recolorés selon `Kingdom.color`, avec un repli si une image manque |
| `tools/build_sprites.py` (nouveau) | Produit les images de `img/sprites/` à partir de `MiniWorldSprites.zip` et de dessins codés dans le script |
| `img/sprites/` (nouveau) | 42 petites images, 168 Ko : unités, bâtiments, quatre tailles de ville, ressources, décor |
| `ui/main.py`, `ui/roads.py`, `ui/ui_manager.py`, `tools/bench_render.py` | Raccords avec le nouveau rendu |

### Mesures

Temps de calcul par image en 1920x1080, au tour 75 de la seed 42, sans l'envoi à l'écran. Pour tenir 60 images par seconde, il faut rester sous 16,7 ms.

| Médiane, sauf mention contraire | Avant | Après |
|---|---|---|
| Caméra immobile, zoom 3 | 19,3 ms | 1,9 ms |
| Déplacement, zoom 3 | 23,5 ms | 3,1 ms |
| Pendant un zoom | 20,5 ms | 2,2 ms |
| Unité sélectionnée, zoom 3 | 24,3 ms | 3,0 ms |
| Image qui suit une action | 117 ms | 5,9 ms |
| Image qui suit une action, avec brouillard | 113 ms | 18 ms |
| Génération de la carte (une mesure) | 2,9 s | 1,4 s |
| Première image (une mesure) | 145 ms | 621 ms |
| Mémoire des caches | 2 559 Mo | 55 Mo |

Ce sont des mesures d'étape, à refaire à la fin : les deux parties mesurées n'étaient pas exactement les mêmes (77 unités et 32 villes avant, 86 et 35 après). La première image est plus lente, car toute la carte y est peinte d'un coup.

## 2. Terminer la refonte

- [ ] **Adapter les tests de l'interface.** Ils importent des noms supprimés de `ui/sprites.py` :
  - `test/ui/test_sprites.py` ne se charge plus (`fit_in_square`) ;
  - 37 scénarios de `test/ui/ui_scenarios.py` échouent dès l'import (`SPRITE_SIZE`). D'autres méthodes qu'ils utilisent ont aussi disparu du renderer, comme `build_city_border_sf` et `get_unit_sprite` ;
  - les 805 tests hors de `test/ui` passent.
- [ ] Ajouter des tests pour `ui/terrain.py` et `ui/world_image.py`.
- [ ] Commiter en changements séparés : sprites, terrain, image du monde, renderer.
- [ ] Réduire l'image qui suit une action avec brouillard (18 ms, juste au-dessus de la limite).
- [ ] Revoir les routes : de longs segments traversent la mer en ligne droite.
- [ ] Alléger les zones chargées : les ressources recouvrent souvent les arbres, et les unités se chevauchent près des villes.
- [ ] Harmoniser les boutons, panneaux et infobulles avec le nouveau style : seules les icônes de ressources ont changé.
- [ ] Refaire les mesures avant/après sur une même partie, puis essayer le jeu sur un vrai écran.
- [ ] Vérifier la licence du pack `MiniWorldSprites`. L'archive ne contient aucun fichier de licence repéré ; un document y remercie du téléchargement et nomme l'auteur, « Shade ».

## 3. Mise à l'échelle selon le DPI

**Problème :** sur un écran 13" 4K (environ 330 points par pouce), l'interface est trop petite.

**Cause :** toutes les tailles sont fixes, en pixels :

- polices de 11 à 44 px, créées séparément dans `ui/main.py`, `ui_manager.py`, `research_panel.py`, `button.py`, `renderer.py` et les écrans de démarrage, de passage et de fin ;
- `SIDEBAR_WIDTH` (210), `STATUS_H` (52), tailles des boutons et des menus dans `config.py` ;
- panneau de recherche limité à 1080x660 (`_MAX_SIZE`) ;
- fenêtre ouverte en 888x500, avec un zoom initial de 1.

**À faire :**

- [ ] Créer un facteur d'échelle unique, par exemple dans `ui/scale.py`, avec une fonction pour les longueurs et une autre pour les polices. Aucun autre fichier de `ui/` ne doit garder de taille en pixels bruts.
- [ ] Choisir ce facteur automatiquement au démarrage, selon l'écran. Vérifier d'abord ce que pygame-ce sait lire du DPI et de l'échelle du bureau, notamment sous Wayland, pour ne pas appliquer l'échelle deux fois. À défaut, se baser sur la hauteur de l'écran.
- [ ] Permettre de le régler à la main (raccourci ou écran de démarrage) et mémoriser ce choix : la détection se trompera sur certains écrans.
- [ ] Adapter aussi la taille de la fenêtre, le zoom de départ, les noms de villes, les nombres de dégâts et l'épaisseur des traits.
- [ ] Garder des facteurs entiers pour les icônes en pixel-art. Les textes peuvent suivre un facteur comme 1,5.
- [ ] Vider les caches de polices et de surfaces quand le facteur change.

**Terminé quand** l'interface est lisible sans effort sur le 13" 4K, inchangée sur un écran 1920x1080 classique, et que rien ne déborde à 100, 150, 200 et 300 %, fenêtre réduite comprise.

## 4. Arbre des technologies

**Problème :** `ui/research_panel.py` empile les technologies en trois colonnes, une par branche. Les liens passent dans les couloirs étroits entre les colonnes : on ne voit ni par où commencer, ni ce que débloque une technologie.

**À faire :** un vrai arbre, lu de gauche à droite. La colonne dépend du nombre d'étapes nécessaires, et chaque lien va d'un prérequis à ce qu'il débloque. La branche (Économie, Militaire, Exploration) n'est plus indiquée que par la couleur.

Disposition proposée, sans aucun croisement de liens :

```
Départ                Étape 2            Étape 3

Agriculture ───────── Irrigation

Cartographie ──────── Équitation ─────── Logistique
                                             │
Outillage ─────────── Monnaie ───────────────┤
                                             │
Écriture ─────────────────────────────── Philosophie
    │
    └────────────────────────────────┐
Forge ─────────────── Armures ─────── Tactique
```

Trois technologies ont deux prérequis :

| Technologie | Prérequis |
|---|---|
| Logistique | Équitation et Monnaie |
| Philosophie | Écriture et Monnaie |
| Tactique | Armures et Écriture |

- [ ] Calculer la colonne depuis `TECH_TREE` (la plus longue chaîne de prérequis), pour que l'arbre suive les ajouts futurs.
- [ ] Alléger les cartes : nom, coût et état. La description complète va dans l'infobulle.
- [ ] Rendre les quatre états reconnaissables d'un coup d'œil : acquise, en cours, disponible, verrouillée.
- [ ] Au survol, mettre en valeur tout le chemin de prérequis et ce que la technologie débloque.
- [ ] Placer l'infobulle à côté de la carte survolée : elle cache aujourd'hui les cartes voisines.
- [ ] Permettre de faire défiler ou d'agrandir le panneau si l'arbre ne tient pas, en utilisant l'échelle de la partie 3.

## 5. Équilibrage des ressources

**Problème :** au tour 30, on a déjà 500 bois, et ils ne servent absolument à rien.

Trois parties simulées entre IA, sur la version actuelle du jeu, le confirment. Stock des Marchands, le royaume qui bâtit le plus :

| Seed | Tour | Bois | Pierre | Fer | Or |
|---|---|---|---|---|---|
| 1 | 30 | 585 | 414 | 62 | 100 |
| 7 | 30 | 250 | 301 | 71 | 29 |
| 42 | 30 | 640 | 365 | 18 | 47 |
| 1 | 60 | 3 866 | 2 148 | 335 | 374 |
| 7 | 60 | 2 513 | 1 967 | 630 | 303 |
| 42 | 60 | 3 443 | 1 883 | 457 | 579 |

**Cause :** presque rien ne consomme ces ressources.

- Le bois et la pierre ne paient que les bâtiments, une seule fois : de 1 bois et 1 pierre pour une route à 25 de chaque pour une Université.
- **Le fer ne sert à rien du tout.**
- Les unités, les tuiles et l'entretien ne coûtent que de l'or. C'est donc la seule ressource qui compte.

**Pistes, à choisir avant de coder :**

- [ ] **Unités :** ajouter du bois (archer, bateau, artillerie) et du fer (soldat, cavalerie, artillerie) à leur coût. C'est la piste la plus simple : `GameEngine.unit_cost` renvoie déjà un coût par ressource.
- [ ] **Bâtiments à niveaux :** une ferme ou une mine améliorable, de plus en plus chère.
- [ ] **Grands projets de ville :** remparts, port, merveille, comme débouché de fin de partie.
- [ ] **Entretien :** une part de bois ou de pierre pour les villes, les routes ou les Forts.
- [ ] **Marché :** vendre les surplus contre de l'or, à un taux faible et dégressif. À manier avec prudence, car la victoire par richesse domine déjà (88 % des parties simulées entre IA).
- [ ] **Production :** la baisser si les débouchés ne suffisent pas.

**À ne pas oublier :**

- `UtilityAI`, l'IA par défaut, ne regarde que le prix en or des unités. Il faut lui apprendre les nouveaux coûts, puis la régler à nouveau.
- Chaque royaume doit pouvoir obtenir les ressources indispensables, même avec un mauvais départ.
- Mesurer avant et après avec `tools/ai_arena.py`, puis essayer une vraie partie.

**Objectif proposé, à ajuster :** au tour 30, un stock qui correspond à deux ou trois achats utiles, et un vrai choix entre plusieurs dépenses pendant toute la partie.
