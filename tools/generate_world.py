#!/usr/bin/env python3
"""Validate the locked Moon Below design and emit deterministic packed tables."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import deque
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = ROOT / "adventure" / "world.json"
DEFAULT_JSON = ROOT / "adventure" / "game" / "generated" / "world.json"
DEFAULT_HEADER = ROOT / "gb" / "src" / "moon_world_generated.h"
DEFAULT_C = ROOT / "gb" / "src" / "moon_world_generated.c"


class DesignError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise DesignError(message)


def _unique(rows: list[dict[str, Any]], field: str, label: str) -> None:
    values = [row[field] for row in rows]
    require(len(values) == len(set(values)), f"duplicate {label} {field}")


def _distances(graph: list[list[int]], start: int) -> list[int]:
    result = [255] * len(graph)
    result[start] = 0
    queue = deque([start])
    while queue:
        current = queue.popleft()
        for neighbor in graph[current]:
            if result[neighbor] == 255:
                result[neighbor] = result[current] + 1
                queue.append(neighbor)
    return result


def validate_and_pack(world: dict[str, Any]) -> dict[str, Any]:
    require(world.get("schema") == "moon-below-world-v1", "unsupported world schema")
    require(world.get("design_status") == "release_locked", "world design is not locked")

    rooms = world.get("rooms", [])
    objects = world.get("objects", [])
    endings = world.get("endings", [])
    verbs = world.get("verbs", [])
    require(len(rooms) == 14, "Moon Below must contain exactly 14 rooms")
    require(len(objects) == 10, "Moon Below must contain exactly 10 important objects")
    require(len(endings) == 6, "Moon Below must contain exactly six endings")
    require(len(verbs) == 10, "Moon Below must contain exactly ten verb kinds")
    _unique(rooms, "id", "room")
    _unique(rooms, "index", "room")
    _unique(objects, "id", "object")
    _unique(endings, "id", "ending")
    _unique(endings, "number", "ending")
    _unique(verbs, "id", "verb")
    require(sorted(row["index"] for row in rooms) == list(range(14)), "room indices must be contiguous 0..13")
    require(sorted(row["number"] for row in endings) == list(range(1, 7)), "ending numbers must be contiguous 1..6")

    room_by_id = {row["id"]: row for row in rooms}
    object_ids = {row["id"] for row in objects}
    room_graph = [set() for _ in rooms]
    directed_edges: list[dict[str, Any]] = []
    for room in rooms:
        require(room.get("ambient") in {"dark", "eclipse"}, f"invalid ambient value in {room['id']}")
        require(isinstance(room.get("safe"), bool), f"safe must be boolean in {room['id']}")
        unknown_objects = set(room.get("objects", [])) - object_ids
        require(not unknown_objects, f"unknown objects in {room['id']}: {sorted(unknown_objects)}")
        seen_targets: set[str] = set()
        for edge in room.get("connections", []):
            target = edge.get("to")
            require(target in room_by_id, f"dangling edge {room['id']} -> {target}")
            require(target not in seen_targets, f"duplicate edge {room['id']} -> {target}")
            seen_targets.add(target)
            src_index = room["index"]
            dst_index = room_by_id[target]["index"]
            room_graph[src_index].add(dst_index)
            directed_edges.append({
                "from": src_index,
                "to": dst_index,
                "condition": edge.get("condition", "always"),
                "noise": edge.get("noise", 0),
            })
    for edge in directed_edges:
        require(edge["from"] in room_graph[edge["to"]],
                f"non-reciprocal room edge {edge['from']} -> {edge['to']}")
    room_dist = _distances([sorted(row) for row in room_graph], 0)
    require(all(distance != 255 for distance in room_dist), "room graph is disconnected")

    warden = world.get("systems", {}).get("warden", {})
    node_ids = warden.get("nodes", [])
    safe_ids = warden.get("safe_rooms", [])
    require(len(node_ids) == 10 and len(set(node_ids)) == 10, "Warden must have ten unique nodes")
    require(set(node_ids) | set(safe_ids) == set(room_by_id), "Warden vulnerable/safe partition must cover all rooms")
    require(not (set(node_ids) & set(safe_ids)), "Warden vulnerable and safe rooms overlap")
    require(all(not room_by_id[name]["safe"] for name in node_ids), "Warden node marked safe")
    require(all(room_by_id[name]["safe"] for name in safe_ids), "Warden sanctuary marked vulnerable")
    node_index = {name: index for index, name in enumerate(node_ids)}
    threat_graph = [set() for _ in node_ids]
    for left, right in warden.get("graph_edges", []):
        require(left in node_index and right in node_index, f"invalid Warden edge {left}--{right}")
        a, b = node_index[left], node_index[right]
        threat_graph[a].add(b)
        threat_graph[b].add(a)
    threat_graph_sorted = [sorted(row) for row in threat_graph]
    distances = [_distances(threat_graph_sorted, source) for source in range(10)]
    require(all(value != 255 for row in distances for value in row), "Warden graph is disconnected")
    next_hop: list[list[int]] = []
    for source in range(10):
        row: list[int] = []
        for target in range(10):
            if source == target:
                row.append(source)
                continue
            candidates = sorted(threat_graph[source])
            row.append(min(candidates, key=lambda candidate: (distances[candidate][target], candidate)))
        next_hop.append(row)

    patrol = warden.get("patrol_cycle", [])
    require(len(patrol) == 14, "Warden patrol must contain 14 entries")
    require(all(name in node_index for name in patrol), "Warden patrol references a sanctuary or unknown room")
    room_to_threat = [255] * len(rooms)
    for name, index in node_index.items():
        room_to_threat[room_by_id[name]["index"]] = index

    packed: dict[str, Any] = {
        "schema": "moon-below-world-tables-v1",
        "source_schema": world["schema"],
        "room_ids": [room["id"] for room in sorted(rooms, key=lambda row: row["index"])],
        "room_safe": [int(room["safe"]) for room in sorted(rooms, key=lambda row: row["index"])],
        "room_ambient": [1 if room["ambient"] == "eclipse" else 0 for room in sorted(rooms, key=lambda row: row["index"])],
        "room_to_threat": room_to_threat,
        "threat_room_ids": node_ids,
        "threat_graph": threat_graph_sorted,
        "threat_distance": distances,
        "threat_next_hop": next_hop,
        "patrol_cycle": [node_index[name] for name in patrol],
        "directed_edges": sorted(directed_edges, key=lambda row: (row["from"], row["to"])),
        "ending_ids": [row["id"] for row in sorted(endings, key=lambda row: row["number"])],
    }
    canonical = json.dumps(packed, sort_keys=True, separators=(",", ":")).encode("utf-8")
    packed["table_sha256"] = hashlib.sha256(canonical).hexdigest().upper()
    return packed


def _format_u8(name: str, values: list[int], width: int) -> str:
    rows = []
    for offset in range(0, len(values), width):
        rows.append("    " + ", ".join(str(value) for value in values[offset:offset + width]))
    return f"const uint8_t {name}[{len(values)}] = {{\n" + ",\n".join(rows) + "\n};\n"


def render_header(packed: dict[str, Any]) -> str:
    room_lines = [f"    MOON_ROOM_{name.upper()} = {index}," for index, name in enumerate(packed["room_ids"])]
    return """/* Generated by tools/generate_world.py; do not edit. */
