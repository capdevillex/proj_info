"""
Musique et sons : ce qui joue, à quel volume, et quand se taire.

Rien ici ne touche à l'état du jeu ni à ses tirages. Sans carte son, sans mixer ou sans fichier,
tout reste silencieux et le jeu continue. Utilisation :
    audio = Audio(preference_path("audio"))
    audio.play("click")
    audio.update(dt)  # à chaque image
"""

import random
from collections import deque
from pathlib import Path

import pygame

from core.actions import UnitAttacked
from core.relations import Status

FOLDER = Path(__file__).resolve().parent.parent / "audio"
DEFAULT_MUSIC, DEFAULT_SOUNDS = 50, 70
STEP = 10  # pas des réglages de volume, en pour cent

# Morceaux fournis avec le jeu. Le dossier peut en contenir d'autres, ou aucun : voir
# audio/README.md
TITLES = {
    "imperium_novum": "Imperium Novum",
    "terra_incognita": "Terra Incognita",
    "pierre_sur_pierre": "Pierre sur pierre",
    "le_fer_et_la_banniere": "Le Fer et la Bannière",
    "la_cour_des_roses": "La Cour des roses",
    "crepuscule_sur_les_remparts": "Crépuscule sur les remparts",
}
MAIN_THEME, WAR_THEME = "imperium_novum", "le_fer_et_la_banniere"

_PAUSE = 3.0  # secondes de silence entre deux morceaux
_FADE = 2.5  # secondes de fondu quand un morceau est interrompu
_FADE_IN = 1.5

# Voies du mixer par famille : un son est abandonné quand toutes celles de la sienne sont prises
_CHANNELS = {"world": range(0, 5), "interface": range(5, 7), "phrase": range(7, 9)}
_WORLD = {
    "step", "gallop", "rattle", "tumble", "splash", "flight", "arrow", "cannon", "bomb", "hit",
    "thunk", "boom", "death", "crash", "sink",
}
_INTERFACE = {"click", "refuse", "coins", "build", "end_turn", "notify"}
# Son de chaque niveau d'annonce, voir ui/notifications.py
_NEWS = {"info": "notify", "success": "research", "danger": "danger"}
_REPEAT = 0.09  # secondes au moins entre deux sons du même nom
_WORLD_RATE = 7  # sons du monde par seconde, au plus : les IA jouent toutes d'un coup

_WAR_BLOWS, _WAR_TURNS = 3, 4  # coups échangés, en autant de tours, qui font une guerre
_WAR_NEWS = 4  # tours pendant lesquels une guerre déclarée appelle le thème, même sans combat


def list_pieces(folder) -> dict:
    """Morceaux présents dans audio/music : nom de fichier sans extension -> titre."""
    names = sorted(path.stem for path in (folder / "music").glob("*.ogg") if path.is_file())
    return {name: TITLES.get(name) or name.replace("_", " ").capitalize() for name in names}


def _family(name: str) -> str:
    return "world" if name in _WORLD else "interface" if name in _INTERFACE else "phrase"


class Playlist:
    """Ordre des morceaux : tous passent avant qu'un seul ne revienne, sans répétition.

    Les thèmes d'accueil et de guerre ne jouent leur rôle que si leur fichier est là.
    """

    def __init__(self, names, rng=None):
        self._random = rng or random.Random()  # à part : ne jamais toucher aux tirages du jeu
        self.names = list(names)
        self._bag = list(self.names)
        self.current = None

    def next(self, war: bool = False) -> str:
        """Morceau suivant. En guerre, un sur deux au moins est le thème de guerre."""
        if self.current is None and MAIN_THEME in self.names:
            choice = MAIN_THEME
        elif war and self.current != WAR_THEME and WAR_THEME in self.names:
            choice = WAR_THEME
        else:
            choice = self._draw(war)
        if choice in self._bag:
            self._bag.remove(choice)
        self.current = choice
        return choice

    def remove(self, name: str) -> None:
        """Retire un morceau illisible, qui ne sera plus essayé."""
        self.names.remove(name)
        if name in self._bag:
            self._bag.remove(name)

    def _draw(self, war: bool) -> str:
        def allowed(names):
            return [name for name in names
                    if name != self.current and (war or name != WAR_THEME)]

        options = allowed(self._bag)
        if not options:
            self._bag = list(self.names)
            options = allowed(self._bag) or self.names  # un morceau seul se répète
        return self._random.choice(options)


