# Refonte graphique : état des lieux et suite

État au 22 décembre 2026. Les quatre chantiers sont intégrés sur `todo/graphisme`.
Les 962 tests passent. Les contrôles graphiques ont été réalisés avec SDL sans écran.
Il reste à évaluer la lisibilité sur un 13 pouces 4K et l’équilibre en partie humaine.

## 1. Ce qui a été fait

### Commité

| Commit | Contenu |
|---|---|
| `1ea2ff9` | `tools/bench_render.py` : mesure le temps des images et des tours, sans écran, à seed fixe |
| `97512f7` | Génération de carte accélérée : bruit de Perlin calculé avec numpy, voisinage et validation allégés. Ajoute `numpy` à `requirements.txt` |
| `969beff` | Recherche de chemin et vision étendue (Cartographie) allégées |

Les empreintes de six parties (seeds 1, 7, 13, 42, 100 et 256), relevées avant et après, sont identiques : ces optimisations ne changent pas les règles.

### Rendu intégré de 2360202 à fab6976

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

Comparaison sans écran entre `9758187` et `fab6976`, en 1920×1080, avec
`PYTHONHASHSEED=0 python tools/bench_render.py --seed 42 --turns 75`.
Les deux exécutions indiquent le tour 80, 79 unités, 36 villes et 1 522 tuiles.
Les temps excluent l’envoi à l’écran.

| Médiane, sauf mention contraire | Avant | Après |
|---|---|---|
| Caméra immobile, zoom 3 | 18,03 ms | 1,62 ms |
| Déplacement, zoom 3 | 22,26 ms | 3,16 ms |
| Pendant un zoom | 20,86 ms | 2,32 ms |
| Unité sélectionnée, zoom 3 | 21,03 ms | 2,91 ms |
| Après action | 104,99 ms | 6,74 ms |
| Après action avec brouillard | 98,35 ms | 7,43 ms |
| Première image (une mesure) | 126,5 ms | 538,7 ms |
| Mémoire des caches | 2 113,5 Mo | 62,5 Mo |

La première image peint toute la carte. Pour les dix actions avec brouillard, le maximum
observé est de 12,58 ms. Vérifier aussi les situations où la visibilité change sur une grande zone.

## 2. Terminer la refonte

- [x] Adapter les tests et ajouter des scénarios pour le terrain, le brouillard, les routes et les unités empilées.
- [x] Commiter séparément les sprites, le terrain, l’image du monde et le rendu.
- [x] Refaire les mesures sur une même partie. Le budget de 16,7 ms est respecté après action avec brouillard sur cette partie.
- [x] Masquer les routes en mer. Sur une côte concave, le tracé peut être interrompu.
- [x] Dégager les ressources et espacer les unités qui partagent une tuile.
- [x] Vérifier la licence de [MiniWorldSprites](https://merchant-shade.itch.io/16x16-mini-world-sprites). La page indique CC0 1.0.
- [ ] Vérifier en jeu les zones denses autour des villes et la lisibilité à faible zoom sur écran réel.
- [x] Harmoniser les boutons, panneaux et infobulles avec le nouveau style.

## 3. Mise à l'échelle selon le DPI

Le module `ui/scale.py` adapte la fenêtre et présente le jeu depuis une surface logique
commune aux menus, au terrain et aux textes. Les coordonnées de souris suivent la conversion
inverse. Les caches conservent leurs dimensions logiques. La surface de rendu est recréée
quand ces dimensions changent. La fenêtre conserve au moins 888 × 500 pixels logiques.

La hauteur annoncée par SDL détermine le facteur initial, faute de DPI physique fiable.
Le facteur vaut 1 sous 1350 pixels, 1,5 à partir de 1350, 2 dès 1800 et 3 dès 2880.
F7 change le réglage et le mémorise dans `$XDG_CONFIG_HOME/imperium-novum/scale`
(par défaut sous `~/.config`). F8 rétablit le mode automatique.

- [x] Jouer la boucle avec les quatre échelles, vérifier la souris et les petites fenêtres.
- [ ] Vérifier le résultat en session Wayland sur écran 4K. À 150 %, le redimensionnement final au plus proche voisin peut produire des pixels de largeurs différentes.

## 4. Arbre des technologies

Le panneau présente les technologies par profondeur de prérequis. Les couleurs des bandes
indiquent les branches. Le survol souligne les chemins dans les deux sens et affiche les
effets détaillés. Des flèches permettent de défiler si la place manque.

Trois technologies ont deux prérequis :

| Technologie | Prérequis |
|---|---|
| Logistique | Équitation et Monnaie |
| Philosophie | Écriture et Monnaie |
| Tactique | Armures et Écriture |

## 5. Équilibrage des ressources

Les unités conservent leur prix en or. Les achats consomment aussi les matériaux suivants.

| Unité | Bois | Fer |
|---|---:|---:|
| Soldat | 0 | 4 |
| Archer | 10 | 0 |
| Cavalerie | 0 | 8 |
| Artillerie | 20 | 12 |
| Bateau | 25 | 0 |
| Avion | 0 | 20 |
| Colon | 0 | 0 |

Les grands royaumes commencent avec 8 fer. Avec au moins une ville, chaque royaume
produit au minimum une unité de chaque matériau par tour tant que le stock le permet.
Les plafonds de collecte sont de 60 bois, 60 pierre et 30 fer, plus 5 de chaque par ville
supplémentaire. Une perte de ville conserve les réserves existantes. L’IA prend en compte
les matériaux lors des recrutements et valorise les gisements de fer.

Simulation via `tools.ai_arena.create_game`, profils `utility:batisseur` et
`utility:agressif`, graines 1, 7 et 42, sans cités-états. Médianes sur six royaumes.

| Stock | Avant | Après |
|---|---:|---:|
| Bois au tour 30 | 176,5 | 66 |
| Pierre au tour 30 | 152 | 67,5 |
| Bois au tour 60 | 935,5 | 102,5 |

Les plafonds limitent l’accumulation. Ces mesures ne suffisent pas à établir la fréquence
des arbitrages entre dépenses, ni l’effet sur les victoires par richesse.

- [ ] Tester sur davantage de cartes et en partie humaine, notamment les départs sans fer.
- [ ] Si la pierre reste trop abondante, étudier les améliorations de bâtiments ou les grands projets de ville.
