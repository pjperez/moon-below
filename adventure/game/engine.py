"""Deterministic Moon Below transition system.

The narrator never decides facts in this module.  Every authoritative value is
packed into the documented 16-byte state; temporary values exist only for one
transition and its nine-token narration description.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from enum import IntEnum, IntFlag
from typing import Iterable


class Room(IntEnum):
    FLOODED_CELLAR = 0
    PUMP_GALLERY = 1
    OSSUARY = 2
    SERVICE_STAIR = 3
    WEST_HALL = 4
    STAR_ARCHIVE = 5
    LENS_WORKSHOP = 6
    RELIQUARY = 7
    RAIN_COURT = 8
    CLOCKWORK_CHAMBER = 9
    OWL_ROOST = 10
    OBSERVATORY_DOME = 11
    MOON_SHAFT = 12
    MOON_GATE = 13


class Item(IntFlag):
    LAMP = 1 << 0
    OIL = 1 << 1
    CRANK = 1 << 2
    MOON_KEY = 1 << 3
    FORK = 1 << 4
    MIRROR = 1 << 5
    PRISM = 1 << 6
    FEATHER = 1 << 7


class Knowledge(IntFlag):
    ECHO = 1 << 0
    CHART = 1 << 1
    BIND = 1 << 2
    TURN = 1 << 3
    BREAK = 1 << 4
    WARDEN_RULE = 1 << 5


class FlagA(IntFlag):
    PUMP_PRIMED = 1 << 0
    PUMP_DRAINED = 1 << 1
    RELIQUARY_OPEN = 1 << 2
    VEIN_OPEN = 1 << 3
    HATCH_OPEN = 1 << 4
    LENS_ALIGNED = 1 << 5
    KEY_PURIFIED = 1 << 6
    RAIN_CLEANSED = 1 << 7


class FlagB(IntFlag):
    BELL_SPENT = 1 << 0
    CLOCKWORK_PRIMED = 1 << 1
    OIL_SPENT = 1 << 2
    HIDE_CELLAR_SPENT = 1 << 3
    HIDE_STAIR_SPENT = 1 << 4
    HIDE_HALL_SPENT = 1 << 5
    HIDE_WORKSHOP_SPENT = 1 << 6
    UNKNOWN_RUNE_TOUCHED = 1 << 7


class CrankMode(IntEnum):
    UNCOMMITTED = 0
    PUMP = 1
    CLOCKWORK = 2


class MirrorMode(IntEnum):
    RELIQUARY = 0
    CARRIED = 1
    INSTALLED = 2
    SCARRED = 3


class PrismMode(IntEnum):
    WORKSHOP = 0
    CARRIED = 1
    INSTALLED = 2


class VesperState(IntEnum):
    UNMET = 0
    WARY = 1
    ALLIED = 2
    FLED = 3


class Ending(IntEnum):
    NONE = 0
    FLED_AT_DAWN = 1
    SEALED_MERCY = 2
    OPEN_SKY = 3
    STARLESS_MORNING = 4
    NEW_WARDEN = 5
    TAKEN_BELOW = 6


class Action(IntEnum):
    LOOK = 0
    LISTEN = 1
    HIDE = 2
    WAIT = 3
    TAKE_LAMP = 4
    TOGGLE_LAMP = 5
    REFILL_LAMP = 6
    TAKE_OIL = 7
    TAKE_CRANK = 8
    PRIME_PUMP = 9
    INSTALL_PUMP = 10
    ENTER_CELLAR = 11
    ENTER_PUMP = 12
    ENTER_SLUICE = 13
    ENTER_DRAIN = 14
    ENTER_STAIR = 15
    ENTER_HALL = 16
    ENTER_ARCHIVE = 17
    LEAVE_ARCHIVE = 18
    ENTER_WORKSHOP = 19
    ENTER_GEARS = 20
    ENTER_COURT = 21
    ENTER_ROOST = 22
    ENTER_DOME = 23
    ENTER_SHAFT = 24
    ENTER_OSSUARY = 25
    ENTER_RELIQUARY = 26
    ENTER_GATE = 27
    LEAVE_GATE = 28
    TAKE_FORK = 29
    TAKE_PRISM = 30
    USE_FORK = 31
    RING_BELL = 32
    READ_CHART = 33
    TAKE_KEY = 34
    TAKE_MIRROR = 35
    LEARN_BREAK = 36
    OPEN_VEIN = 37
    PURIFY_KEY = 38
    MOONWASH = 39
    PRIME_GEARS = 40
    INSTALL_GEARS = 41
    SPEAK_VESPER = 42
    TOUCH_VESPER = 43
    INSTALL_PRISM = 44
    INSTALL_MIRROR = 45
    ALIGN_ORRERY = 46
    FORCE_ORRERY = 47
    LEAVE_DAWN = 48
    TOUCH_UNKNOWN = 49
    TOUCH_BIND = 50
    TOUCH_TURN = 51
    TOUCH_SEVER = 52
    TOUCH_CLAIM = 53


class Outcome(IntEnum):
    NONE = 0
    LOOKED = 1
    LISTENED_FAR = 2
    LISTENED_NEAR = 3
    WAITED = 4
    ITEM_TAKEN = 5
    LAMP_LIT = 6
    LAMP_EXTINGUISHED = 7
    LAMP_EMPTY = 8
    LAMP_REFILLED = 9
    MACHINE_PRIMED = 10
    MACHINE_COMMITTED = 11
    ENTERED = 12
    DARK_ENTRY = 13
    FLOODED_CROSSING = 14
    ECHO_LEARNED = 15
    ECHO_OPENED = 16
    ECHO_FAILED = 17
    BELL_RUNG = 18
    CHART_LEARNED = 19
    KEY_TAKEN = 20
    BREAK_LEARNED = 21
    VEIN_OPENED = 22
    KEY_PURIFIED = 23
    VESPER_WARY = 24
    VESPER_ALLIED = 25
    VESPER_WARNED = 26
    VESPER_FLED = 27
    MOONWASHED = 28
    ORRERY_ALIGNED = 29
    ORRERY_FORCED = 30
    OPTIC_INSTALLED = 31
    UNKNOWN_RUNE = 32
    ENDING_FLED = 33
    ENDING_BIND = 34
    ENDING_TURN = 35
    ENDING_SEVER = 36
    ENDING_CLAIM = 37
    CAPTURED = 38
    HIDDEN = 39
    FEATHER_WARD = 40


OUTCOME_SLOT = {
    Outcome.NONE: "WAIT", Outcome.LOOKED: "LOOK", Outcome.LISTENED_FAR: "LISTEN_FAR",
    Outcome.LISTENED_NEAR: "LISTEN_NEAR", Outcome.WAITED: "WAIT", Outcome.ITEM_TAKEN: "ITEM",
    # Ambient rooms deliberately ignore the lamp in slot 1, so collapsing these
    # transitions made lit and extinguished narration indistinguishable.  Slot 7
    # owns exact resolved semantics as required by the narration contract.
    Outcome.LAMP_LIT: "LAMP_LIT",
    Outcome.LAMP_EXTINGUISHED: "LAMP_EXTINGUISHED",
    Outcome.LAMP_EMPTY: "LAMP_EXTINGUISHED",
    Outcome.LAMP_REFILLED: "LAMP_REFILLED", Outcome.MACHINE_PRIMED: "MACHINE",
    Outcome.MACHINE_COMMITTED: "MACHINE", Outcome.ENTERED: "ENTERED",
    Outcome.DARK_ENTRY: "DARK_ENTRY", Outcome.FLOODED_CROSSING: "FLOODED_CROSSING",
    Outcome.ECHO_LEARNED: "ECHO_LEARNED", Outcome.CHART_LEARNED: "CHART_LEARNED",
    Outcome.BREAK_LEARNED: "BREAK_LEARNED", Outcome.ECHO_OPENED: "PUZZLE",
    Outcome.ECHO_FAILED: "PUZZLE", Outcome.VEIN_OPENED: "PUZZLE", Outcome.BELL_RUNG: "BELL",
    Outcome.KEY_TAKEN: "KEY_TAKEN", Outcome.KEY_PURIFIED: "KEY_PURIFIED",
    Outcome.VESPER_WARY: "VESPER_WARY", Outcome.VESPER_ALLIED: "VESPER_ALLIED",
    Outcome.VESPER_WARNED: "VESPER_WARNED", Outcome.VESPER_FLED: "VESPER_FLED",
    Outcome.MOONWASHED: "MOONWASH", Outcome.ORRERY_ALIGNED: "ORRERY_ALIGNED",
    Outcome.ORRERY_FORCED: "ORRERY_FORCED", Outcome.OPTIC_INSTALLED: "OPTIC",
    Outcome.UNKNOWN_RUNE: "UNKNOWN", Outcome.ENDING_FLED: "ENDING_FLED",
    Outcome.ENDING_BIND: "ENDING_BIND", Outcome.ENDING_TURN: "ENDING_TURN",
    Outcome.ENDING_SEVER: "ENDING_SEVER", Outcome.ENDING_CLAIM: "ENDING_CLAIM",
    Outcome.CAPTURED: "CAPTURE", Outcome.HIDDEN: "HIDDEN", Outcome.FEATHER_WARD: "FEATHER",
}


ROOM_IDS = (
    "flooded_cellar", "pump_gallery", "ossuary", "service_stair", "west_hall",
    "star_archive", "lens_workshop", "reliquary", "rain_court",
    "clockwork_chamber", "owl_roost", "observatory_dome", "moon_shaft", "moon_gate",
)
ROOM_AMBIENT = (False, False, False, False, False, False, False, False, True, False, True, True, False, True)
ROOM_SAFE = (False, False, False, False, False, True, False, True, False, False, True, False, False, True)

# Threat node order is locked by world.json.
ROOM_TO_THREAT = (0, 1, 2, 3, 4, 255, 5, 255, 6, 7, 255, 8, 9, 255)
THREAT_TO_ROOM = (0, 1, 2, 3, 4, 6, 8, 9, 11, 12)
THREAT_GRAPH = (
    (1, 2), (0, 3), (0,), (1, 4), (3, 5, 6),
    (4, 7), (4, 7), (5, 6, 8), (7, 9), (8,),
)
PATROL = (8, 7, 5, 4, 3, 1, 0, 2, 0, 1, 3, 4, 6, 7)


def _all_pairs() -> tuple[tuple[tuple[int, ...], ...], tuple[tuple[int, ...], ...]]:
    distances: list[tuple[int, ...]] = []
    for source in range(10):
        row = [255] * 10
        row[source] = 0
        queue = deque([source])
        while queue:
            current = queue.popleft()
            for neighbor in THREAT_GRAPH[current]:
                if row[neighbor] == 255:
                    row[neighbor] = row[current] + 1
                    queue.append(neighbor)
        distances.append(tuple(row))
    hops: list[tuple[int, ...]] = []
    for source in range(10):
        row = []
        for target in range(10):
            if source == target:
                row.append(source)
            else:
                row.append(min(THREAT_GRAPH[source], key=lambda node: (distances[node][target], node)))
        hops.append(tuple(row))
    return tuple(distances), tuple(hops)


THREAT_DISTANCE, THREAT_NEXT_HOP = _all_pairs()

HIDE_FLAGS = {
    Room.FLOODED_CELLAR: FlagB.HIDE_CELLAR_SPENT,
    Room.SERVICE_STAIR: FlagB.HIDE_STAIR_SPENT,
    Room.WEST_HALL: FlagB.HIDE_HALL_SPENT,
    Room.LENS_WORKSHOP: FlagB.HIDE_WORKSHOP_SPENT,
}

MOVES = {
    (Room.FLOODED_CELLAR, Action.ENTER_PUMP): Room.PUMP_GALLERY,
    (Room.FLOODED_CELLAR, Action.ENTER_SLUICE): Room.OSSUARY,
    (Room.PUMP_GALLERY, Action.ENTER_CELLAR): Room.FLOODED_CELLAR,
    (Room.PUMP_GALLERY, Action.ENTER_STAIR): Room.SERVICE_STAIR,
    (Room.PUMP_GALLERY, Action.ENTER_DRAIN): Room.OSSUARY,
    (Room.OSSUARY, Action.ENTER_SLUICE): Room.FLOODED_CELLAR,
    (Room.OSSUARY, Action.ENTER_DRAIN): Room.PUMP_GALLERY,
    (Room.OSSUARY, Action.ENTER_RELIQUARY): Room.RELIQUARY,
    (Room.SERVICE_STAIR, Action.ENTER_PUMP): Room.PUMP_GALLERY,
    (Room.SERVICE_STAIR, Action.ENTER_HALL): Room.WEST_HALL,
    (Room.WEST_HALL, Action.ENTER_STAIR): Room.SERVICE_STAIR,
    (Room.WEST_HALL, Action.ENTER_ARCHIVE): Room.STAR_ARCHIVE,
    (Room.WEST_HALL, Action.ENTER_WORKSHOP): Room.LENS_WORKSHOP,
    (Room.WEST_HALL, Action.ENTER_COURT): Room.RAIN_COURT,
    (Room.STAR_ARCHIVE, Action.LEAVE_ARCHIVE): Room.WEST_HALL,
    (Room.LENS_WORKSHOP, Action.ENTER_HALL): Room.WEST_HALL,
    (Room.LENS_WORKSHOP, Action.ENTER_GEARS): Room.CLOCKWORK_CHAMBER,
    (Room.RELIQUARY, Action.ENTER_OSSUARY): Room.OSSUARY,
    (Room.RELIQUARY, Action.ENTER_SHAFT): Room.MOON_SHAFT,
    (Room.RAIN_COURT, Action.ENTER_HALL): Room.WEST_HALL,
    (Room.RAIN_COURT, Action.ENTER_ROOST): Room.OWL_ROOST,
    (Room.RAIN_COURT, Action.ENTER_GEARS): Room.CLOCKWORK_CHAMBER,
    (Room.CLOCKWORK_CHAMBER, Action.ENTER_WORKSHOP): Room.LENS_WORKSHOP,
    (Room.CLOCKWORK_CHAMBER, Action.ENTER_COURT): Room.RAIN_COURT,
    (Room.CLOCKWORK_CHAMBER, Action.ENTER_DOME): Room.OBSERVATORY_DOME,
    (Room.OWL_ROOST, Action.ENTER_COURT): Room.RAIN_COURT,
    (Room.OWL_ROOST, Action.ENTER_DOME): Room.OBSERVATORY_DOME,
    (Room.OBSERVATORY_DOME, Action.ENTER_ROOST): Room.OWL_ROOST,
    (Room.OBSERVATORY_DOME, Action.ENTER_GEARS): Room.CLOCKWORK_CHAMBER,
    (Room.OBSERVATORY_DOME, Action.ENTER_SHAFT): Room.MOON_SHAFT,
    (Room.MOON_SHAFT, Action.ENTER_DOME): Room.OBSERVATORY_DOME,
    (Room.MOON_SHAFT, Action.ENTER_RELIQUARY): Room.RELIQUARY,
    (Room.MOON_SHAFT, Action.ENTER_GATE): Room.MOON_GATE,
    (Room.MOON_GATE, Action.LEAVE_GATE): Room.MOON_SHAFT,
}


ACTION_VERB = {
    Action.LOOK: "LOOK", Action.LISTEN: "LISTEN", Action.HIDE: "HIDE", Action.WAIT: "WAIT",
    Action.TAKE_LAMP: "TAKE", Action.TAKE_OIL: "TAKE", Action.TAKE_CRANK: "TAKE",
    Action.TAKE_FORK: "TAKE", Action.TAKE_PRISM: "TAKE", Action.TAKE_KEY: "TAKE",
    Action.TAKE_MIRROR: "TAKE", Action.TOGGLE_LAMP: "USE", Action.REFILL_LAMP: "USE",
    Action.PRIME_PUMP: "USE", Action.INSTALL_PUMP: "USE", Action.USE_FORK: "USE",
    Action.PRIME_GEARS: "USE", Action.INSTALL_GEARS: "USE", Action.INSTALL_PRISM: "USE",
    Action.INSTALL_MIRROR: "USE", Action.PURIFY_KEY: "USE", Action.READ_CHART: "TOUCH",
    Action.RING_BELL: "TOUCH", Action.LEARN_BREAK: "TOUCH", Action.OPEN_VEIN: "TOUCH",
    Action.ALIGN_ORRERY: "TOUCH", Action.FORCE_ORRERY: "TOUCH", Action.TOUCH_VESPER: "TOUCH",
    Action.TOUCH_UNKNOWN: "TOUCH", Action.TOUCH_BIND: "TOUCH", Action.TOUCH_TURN: "TOUCH",
    Action.TOUCH_SEVER: "TOUCH", Action.TOUCH_CLAIM: "TOUCH", Action.SPEAK_VESPER: "SPEAK",
    Action.MOONWASH: "WAIT", Action.LEAVE_DAWN: "LEAVE", Action.LEAVE_ARCHIVE: "LEAVE",
    Action.LEAVE_GATE: "LEAVE",
}
for _action in MOVES.values():
    pass
for _action in Action:
    if _action.name.startswith("ENTER_"):
        ACTION_VERB[_action] = "ENTER"


@dataclass
class MoonState:
    data: bytearray

    def __post_init__(self) -> None:
        if len(self.data) != 16:
            raise ValueError("MoonState must contain exactly 16 bytes")

    def copy(self) -> "MoonState":
        return MoonState(bytearray(self.data))

    def serialize(self) -> bytes:
        return bytes(self.data)

    @classmethod
    def deserialize(cls, payload: bytes | bytearray) -> "MoonState":
        state = cls(bytearray(payload))
        state.validate()
        return state

    def validate(self) -> None:
        if self.data[0] >= 14:
            raise ValueError("invalid room")
        if self.warden_room not in range(10) and self.warden_room != 15:
            raise ValueError("invalid Warden room")
        if self.warden_target >= 10:
            raise ValueError("invalid Warden target")
        if self.data[5] & 0xC0:
            raise ValueError("reserved object mode bits set")
        if self.crank_mode == 3 or self.prism_mode == 3:
            raise ValueError("invalid object mode")
        if self.data[8] & 0x80 or self.data[10] & 0xF0:
            raise ValueError("reserved state bits set")
        if self.fuel > 6 or self.ending > Ending.TAKEN_BELOW:
            raise ValueError("resource or ending out of range")

    @property
    def room(self) -> Room:
        return Room(self.data[0])

    @room.setter
    def room(self, value: Room | int) -> None:
        self.data[0] = int(value)

    @property
    def inventory(self) -> Item:
        return Item(self.data[1])

    @inventory.setter
    def inventory(self, value: Item | int) -> None:
        self.data[1] = int(value) & 0xFF

    @property
    def knowledge(self) -> Knowledge:
        return Knowledge(self.data[2])

    @knowledge.setter
    def knowledge(self, value: Knowledge | int) -> None:
        self.data[2] = int(value) & 0x3F

    @property
    def flags_a(self) -> FlagA:
        return FlagA(self.data[3])

    @flags_a.setter
    def flags_a(self, value: FlagA | int) -> None:
        self.data[3] = int(value) & 0xFF

    @property
    def flags_b(self) -> FlagB:
        return FlagB(self.data[4])

    @flags_b.setter
    def flags_b(self, value: FlagB | int) -> None:
        self.data[4] = int(value) & 0xFF

    @property
    def crank_mode(self) -> int:
        return self.data[5] & 0x03

    @crank_mode.setter
    def crank_mode(self, value: CrankMode | int) -> None:
        self.data[5] = (self.data[5] & 0xFC) | (int(value) & 0x03)

    @property
    def mirror_mode(self) -> int:
        return (self.data[5] >> 2) & 0x03

    @mirror_mode.setter
    def mirror_mode(self, value: MirrorMode | int) -> None:
        self.data[5] = (self.data[5] & 0xF3) | ((int(value) & 0x03) << 2)

    @property
    def prism_mode(self) -> int:
        return (self.data[5] >> 4) & 0x03

    @prism_mode.setter
    def prism_mode(self, value: PrismMode | int) -> None:
        self.data[5] = (self.data[5] & 0xCF) | ((int(value) & 0x03) << 4)

    @property
    def warden_room(self) -> int:
        return self.data[6]

    @warden_room.setter
    def warden_room(self, value: int) -> None:
        self.data[6] = value

    @property
    def warden_target(self) -> int:
        return self.data[7]

    @warden_target.setter
    def warden_target(self, value: int) -> None:
        self.data[7] = value

    @property
    def alertness(self) -> int:
        return self.data[8] & 0x03

    @alertness.setter
    def alertness(self, value: int) -> None:
        self.data[8] = (self.data[8] & 0xFC) | (value & 0x03)

    @property
    def quiet_streak(self) -> int:
        return (self.data[8] >> 2) & 0x01

    @quiet_streak.setter
    def quiet_streak(self, value: int) -> None:
        self.data[8] = (self.data[8] & 0xFB) | ((value & 0x01) << 2)

    @property
    def patrol_cursor(self) -> int:
        return (self.data[8] >> 3) & 0x0F

    @patrol_cursor.setter
    def patrol_cursor(self, value: int) -> None:
        self.data[8] = (self.data[8] & 0x87) | ((value % len(PATROL)) << 3)

    @property
    def fuel(self) -> int:
        return self.data[9] & 0x07

    @fuel.setter
    def fuel(self, value: int) -> None:
        self.data[9] = (self.data[9] & 0xF8) | max(0, min(6, value))

    @property
    def lamp_on(self) -> bool:
        return bool(self.data[9] & 0x08)

    @lamp_on.setter
    def lamp_on(self, value: bool) -> None:
        self.data[9] = (self.data[9] | 0x08) if value else (self.data[9] & 0xF7)

    @property
    def lamp_phase(self) -> int:
        return (self.data[9] >> 4) & 0x03

    @lamp_phase.setter
    def lamp_phase(self, value: int) -> None:
        self.data[9] = (self.data[9] & 0xCF) | ((value & 0x03) << 4)

    @property
    def corruption(self) -> int:
        return (self.data[9] >> 6) & 0x03

    @corruption.setter
    def corruption(self, value: int) -> None:
        self.data[9] = (self.data[9] & 0x3F) | (max(0, min(3, value)) << 6)

    @property
    def vesper_state(self) -> VesperState:
        return VesperState(self.data[10] & 0x07)

    @vesper_state.setter
    def vesper_state(self, value: VesperState | int) -> None:
        self.data[10] = (self.data[10] & 0xF8) | (int(value) & 0x07)

    @property
    def vesper_warned(self) -> bool:
        return bool(self.data[10] & 0x08)

    @vesper_warned.setter
    def vesper_warned(self, value: bool) -> None:
        self.data[10] = (self.data[10] | 0x08) if value else (self.data[10] & 0xF7)

    @property
    def turn(self) -> int:
        return self.data[11]

    @turn.setter
    def turn(self, value: int) -> None:
        self.data[11] = max(0, min(255, value))

    @property
    def prng(self) -> int:
        return self.data[12] | (self.data[13] << 8)

    @prng.setter
    def prng(self, value: int) -> None:
        self.data[12] = value & 0xFF
        self.data[13] = (value >> 8) & 0xFF

    @property
    def ending(self) -> Ending:
        return Ending(self.data[14])

    @ending.setter
    def ending(self, value: Ending | int) -> None:
        self.data[14] = int(value)

    @property
    def last_outcome(self) -> Outcome:
        return Outcome(self.data[15])

    @last_outcome.setter
    def last_outcome(self, value: Outcome | int) -> None:
        self.data[15] = int(value)


@dataclass(frozen=True)
class Transition:
    before: MoonState
    after: MoonState
    action: Action
    valid: bool
    turns: int
    noise: int
    narration: tuple[str, ...]


def reset_state(seed: int = 0x4D42) -> MoonState:
    data = bytearray(16)
    data[6] = 8  # Observatory Dome threat node.
    data[7] = 8
    data[12] = seed & 0xFF
    data[13] = (seed >> 8) & 0xFF
    return MoonState(data)


def _has(state: MoonState, item: Item) -> bool:
    return bool(state.inventory & item)


def _knows(state: MoonState, bit: Knowledge) -> bool:
    return bool(state.knowledge & bit)


def _flag_a(state: MoonState, bit: FlagA) -> bool:
    return bool(state.flags_a & bit)


def _flag_b(state: MoonState, bit: FlagB) -> bool:
    return bool(state.flags_b & bit)


def _set_item(state: MoonState, item: Item, present: bool) -> None:
    state.inventory = (state.inventory | item) if present else (state.inventory & ~item)


def _distance_to_player(state: MoonState) -> int:
    if state.warden_room == 15:
        return 255
    player_node = ROOM_TO_THREAT[state.room]
    if player_node == 255:
        player_node = state.warden_target
    return THREAT_DISTANCE[state.warden_room][player_node]


def threat_band(state: MoonState) -> str:
    if state.ending == Ending.TAKEN_BELOW:
        return "COLLISION"
    if ROOM_TO_THREAT[state.room] != 255 and _distance_to_player(state) == 0:
        return "COLLISION"
    distance = _distance_to_player(state)
    if distance == 1 or (ROOM_SAFE[state.room] and state.warden_room == state.warden_target):
        return "NEAR"
    if distance == 2 or state.alertness:
        return "ECHO"
    return "STILL"


def _can_sever(state: MoonState) -> bool:
    required_knowledge = Knowledge.BIND | Knowledge.TURN | Knowledge.BREAK
    return (
        _has(state, Item.MOON_KEY)
        and (state.knowledge & required_knowledge) == required_knowledge
        and _flag_a(state, FlagA.LENS_ALIGNED)
        and state.mirror_mode == MirrorMode.INSTALLED
        and state.prism_mode == PrismMode.INSTALLED
        and state.vesper_state == VesperState.ALLIED
        and _has(state, Item.FEATHER)
        and state.corruption <= 1
    )


def available_actions(state: MoonState) -> tuple[Action, ...]:
    if state.ending != Ending.NONE:
        return ()
    room = state.room
    irreversible: list[Action] = []
    reversible: list[Action] = []
    exits: list[Action] = []
    prefix: list[Action] = []

    hide_flag = HIDE_FLAGS.get(room)
    if (hide_flag is not None and not state.lamp_on and _distance_to_player(state) == 1
            and not _flag_b(state, hide_flag)):
        prefix.append(Action.HIDE)

    if room == Room.FLOODED_CELLAR:
        if not _has(state, Item.LAMP):
            irreversible.append(Action.TAKE_LAMP)
        exits += [Action.ENTER_PUMP, Action.ENTER_SLUICE]
    elif room == Room.PUMP_GALLERY:
        if not _has(state, Item.OIL) and not _flag_b(state, FlagB.OIL_SPENT):
            irreversible.append(Action.TAKE_OIL)
        if state.crank_mode == CrankMode.UNCOMMITTED and not _has(state, Item.CRANK):
            irreversible.append(Action.TAKE_CRANK)
        if _has(state, Item.OIL):
            if _has(state, Item.LAMP) and state.fuel < 6:
                reversible.append(Action.REFILL_LAMP)
            if not _flag_a(state, FlagA.PUMP_PRIMED) and state.lamp_on:
                irreversible.append(Action.PRIME_PUMP)
        if _has(state, Item.CRANK) and state.lamp_on:
            irreversible.append(Action.INSTALL_PUMP)
        exits += [Action.ENTER_CELLAR, Action.ENTER_STAIR]
        if _flag_a(state, FlagA.PUMP_DRAINED):
            exits.append(Action.ENTER_DRAIN)
    elif room == Room.OSSUARY:
        if _has(state, Item.FORK) and not _flag_a(state, FlagA.RELIQUARY_OPEN) and state.lamp_on:
            irreversible.append(Action.USE_FORK)
        if not _flag_b(state, FlagB.BELL_SPENT):
            irreversible.append(Action.RING_BELL)
        exits.append(Action.ENTER_SLUICE)
        if _flag_a(state, FlagA.PUMP_DRAINED):
            exits.append(Action.ENTER_DRAIN)
        if _flag_a(state, FlagA.RELIQUARY_OPEN):
            exits.append(Action.ENTER_RELIQUARY)
    elif room == Room.SERVICE_STAIR:
        reversible.append(Action.WAIT)
        exits += [Action.ENTER_PUMP, Action.ENTER_HALL]
    elif room == Room.WEST_HALL:
        exits += [Action.ENTER_STAIR, Action.ENTER_ARCHIVE, Action.ENTER_WORKSHOP, Action.ENTER_COURT]
    elif room == Room.STAR_ARCHIVE:
        if not _knows(state, Knowledge.CHART) and state.lamp_on:
            irreversible.append(Action.READ_CHART)
        if not _has(state, Item.MOON_KEY):
            irreversible.append(Action.TAKE_KEY)
        exits.append(Action.LEAVE_ARCHIVE)
    elif room == Room.LENS_WORKSHOP:
        if not _has(state, Item.FORK):
            irreversible.append(Action.TAKE_FORK)
        if state.prism_mode == PrismMode.WORKSHOP:
            irreversible.append(Action.TAKE_PRISM)
        exits += [Action.ENTER_HALL, Action.ENTER_GEARS]
    elif room == Room.RELIQUARY:
        if state.mirror_mode == MirrorMode.RELIQUARY:
            irreversible.append(Action.TAKE_MIRROR)
        if not _knows(state, Knowledge.BREAK):
            irreversible.append(Action.LEARN_BREAK)
        elif not _flag_a(state, FlagA.VEIN_OPEN):
            irreversible.append(Action.OPEN_VEIN)
        if (_has(state, Item.MIRROR) and _has(state, Item.MOON_KEY)
                and state.mirror_mode == MirrorMode.CARRIED and state.corruption):
            irreversible.append(Action.PURIFY_KEY)
        exits.append(Action.ENTER_OSSUARY)
        if _flag_a(state, FlagA.VEIN_OPEN):
            exits.append(Action.ENTER_SHAFT)
    elif room == Room.RAIN_COURT:
        if (state.vesper_state == VesperState.ALLIED and state.corruption
                and not _flag_a(state, FlagA.RAIN_CLEANSED)):
            irreversible.append(Action.MOONWASH)
        exits += [Action.ENTER_HALL, Action.ENTER_ROOST, Action.ENTER_GEARS]
    elif room == Room.CLOCKWORK_CHAMBER:
        if _has(state, Item.OIL) and not _flag_b(state, FlagB.CLOCKWORK_PRIMED) and state.lamp_on:
            irreversible.append(Action.PRIME_GEARS)
        if _has(state, Item.CRANK) and state.lamp_on:
            irreversible.append(Action.INSTALL_GEARS)
        exits += [Action.ENTER_WORKSHOP, Action.ENTER_COURT]
        if state.crank_mode == CrankMode.CLOCKWORK:
            exits.append(Action.ENTER_DOME)
    elif room == Room.OWL_ROOST:
        if state.vesper_state not in (VesperState.ALLIED, VesperState.FLED):
            irreversible += [Action.SPEAK_VESPER, Action.TOUCH_VESPER]
        exits += [Action.ENTER_COURT, Action.ENTER_DOME]
    elif room == Room.OBSERVATORY_DOME:
        if state.prism_mode == PrismMode.CARRIED:
            irreversible.append(Action.INSTALL_PRISM)
        if state.mirror_mode == MirrorMode.CARRIED:
            irreversible.append(Action.INSTALL_MIRROR)
        if not _flag_a(state, FlagA.HATCH_OPEN):
            if _knows(state, Knowledge.CHART):
                irreversible.append(Action.ALIGN_ORRERY)
            irreversible.append(Action.FORCE_ORRERY)
        else:
            irreversible.append(Action.LEAVE_DAWN)
        exits.append(Action.ENTER_ROOST)
        if state.crank_mode == CrankMode.CLOCKWORK:
            exits.append(Action.ENTER_GEARS)
        if _flag_a(state, FlagA.HATCH_OPEN):
            exits.append(Action.ENTER_SHAFT)
    elif room == Room.MOON_SHAFT:
        if _flag_a(state, FlagA.HATCH_OPEN):
            exits.append(Action.ENTER_DOME)
        if _flag_a(state, FlagA.VEIN_OPEN):
            exits.append(Action.ENTER_RELIQUARY)
        if _has(state, Item.MOON_KEY):
            exits.append(Action.ENTER_GATE)
    elif room == Room.MOON_GATE:
        if _has(state, Item.MOON_KEY) and _knows(state, Knowledge.BIND) and state.corruption <= 2:
            irreversible.append(Action.TOUCH_BIND)
        if _has(state, Item.MOON_KEY) and _knows(state, Knowledge.TURN):
            irreversible.append(Action.TOUCH_TURN)
        if _can_sever(state):
            irreversible.append(Action.TOUCH_SEVER)
        if _has(state, Item.MOON_KEY) and state.corruption == 3:
            irreversible.append(Action.TOUCH_CLAIM)
        if not _flag_b(state, FlagB.UNKNOWN_RUNE_TOUCHED):
            irreversible.append(Action.TOUCH_UNKNOWN)
        exits.append(Action.LEAVE_GATE)

    # Toggle is reversible and may be hidden in the one dense Dome state where
    # four irreversible choices plus two exits already fill the six slots.
    if (_has(state, Item.LAMP) and (state.lamp_on or state.fuel > 0)
            and len(prefix + irreversible + reversible + exits) < 6):
        reversible.append(Action.TOGGLE_LAMP)

    actions = prefix + irreversible + reversible + exits
    for observation in (Action.LOOK, Action.LISTEN):
        if len(actions) < 6:
            actions.append(observation)
    if len(actions) < 3:
        if Action.WAIT not in actions:
            actions.append(Action.WAIT)
        if len(actions) < 3 and Action.LOOK not in actions:
            actions.append(Action.LOOK)
        if len(actions) < 3 and Action.LISTEN not in actions:
            actions.append(Action.LISTEN)
    if len(actions) > 6:
        raise AssertionError(f"action budget exceeded in {room.name}: {[action.name for action in actions]}")
    if len(actions) != len(set(actions)):
        raise AssertionError("duplicate action")
    return tuple(actions)


def _gain_corruption(state: MoonState, amount: int = 1) -> None:
    state.corruption = state.corruption + amount
    if state.corruption == 3:
        state.vesper_state = VesperState.FLED


def _lowest_patrol_index(node: int) -> int:
    # The exposed Moon Shaft is a pursuit spur, not part of the patrol loop.
    # Treat its return edge to the Dome as the cycle boundary so alert decay
    # sends the Warden back to the Dome on the next patrol step.
    return PATROL.index(node) if node in PATROL else len(PATROL) - 1


def _collision(state: MoonState, hide_active: bool) -> Outcome | None:
    player_node = ROOM_TO_THREAT[state.room]
    if player_node == 255 or state.warden_room != player_node:
        return None
    hide_flag = HIDE_FLAGS.get(state.room)
    if hide_active and hide_flag is not None and not _flag_b(state, hide_flag) and not state.lamp_on:
        state.flags_b |= hide_flag
        state.patrol_cursor = state.patrol_cursor + 1
        state.warden_room = PATROL[state.patrol_cursor]
        state.alertness = 1
        return Outcome.HIDDEN
    if _has(state, Item.FEATHER):
        _set_item(state, Item.FEATHER, False)
        state.patrol_cursor = state.patrol_cursor - 1
        state.warden_room = PATROL[state.patrol_cursor]
        state.alertness = 1
        return Outcome.FEATHER_WARD
    state.ending = Ending.TAKEN_BELOW
    return Outcome.CAPTURED


def _lamp_tick(state: MoonState) -> None:
    if not state.lamp_on:
        return
    state.lamp_phase += 1
    if state.lamp_phase == 0:
        state.fuel -= 1
        if state.fuel == 0:
            state.lamp_on = False


def _warden_step(state: MoonState) -> None:
    if state.warden_room == 15:
        return
    if state.alertness == 0:
        state.patrol_cursor += 1
        state.warden_room = PATROL[state.patrol_cursor]
    else:
        state.warden_room = THREAT_NEXT_HOP[state.warden_room][state.warden_target]
        state.patrol_cursor = _lowest_patrol_index(state.warden_room)


def _advance_subturn(state: MoonState, noise: int, hide_active: bool) -> Outcome | None:
    protected: Outcome | None = None
    state.turn = state.turn + 1
    _lamp_tick(state)
    player_node = ROOM_TO_THREAT[state.room]
    if noise:
        if player_node != 255:
            state.warden_target = player_node
        state.quiet_streak = 0
        state.alertness = max(state.alertness, 3 if noise == 2 else 2)
    elif state.quiet_streak:
        floor = 1 if state.corruption == 3 and player_node != 255 else 0
        state.alertness = max(floor, state.alertness - 1)
        state.quiet_streak = 0
    else:
        state.quiet_streak = 1

    scheduled = state.alertness >= 2 or (state.turn & 1) == 0
    if scheduled:
        _warden_step(state)
        collision = _collision(state, hide_active)
        if collision is not None:
            if collision == Outcome.CAPTURED:
                return collision
            protected = collision
            hide_active = False
    if noise == 2 and state.ending == Ending.NONE:
        _warden_step(state)
        collision = _collision(state, hide_active)
        if collision is not None:
            return collision
    return protected


def _movement_noise(state: MoonState, source: Room, destination: Room, action: Action) -> int:
    noise = 0
    if action in (Action.ENTER_GEARS, Action.ENTER_COURT) and {source, destination} == {
            Room.RAIN_COURT, Room.CLOCKWORK_CHAMBER}:
        noise = 1
    if not ROOM_AMBIENT[destination] and not state.lamp_on:
        noise = max(noise, 2 if destination == Room.LENS_WORKSHOP else 1)
    return noise


def transition(state: MoonState, action: Action | int) -> Transition:
    before = state.copy()
    try:
        selected = Action(action)
    except ValueError:
        return Transition(before, before.copy(), Action.LOOK, False, 0, 0, ())
    if selected not in available_actions(state):
        return Transition(before, before.copy(), selected, False, 0, 0, ())

    result = state.copy()
    noise = 0
    subturns = 1
    outcome = Outcome.WAITED
    hide_active = selected == Action.HIDE
    pending_ending = Ending.NONE
    source = result.room
    destination = MOVES.get((source, selected))

    if destination is not None:
        result.room = destination
        outcome = Outcome.ENTERED
        if ROOM_SAFE[destination] and ROOM_TO_THREAT[source] != 255:
            result.warden_target = ROOM_TO_THREAT[source]
        noise = _movement_noise(result, source, destination, selected)
        if selected == Action.ENTER_SLUICE and not _flag_a(result, FlagA.PUMP_DRAINED):
            noise = max(noise, 1)
            _gain_corruption(result)
            if result.lamp_on:
                result.fuel -= 1
                if result.fuel == 0:
                    result.lamp_on = False
            outcome = Outcome.FLOODED_CROSSING
        elif noise:
            outcome = Outcome.DARK_ENTRY
        if destination == Room.OWL_ROOST:
            if result.corruption == 3:
                result.vesper_state = VesperState.FLED
                outcome = Outcome.VESPER_FLED
            elif result.lamp_on and result.vesper_state == VesperState.UNMET:
                result.vesper_state = VesperState.WARY
                outcome = Outcome.VESPER_WARY
        immediate = _collision(result, False)
        if immediate is not None:
            outcome = immediate
    elif selected == Action.LOOK:
        outcome = Outcome.LOOKED
    elif selected == Action.LISTEN:
        outcome = Outcome.LISTENED_NEAR if _distance_to_player(result) <= 1 else Outcome.LISTENED_FAR
        if result.room == Room.PUMP_GALLERY and result.crank_mode == CrankMode.UNCOMMITTED:
            result.knowledge |= Knowledge.ECHO
            outcome = Outcome.ECHO_LEARNED
    elif selected == Action.WAIT:
        outcome = Outcome.WAITED
    elif selected == Action.HIDE:
        outcome = Outcome.WAITED
    elif selected == Action.TAKE_LAMP:
        _set_item(result, Item.LAMP, True)
        result.fuel = 4
        outcome = Outcome.ITEM_TAKEN
    elif selected == Action.TOGGLE_LAMP:
        if result.lamp_on:
            result.lamp_on = False
            outcome = Outcome.LAMP_EXTINGUISHED
        elif result.fuel:
            result.lamp_on = True
            outcome = Outcome.LAMP_LIT
        else:
            outcome = Outcome.LAMP_EMPTY
    elif selected == Action.REFILL_LAMP:
        _set_item(result, Item.OIL, False)
        result.flags_b |= FlagB.OIL_SPENT
        result.fuel = result.fuel + 3
        outcome = Outcome.LAMP_REFILLED
    elif selected == Action.TAKE_OIL:
        _set_item(result, Item.OIL, True)
        outcome = Outcome.ITEM_TAKEN
    elif selected == Action.TAKE_CRANK:
        _set_item(result, Item.CRANK, True)
        outcome = Outcome.ITEM_TAKEN
    elif selected == Action.PRIME_PUMP:
        _set_item(result, Item.OIL, False)
        result.flags_a |= FlagA.PUMP_PRIMED
        result.flags_b |= FlagB.OIL_SPENT
        outcome = Outcome.MACHINE_PRIMED
    elif selected == Action.INSTALL_PUMP:
        _set_item(result, Item.CRANK, False)
        result.crank_mode = CrankMode.PUMP
        result.flags_a |= FlagA.PUMP_DRAINED
        noise = 0 if _flag_a(result, FlagA.PUMP_PRIMED) else 2
        outcome = Outcome.MACHINE_COMMITTED
    elif selected == Action.TAKE_FORK:
        _set_item(result, Item.FORK, True)
        outcome = Outcome.ITEM_TAKEN
    elif selected == Action.TAKE_PRISM:
        _set_item(result, Item.PRISM, True)
        result.prism_mode = PrismMode.CARRIED
        outcome = Outcome.ITEM_TAKEN
    elif selected == Action.USE_FORK:
        if _knows(result, Knowledge.ECHO):
            result.flags_a |= FlagA.RELIQUARY_OPEN
            outcome = Outcome.ECHO_OPENED
        else:
            noise = 2
            outcome = Outcome.ECHO_FAILED
    elif selected == Action.RING_BELL:
        result.flags_b |= FlagB.BELL_SPENT
        result.knowledge |= Knowledge.WARDEN_RULE
        noise = 2
        outcome = Outcome.BELL_RUNG
    elif selected == Action.READ_CHART:
        result.knowledge |= Knowledge.CHART | Knowledge.BIND
        outcome = Outcome.CHART_LEARNED
    elif selected == Action.TAKE_KEY:
        _set_item(result, Item.MOON_KEY, True)
        _gain_corruption(result)
        outcome = Outcome.KEY_TAKEN
    elif selected == Action.TAKE_MIRROR:
        _set_item(result, Item.MIRROR, True)
        result.mirror_mode = MirrorMode.CARRIED
        outcome = Outcome.ITEM_TAKEN
    elif selected == Action.LEARN_BREAK:
        result.knowledge |= Knowledge.BREAK
        outcome = Outcome.BREAK_LEARNED
    elif selected == Action.OPEN_VEIN:
        result.flags_a |= FlagA.VEIN_OPEN
        outcome = Outcome.VEIN_OPENED
    elif selected == Action.PURIFY_KEY:
        result.corruption = 0
        result.flags_a |= FlagA.KEY_PURIFIED
        result.mirror_mode = MirrorMode.SCARRED
        outcome = Outcome.KEY_PURIFIED
    elif selected == Action.MOONWASH:
        subturns = 3
        outcome = Outcome.MOONWASHED
    elif selected == Action.PRIME_GEARS:
        _set_item(result, Item.OIL, False)
        result.flags_b |= FlagB.CLOCKWORK_PRIMED | FlagB.OIL_SPENT
        outcome = Outcome.MACHINE_PRIMED
    elif selected == Action.INSTALL_GEARS:
        _set_item(result, Item.CRANK, False)
        result.crank_mode = CrankMode.CLOCKWORK
        noise = 0 if _flag_b(result, FlagB.CLOCKWORK_PRIMED) else 2
        outcome = Outcome.MACHINE_COMMITTED
    elif selected == Action.SPEAK_VESPER:
        noise = 1
        if result.corruption >= 3:
            result.vesper_state = VesperState.FLED
            outcome = Outcome.VESPER_FLED
        elif result.corruption == 2:
            result.vesper_warned = True
            outcome = Outcome.VESPER_WARNED
        elif not result.lamp_on:
            result.vesper_state = VesperState.ALLIED
            result.knowledge |= Knowledge.TURN | Knowledge.WARDEN_RULE
            _set_item(result, Item.FEATHER, True)
            outcome = Outcome.VESPER_ALLIED
        else:
            result.vesper_state = VesperState.WARY
            outcome = Outcome.VESPER_WARY
    elif selected == Action.TOUCH_VESPER:
        result.vesper_state = VesperState.FLED
        outcome = Outcome.VESPER_FLED
    elif selected == Action.INSTALL_PRISM:
        _set_item(result, Item.PRISM, False)
        result.prism_mode = PrismMode.INSTALLED
        outcome = Outcome.OPTIC_INSTALLED
    elif selected == Action.INSTALL_MIRROR:
        _set_item(result, Item.MIRROR, False)
        result.mirror_mode = MirrorMode.INSTALLED
        outcome = Outcome.OPTIC_INSTALLED
    elif selected == Action.ALIGN_ORRERY:
        result.flags_a |= FlagA.HATCH_OPEN | FlagA.LENS_ALIGNED
        result.knowledge |= Knowledge.TURN
        outcome = Outcome.ORRERY_ALIGNED
    elif selected == Action.FORCE_ORRERY:
        result.flags_a |= FlagA.HATCH_OPEN
        _gain_corruption(result)
        noise = 2
        outcome = Outcome.ORRERY_FORCED
    elif selected == Action.LEAVE_DAWN:
        pending_ending = Ending.FLED_AT_DAWN
    elif selected == Action.TOUCH_UNKNOWN:
        result.flags_b |= FlagB.UNKNOWN_RUNE_TOUCHED
        _gain_corruption(result)
        outcome = Outcome.UNKNOWN_RUNE
    elif selected == Action.TOUCH_BIND:
        pending_ending = Ending.SEALED_MERCY
    elif selected == Action.TOUCH_TURN:
        pending_ending = Ending.OPEN_SKY
    elif selected == Action.TOUCH_SEVER:
        pending_ending = Ending.STARLESS_MORNING
    elif selected == Action.TOUCH_CLAIM:
        pending_ending = Ending.NEW_WARDEN

    turns_taken = 0
    if result.ending == Ending.TAKEN_BELOW:
        result.turn = result.turn + 1
        _lamp_tick(result)
        turns_taken = 1
    else:
        for index in range(subturns):
            collision = _advance_subturn(result, noise if index == 0 else 0, hide_active)
            turns_taken += 1
            if collision is not None:
                outcome = collision
                if collision == Outcome.CAPTURED:
                    break
                hide_active = False

    if result.ending == Ending.NONE and selected == Action.MOONWASH and turns_taken == 3:
        result.corruption -= 1
        result.flags_a |= FlagA.RAIN_CLEANSED
        outcome = Outcome.MOONWASHED
    if result.ending == Ending.NONE and pending_ending != Ending.NONE:
        result.ending = pending_ending
        outcome = {
            Ending.FLED_AT_DAWN: Outcome.ENDING_FLED,
            Ending.SEALED_MERCY: Outcome.ENDING_BIND,
            Ending.OPEN_SKY: Outcome.ENDING_TURN,
            Ending.STARLESS_MORNING: Outcome.ENDING_SEVER,
            Ending.NEW_WARDEN: Outcome.ENDING_CLAIM,
        }[pending_ending]
        result.warden_room = 15
    result.last_outcome = outcome
    result.validate()
    narration = encode_narration(result, selected)
    return Transition(before, result, selected, True, turns_taken, noise, narration)


def _salient_item(state: MoonState, action: Action) -> str:
    explicit = {
        Action.TAKE_LAMP: "LAMP", Action.TOGGLE_LAMP: "LAMP", Action.REFILL_LAMP: "OIL",
        Action.TAKE_OIL: "OIL", Action.PRIME_PUMP: "OIL", Action.PRIME_GEARS: "OIL",
        Action.TAKE_CRANK: "CRANK", Action.INSTALL_PUMP: "CRANK", Action.INSTALL_GEARS: "CRANK",
        Action.TAKE_KEY: "KEY", Action.PURIFY_KEY: "KEY", Action.TAKE_FORK: "FORK",
        Action.USE_FORK: "FORK", Action.TAKE_MIRROR: "MIRROR", Action.INSTALL_MIRROR: "MIRROR",
        Action.TAKE_PRISM: "PRISM", Action.INSTALL_PRISM: "PRISM", Action.TOUCH_SEVER: "FEATHER",
    }
    if action in explicit:
        return explicit[action]
    for item, name in (
        (Item.MOON_KEY, "KEY"), (Item.FEATHER, "FEATHER"), (Item.MIRROR, "MIRROR"),
        (Item.PRISM, "PRISM"), (Item.CRANK, "CRANK"), (Item.OIL, "OIL"),
        (Item.FORK, "FORK"), (Item.LAMP, "LAMP"),
    ):
        if _has(state, item):
            return name
    return "NONE"


def _local_object(state: MoonState) -> str:
    room = state.room
    if room == Room.FLOODED_CELLAR:
        return "WATER_DRAINED" if _flag_a(state, FlagA.PUMP_DRAINED) else "WATER_HIGH"
    if room == Room.PUMP_GALLERY:
        return "PUMP_DRAINED" if _flag_a(state, FlagA.PUMP_DRAINED) else ("PUMP_PRIMED" if _flag_a(state, FlagA.PUMP_PRIMED) else "PUMP_IDLE")
    if room == Room.OSSUARY:
        return "SILVER_OPEN" if _flag_a(state, FlagA.RELIQUARY_OPEN) else ("BELL_SPENT" if _flag_b(state, FlagB.BELL_SPENT) else "BONE_BELL")
    if room == Room.STAR_ARCHIVE:
        return "CHART_READ" if _knows(state, Knowledge.CHART) else "STAR_CHART"
    if room == Room.LENS_WORKSHOP:
        return "GLASS_TOOLS"
    if room == Room.RELIQUARY:
        return "VEIN_OPEN" if _flag_a(state, FlagA.VEIN_OPEN) else "BREAK_RUNE"
    if room == Room.RAIN_COURT:
        return "RAIN_SPENT" if _flag_a(state, FlagA.RAIN_CLEANSED) else "MOON_RAIN"
    if room == Room.CLOCKWORK_CHAMBER:
        return "GEARS_MOVING" if state.crank_mode == CrankMode.CLOCKWORK else ("GEARS_PRIMED" if _flag_b(state, FlagB.CLOCKWORK_PRIMED) else "GEARS_IDLE")
    if room == Room.OWL_ROOST:
        return f"VESPER_{state.vesper_state.name}"
    if room == Room.OBSERVATORY_DOME:
        return "ORRERY_TRUE" if _flag_a(state, FlagA.LENS_ALIGNED) else ("ORRERY_OPEN" if _flag_a(state, FlagA.HATCH_OPEN) else "ORRERY_IDLE")
    if room == Room.MOON_SHAFT:
        return "WARDEN_CHAINS"
    if room == Room.MOON_GATE:
        return "MOON_GATE"
    return "NONE"


def encode_narration(state: MoonState, action: Action) -> tuple[str, ...]:
    light = "AMBIENT" if ROOM_AMBIENT[state.room] else ("LIT" if state.lamp_on else "DARK")
    condition = ("CLEAR", "TAINTED", "CORRUPT", "POSSESSED")[state.corruption]
    mood = "ENDING" if state.ending != Ending.NONE else (
        "LOSS" if state.last_outcome in (Outcome.CAPTURED, Outcome.FEATHER_WARD, Outcome.VESPER_FLED) else
        "IRREVERSIBLE" if state.last_outcome in (
            Outcome.MACHINE_COMMITTED, Outcome.KEY_TAKEN, Outcome.KEY_PURIFIED, Outcome.ORRERY_FORCED,
            Outcome.ORRERY_ALIGNED, Outcome.VEIN_OPENED, Outcome.UNKNOWN_RUNE,
        ) else
        "DISCOVERY" if state.last_outcome in (
            Outcome.ECHO_LEARNED, Outcome.ECHO_OPENED, Outcome.CHART_LEARNED,
            Outcome.BREAK_LEARNED, Outcome.VESPER_ALLIED, Outcome.OPTIC_INSTALLED,
        ) else
        "DREAD" if threat_band(state) in ("NEAR", "COLLISION") else "WATCHFUL"
    )
    tokens = (
        f"ROOM_{ROOM_IDS[state.room].upper()}",
        f"LIGHT_{light}",
        f"THREAT_{threat_band(state)}",
        f"CONDITION_{condition}",
        f"ITEM_{_salient_item(state, action)}",
        f"LOCAL_{_local_object(state)}",
        f"ACTION_{ACTION_VERB.get(action, 'WAIT')}",
        f"OUTCOME_{OUTCOME_SLOT[state.last_outcome]}",
        f"MOOD_{mood}",
    )
    assert len(tokens) == 9
    return tokens


def play(actions: Iterable[Action], state: MoonState | None = None) -> MoonState:
    current = reset_state() if state is None else state.copy()
    for action in actions:
        step = transition(current, action)
        if not step.valid:
            raise ValueError(f"invalid action {action.name} in {current.room.name}")
        current = step.after
    return current