def war_declared(state) -> bool:
    """Une guerre où est le joueur courant a été déclarée depuis peu, et dure encore.

    Celles du début de partie ne comptent pas : tous les grands royaumes commencent en guerre.
    """
    return any(
        state.current_player in pair and relation.status is Status.WAR
        and relation.since >= 0 and state.turn - relation.since < _WAR_NEWS
        for pair, relation in state.diplomacy.relations.items()
    )


class War:
    """Retient les combats : plusieurs coups échangés depuis peu font une guerre."""

    def __init__(self):
        self._blows = deque()

    def blow(self, turn: int) -> None:
        self._blows.append(turn)

    def active(self, turn: int) -> bool:
        while self._blows and not 0 <= turn - self._blows[0] < _WAR_TURNS:
            self._blows.popleft()
        return len(self._blows) >= _WAR_BLOWS


def read_settings(path) -> tuple:
    """Volumes de la musique et des sons (0 à 100), et son coupé ou non."""
    try:
        music, sounds, on = (int(n) for n in path.read_text(encoding="utf-8").split())
    except (AttributeError, OSError, ValueError):
        return DEFAULT_MUSIC, DEFAULT_SOUNDS, False
    return min(100, max(0, music)), min(100, max(0, sounds)), not on


class Silence:
    """Remplace Audio pour une interface muette."""

    def _nothing(self, *_) -> None:
        """Ne joue rien."""

    play = announce = observe = follow = new_game = _nothing


