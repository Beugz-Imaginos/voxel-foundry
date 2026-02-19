"""Typed action objects produced by the LLM brain and consumed by the bot tick loop."""

from dataclasses import dataclass


@dataclass
class ChatAction:
    message: str


@dataclass
class MoveToAction:
    x: float
    y: float
    z: float


@dataclass
class MoveToPlayerAction:
    player_name: str


@dataclass
class PlaceBlockAction:
    x: int
    y: int
    z: int
    block_type: int


@dataclass
class BreakBlockAction:
    x: int
    y: int
    z: int


@dataclass
class BuildStructureAction:
    structure_name: str
    x: int
    y: int
    z: int


@dataclass
class CreativeBuildAction:
    description: str   # ex: "un phare en pierre avec une lanterne"
    x: int
    y: int
    z: int


@dataclass
class WaitAction:
    duration: float


@dataclass
class ShootAction:
    target_type: str   # "player" | "creature"
    target_name: str   # player name or creature id
    charge: float = 0.0


@dataclass
class CommandCreaturesAction:
    command: str          # "encircle" | "follow" | "move_to" | "scatter"
    target: str           # player name or "x,y,z" coords
    radius: float = 15.0  # selection radius around bot
    params: dict = None    # e.g. {"radius": 4} for encircle
