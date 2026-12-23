"""
Animations des unités : bonds, coups, projectiles et sorties comiques.

Purement visuel : l'état du jeu a déjà changé quand une action arrive ici (voir
core/actions.py), et rien de ce module ne le modifie. L'Animator transforme chaque action en
mouvements (Clip) sur la ligne de temps des unités concernées, et en petits effets (Effect).
Le rendu lui demande ensuite où et comment dessiner chaque unité.

Ce module n'utilise pas pygame ; le dessin est dans ui/animation_sprites.py et ui/renderer.py.

Brouillard : une action n'est retenue que pour la part que le joueur courant voit au moment
où elle a lieu. Un déplacement ennemi est coupé aux tuiles visibles, un tireur caché ne trahit
pas la direction de son tir. Les sons (Animator.on_sound) suivent les mêmes règles : ils
accompagnent ce qui est montré, et rien d'autre.
"""

import math
import random
from dataclasses import dataclass
from typing import Callable, NamedTuple, Optional

from core.actions import (
    CityCaptured, CityFounded, RuinExplored, SoldiersGathered, UnitAttacked, UnitDisbanded, UnitMoved,
    UnitRemoved, UnitSpawned, UnitsHealed,
)
from ui.view_mode import is_tile_visible

# --- Réglages. Durées en secondes, longueurs en pixels de l'image du monde, angles en degrés ---

MAX_BACKLOG = 1.5  # au-delà, tout ce qui reste à jouer est accéléré (tours des IA)
MAX_EFFECTS = 250  # étoiles, poussières et projectiles simultanés

_WALK_TIME = (0.24, 0.7)  # bornes de la durée d'un trajet, quelle que soit sa longueur
_HOP_TIME = 0.09  # durée minimale d'un bond
_LUNGE_TIME, _LUNGE_IMPACT, _LUNGE_REACH = 0.42, 0.6, 0.62
_SHOT_TIME, _SHOT_FIRE = 0.42, 0.4
_SWOOP_TIME, _SWOOP_DROP = 0.75, 0.5
_FLIGHT_TIME = (0.16, 0.32)  # projectiles
_HIT_TIME = 0.32
_DEATH_DELAY = 0.1  # le temps de voir le coup avant la sortie
_DEATH_TIME = 0.6
_GHOST_TIME = 1.0
_POP_TIME = 0.36
_FOUND_TIME = 0.5
_FAREWELL_TIME = 0.8
_GATHER_TIME = 0.4
_HEAL_TIME = 1.1
_CHEER_TIME = 0.5
_REPLY_DELAY = 0.05  # entre l'attaque et la riposte
_FLIGHT_LIFT = 15
_SKY = 60  # hauteur d'où tombent les tirs dont l'origine est cachée

_IDLE_PERIOD, _IDLE_HOP = 3.4, 0.14  # petit sursaut des unités qui peuvent encore agir

# Sons, nommés comme dans audio/sounds/
_GAIT_SOUNDS = {"hop": "step", "gallop": "gallop", "rattle": "rattle", "sail": "splash",
                "roll": "tumble"}
_SHOT_SOUNDS = {"arrow": "arrow", "ball": "cannon", "bomb": "bomb"}
_IMPACT_SOUNDS = {"lunge": "hit", "arrow": "thunk", "ball": "boom", "bomb": "boom"}
_MAX_STEPS = 3  # pas entendus par trajet
_FOREIGN_GAIN = 0.6  # les unités des autres sont plus discrètes

# Décalage sur une ville ou un bâtiment, pour les laisser voir
GARRISON_SHIFT = (6, 5)

_DUST, _SMOKE, _SPLASH = (214, 196, 160), (120, 116, 120), (170, 214, 244)
_YELLOW, _ORANGE = (255, 224, 92), (255, 150, 50)
_HEAL = (150, 236, 130)
_CONFETTI = ((236, 84, 84), (255, 214, 80), (110, 200, 120), (110, 170, 250))


_RUIN_SOUNDS = {"gold": "coins", "materials": "build", "science": "research",
                "recruit": "recruit", "collapse": "crash"}


class Style(NamedTuple):
    """Démarche d'un type d'unité."""

    step: float = 0.16  # secondes par tuile
    hops: float = 1  # bonds par tuile
    height: float = 6
    tilt: float = 9  # balancement
    squash: float = 0.28
    facing: int = 0  # côté vers lequel regarde l'image : 1 droite, -1 gauche, 0 de face
    gait: str = "hop"  # "hop", "gallop", "rattle", "sail" ou "roll"
    trail: Optional[str] = "dust"
    weapon: str = "lunge"  # "lunge", "arrow", "ball" ou "bomb"