#ifndef MOON_WORLD_GENERATED_H
#define MOON_WORLD_GENERATED_H

#include <stdint.h>

#define MOON_ROOM_COUNT 14u
#define MOON_THREAT_NODE_COUNT 10u
#define MOON_PATROL_LENGTH 14u
#define MOON_SAFE_NODE 255u

typedef enum MoonRoomId {
""" + "\n".join(room_lines) + "\n} MoonRoomId;\n\n" + """extern const uint8_t moon_room_safe[MOON_ROOM_COUNT];
extern const uint8_t moon_room_ambient[MOON_ROOM_COUNT];
extern const uint8_t moon_room_to_threat[MOON_ROOM_COUNT];
extern const uint8_t moon_threat_distance[MOON_THREAT_NODE_COUNT * MOON_THREAT_NODE_COUNT];
extern const uint8_t moon_threat_next_hop[MOON_THREAT_NODE_COUNT * MOON_THREAT_NODE_COUNT];
extern const uint8_t moon_patrol_cycle[MOON_PATROL_LENGTH];

#endif /* MOON_WORLD_GENERATED_H */
"""


def render_c(packed: dict[str, Any]) -> str:
    flatten = lambda rows: [value for row in rows for value in row]
    return "/* Generated by tools/generate_world.py; do not edit. */\n#pragma bank 6\n#include \"moon_world_generated.h\"\n\n" + "\n".join([
        _format_u8("moon_room_safe", packed["room_safe"], 14),
        _format_u8("moon_room_ambient", packed["room_ambient"], 14),
        _format_u8("moon_room_to_threat", packed["room_to_threat"], 14),
        _format_u8("moon_threat_distance", flatten(packed["threat_distance"]), 10),
        _format_u8("moon_threat_next_hop", flatten(packed["threat_next_hop"]), 10),
        _format_u8("moon_patrol_cycle", packed["patrol_cycle"], 14),
    ])


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--json", type=Path, default=DEFAULT_JSON)
    parser.add_argument("--header", type=Path, default=DEFAULT_HEADER)
    parser.add_argument("--c", type=Path, default=DEFAULT_C)
    parser.add_argument("--check", action="store_true", help="validate without writing outputs")
    args = parser.parse_args()
    try:
        world = json.loads(args.source.read_text(encoding="utf-8"))
        packed = validate_and_pack(world)
    except (OSError, json.JSONDecodeError, DesignError) as error:
        parser.error(str(error))
    if not args.check:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.header.parent.mkdir(parents=True, exist_ok=True)
        args.c.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(packed, indent=2) + "\n", encoding="utf-8", newline="\n")
        args.header.write_text(render_header(packed), encoding="utf-8", newline="\n")
        args.c.write_text(render_c(packed), encoding="utf-8", newline="\n")
    print(f"Moon Below world PASS: rooms=14 threat_nodes=10 sha256={packed['table_sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
