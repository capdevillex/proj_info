# Musique et sons du jeu

La musique est originale, écrite pour Imperium Novum avec l'assistant Claude : les partitions sont en Python dans `tools/music/pieces.py`. Elle ne reprend aucune mélodie existante. Le style vise l'orchestre des jeux de grande stratégie : cordes, cuivres, chœur et timbales, avec dans chaque morceau une page calme aux bois, à la harpe ou au luth.

| Fichier de `music/` | Titre | Durée | Caractère |
| --- | --- | --- | --- |
| `imperium_novum.ogg` | Imperium Novum | 2 min 55 | accueil, ré mineur, à 4 temps, solennel |
| `terra_incognita.ogg` | Terra Incognita | 2 min 42 | exploration, mi dorien, à 6/8, harpe et bois |
| `pierre_sur_pierre.ogg` | Pierre sur pierre | 3 min 09 | bâtisseurs, sol mixolydien, pizzicati et marche |
| `le_fer_et_la_banniere.ogg` | Le Fer et la Bannière | 3 min 07 | guerre, do mineur, rythme 3+3+2, cuivres graves et tambours |
| `la_cour_des_roses.ogg` | La Cour des roses | 2 min 59 | cour, fa majeur, à 3 temps, luth, flûte à bec et clavecin |
| `crepuscule_sur_les_remparts.ogg` | Crépuscule sur les remparts | 2 min 55 | crépuscule, la mineur, lent, violoncelle et voix |

Les sons courts de `sounds/` viennent de `tools/music/sounds.py` : bruits synthétisés et petites phrases d'orchestre. Un nom suivi de `_1`, `_2`… désigne les variantes d'un même son.

## Installer la musique

Les morceaux pèsent 15 Mo et ne sont pas dans le dépôt : git ignore `audio/music/*.ogg`. Copiez les fichiers `.ogg` dans `audio/music/`, un dossier à créer s'il manque, ou refaites-les comme expliqué plus bas. Sans eux, le jeu se joue avec les seuls sons courts.

D'autres morceaux peuvent les remplacer ou s'y ajouter, au format OGG Vorbis. Le jeu passe tous ceux du dossier et tire leur titre du nom du fichier : `mon_morceau.ogg` donne « Mon morceau ». Deux noms ont un rôle, que garde un fichier de remplacement : `imperium_novum.ogg` ouvre la partie et `le_fer_et_la_banniere.ogg` accompagne la guerre. Sans eux, l'ordre est libre. Pour convertir un MP3 ou un WAV :

    ffmpeg -i morceau.mp3 -vn -c:a libvorbis -q:a 4 audio/music/mon_morceau.ogg

## Refaire les fichiers

Le jeu n'a pas besoin de cette étape. Il faut numpy, scipy, ffmpeg (avec libvorbis), pygame-ce sous Linux, dont la roue contient FluidSynth (ailleurs, FluidSynth installé sur le système), et la banque de sons `MuseScore_General.sf2` (version 0.2, 206 Mo, absente du dépôt), prise sur <https://ftp.osuosl.org/pub/musescore/soundfont/MuseScore_General/> :

    python tools/build_audio.py --soundfont chemin/vers/MuseScore_General.sf2 [nom ...]
    python tools/build_audio.py --check

La seconde commande contrôle les partitions sans rien rendre : tessitures, dissonances non résolues, frottements.

SHA-256 de la banque utilisée : `ee51d2c4b1525e70f19a45909c4fd7a2e26d91d115fa89dbf5a6bc413d8b9bf3`.

## Licences

- **MuseScore_General.sf2** : banque d'instruments enregistrés, dont viennent les notes d'orchestre des morceaux et de certains sons. FluidR3 de Frank Wen (2000-2002, 2008), version mono de Michael Cowgill (2014-2017), adaptation de S. Christian Collins (2018-2019), avec des sons d'Ethan Winer et de Michael Schorsch. Licence MIT, qui permet de distribuer les rendus ; ses mentions, à conserver, sont dans `LICENSE-MuseScore_General.md`.
- **FluidSynth** (LGPL 2.1 ou ultérieure) et **ffmpeg** ne servent qu'à fabriquer les fichiers et ne sont pas distribués ici.
- Aucun autre enregistrement ni échantillon n'est utilisé. Les bruits sans orchestre sont calculés de toutes pièces.