_DEFAULT_STYLE = Style()
STYLES = {
    "SOLDIER": Style(facing=-1),
    "ARCHER": Style(height=8, tilt=5, facing=1, weapon="arrow"),
    "CAVALRY": Style(step=0.12, height=5, tilt=16, squash=0.18, facing=1, gait="gallop"),
    "COLON": Style(step=0.24, hops=2, height=3, tilt=14),
    "BABY": Style(height=4, squash=0.15, gait="roll"),
    "ARTILLERY": Style(step=0.22, hops=3, height=2, tilt=8, squash=0.12, facing=1,
                       gait="rattle", trail="smoke", weapon="ball"),
    "BOAT": Style(step=0.2, height=2, tilt=13, squash=0.1, facing=1, gait="sail",
                  trail="splash", weapon="ball"),
    "PLANE": Style(weapon="bomb"),
    "PHALANX": Style(step=0.24, hops=2, height=3, tilt=5, squash=0.12, facing=-1),
}
# À pied sur l'eau, on barbote
_SWIM = Style(height=2, tilt=15, squash=0.15, gait="sail", trail="splash")


class Place(NamedTuple):
    """Point de la carte : position en cellules et décalage en pixels de l'image du monde."""

    x: float
    y: float
    dx: float = 0
    dy: float = 0

    def toward(self, other: "Place", part: float) -> "Place":
        """Point à `part` du trajet vers un autre (négatif : à l'opposé)."""
        return Place(*(a + (b - a) * part for a, b in zip(self, other)))


@dataclass(slots=True)
class Pose:
    """Comment dessiner une unité à un instant donné."""

    place: Place
    lift: float = 0  # hauteur au-dessus du sol
    sway: float = 0  # décalage horizontal de l'image seule
    squash: float = 0  # part de la hauteur écrasée, négative pour un étirement
    angle: float = 0  # sens inverse des aiguilles d'une montre
    scale: float = 1
    alpha: float = 1
    flip: bool = False
    flash: bool = False
    grounded: bool = True  # dessiner le socle et la barre de vie
    hp: float = 0
    slot: float = 0  # reste du décalage dans la pile quittée
    arrival: float = 1  # part du décalage dans la pile rejointe


class Clip(NamedTuple):
    """Mouvement d'une unité pendant une durée : pose(avancement de 0 à 1)."""

    start: float
    duration: float
    pose: Callable[[float], Pose]
    hp_before: float
    hp: float
    appears: bool = False  # l'unité est cachée jusque-là

    @property
    def end(self) -> float:
        return self.start + self.duration


class Spot(NamedTuple):
    """Position d'un effet à un instant donné."""

    place: Place
    angle: float = 0
    scale: float = 1
    alpha: float = 1


class Effect(NamedTuple):
    """Petit dessin passager, sans lien avec l'état du jeu : spot(avancement de 0 à 1)."""

    image: str  # voir ui/animation_sprites.py ; « !texte » pour une onomatopée
    start: float
    duration: float
    spot: Callable[[float], Spot]
    color: tuple = (255, 255, 255)


class Actor:
    """Unité en cours d'animation, éventuellement déjà retirée du jeu."""

    __slots__ = ("unit", "clips", "gone", "slot", "hit_at")

    def __init__(self, unit):
        self.unit = unit
        self.clips = []
        self.gone = False  # retirée du jeu : le rendu ne la trouvera plus sur sa tuile
        self.slot = 0  # décalage dans sa pile quand elle a été retirée
        self.hit_at = 0.0

    @property
    def end(self) -> float:
        return self.clips[-1].end if self.clips else 0.0

    def pose(self, now: float) -> Optional[Pose]:
        """Pose à cet instant, None si l'unité est cachée."""
        clips = self.clips
        while len(clips) > 1 and clips[1].start <= now:
            clips.pop(0)
        clip = clips[0]
        if now < clip.start and clip.appears:
            return None
        if not clip.start <= now < clip.end:  # au repos, dans l'attente du mouvement suivant
            early = now < clip.start
            pose = clip.pose(0 if early else 1)
            return Pose(pose.place, slot=pose.slot, arrival=pose.arrival,
                        hp=clip.hp_before if early else clip.hp)
        pose = clip.pose((now - clip.start) / clip.duration)
        pose.hp = clip.hp
        return pose


# --- Outils ---


def unit_shift(tile, is_city: bool) -> tuple:
    """Décalage des unités d'une tuile, pour laisser voir la ville ou le bâtiment."""
    if is_city or tile.building is not None:
        return GARRISON_SHIFT
    return 0, 0


def idle_lift(unit, time: float) -> int:
    """Sursaut d'attente d'une unité au repos (0 ou 1), décalé d'une unité à l'autre."""
    return int((time + unit.id * 0.83) % _IDLE_PERIOD < _IDLE_HOP)


def _style(unit) -> Style:
    return STYLES.get(unit.unit_type.name, _DEFAULT_STYLE)


def _bump(p: float) -> float:
    """Cloche de 0 à 0 en passant par 1."""
    return math.sin(math.pi * min(1.0, max(0.0, p)))


def _direction(a: Place, b: Place) -> int:
    return -1 if b.x < a.x else 1


def _heading(a: Place, b: Place) -> float:
    """Angle d'une image pointant vers le haut pour qu'elle pointe de a vers b."""
    return math.degrees(math.atan2(a.x - b.x, a.y - b.y))


# --- Mouvements ---