class Audio:
    """Joue la musique en flux et les sons courts, chargés à leur premier usage."""

    def __init__(self, path=None, folder=FOLDER, rng=None):
        self._path, self._folder = path, folder
        self.music, self.sounds, self.muted = read_settings(path)
        self.titles = list_pieces(folder)
        self.playlist = Playlist(self.titles, rng)
        self.war = War()
        self.at_war = False
        self._variants = random.Random()
        self._loaded = {}  # nom -> variantes du son
        self._playing = {}  # voie -> atténuation du son qu'elle joue
        self._now = 0.0
        self._last = {}  # nom -> instant de sa dernière lecture
        self._recent = deque()  # instants des derniers sons du monde
        self._wait = 0.0  # silence restant avant le prochain morceau
        self._started = False  # un morceau a été lancé et n'est pas terminé
        self.ready = self._open()

    @staticmethod
    def _open() -> bool:
        """Le mixer, ouvert par pygame.init(), est-il utilisable ?"""
        try:
            if not pygame.mixer.get_init():
                return False
            pygame.mixer.set_num_channels(max(channels.stop for channels in _CHANNELS.values()))
            return True
        except (pygame.error, NotImplementedError, AttributeError):
            return False  # pas de carte son, ou pygame sans mixer

    # --- Réglages ---

    @staticmethod
    def _gain(percent: int) -> float:
        """L'oreille est logarithmique : le carré rend le réglage régulier."""
        return (percent / 100) ** 2

    def set_volumes(self, music=None, sounds=None) -> None:
        """Règle les volumes de 0 à 100 ; toucher un réglage rétablit le son."""
        if music is not None:
            self.music = min(100, max(0, music))
        if sounds is not None:
            self.sounds = min(100, max(0, sounds))
        self.muted = False
        self._apply()

    def toggle_mute(self) -> None:
        self.muted = not self.muted
        self._apply()

    def _apply(self) -> None:
        """Applique les réglages à ce qui joue, et les mémorise."""
        if self.ready:
            pygame.mixer.music.set_volume(0 if self.muted else self._gain(self.music))
            for index, gain in self._playing.items():
                level = 0 if self.muted else gain * self._gain(self.sounds)
                pygame.mixer.Channel(index).set_volume(level)
        if self._path is None:
            return
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._path.write_text(f"{self.music} {self.sounds} {int(not self.muted)}",
                                  encoding="utf-8")
        except OSError as error:
            print(f"Réglage du son appliqué sans sauvegarde : {error}")

    # --- Sons ---

    def play(self, name: str, gain: float = 1.0) -> bool:
        """Joue un son, sauf s'il ferait double emploi ou s'il y en a déjà trop."""
        if not self.ready or self.muted or not self.sounds:
            return False
        family = _family(name)
        if self._now - self._last.get(name, -1.0) < _REPEAT:
            return False
        if family == "world":
            while self._recent and self._now - self._recent[0] >= 1:
                self._recent.popleft()
            if len(self._recent) >= _WORLD_RATE:
                return False
        channels = ((i, pygame.mixer.Channel(i)) for i in _CHANNELS[family])
        index, channel = next(((i, c) for i, c in channels if not c.get_busy()), (None, None))
        takes = self._load(name)
        if channel is None or not takes:
            return False
        self._last[name] = self._now
        if family == "world":
            self._recent.append(self._now)
        channel.play(self._variants.choice(takes))
        channel.set_volume(gain * self._gain(self.sounds))
        self._playing[index] = gain
        return True

    def _load(self, name: str) -> list:
        if name not in self._loaded:
            folder = self._folder / "sounds"
            paths = [folder / f"{name}.ogg", *sorted(folder.glob(f"{name}_[0-9].ogg"))]
            takes = []
            for path in paths:
                try:
                    if path.is_file():
                        takes.append(pygame.mixer.Sound(str(path)))
                except (pygame.error, OSError) as error:
                    print(f"Son illisible : {path.name} ({error})")
            self._loaded[name] = takes
        return self._loaded[name]

    def announce(self, level: str) -> None:
        """Accompagne une annonce."""
        self.play(_NEWS[level])

    def finale(self, won: bool) -> None:
        """Victoire ou défaite : la musique s'efface, puis reprend."""
        if not self.ready:
            return
        pygame.mixer.music.fadeout(800)
        self._started = False
        name = "victory" if won else "defeat"
        length = max((take.get_length() for take in self._load(name)), default=0)
        self._wait = length + 1 if self.play(name) else _PAUSE

    # --- Musique ---

    @property
    def title(self) -> str:
        """Morceau en cours, vide pendant un silence."""
        return self.titles[self.playlist.current] if self.ready and self._started else ""

    def new_game(self) -> None:
        """Oublie les guerres de la partie précédente ; la musique, elle, continue."""
        self.war, self.at_war = War(), False

    def observe(self, state, action) -> None:
        """Retient les coups que le joueur courant donne ou reçoit."""
        if isinstance(action, UnitAttacked) and state.current_player in (
            action.attacker.owner, action.defender.owner
        ):
            self.war.blow(state.turn)
            self.follow(state)

    def follow(self, state) -> None:
        """Met la musique en accord avec la partie : à chaque tour et après un acte diplomatique.

        La guerre s'entend quand elle est déclarée ou que l'on se bat, et finit d'elle-même
        après quelques tours sans combat.
        """
        self.set_war(self.war.active(state.turn) or war_declared(state))

    def set_war(self, at_war: bool) -> None:
        """Adapte la musique : le thème de guerre arrive quand elle éclate, en fondu."""
        broke_out = at_war and not self.at_war
        self.at_war = at_war
        if (broke_out and self._started and WAR_THEME in self.playlist.names
                and self.playlist.current != WAR_THEME):
            pygame.mixer.music.fadeout(int(1000 * _FADE))
            self._started = False
            self._wait = _FADE + 0.5

    def update(self, dt: float) -> None:
        """Fait avancer le temps et enchaîne les morceaux."""
        self._now += dt
        if not self.ready or not self.playlist.names:
            return
        if self._started:
            if pygame.mixer.music.get_busy():
                return
            self._started, self._wait = False, _PAUSE
        self._wait -= dt
        # Rien n'est décodé pour une musique coupée : elle attend d'être audible
        if self._wait <= 0 and self.music and not self.muted:
            self._start(self.playlist.next(self.at_war))

    def _start(self, name: str) -> None:
        try:
            pygame.mixer.music.load(str(self._folder / "music" / f"{name}.ogg"))
            pygame.mixer.music.set_volume(self._gain(self.music))
            pygame.mixer.music.play(fade_ms=int(1000 * _FADE_IN))
        except (pygame.error, OSError) as error:
            print(f"Morceau illisible : {name}.ogg ({error})")
            self.playlist.remove(name)
            self._wait = _PAUSE
            return
        self._started = True