def _walk(places, waters, style: Style, duration: float, slot: float):
    """Trajet de tuile en tuile, à la démarche du type d'unité."""
    segments = len(places) - 1
    hops = max(1, min(round(segments * style.hops), int(duration / _HOP_TIME)))
    forward = _direction(places[0], places[-1])

    def pose(p):
        along = p * segments
        i = min(int(along), segments - 1)
        here, there = places[i], places[i + 1]
        gait = _SWIM if waters[i + 1] and style.gait != "sail" else style
        direction = _direction(here, there)
        phase = p * hops % 1 if p < 1 else 1
        side = -1 if int(p * hops) % 2 else 1
        air = _bump(phase)
        angle = gait.tilt * air * side
        if gait.gait == "gallop":
            angle = gait.tilt * math.cos(math.pi * phase) * direction * (1 if 0 < p < 1 else 0)
        elif gait.gait == "roll":
            angle = -360 * p * segments * forward
        elif gait.gait == "sail":
            angle = gait.tilt * math.sin(2 * math.pi * p * segments)
        return Pose(
            here.toward(there, along - i),
            lift=gait.height * air,
            squash=gait.squash * (abs(math.cos(math.pi * phase)) ** 3 - 0.6 * air),
            angle=angle,
            flip=style.facing * direction < 0,
            slot=slot * (1 - p),
            arrival=p,
        )

    return pose


def _fly(start: Place, end: Place, slot: float, looping: bool):
    """Vol en ligne droite, avec un looping pour les longs trajets."""
    heading = _heading(start, end)

    def pose(p):
        eased = p * p * (3 - 2 * p)
        turn = min(1.0, p / 0.15, (1 - p) / 0.15)  # l'image au repos pointe vers le haut
        spin = 360 * min(1.0, max(0.0, (p - 0.35) / 0.3)) if looping else 12 * math.sin(p * 12)
        return Pose(
            start.toward(end, eased), lift=_FLIGHT_LIFT * _bump(p) ** 0.6,
            angle=heading * turn + spin, scale=1 + 0.25 * _bump(p),
            slot=slot * (1 - p), arrival=p,
        )

    return pose


def _lunge(home: Place, target: Place, style: Style):
    """Prise d'élan, bond sur la cible, retour."""
    direction = _direction(home, target)
    flip = style.facing * direction < 0

    def pose(p):
        if p < 0.36:
            back = _bump(p / 0.72)
            return Pose(home.toward(target, -0.16 * back), squash=0.35 * back,
                        angle=14 * direction * back, flip=flip)
        if p < _LUNGE_IMPACT:
            q = (p - 0.36) / (_LUNGE_IMPACT - 0.36)
            return Pose(home.toward(target, -0.16 + (_LUNGE_REACH + 0.16) * q * q),
                        lift=7 * _bump(q), squash=-0.25 * _bump(q), angle=-24 * direction * q,
                        flip=flip)
        q = (p - _LUNGE_IMPACT) / (1 - _LUNGE_IMPACT)
        return Pose(home.toward(target, _LUNGE_REACH * (1 - q)), lift=5 * _bump(q),
                    squash=0.3 * (1 - q) ** 3, angle=-24 * direction * (1 - q) ** 2, flip=flip)

    return pose


def _shoot(home: Place, target: Place, style: Style):
    """L'unité se tasse, tire et recule sous le choc."""
    direction = _direction(home, target)
    flip = style.facing * direction < 0
    heavy = style.weapon == "ball"
    recoil = 8 if heavy else 4

    def pose(p):
        if p < _SHOT_FIRE:
            q = p / _SHOT_FIRE
            return Pose(home, squash=0.35 * q, angle=8 * direction * q, flip=flip)
        q = (p - _SHOT_FIRE) / (1 - _SHOT_FIRE)
        kick = (1 - q) ** 2 * min(1.0, q * 6)
        return Pose(home._replace(dx=home.dx - direction * recoil * kick),
                    lift=(6 if heavy else 2) * _bump(q), squash=-0.25 * kick,
                    angle=(26 if heavy else 10) * direction * kick, flip=flip)

    return pose


def _swoop(home: Place, target: Place):
    """Aller-retour en piqué au-dessus de la cible."""
    there, back = _heading(home, target), _heading(target, home)

    def pose(p):
        out = _bump(p)
        turn = min(1.0, max(0.0, (p - 0.42) / 0.16))
        settle = min(1.0, p / 0.1, (1 - p) / 0.1)
        return Pose(home.toward(target, out), lift=_FLIGHT_LIFT * min(1.0, out * 2),
                    angle=(there + ((back - there) % 360) * turn) * settle, scale=1 + 0.25 * out)

    return pose


def _hit(home: Place, push: int):
    """Secousse, écrasement et éclair blanc."""

    def pose(p):
        left = 1 - p
        return Pose(home, sway=(4 * math.sin(p * 26) + 3 * push * _bump(p)) * left,
                    squash=0.45 * left * abs(math.cos(p * 9)), angle=-14 * push * left * _bump(p),
                    flash=p < 0.25)

    return pose


def _spin_away(home: Place, push: int):
    """L'unité s'envole en vrille."""

    def pose(p):
        return Pose(home, sway=22 * push * p, lift=34 * _bump(p * 0.8), angle=-900 * push * p,
                    scale=1 - 0.5 * p, alpha=min(1.0, (1 - p) * 3), grounded=False)

    return pose


def _flatten(home: Place, push: int):
    """L'unité s'aplatit comme une crêpe."""

    def pose(p):
        squash = -0.3 * _bump(p * 5) if p < 0.2 else min(0.8, (p - 0.2) * 7)
        return Pose(home, squash=squash, alpha=min(1.0, (1 - p) * 3), grounded=False)

    return pose


def _sink(home: Place, push: int):
    """L'unité pique du nez et disparaît sous l'eau."""

    def pose(p):
        return Pose(home, lift=4 * _bump(p * 3) - 6 * p, angle=-75 * push * min(1.0, p * 1.4),
                    scale=1 - 0.45 * p, alpha=min(1.0, (1 - p) * 2.5), grounded=False)

    return pose


def _crash(home: Place, push: int):
    """L'avion tombe en tournoyant."""

    def pose(p):
        return Pose(home, sway=8 * math.sin(p * 14), lift=20 * (1 - p) * min(1.0, p * 8),
                    angle=-1080 * push * p, scale=1.25 - 0.75 * p, grounded=False,
                    alpha=min(1.0, (1 - p) * 6))

    return pose


def _pop(home: Place):
    """L'unité jaillit du sol en dépassant un peu sa taille."""

    def pose(p):
        scale = 1 + math.exp(-5 * p) * -math.cos(p * 11) if p < 1 else 1
        return Pose(home, scale=max(0.12, scale), squash=-0.35 * _bump(p * 1.8),
                    lift=5 * _bump(p * 1.4), grounded=p > 0.3)

    return pose


def _settle_in(home: Place):
    """Le colon saute de joie et se change en ville."""

    def pose(p):
        return Pose(home, lift=26 * _bump(p * 0.75), angle=720 * p, scale=1 - 0.6 * p * p,
                    alpha=min(1.0, (1 - p) * 4), grounded=False)

    return pose


def _farewell(home: Place):
    """Un saut d'adieu, puis l'unité s'éloigne et s'efface."""

    def pose(p):
        if p < 0.4:
            return Pose(home, lift=9 * _bump(p / 0.4), angle=10 * math.sin(p * 5 * math.pi))
        q = (p - 0.4) / 0.6
        return Pose(home, sway=16 * q, lift=4 * abs(math.sin(q * 3 * math.pi)),
                    scale=1 - 0.4 * q, alpha=min(1.0, (1 - q) * 2), grounded=False)

    return pose


def _gather(home: Place, center: Place):
    """L'unité rejoint les rangs d'une phalange en deux bonds."""

    def pose(p):
        return Pose(home.toward(center, p * p * (3 - 2 * p)), lift=6 * abs(math.sin(p * 2 * math.pi)),
                    alpha=min(1.0, (1 - p) * 5), grounded=False)

    return pose


def _cheer(home: Place):
    """Deux bonds de victoire."""

    def pose(p):
        phase = p * 2 % 1
        return Pose(home, lift=10 * _bump(phase), squash=0.25 - 0.5 * _bump(phase) if p < 1 else 0,
                    angle=12 * math.sin(p * 4 * math.pi))

    return pose


# --- Réglage mémorisé ---


def read_enabled(path) -> bool:
    """Animations actives, sauf si le joueur les a coupées. Sert aussi à la minicarte."""
    try:
        return path.read_text(encoding="utf-8").strip() != "0"
    except (OSError, ValueError):
        return True


def write_enabled(path, enabled: bool) -> None:
    """Mémorise la coupure ; sans fichier, le réglage est actif."""
    try:
        if enabled:
            path.unlink(missing_ok=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("0", encoding="utf-8")
    except OSError as error:
        print(f"Réglage d'affichage appliqué sans sauvegarde : {error}")


# --- Chef d'orchestre ---


class Animator:
    """Joue les actions du moteur, en simultané d'une unité à l'autre."""

    def __init__(self):
        self.enabled = True
        self.on_sound = None  # appelée avec le nom d'un son et son atténuation, à l'instant voulu
        self.slots = {}  # unité -> décalage dans sa pile à la dernière image
        self._leavers = set()  # unités dont la sortie est déjà réglée : fondation, démobilisation
        self._random = random.Random(0)  # à part : ne jamais toucher aux tirages du jeu
        self.clear()

    def clear(self) -> None:
        """Oublie tout : nouvelle partie, changement de joueur ou de point de vue."""
        self.actors = {}
        self.effects = []
        self.cues = []  # sons à venir : (instant, nom, atténuation)
        self.now = 0.0
        self.rate = 1.0
        self._tiles = {}  # tuile -> instant où son ancien occupant la libère
        self.slots.clear()

    @property
    def active(self) -> bool:
        return bool(self.actors or self.effects)

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        self.clear()

    def update(self, dt: float) -> None:
        """Avance le temps et retire ce qui est terminé."""
        if not (self.active or self.cues):
            return
        self.now += dt * self.rate
        now = self.now
        self._play_cues(now)
        self.actors = {u: actor for u, actor in self.actors.items() if actor.end > now}
        self.effects = [e for e in self.effects if e.start + e.duration > now]
        if not (self.active or self.cues):
            self.now, self.rate = 0.0, 1.0
            self._tiles.clear()

    def hit_at(self, unit) -> float:
        """Instant où le dernier coup reçu par l'unité porte à l'écran."""
        actor = self.actors.get(unit)
        return actor.hit_at if actor else 0.0

    def time_to_hit(self, unit) -> float:
        """Secondes avant que le dernier coup reçu par l'unité ne porte à l'écran."""
        return self.seconds_until(self.hit_at(unit))

    def seconds_until(self, instant: float) -> float:
        """Secondes avant un instant de la ligne de temps, à l'allure actuelle."""
        return max(0.0, instant - self.now) / self.rate

    def play(self, state, action) -> None:
        """Met en scène une action du moteur, si le joueur courant peut la voir.

        Sans animations, seuls ses sons sont gardés.
        """
        if not self.enabled and self.on_sound is None:
            return
        if not (self.active or self.cues):
            self.now, self.rate = 0.0, 1.0
            self._tiles.clear()
        self._scenes[type(action)](self, state, action)
        if not self.enabled:
            self.actors, self.effects = {}, []
            self._tiles.clear()
            return
        backlog = max((actor.end for actor in self.actors.values()), default=0.0) - self.now
        self.rate = max(self.rate, backlog / MAX_BACKLOG)

    def _play_cues(self, now: float) -> None:
        """Fait entendre les sons dont l'instant est venu."""
        due = [cue for cue in self.cues if cue[0] <= now]
        if due:
            self.cues = [cue for cue in self.cues if cue[0] > now]
            for _, name, gain in sorted(due):
                self.on_sound(name, gain)

    # --- Construction ---

    def _sound(self, name: str, at: float, own: bool = True) -> None:
        """Prévoit un son à un instant de la ligne de temps."""
        if self.on_sound is not None:
            self.cues.append((at, name, 1.0 if own else _FOREIGN_GAIN))

    @staticmethod
    def _sees(state, unit) -> bool:
        return unit.owner == state.current_player or is_tile_visible(state, unit.tile_id)

    @staticmethod
    def _place(state, tile_id: int) -> Place:
        """Point où le rendu dessine une unité seule sur cette tuile."""
        tile = state.map.tiles[tile_id]
        is_city = any(city.center_tile_id == tile_id for city in state.cities)
        return Place(*tile.center, *unit_shift(tile, is_city))

    def _free_at(self, unit) -> float:
        actor = self.actors.get(unit)
        return max(self.now, actor.end) if actor else self.now

    def _add_clip(self, unit, start, duration, pose, hp_before=None, hp=None,
                  appears=False) -> Clip:
        """Ajoute un mouvement à la suite de ceux de l'unité, au plus tôt à `start`.

        Les points de vie affichés sont par défaut ceux de l'unité, avant comme pendant.
        """
        actor = self.actors.setdefault(unit, Actor(unit))
        hp = unit.hp if hp is None else hp
        clip = Clip(max(start, actor.end), duration, pose, hp if hp_before is None else hp_before,
                    hp, appears)
        actor.clips.append(clip)
        return clip

    def _add_effect(self, image, start, duration, spot, color=(255, 255, 255)) -> None:
        if len(self.effects) < MAX_EFFECTS:
            self.effects.append(Effect(image, start, duration, spot, color))

    def _burst(self, image, start, place, colors, count, speed=30, gravity=90, duration=0.45,
               spread=(0, 2 * math.pi)) -> None:
        """Gerbe de petits morceaux."""
        rng = self._random
        for i in range(count):
            angle = rng.uniform(*spread)
            force = speed * rng.uniform(0.6, 1.2)
            vx, vy, spin = force * math.cos(angle), -force * math.sin(angle), rng.uniform(-400, 400)

            def spot(p, vx=vx, vy=vy, spin=spin):
                t = p * duration
                return Spot(
                    place._replace(dx=place.dx + vx * t,
                                   dy=place.dy + vy * t + gravity * t * t / 2),
                    angle=0 if image == "puff" else spin * t,
                    scale=1 - 0.6 * p, alpha=min(1.0, (1 - p) * 2),
                )

            self._add_effect(image, start, duration, spot, colors[i % len(colors)])

    def _word(self, text, start, place, color, duration=0.55) -> None:
        """Onomatopée qui gonfle, tremble et s'efface."""
        tilt = self._random.choice((-10, 10))

        def spot(p):
            return Spot(place._replace(dy=place.dy - 23 - 5 * p), angle=tilt,
                        scale=min(0.875, 0.375 + p * 4), alpha=min(1.0, (1 - p) * 3))

        self._add_effect("!" + text, start, duration, spot, color)

    def _stars(self, start, place) -> None:
        """Étoiles qui tournent au-dessus d'une unité sonnée."""
        for i in range(3):
            def spot(p, turn=i * 2 * math.pi / 3):
                angle = turn + p * 9
                return Spot(
                    place._replace(dx=place.dx + 9 * math.cos(angle),
                                   dy=place.dy - 11 + 3 * math.sin(angle)),
                    alpha=min(1.0, (1 - p) * 4),
                )

            self._add_effect("star", start, 0.65, spot, _YELLOW)

    # --- Arrivée, déplacement ---

    def _spawn(self, state, action) -> None:
        unit = action.unit
        if not self._sees(state, unit):
            return
        place = self._place(state, unit.tile_id)
        clip = self._add_clip(unit, self._tiles.get(unit.tile_id, 0.0), _POP_TIME, _pop(place),
                              appears=True)
        self._burst("puff", clip.start, place._replace(dy=place.dy + 6), (_DUST,), 6,
                    speed=34, gravity=0, spread=(-0.3, math.pi + 0.3))
        if unit.owner == state.current_player:
            self._sound("recruit", clip.start)

    def _move(self, state, action) -> None:
        unit, origin, target = action.unit, action.origin, action.unit.tile_id
        path = action.path or (origin, target)
        own = unit.owner == state.current_player
        ends = [own or is_tile_visible(state, tile_id) for tile_id in (origin, target)]
        start = max(self._free_at(unit), self._tiles.get(target, 0.0))
        if any(ends):
            slot = self.slots.get(unit, 0)
            if unit.FLY:
                self._fly_over(state, unit, origin, target, own, start, slot)
            else:
                self._walk_along(state, unit, path, own, start, slot)
            self._tiles[origin] = start + 0.1
    def _capture(self, state, action: CityCaptured) -> None:
        """Fête la prise d'une ville, à sa place."""
        unit = action.unit
        own = unit.owner == state.current_player
        if not (own or is_tile_visible(state, unit.tile_id)):
            return
        start = max(self._free_at(unit), self._tiles.get(unit.tile_id, 0.0))
        place = self._place(state, unit.tile_id)
        clip = self._add_clip(unit, start, _CHEER_TIME, _cheer(place))
        self._burst("confetti", clip.start, place, _CONFETTI, 16, speed=65, duration=0.8,
                    spread=(0.4, math.pi - 0.4))
        if own:
            self._sound("capture", clip.start)

    def _walk_along(self, state, unit, path, own, start, slot) -> None:
        origin, target = path[0], path[-1]
        style = _style(unit)
        for run in _visible_runs(path, lambda t: own or is_tile_visible(state, t)):
            places = [self._place(state, t) for t in run]
            if len(run) == 1:
                if run[0] == target:  # l'ennemi sort du brouillard
                    self._add_clip(unit, start, _POP_TIME, _pop(places[0]), appears=True)
                continue
            waters = [state.map.tiles[t].is_water() for t in run]
            shortest, longest = _WALK_TIME
            duration = min(longest, max(shortest, style.step * (len(run) - 1)))
            clip = self._add_clip(unit, start, duration,
                                  _walk(places, waters, style, duration, slot),
                                  appears=run[0] != origin)
            for i, place in enumerate(places[1:], 1):
                trail = "splash" if waters[i] else style.trail
                at = clip.start + duration * i / (len(run) - 1)
                self._trail(trail, at, place)
                if i <= _MAX_STEPS:
                    self._sound("splash" if waters[i] else _GAIT_SOUNDS[style.gait], at, own)

    def _trail(self, trail, start, place) -> None:
        """Trace laissée à chaque pas."""
        foot = place._replace(dy=place.dy + 6)
        upward = (0.3, math.pi - 0.3)
        if trail == "splash":
            self._burst("drop", start, foot, (_SPLASH,), 3, speed=38, duration=0.35, spread=upward)
        elif trail is not None:
            color = _SMOKE if trail == "smoke" else _DUST
            self._burst("puff", start, foot, (color,), 2, speed=14, gravity=-10, duration=0.35)

    def _fly_over(self, state, unit, origin, target, own, start, slot) -> None:
        begin, end = self._place(state, origin), self._place(state, target)
        parts = [(0.0, 1.0)] if own else _visible_parts(state, begin, end)
        for first, last in parts:
            if last == first == 0:
                continue
            a, b = begin.toward(end, first), begin.toward(end, last)
            distance = math.hypot(b.x - a.x, b.y - a.y)
            if distance < 1:
                self._add_clip(unit, start, _POP_TIME, _pop(end), appears=True)
                continue
            duration = min(_WALK_TIME[1], max(0.3, distance * 0.02))
            clip = self._add_clip(unit, start, duration,
                                  _fly(a, b, slot, looping=distance > 22), appears=first > 0)
            self._sound("flight", clip.start, own)

    # --- Combat ---

    def _attack(self, state, action) -> None:
        attacker, defender = action.attacker, action.defender
        seen = self._sees(state, attacker), self._sees(state, defender)
        hits = [(defender, action.damage)]
        hits += [(unit, damage) for unit, damage, _ in action.splash if self._sees(state, unit)]
        # La barre de vie de l'attaquant ne doit pas annoncer la riposte, encore à venir
        end = self._strike(state, attacker, attacker.hp + action.counter_damage, hits, seen)
        if action.counter_damage > 0:
            self._strike(state, defender, defender.hp, [(attacker, action.counter_damage)],
                         seen[::-1], end + _REPLY_DELAY)

    def _strike(self, state, striker, striker_hp, hits, seen, start=0.0) -> float:
        """Coup porté par une unité, et ses effets sur ses victimes. Retourne l'instant de fin.

        Args:
            hits: [(victime, dégâts)], la cible principale en premier
            striker_hp: points de vie à afficher pour l'auteur du coup
            seen: visibilité de l'auteur du coup, puis de sa cible
        """
        victim = hits[0][0]
        striker_seen, victim_seen = seen
        style = _style(striker)
        start = max(start, self._free_at(striker), self._free_at(victim))
        home, target = self._place(state, striker.tile_id), self._place(state, victim.tile_id)
        push = _direction(home, target) if striker_seen else 1
        if striker_seen and victim_seen and style.weapon == "bomb" and (
            striker.owner != state.current_player
        ):
            striker_seen = _visible_parts(state, home, target) == [(0.0, 1.0)]

        impact = start
        if striker_seen and victim_seen:
            if style.weapon == "lunge":
                moves = _LUNGE_TIME, _lunge(home, target, style)
                impact = start + _LUNGE_TIME * _LUNGE_IMPACT
            elif style.weapon == "bomb":
                moves = _SWOOP_TIME, _swoop(home, target)
                impact = self._shot("bomb", start + _SWOOP_TIME * _SWOOP_DROP,
                                    target._replace(dy=target.dy - _FLIGHT_LIFT), target)
            else:
                moves = _SHOT_TIME, _shoot(home, target, style)
                fire = start + _SHOT_TIME * _SHOT_FIRE
                impact = self._shot(style.weapon, fire, home, target)
                if style.weapon == "ball":
                    self._burst("puff", fire, home.toward(target, 0.25), (_SMOKE,), 5, gravity=-20)
            self._add_clip(striker, start, *moves, hp=striker_hp)
        elif victim_seen and style.weapon != "lunge":
            impact = self._shot(style.weapon, start,
                                target._replace(dy=target.dy - _SKY), target)

        for unit, damage in hits:
            if unit is not victim or victim_seen:
                self._suffer(state, unit, damage, impact, push, main=unit is victim)
        if victim_seen:
            self._sound(_IMPACT_SOUNDS[style.weapon], impact)
            loud = style.weapon in ("ball", "bomb")
            self._word("BOUM" if loud else "TOC" if style.weapon == "arrow" else "PAF", impact,
                       target, _ORANGE if loud else _YELLOW)
            if loud:
                self._burst("puff", impact, target, (_ORANGE, _YELLOW, _SMOKE), 10, speed=55,
                            gravity=-10)
        return max(impact + _HIT_TIME, start + _LUNGE_TIME) if any(seen) else start

    def _shot(self, image, start, origin, target) -> float:
        """Projectile en cloche. Retourne l'instant de l'impact."""
        distance = math.hypot(target.x - origin.x, target.y - origin.y)
        shortest, longest = _FLIGHT_TIME
        duration = min(longest, shortest + distance * 0.012)
        arc = min(26, distance * 2)

        def at(p):
            place = origin.toward(target, p)
            return place._replace(dy=place.dy - arc * _bump(p))

        def screen(place):  # une cellule vaut quatre pixels de l'image du monde
            return Place(place.x + place.dx / 4, place.y + place.dy / 4)

        def spot(p):
            q = min(p, 0.95)
            angle = _heading(screen(at(q)), screen(at(q + 0.05)))
            return Spot(at(p), angle=angle if image != "ball" else 0)

        self._add_effect(image, start, duration, spot)
        self._sound(_SHOT_SOUNDS[image], start)
        return start + duration

    def _suffer(self, state, unit, damage, impact, push, main) -> None:
        """Coup reçu, au plus tôt à l'impact."""
        place = self._place(state, unit.tile_id)
        clip = self._add_clip(unit, impact, _HIT_TIME, _hit(place, push), unit.hp + damage)
        self.actors[unit].hit_at = clip.start
        if main:
            self._burst("star", clip.start, place, (_YELLOW, (255, 255, 255)), 5, speed=60)
        if unit.hp > 0:
            self._stars(clip.start + 0.08, place)

    # --- Disparitions ---

    def _remove(self, state, action) -> None:
        unit = action.unit
        if unit in self._leavers:
            self._leavers.remove(unit)
            return
        actor = self.actors.get(unit)
        if not self._sees(state, unit):
            return
        place = self._place(state, unit.tile_id)
        push = 1 if unit.id % 2 else -1
        if unit.unit_type.name == "PLANE":
            exit_ = _crash
        elif state.map.tiles[unit.tile_id].is_water():
            exit_ = _sink
        else:
            exit_ = (_spin_away, _flatten)[unit.id // 2 % 2]
        start = self.now
        if actor is not None:
            start = max(start, actor.hit_at + _DEATH_DELAY)
            if actor.hit_at >= actor.clips[-1].start:  # la sortie interrompt la secousse
                last = actor.clips[-1]
                actor.clips[-1] = _cut(last, max(0.01, start - last.start))
        clip = self._leave(unit, start, _DEATH_TIME, exit_(place, push))
        self._sound({_crash: "crash", _sink: "sink"}.get(exit_, "death"), clip.start)
        if exit_ is _sink:
            self._burst("drop", clip.start + 0.1, place, (_SPLASH,), 8, speed=60,
                        spread=(0.4, math.pi - 0.4))
        else:
            late = _DEATH_TIME * (0.85 if exit_ is _crash else 0.3)
            self._burst("puff", clip.start + late, place._replace(dy=place.dy + 5), (_DUST,), 5,
                        speed=26, gravity=0)

        def haunt(p):
            return Spot(place._replace(dx=place.dx + 4 * math.sin(p * 11),
                                       dy=place.dy - 4 - 24 * p),
                        scale=min(1.0, 0.3 + p * 4), alpha=min(0.9, (1 - p) * 2))

        self._add_effect("ghost", clip.start + _DEATH_TIME * 0.4, _GHOST_TIME, haunt)

    def _found(self, state, action) -> None:
        unit = action.unit
        if not self._sees(state, unit):
            return
        self._leavers.add(unit)
        place = Place(*state.map.tiles[unit.tile_id].center)
        clip = self._leave(unit, self.now, _FOUND_TIME, _settle_in(place))
        end = clip.end - 0.1
        self._burst("puff", end, place, (_DUST, (255, 255, 255)), 8, speed=45, gravity=0)
        self._burst("confetti", end, place, _CONFETTI, 18, speed=75, duration=0.8,
                    spread=(0.3, math.pi - 0.3))
        if unit.owner == state.current_player:
            self._sound("found", clip.start)

    def _disband(self, state, action) -> None:
        unit = action.unit
        if not self._sees(state, unit):
            return
        self._leavers.add(unit)
        place = self._place(state, unit.tile_id)
        clip = self._leave(unit, self._free_at(unit), _FAREWELL_TIME, _farewell(place))
        self._burst("puff", clip.end - 0.3, place._replace(dx=place.dx + 14, dy=place.dy + 6),
                    (_DUST,), 4, speed=16, gravity=-10)
        if unit.owner == state.current_player:
            self._sound("tumble", clip.start)

    def _assemble(self, state, action) -> None:
        """Les soldats se rejoignent ; la phalange surgit ensuite sur leur tuile."""
        center = self._place(state, action.soldiers[0].tile_id)
        for unit in action.soldiers:
            if self._sees(state, unit):
                self._leavers.add(unit)
                self._leave(unit, self._free_at(unit), _GATHER_TIME,
                            _gather(self._place(state, unit.tile_id), center))
        self._tiles[action.soldiers[0].tile_id] = self.now + _GATHER_TIME * 0.8

    def _heal(self, state, action) -> None:
        """PV rendus au-dessus de chaque blessé, tous à la fois."""
        for unit, amount in action.healed:
            if self._sees(state, unit):
                place = self._place(state, unit.tile_id)
                self._word(f"+{math.ceil(amount)}", self._free_at(unit),
                           place._replace(dy=place.dy + 9), _HEAL, _HEAL_TIME)  # sous le nom de la ville

    def _leave(self, unit, start, duration, pose) -> Clip:
        """Dernier mouvement d'une unité qui n'est déjà plus en jeu."""
        clip = self._add_clip(unit, start, duration, pose)
        actor = self.actors[unit]
        actor.gone, actor.slot = True, self.slots.get(unit, 0)
        self._tiles[unit.tile_id] = clip.start + 0.15
        return clip

    def _ruin(self, state, action: RuinExplored) -> None:
        """Le son d'une trouvaille, pour le seul joueur qui fouille."""
        if action.owner == state.current_player:
            arrived = max((actor.end for actor in self.actors.values()), default=self.now)
            self._sound(_RUIN_SOUNDS.get(action.kind, "found"), arrived)

    _scenes = {
        UnitSpawned: _spawn,
        UnitMoved: _move,
        CityCaptured: _capture,
        UnitAttacked: _attack,
        CityFounded: _found,
        UnitDisbanded: _disband,
        SoldiersGathered: _assemble,
        UnitsHealed: _heal,
        UnitRemoved: _remove,
        RuinExplored: _ruin,
    }


def _cut(clip: Clip, duration: float) -> Clip:
    """Même mouvement interrompu avant sa fin."""
    part = duration / clip.duration
    return clip._replace(duration=duration, pose=lambda p, pose=clip.pose: pose(p * part))


def _visible_runs(path, is_visible) -> list:
    """Suites de tuiles visibles consécutives d'un trajet."""
    runs, run = [], []
    for tile_id in path:
        if is_visible(tile_id):
            run.append(tile_id)
        elif run:
            runs.append(run)
            run = []
    return runs + [run] if run else runs


def _visible_parts(state, start: Place, end: Place) -> list:
    """Portions visibles (début, fin) d'une ligne droite, une par passage hors du brouillard."""
    grid = state.map.grid
    steps = max(1, math.ceil(math.hypot(end.x - start.x, end.y - start.y)))
    parts = []
    for i in range(steps + 1):
        point = start.toward(end, i / steps)
        tile_id = grid[int(point.y)][int(point.x)]
        if not is_tile_visible(state, tile_id):
            continue
        if parts and parts[-1][1] == (i - 1) / steps:
            parts[-1] = (parts[-1][0], i / steps)
        else:
            parts.append((i / steps, i / steps))
    return parts
