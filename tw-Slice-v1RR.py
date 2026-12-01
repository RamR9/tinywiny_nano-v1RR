
"""
TinyWiny V13 - Standalone GWL Slicer
==================================

Features:
    - TinyWinyBuild .twbuild import
    - Fixed and adaptive Z slicing
    - Flat and spherical substrates
    - Pillar geometry and tilted pillars
    - Shell contours
    - Solid hatch
    - Rectangular / triangular scaffold
    - Automatic top and bottom skins
    - Rectangular and hexagonal writing blocks
    - XY and Z block overlap
    - GWL master job export
    - Independent GWL export for every nonempty writing cell
    - Bounded dynamic multiprocessing scheduling
    - Spatially filtered, cached geometry calculations
    - Tkinter XY preview
    - Export manifest and settings

Requirements:
    pip install shapely

Run:
    py twbuild_v10_multicore.py

IMPORTANT:
    Experimental GWL generator.
    Validate exported writing geometry in DeScribe.
    Do not assume machine compatibility from parsing alone.
"""

import os
import csv
import json
import math
import hashlib
import shutil
import queue
import tempfile
import threading
import traceback
import re
import tkinter as tk

from pathlib import Path
from collections import defaultdict, OrderedDict
from bisect import bisect_left, bisect_right
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
from tkinter import ttk, filedialog, messagebox

from shapely.geometry import (
    Point,
    Polygon,
    LineString,
    GeometryCollection,
    box,
)

from shapely.affinity import (
    translate,
    rotate,
)

from shapely.ops import (
    unary_union,
    polygonize,
)

EPS = 1e-7
VERSION = "13.0"


# ============================================================
# GEOMETRY UTILITIES
# ============================================================

def empty():
    return GeometryCollection()


def clean(shape):
    if shape.is_empty:
        return shape
    return shape if shape.is_valid else shape.buffer(0)


def circle(x, y, radius, resolution=32):
    if radius <= EPS:
        return empty()
    return Point(x, y).buffer(radius, resolution=resolution)


def polygons(shape):
    if shape.is_empty:
        return []

    if shape.geom_type == "Polygon":
        return [shape]

    result = []

    for part in getattr(shape, "geoms", []):
        result.extend(polygons(part))

    return result


def lines(shape):
    if shape.is_empty:
        return []

    if shape.geom_type == "LineString":
        return [shape] if shape.length > EPS else []

    result = []

    for part in getattr(shape, "geoms", []):
        result.extend(lines(part))

    return result


def intersects_bounds(a, b):
    return not (
        a[2] < b[0]
        or a[0] > b[2]
        or a[3] < b[1]
        or a[1] > b[3]
    )


def float3(values):
    return tuple(float(x) for x in values)


def canonical_hash(value):
    payload = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")

    return hashlib.sha256(payload).hexdigest()


# ============================================================
# TWBUILD LOADING
# ============================================================

def top_height(sub, x, y):
    h = float(sub["thickness"])

    radius = sub.get("sphere_radius")

    if radius is None:
        return h

    radius = float(radius)
    outer = float(sub["outer_radius"])

    if radius <= outer:
        raise ValueError(
            "Sphere radius must exceed substrate outer radius."
        )

    r2 = x*x + y*y

    return (
        h
        + math.sqrt(max(0, radius*radius-r2))
        - math.sqrt(max(0, radius*radius-outer*outer))
    )


def surface_normal(sub, x, y):
    radius = sub.get("sphere_radius")

    if radius is None:
        return [0.0, 0.0, 1.0]

    radius = float(radius)

    nx = x/radius
    ny = y/radius

    nz = math.sqrt(
        max(0, 1-nx*nx-ny*ny)
    )

    return [nx, ny, nz]


def regenerate_placements(sub, pillars, profile):
    array = pillars["array"]

    px = float(array["pitch_x"])
    py = float(array["pitch_y"])

    if px <= 0 or py <= 0:
        raise ValueError("Invalid pillar pitch.")

    clearance_outer = float(
        array.get("outer_clearance", 0)
    )

    clearance_inner = float(
        array.get("inner_clearance", 0)
    )

    envelope = max(
        (r for _, r in profile),
        default=0,
    )

    hexagonal = (
        array.get("grid_type") == "Hexagonal grid"
    )

    positions = []

    rect = sub.get("rectangle_size")

    if rect:
        hx = float(rect[0])/2-clearance_outer-envelope
        hy = float(rect[1])/2-clearance_outer-envelope

        if hx >= 0 and hy >= 0:
            jmax = math.floor(hy/py)

            for j in range(-jmax, jmax+1):
                shift = px/2 if hexagonal and j % 2 else 0

                imin = math.ceil(
                    (-hx-shift-EPS)/px
                )

                imax = math.floor(
                    (hx-shift+EPS)/px
                )

                for i in range(imin, imax+1):
                    positions.append(
                        (i*px+shift, j*py)
                    )

    else:
        outer = (
            float(sub["outer_radius"])
            - clearance_outer
            - envelope
        )

        inner = float(
            sub.get("inner_radius", 0)
        )

        if inner > 0:
            inner += clearance_inner+envelope

        if outer >= inner:
            jmax = math.floor(outer/py)

            for j in range(-jmax, jmax+1):
                y = j*py

                xmax = math.sqrt(
                    max(0, outer*outer-y*y)
                )

                shift = px/2 if hexagonal and j % 2 else 0

                imin = math.ceil(
                    (-xmax-shift-EPS)/px
                )

                imax = math.floor(
                    (xmax-shift+EPS)/px
                )

                for i in range(imin, imax+1):
                    x = i*px+shift

                    if x*x+y*y >= inner*inner-EPS:
                        positions.append((x, y))

    expected = int(
        pillars.get("count", len(positions))
    )

    if len(positions) != expected:
        raise ValueError(
            f"Regenerated {len(positions)} pillars, "
            f"but expected {expected}."
        )

    return [
        {
            "id": i,
            "position": [
                x,
                y,
                top_height(sub, x, y),
            ],
            "surface_normal": surface_normal(
                sub, x, y
            ),
        }
        for i, (x, y) in enumerate(positions)
    ]


def load_twbuild(path):
    doc = json.loads(
        Path(path).read_text(
            encoding="utf-8-sig"
        )
    )

    if doc.get("format") != "TinyWinyBuild":
        raise ValueError("Not a TinyWinyBuild file.")

    if doc.get("format_version") != 1:
        raise ValueError(
            "Unsupported TinyWinyBuild version."
        )

    if doc.get("units") != "micrometers":
        raise ValueError(
            "Expected micrometer units."
        )

    integrity = doc.get("integrity")

    if integrity:
        original = {
            k: v
            for k, v in doc.items()
            if k != "integrity"
        }

        expected = integrity.get("sha256")

        if expected and canonical_hash(original) != expected:
            raise ValueError(
                "TWBuild SHA-256 integrity check failed."
            )

    model = doc["model"]
    sub = model["substrate"]
    pillars = model["pillars"]

    allowed = (
        "Solid disk",
        "Annular ring",
        "Spherical top disk",
        "Rectangular plate",
    )

    if sub["type"] not in allowed:
        raise ValueError(
            "Unsupported substrate: "
            + str(sub["type"])
        )

    profile = [
        (float(z), float(r))
        for z, r in pillars.get(
            "profile_z_radius", []
        )
    ]

    profile.sort()

    placements = pillars.get("placements", [])

    if pillars.get("enabled", False):
        if not pillars.get(
            "placements_expanded", True
        ):
            placements = regenerate_placements(
                sub,
                pillars,
                profile,
            )
    else:
        placements = []

    doc["_profile"] = profile
    doc["_placements"] = placements

    return doc


# ============================================================
# PILLAR GEOMETRY
# ============================================================

def pillar_radius(profile, z):
    if not profile:
        return 0.0

    if (
        z < profile[0][0]-EPS
        or z > profile[-1][0]+EPS
    ):
        return 0.0

    for (z0, r0), (z1, r1) in zip(
        profile,
        profile[1:],
    ):
        if z0-EPS <= z <= z1+EPS:
            if abs(z1-z0) < EPS:
                return max(0, r1)

            t = (z-z0)/(z1-z0)

            return max(
                0,
                r0+(r1-r0)*t,
            )

    return max(0, profile[-1][1])


def transform_vertex(x, y, z, position, normal):
    nx, ny, nz = normal

    if 1+nz <= EPS:
        raise ValueError(
            "Unsupported inverted pillar normal."
        )

    k = 1/(1+nz)

    px, py, pz = position

    return (
        px+(1-nx*nx*k)*x-nx*ny*k*y+nx*z,
        py-nx*ny*k*x+(1-ny*ny*k)*y+ny*z,
        pz-nx*x-ny*y+nz*z,
    )


def pillar_mesh(profile, placement, facets=40):
    rings = []

    for z, r in profile:
        ring = []

        for i in range(facets):
            a = 2*math.pi*i/facets

            ring.append(
                transform_vertex(
                    r*math.cos(a),
                    r*math.sin(a),
                    z,
                    placement["position"],
                    placement["surface_normal"],
                )
            )

        rings.append(ring)

    triangles = []

    for a, b in zip(rings, rings[1:]):
        for i in range(facets):
            j = (i+1) % facets

            triangles.append(
                (a[i], a[j], b[j])
            )

            triangles.append(
                (a[i], b[j], b[i])
            )

    return triangles


def triangle_section(triangle, z):
    points = []

    edges = (
        (triangle[0], triangle[1]),
        (triangle[1], triangle[2]),
        (triangle[2], triangle[0]),
    )

    for a, b in edges:
        da = a[2]-z
        db = b[2]-z

        if abs(da) < EPS and abs(db) < EPS:
            continue

        if (
            (da <= 0 <= db or db <= 0 <= da)
            and abs(da-db) > EPS
        ):
            t = da/(da-db)

            point = (
                a[0]+t*(b[0]-a[0]),
                a[1]+t*(b[1]-a[1]),
            )

            if not any(
                math.dist(point, q) < 1e-5
                for q in points
            ):
                points.append(point)

    if len(points) < 2:
        return None

    return LineString(points[:2])


def tilted_pillar_section(profile, placement, z):
    segments = []

    for triangle in pillar_mesh(
        profile, placement
    ):
        segment = triangle_section(
            triangle, z
        )

        if segment is not None and segment.length > EPS:
            segments.append(segment)

    if not segments:
        return empty()

    merged = unary_union(segments)
    found = list(polygonize(merged))

    if not found:
        return empty()

    return clean(unary_union(found))


# ============================================================
# SUBSTRATE GEOMETRY
# ============================================================

def substrate_section(sub, z):
    if z < -EPS:
        return empty()

    kind = sub["type"]
    thickness = float(sub["thickness"])

    if kind == "Rectangular plate":
        if z > thickness+EPS:
            return empty()

        sx, sy = map(
            float,
            sub["rectangle_size"],
        )

        return box(
            -sx/2,
            -sy/2,
            sx/2,
            sy/2,
        )

    outer = float(sub["outer_radius"])
    inner = float(sub.get("inner_radius", 0))

    if kind == "Spherical top disk":
        radius = float(sub["sphere_radius"])

        if radius <= outer:
            raise ValueError(
                "Invalid spherical substrate radius."
            )

        base = (
            thickness
            - math.sqrt(radius*radius-outer*outer)
        )

        if z > thickness+EPS:
            # The spherical surface is highest at the center.
            maximum = base+radius

            if z > maximum+EPS:
                return empty()

            outer = min(
                outer,
                math.sqrt(
                    max(
                        0,
                        radius*radius-(z-base)**2,
                    )
                ),
            )

    elif z > thickness+EPS:
        return empty()

    result = circle(0, 0, outer)

    if inner > EPS:
        result = result.difference(
            circle(0, 0, inner)
        )

    return clean(result)


def _nearby_placements(doc, region):
    """Find potentially intersecting pillars without scanning the full array.

    For tilted pillars the XY displacement is bounded by the local profile's
    largest |z| plus its largest radius (a conservative rigid-rotation bound).
    """
    if region is None:
        return doc["_placements"]

    profile = doc["_profile"]
    reach = max((abs(z) + r for z, r in profile), default=0.0) + EPS
    xmin, ymin, xmax, ymax = region.bounds

    if _WORKER_DOC is doc and _WORKER_PLACEMENTS_X is not None:
        lo = bisect_left(_WORKER_PLACEMENT_COORDS, xmin - reach)
        hi = bisect_right(_WORKER_PLACEMENT_COORDS, xmax + reach)
        candidates = _WORKER_PLACEMENTS_X[lo:hi]
    else:
        candidates = doc["_placements"]

    return [p for p in candidates if
            xmin - reach <= float(p["position"][0]) <= xmax + reach and
            ymin - reach <= float(p["position"][1]) <= ymax + reach]


def _cached_substrate_section(doc, z):
    """Per-process, bounded Z-layer substrate cache (not a cell cache)."""
    if _WORKER_DOC is not doc:
        return substrate_section(doc["model"]["substrate"], z)
    key = round(z, 9)
    if key in _WORKER_SUBSTRATE_CACHE:
        _WORKER_SUBSTRATE_CACHE.move_to_end(key)
        return _WORKER_SUBSTRATE_CACHE[key]
    shape = substrate_section(doc["model"]["substrate"], z)
    _WORKER_SUBSTRATE_CACHE[key] = shape
    if len(_WORKER_SUBSTRATE_CACHE) > 96:
        _WORKER_SUBSTRATE_CACHE.popitem(last=False)
    return shape


def geometry_at(doc, z, region=None):
    model = doc["model"]
    sub = model["substrate"]
    pieces = []

    def add(piece):
        if region is not None and not piece.is_empty:
            piece = piece.intersection(region)
        if not piece.is_empty:
            pieces.append(piece)

    add(_cached_substrate_section(doc, z))

    support = model.get("lower_support")
    if support:
        height = float(support["height"])
        if -height-EPS <= z <= EPS:
            result = circle(0, 0, float(support["outer"]))
            inner = float(support.get("inner", 0))
            if inner > EPS:
                result = result.difference(circle(0, 0, inner))
            add(result)

    extension = model.get("side_extension")
    if extension:
        z0 = float(extension["z0"])
        z1 = float(extension["z1"])
        if z0-EPS <= z <= z1+EPS:
            add(box(float(extension["x0"]), float(extension["y0"]),
                    float(extension["x1"]), float(extension["y1"])))

    profile = doc["_profile"]
    if profile:
        maximum_radius = max((r for _, r in profile), default=0)
        zmin, zmax = profile[0][0], profile[-1][0]

        for placement in _nearby_placements(doc, region):
            px, py, pz = float3(placement["position"])
            nx, ny, nz = float3(placement["surface_normal"])
            if abs(nx) + abs(ny) < 1e-8:
                radius = pillar_radius(profile, z-pz)
                if radius > EPS:
                    # Bounding-box rejection before constructing Shapely circles.
                    if region is not None:
                        xmin, ymin, xmax, ymax = region.bounds
                        if px + radius < xmin or px - radius > xmax or py + radius < ymin or py - radius > ymax:
                            continue
                    add(circle(px, py, radius))
            else:
                lower = pz + zmin - maximum_radius
                upper = pz + zmax + maximum_radius
                if lower-EPS <= z <= upper+EPS:
                    section = tilted_pillar_section(profile, placement, z)
                    if not section.is_empty:
                        add(section)

    if not pieces:
        return empty()
    return clean(unary_union(pieces))


# ============================================================
# HATCHING AND TOOLPATHS
# ============================================================

def line_hatch(
    region,
    pitch,
    angle,
    origin=(0, 0),
):
    if region.is_empty:
        return []

    if pitch <= 0:
        raise ValueError(
            "Hatch pitch must be positive."
        )

    rotated = rotate(
        region,
        -angle,
        origin=origin,
    )

    xmin, ymin, xmax, ymax = rotated.bounds

    ox, oy = origin

    kmin = math.floor(
        (xmin-ox)/pitch
    )

    kmax = math.ceil(
        (xmax-ox)/pitch
    )

    paths = []

    for k in range(kmin, kmax+1):
        x = ox+k*pitch

        cutter = LineString([
            (x, ymin-2),
            (x, ymax+2),
        ])

        intersection = rotated.intersection(
            cutter
        )

        for part in lines(intersection):
            coords = list(part.coords)

            if k % 2:
                coords.reverse()

            restored = rotate(
                LineString(coords),
                angle,
                origin=origin,
            )

            paths.append(
                list(restored.coords)
            )

    return paths


def skin_region(doc, shape, z, cfg, region=None):
    if (
        shape.is_empty
        or cfg["fill_mode"] != "Shell + Scaffold"
    ):
        return empty()

    regions = []

    top = cfg["top_skin_thickness"]
    bottom = cfg["bottom_skin_thickness"]

    if top > 0:
        above = geometry_at(
            doc,
            z+top+0.001,
            region,
        )

        regions.append(
            shape.difference(above)
        )

    if bottom > 0:
        below = geometry_at(
            doc,
            z-bottom-0.001,
            region,
        )

        regions.append(
            shape.difference(below)
        )

    if not regions:
        return empty()

    return clean(unary_union(regions))


def is_skin_layer(z, cfg):
    spacing = cfg["skin_layer_height"]

    if spacing <= 0:
        return False

    origin = cfg["skin_origin"]

    n = round(
        (z-origin)/spacing
    )

    return abs(
        z-(origin+n*spacing)
    ) < 0.00002


def toolpaths(
    shape,
    layer_index,
    z,
    cfg,
    skin=None,
    hatch_origin=(0, 0),
):
    if shape.is_empty:
        return []

    result = []

    count = cfg["shell_count"]
    spacing = cfg["shell_pitch"]

    for n in range(count):
        offset = (
            n+0.5
        )*spacing

        contour = shape.buffer(
            -offset,
            join_style=1,
        )

        for poly in polygons(contour):
            result.append(
                (
                    "shell",
                    list(poly.exterior.coords),
                )
            )

            for ring in poly.interiors:
                result.append(
                    (
                        "shell",
                        list(ring.coords),
                    )
                )

    interior = shape.buffer(
        -count*spacing
    )

    if interior.is_empty:
        return result

    angle = (
        0 if layer_index % 2 == 0 else 90
    )

    if cfg["fill_mode"] == "Solid":
        for path in line_hatch(
            interior,
            cfg["hatch_pitch"],
            angle,
            hatch_origin,
        ):
            result.append(
                ("solid", path)
            )

        return result

    if skin is None:
        skin = empty()

    if not skin.is_empty:
        skin = clean(
            interior.intersection(skin)
        )

    skin_layer = is_skin_layer(
        z, cfg
    )

    scaffold = (
        interior.difference(skin)
        if skin_layer and not skin.is_empty
        else interior
    )

    if cfg["walls"]:
        if cfg["scaffold_pattern"] == "Triangular":
            angles = (0, 60, 120)
        else:
            angles = (0, 90)

        for a in angles:
            for path in line_hatch(
                scaffold,
                cfg["wall_pitch"],
                a,
                hatch_origin,
            ):
                result.append(
                    ("scaffold", path)
                )

    if cfg["floors"]:
        if any(
            abs(z-f) < 1e-5
            for f in cfg["floor_levels"]
        ):
            for path in line_hatch(
                scaffold,
                cfg["hatch_pitch"],
                angle,
                hatch_origin,
            ):
                result.append(
                    ("scaffold", path)
                )

    if skin_layer and not skin.is_empty:
        for path in line_hatch(
            skin,
            cfg["skin_hatch_pitch"],
            angle,
            hatch_origin,
        ):
            result.append(
                ("skin", path)
            )

    return result


# ============================================================
# Z LAYER GENERATION
# ============================================================

def layers_for(doc, cfg):
    low = float(
        doc["bounds"]["min"][2]
    )

    high = float(
        doc["bounds"]["max"][2]
    )

    if high <= low:
        raise ValueError(
            "Invalid model Z bounds."
        )

    critical = {
        low,
        high,
        0.0,
        float(
            doc["model"]["substrate"]["thickness"]
        ),
    }

    sub = doc["model"]["substrate"]

    if sub.get("sphere_radius"):
        critical.add(
            top_height(sub, 0, 0)
        )

    support = doc["model"].get(
        "lower_support"
    )

    if support:
        critical.add(
            -float(support["height"])
        )

    extension = doc["model"].get(
        "side_extension"
    )

    if extension:
        critical.add(
            float(extension["z0"])
        )

        critical.add(
            float(extension["z1"])
        )

    floors = []

    if (
        cfg["fill_mode"] == "Shell + Scaffold"
        and cfg["floors"]
    ):
        k = 0

        while (
            low+k*cfg["floor_pitch"]
            <= high+EPS
        ):
            value = round(
                low+k*cfg["floor_pitch"],
                6,
            )

            floors.append(value)
            critical.add(value)
            k += 1

    cfg["floor_levels"] = floors
    cfg["skin_origin"] = low

    if (
        cfg["fill_mode"] == "Shell + Scaffold"
        and (
            cfg["top_skin_thickness"] > 0
            or cfg["bottom_skin_thickness"] > 0
        )
    ):
        k = 0

        while (
            low+k*cfg["skin_layer_height"]
            <= high+EPS
        ):
            critical.add(
                round(
                    low+k*cfg["skin_layer_height"],
                    6,
                )
            )

            k += 1

    critical = sorted(
        z
        for z in critical
        if low-EPS <= z <= high+EPS
    )

    layers = [low]
    z = low

    while z < high-EPS:
        if cfg["slicing"] == "Fixed":
            step = cfg["z_fixed"]

        else:
            probe = min(
                cfg["z_max"],
                max(
                    cfg["z_min"],
                    0.25,
                ),
            )

            a = geometry_at(
                doc,
                min(high, z+1e-5),
            )

            b = geometry_at(
                doc,
                min(high, z+probe),
            )

            change = (
                a.symmetric_difference(b).area
                / max(
                    a.length*probe,
                    EPS,
                )
            )

            factor = min(
                1,
                max(0, change),
            )

            step = (
                cfg["z_max"]
                - (
                    cfg["z_max"]
                    - cfg["z_min"]
                )*factor
            )

        target = min(
            high,
            z+step,
        )

        index = bisect_right(
            critical,
            z+1e-5,
        )

        if index < len(critical):
            boundary = critical[index]

            if boundary < target-1e-5:
                target = boundary

        new_z = round(
            target,
            6,
        )

        if new_z <= z+1e-5:
            new_z = round(
                min(
                    high,
                    z+max(
                        cfg["z_min"],
                        0.001,
                    ),
                ),
                6,
            )

        if new_z <= z:
            raise ValueError(
                "Z layer generation stalled."
            )

        z = new_z
        layers.append(z)

        if len(layers) > 100000:
            raise ValueError(
                "More than 100,000 Z layers."
            )

    return layers


# ============================================================
# WRITING BLOCK GEOMETRY
# ============================================================

def block_polygon(cx, cy, cfg):
    if cfg["block_shape"] == "Rectangle":
        hx = (
            cfg["block_x"]
            + cfg["xy_overlap"]
        )/2

        hy = (
            cfg["block_y"]
            + cfg["xy_overlap"]
        )/2

        poly = box(
            -hx,
            -hy,
            hx,
            hy,
        )

    else:
        radius = (
            cfg["hex_size"]
            + cfg["xy_overlap"]
        )/math.sqrt(3)

        points = []

        for i in range(6):
            a = math.radians(
                30+60*i
            )

            points.append((
                radius*math.cos(a),
                radius*math.sin(a),
            ))

        poly = Polygon(points)

    poly = rotate(
        poly,
        cfg["rotation"],
        origin=(0, 0),
    )

    return translate(
        poly,
        xoff=cx,
        yoff=cy,
    )


def make_blocks(doc, cfg):
    xmin, ymin = map(
        float,
        doc["bounds"]["min"][:2],
    )

    xmax, ymax = map(
        float,
        doc["bounds"]["max"][:2],
    )

    diameter = math.hypot(
        xmax-xmin,
        ymax-ymin,
    )

    if cfg["block_shape"] == "Rectangle":
        px = cfg["block_x"]
        py = cfg["block_y"]

    else:
        px = cfg["hex_size"]
        py = (
            cfg["hex_size"]
            * math.sqrt(3)/2
        )

    extent = (
        diameter
        + abs(cfg["offset_x"])
        + abs(cfg["offset_y"])
    )

    n = (
        math.ceil(
            extent/min(px, py)
        )
        + 3
    )

    if (2*n+1)**2 > 300000:
        raise ValueError(
            "Excessive XY block count."
        )

    angle = math.radians(
        cfg["rotation"]
    )

    blocks = []

    for j in range(-n, n+1):
        for i in range(-n, n+1):
            shift = (
                0.5
                if (
                    cfg["block_shape"] == "Hexagon"
                    and j % 2
                )
                else 0
            )

            x = px*(i+shift)
            y = py*j

            cx = (
                cfg["offset_x"]
                + x*math.cos(angle)
                - y*math.sin(angle)
            )

            cy = (
                cfg["offset_y"]
                + x*math.sin(angle)
                + y*math.cos(angle)
            )

            poly = block_polygon(
                cx, cy, cfg
            )

            if not intersects_bounds(
                poly.bounds,
                (xmin, ymin, xmax, ymax),
            ):
                continue

            blocks.append((
                f"{i}_{j}",
                (cx, cy),
                poly,
                (i, j),
            ))

    if cfg["order"] == "Center outward":
        blocks.sort(
            key=lambda b: math.hypot(
                *b[1]
            )
        )

    elif cfg["order"] == "Nearest neighbor":
        pending = blocks
        ordered = []
        previous = (0, 0)

        while pending:
            index = min(
                range(len(pending)),
                key=lambda k: math.dist(
                    previous,
                    pending[k][1],
                ),
            )

            item = pending.pop(index)
            ordered.append(item)
            previous = item[1]

        blocks = ordered

    else:
        blocks.sort(
            key=lambda b: (
                b[3][1],
                (
                    b[3][0]
                    if b[3][1] % 2 == 0
                    else -b[3][0]
                ),
            )
        )

    return blocks


def z_blocks(doc, cfg):
    low = float(
        doc["bounds"]["min"][2]
    )

    high = float(
        doc["bounds"]["max"][2]
    )

    height = cfg["block_height"]
    overlap = cfg["z_overlap"]

    blocks = []
    k = 0

    while low+k*height < high-EPS:
        z0 = max(
            low,
            low+k*height-overlap/2,
        )

        z1 = min(
            high,
            low+(k+1)*height+overlap/2,
        )

        blocks.append(
            (k, z0, z1)
        )

        k += 1

    return blocks


# ============================================================
# GWL WRITING
# ============================================================

def write_gwl(path, lines):
    Path(path).write_text(
        "\n".join(lines)+"\n",
        encoding="utf-8",
    )


def write_path(
    output,
    kind,
    coordinates,
    z,
    cx,
    cy,
):
    output.write(
        f"LaserPower ${kind}LaserPower\n"
    )

    output.write(
        f"ScanSpeed ${kind}ScanSpeed\n"
    )

    for x, y in coordinates:
        output.write(
            f"{x-cx:.6f} "
            f"{y-cy:.6f} "
            f"{z:.6f}\n"
        )

    output.write("Write\n")


def clip_path(coords, poly):
    if len(coords) < 2:
        return []

    path = LineString(coords)

    if path.length <= EPS:
        return []

    if not path.intersects(poly):
        return []

    return lines(
        path.intersection(poly)
    )


def write_cell(
    doc,
    cfg,
    layers,
    zgroup,
    block,
    path,
    local=False,
):
    zk, z0, z1 = zgroup

    name, (cx, cy), poly, _ = block

    count = 0
    length = 0.0

    guard = max(
        2.0,
        cfg["shell_count"] * cfg["shell_pitch"]
        + 2.0 * max(cfg["hatch_pitch"], cfg["wall_pitch"], cfg["skin_hatch_pitch"]),
    )
    region = poly.buffer(guard, join_style=2)

    with Path(path).open(
        "w",
        encoding="utf-8",
        newline="\n",
    ) as output:
        output.write(
            "% TinyWiny V13 experimental local GWL\n"
        )

        for index, z in enumerate(layers):
            if z < z0-EPS or z > z1+EPS:
                continue

            shape = geometry_at(
                doc, z, region
            )

            if shape.is_empty:
                continue

            skin = (
                skin_region(
                    doc,
                    shape,
                    z,
                    cfg,
                    region,
                )
                if is_skin_layer(z, cfg)
                else None
            )

            origin = (
                (0, 0)
                if local
                else (0, 0)
            )

            # Shape and skin have already been spatially clipped by
            # geometry_at(), before the expensive union operations.

            paths = toolpaths(
                shape,
                index,
                z,
                cfg,
                skin,
                origin,
            )

            for kind, coords in paths:
                for segment in clip_path(
                    coords,
                    poly,
                ):
                    if segment.length <= EPS:
                        continue

                    sector = cfg.get("_job_sector")
                    if sector is not None:
                        segment = segment.intersection(sector).difference(cfg["_job_prior"])
                    for piece in lines(segment):
                        write_path(output, kind, piece.coords, z, cx, cy)
                        count += 1
                        length += piece.length

    if count == 0:
        Path(path).unlink(
            missing_ok=True
        )

    return count, length


# Initialized once per process (Windows spawn-compatible).
# The per-process cache contains substrate sections only; every writing cell
# still gets its own GWL file with independently calculated toolpaths.
_WORKER_DOC = None
_WORKER_CFG = None
_WORKER_LAYERS = None
_WORKER_BLOCKS = None
_WORKER_ZGROUPS = None
_WORKER_PLACEMENTS_X = None
_WORKER_PLACEMENT_COORDS = None
_WORKER_SUBSTRATE_CACHE = OrderedDict()


def init_export_worker(doc, cfg, layers, blocks=None, zgroups=None):
    global _WORKER_DOC, _WORKER_CFG, _WORKER_LAYERS
    global _WORKER_BLOCKS, _WORKER_ZGROUPS
    global _WORKER_PLACEMENTS_X, _WORKER_PLACEMENT_COORDS
    global _WORKER_SUBSTRATE_CACHE
    _WORKER_DOC, _WORKER_CFG, _WORKER_LAYERS = doc, cfg, layers
    _WORKER_BLOCKS, _WORKER_ZGROUPS = blocks, zgroups
    _WORKER_PLACEMENTS_X = sorted(doc["_placements"], key=lambda p: float(p["position"][0]))
    _WORKER_PLACEMENT_COORDS = [float(p["position"][0]) for p in _WORKER_PLACEMENTS_X]
    _WORKER_SUBSTRATE_CACHE = OrderedDict()


def export_cell_task(task):
    """Lightweight task: pass indices, not large Shapely block geometries."""
    zi, bi, filepath = task
    return write_cell(
        _WORKER_DOC, _WORKER_CFG, _WORKER_LAYERS,
        _WORKER_ZGROUPS[zi], _WORKER_BLOCKS[bi], filepath,
    )


def fallback_export(
    doc, cfg, layers, blocks, zgroups, files, stem, progress,
):
    """Bounded, completion-driven multicore export with stable final order.

    Every XY/Z cell is calculated and exported independently. Work is kept
    in-flight only up to 2x CPU workers, limiting memory and IPC overhead.
    """
    total = len(blocks) * len(zgroups)
    if not total:
        return [], 1

    workers = min(max(1, int(cfg["cores"]) if cfg["multicore"] else 1), total)

    def tasks():
        for zi, zgroup in enumerate(zgroups):
            zk = zgroup[0]
            for bi, block in enumerate(blocks):
                filename = f"{stem}_z{zk:03d}_{block[0]}.gwl"
                yield zi, bi, str(files / filename)

    def manifest_row(task, result):
        zi, bi, filepath = task
        count, length = result
        if not count:
            return None
        zk, z0, z1 = zgroups[zi]
        name, (cx, cy), _, _ = blocks[bi]
        return {
            "filename": Path(filepath).name,
            "block": name,
            "z_block": zk,
            "center_x_um": cx,
            "center_y_um": cy,
            "z_min_um": z0,
            "z_max_um": z1,
            "trajectories": count,
            "writing_um": round(length, 3),
        }

    manifest = []
    if workers == 1:
        init_export_worker(doc, cfg, layers, blocks, zgroups)
        for done, task in enumerate(tasks(), 1):
            row = manifest_row(task, export_cell_task(task))
            if row is not None:
                manifest.append(row)
            progress(done, total)
    else:
        with ProcessPoolExecutor(
            max_workers=workers,
            initializer=init_export_worker,
            initargs=(doc, cfg, layers, blocks, zgroups),
        ) as executor:
            task_iterator = iter(tasks())
            pending = {}

            def fill_queue():
                while len(pending) < workers * 2:
                    task = next(task_iterator, None)
                    if task is None:
                        break
                    pending[executor.submit(export_cell_task, task)] = task

            fill_queue()
            done_count = 0
            while pending:
                completed, _ = wait(pending, return_when=FIRST_COMPLETED)
                for future in completed:
                    task = pending.pop(future)
                    row = manifest_row(task, future.result())
                    if row is not None:
                        manifest.append(row)
                    done_count += 1
                    progress(done_count, total)
                fill_queue()

    # Completion order is nondeterministic; restore writing order for GWL job.
    order = {block[0]: index for index, block in enumerate(blocks)}
    manifest.sort(key=lambda row: (row["z_block"], order[row["block"]]))
    return manifest, workers


# ============================================================
# MASTER JOB GENERATION
# ============================================================

def job_sectors(doc, cfg):
    n = int(cfg.get("job_parts", "1"))
    if n == 1:
        return []
    if n not in (2, 4, 8):
        raise ValueError("Choose 1, 2, 4 or 8 jobs.")
    xmin, ymin = map(float, doc["bounds"]["min"][:2])
    xmax, ymax = map(float, doc["bounds"]["max"][:2])
    cx, cy = (xmin+xmax)/2, (ymin+ymax)/2
    r = 4 * max(math.hypot(xmax-xmin, ymax-ymin), 1)
    angle = math.radians(cfg.get("job_angle", 0))
    rays = [(cx+r*math.cos(angle+2*math.pi*i/n),
             cy+r*math.sin(angle+2*math.pi*i/n)) for i in range(n)]
    sectors = []
    for i in range(n):
        if n == 2:
            a = angle + i*math.pi
            mid = (cx+r*math.cos(a+math.pi/2), cy+r*math.sin(a+math.pi/2))
            poly = Polygon([(cx,cy), rays[i], mid, rays[(i+1)%n]])
        else:
            poly = Polygon([(cx,cy), rays[i], rays[(i+1)%n]])
        sectors.append(poly)
    return sectors


def generate_master(root, results, cfg):
    """Flatten data dispatch paths to master-relative paths; keep cell files separate."""
    root = Path(root)
    wait_seconds = float(cfg.get("job_wait", 15))
    if not math.isfinite(wait_seconds) or wait_seconds < 0:
        raise ValueError("Job wait must be finite and nonnegative.")
    first = results[0]
    header = (root / first["folder"] / first["job_file"]).read_text(encoding="utf-8").splitlines()
    master = [line for line in header if not line.lower().startswith("include ")]
    master += ["% MASTER: common parameters, sequential sections", "% Verify stage sign, Z state and objective clearance before execution"]
    position = [0.0, 0.0]
    for i, result in enumerate(results):
        folder = result["folder"]
        master.append(f"% Section {i+1}")
        if i:
            master.append(f"Wait {wait_seconds:g}")
            for axis, value in zip("XY", position):
                if abs(value) > EPS:
                    master.append(f"MoveStage{axis} {-value:.6f}")
            master.append(f"Wait {wait_seconds:g}")
            position = [0.0, 0.0]
        data = (root / folder / result["data_file"]).read_text(encoding="utf-8").splitlines()
        for line in data:
            if line.startswith("include "):
                relative = line[8:]
                target = root / folder / Path(relative.replace("\\", "/"))
                if not target.is_file():
                    raise FileNotFoundError(target)
                master.append(f"include {folder}\\{relative}")
            else:
                master.append(line)
                for j, axis in enumerate("XY"):
                    if line.startswith(f"MoveStage{axis} "):
                        position[j] += float(line.split()[1])
        result["commanded_stage_endpoint_um"] = position.copy()
    write_gwl(root / "MASTER_job.gwl", master)


def export_job(doc, cfg, source, destination, progress):
    sectors = job_sectors(doc, cfg)
    if not sectors:
        return _export_single_job(doc, cfg, source, destination, progress)
    root = Path(tempfile.mkdtemp(prefix=Path(source).stem+"_split_", dir=destination))
    results = []
    prior = empty()
    try:
        for i, sector in enumerate(sectors):
            part = f"part_{i+1:02d}"
            overlap = float(cfg.get("job_overlap", 0))
            if not math.isfinite(overlap) or overlap < 0:
                raise ValueError("Job overlap must be finite and nonnegative.")
            expanded = sector.buffer(overlap/2, join_style=2) if overlap else sector
            settings = dict(cfg, _job_sector=expanded, _job_prior=empty() if overlap else prior)
            result = _export_single_job(doc, settings, Path(source).stem+"_"+part,
                root/part, lambda done,total,i=i: progress(i*1000+int(1000*done/max(total,1)),len(sectors)*1000))
            results.append(dict(result, folder=part, sector_vertices=list(sector.exterior.coords)))
            prior = unary_union([prior, sector])
        generate_master(root, results, cfg)
        (root/"assembly.json").write_text(json.dumps({"parts":results,
            "coordinate_system":"Original model origin for every job. Master returns commanded XY to origin between sections; physical stage and Z state require validation.",
            "master_job":"MASTER_job.gwl",
            "machine_validated":False}, indent=2), encoding="utf-8")
    except Exception:
        shutil.rmtree(root, ignore_errors=True)
        raise
    return dict(layers=results[0]["layers"], blocks=sum(r["blocks"] for r in results),
        unique=sum(r["unique"] for r in results), reused=0, workers=max(r["workers"] for r in results), folder=str(root), jobs=len(results))


def _export_single_job(
    doc,
    cfg,
    source,
    destination,
    progress,
):
    layers = layers_for(
        doc, cfg
    )

    blocks = make_blocks(
        doc, cfg
    )

    sector = cfg.get("_job_sector")
    if sector is not None:
        blocks = [b for b in blocks if b[2].intersection(sector).area > EPS]

    zgroups = z_blocks(
        doc, cfg
    )

    if len(blocks)*len(zgroups) > 100000:
        raise ValueError(
            "More than 100,000 writing blocks. "
            "Increase block dimensions."
        )

    stem = re.sub(
        r"[^A-Za-z0-9_-]",
        "_",
        Path(source).stem,
    )

    output = Path(destination)

    files = output/(
        stem+"_files"
    )

    files.mkdir(
        parents=True,
        exist_ok=True,
    )

    manifest, workers = fallback_export(
        doc,
        cfg,
        layers,
        blocks,
        zgroups,
        files,
        stem,
        progress,
    )

    if not manifest:
        raise ValueError(
            "No GWL writing paths generated."
        )

    job = [
        "% TinyWiny V13 experimental GWL job",
        "% VERIFY IN DESCRIBE BEFORE MACHINE USE",
        "InvertZAxis 1",
        "GalvoScanMode",
        "ContinuousMode",
        "PiezoSettlingTime 10",
        "GalvoAcceleration 10",
        "StageVelocity 200",
        "XOffset 0",
        "YOffset 0",
        "ZOffset 0",
        "PowerScaling 1.0",
    ]

    for kind in (
        "shell",
        "scaffold",
        "solid",
        "skin",
    ):
        job.append(
            f"var ${kind}LaserPower = "
            f"{cfg['laser_power']:g}"
        )

        job.append(
            f"var ${kind}ScanSpeed = "
            f"{cfg['scan_speed']:g}"
        )

    job.append(
        f"include {stem}_data.gwl"
    )

    write_gwl(
        output/(stem+"_job.gwl"),
        job,
    )

    data = [
        "% TinyWiny V13 block order"
    ]

    previous = (0.0, 0.0)

    for sequence, row in enumerate(
        manifest,
        1,
    ):
        row["sequence"] = sequence

        cx = row["center_x_um"]
        cy = row["center_y_um"]

        dx = cx-previous[0]
        dy = cy-previous[1]

        if abs(dx) > EPS:
            data.append(
                f"MoveStageX {dx:.6f}"
            )

        if abs(dy) > EPS:
            data.append(
                f"MoveStageY {dy:.6f}"
            )

        data.append(
            f"include {stem}_files\\"
            f"{row['filename']}"
        )

        previous = (cx, cy)

    write_gwl(
        output/(stem+"_data.gwl"),
        data,
    )

    with (
        output/"print_manifest.csv"
    ).open(
        "w",
        encoding="utf-8",
        newline="",
    ) as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=list(
                manifest[0].keys()
            ),
        )

        writer.writeheader()
        writer.writerows(manifest)

    settings = {k:v for k,v in cfg.items() if not k.startswith("_job_")}
    if sector is not None:
        settings["job_sector_vertices"] = list(sector.exterior.coords)

    settings.update({
        "version": VERSION,
        "source": Path(source).name,
        "layers": layers,
        "worker_count": workers,
        "block_placements": len(manifest),
        "unique_gwl_files": len(manifest),
        "reused_placements": 0,
        "machine_validated": False,
        "optimization": (
            "Independent cells; spatial filtering; dynamic multicore scheduling"
        ),
    })

    (
        output/"export_settings.json"
    ).write_text(
        json.dumps(
            settings,
            indent=2,
        ),
        encoding="utf-8",
    )

    # Human-readable copy of all slicing parameters and export settings.
    # The existing JSON settings export is preserved unchanged.
    with (output/"export_parameters.txt").open(
        "w", encoding="utf-8"
    ) as parameter_file:
        parameter_file.write("TinyWiny V13 - Slicing and Export Parameters\n")
        parameter_file.write("=" * 48 + "\n\n")
        for key, value in settings.items():
            if key == "layers":
                parameter_file.write(f"{key} ({len(value)} values):\n")
                for index, layer_z in enumerate(value):
                    parameter_file.write(f"  {index:06d}: {layer_z}\n")
            else:
                parameter_file.write(
                    f"{key}: {json.dumps(value, ensure_ascii=False, default=str)}\n"
                )

    return {
        "layers": len(layers),
        "blocks": len(manifest),
        "unique": len(manifest),
        "reused": 0,
        "workers": workers,
        "folder": str(output),
        "job_file": stem+"_job.gwl",
        "data_file": stem+"_data.gwl",
    }


# ============================================================
# TKINTER GUI
# ============================================================

class Application:

    def __init__(self, root, path):
        self.root = root
        self.doc = None
        self.path = None
        self.vars = {}
        self.exporting = False
        self.events = queue.Queue()
        self.preview_pending = None
        self.preview_zoom = 1.0
        self.preview_pan_x = 0.0
        self.preview_pan_y = 0.0
        self.preview_drag_start = None

        root.title(
            "TinyWiny V13 - All Cells Slicer"
        )

        root.geometry(
            "1280x900"
        )

        container = ttk.Frame(root)
        container.pack(
            fill="both",
            expand=True,
        )

        left = ttk.Frame(
            container,
            padding=8,
        )

        left.pack(
            side="left",
            fill="y",
        )

        right = ttk.Frame(
            container,
            padding=4,
        )

        right.pack(
            side="right",
            fill="both",
            expand=True,
        )

        scroll = tk.Canvas(
            left,
            width=350,
            highlightthickness=0,
        )

        scrollbar = ttk.Scrollbar(
            left,
            orient="vertical",
            command=scroll.yview,
        )

        scroll.configure(
            yscrollcommand=scrollbar.set
        )

        scrollbar.pack(
            side="right",
            fill="y",
        )

        scroll.pack(
            side="left",
            fill="y",
        )

        controls = ttk.Frame(
            scroll
        )

        scroll.create_window(
            (0, 0),
            window=controls,
            anchor="nw",
        )

        controls.bind(
            "<Configure>",
            lambda e: scroll.configure(
                scrollregion=scroll.bbox(
                    "all"
                )
            ),
        )

        scroll.bind(
            "<MouseWheel>",
            lambda e: scroll.yview_scroll(
                -int(e.delta/120),
                "units",
            ),
        )

        def group(title):
            frame = ttk.LabelFrame(
                controls,
                text=title,
                padding=6,
            )

            frame.pack(
                fill="x",
                pady=4,
            )

            return frame

        def field(
            frame,
            key,
            label,
            default,
            integer=False,
        ):
            row = ttk.Frame(frame)
            row.pack(
                fill="x",
                pady=2,
            )

            ttk.Label(
                row,
                text=label,
            ).pack(
                side="left",
            )

            var = (
                tk.IntVar(value=default)
                if integer
                else tk.DoubleVar(value=default)
            )

            ttk.Entry(
                row,
                textvariable=var,
                width=12,
            ).pack(
                side="right",
            )

            self.vars[key] = var

        def choice(
            frame,
            key,
            label,
            options,
            default,
        ):
            ttk.Label(
                frame,
                text=label,
            ).pack(
                anchor="w",
            )

            var = tk.StringVar(
                value=default
            )

            ttk.Combobox(
                frame,
                textvariable=var,
                values=options,
                state="readonly",
            ).pack(
                fill="x",
            )

            self.vars[key] = var

        def check(
            frame,
            key,
            label,
            default,
        ):
            var = tk.BooleanVar(
                value=default
            )

            ttk.Checkbutton(
                frame,
                text=label,
                variable=var,
            ).pack(
                anchor="w",
            )

            self.vars[key] = var

        g = group("Model")

        ttk.Button(
            g,
            text="Open .twbuild",
            command=self.open_model,
        ).pack(
            fill="x",
        )

        self.model_label = ttk.Label(
            g,
            text="No model loaded",
            wraplength=320,
        )

        self.model_label.pack(
            anchor="w",
        )

        g = group("Independent print jobs")
        choice(g, "job_parts", "Number of XY sectors", ["1", "2", "4", "8"], "1")
        field(g, "job_angle", "Split rotation (degrees)", 0.0)
        field(g, "job_overlap", "Job stitching overlap (um)", 0.0)
        field(g, "job_wait", "Between-job wait (s)", 15.0)

        g = group("Slicing")

        choice(
            g,
            "slicing",
            "Layer strategy",
            ["Adaptive", "Fixed"],
            "Adaptive",
        )

        field(
            g,
            "z_min",
            "Adaptive minimum Z (um)",
            0.2,
        )

        field(
            g,
            "z_max",
            "Adaptive maximum Z (um)",
            1.0,
        )

        field(
            g,
            "z_fixed",
            "Fixed Z (um)",
            1.0,
        )

        g = group("Filling")

        choice(
            g,
            "fill_mode",
            "Filling mode",
            ["Shell + Scaffold", "Solid"],
            "Shell + Scaffold",
        )

        field(
            g,
            "shell_count",
            "Shell count",
            11,
            True,
        )

        field(
            g,
            "shell_pitch",
            "Shell spacing (um)",
            0.5,
        )

        field(
            g,
            "hatch_pitch",
            "Solid/floor hatch (um)",
            0.5,
        )

        choice(
            g,
            "scaffold_pattern",
            "Scaffold pattern",
            ["Rectangular", "Triangular"],
            "Rectangular",
        )

        field(
            g,
            "wall_pitch",
            "Scaffold wall pitch (um)",
            25.0,
        )

        field(
            g,
            "floor_pitch",
            "Scaffold floor pitch (um)",
            30.0,
        )

        check(
            g,
            "walls",
            "Scaffold walls",
            True,
        )

        check(
            g,
            "floors",
            "Scaffold floors",
            True,
        )

        g = group("Top and bottom skins")

        field(
            g,
            "top_skin_thickness",
            "Top skin thickness (um)",
            10.0,
        )

        field(
            g,
            "bottom_skin_thickness",
            "Bottom skin thickness (um)",
            5.0,
        )

        field(
            g,
            "skin_layer_height",
            "Skin layer height (um)",
            1.0,
        )

        field(
            g,
            "skin_hatch_pitch",
            "Skin hatch pitch (um)",
            0.5,
        )

        g = group("XY writing blocks")

        check(
            g,
            "show_blocks",
            "Show writing blocks",
            True,
        )

        check(
            g,
            "show_block_numbers",
            "Show block numbers",
            False,
        )

        check(
            g,
            "show_toolpaths",
            "Show toolpaths",
            True,
        )

        choice(
            g,
            "block_shape",
            "Block shape",
            ["Rectangle", "Hexagon"],
            "Hexagon",
        )

        field(
            g,
            "block_x",
            "Rectangle X (um)",
            200.0,
        )

        field(
            g,
            "block_y",
            "Rectangle Y (um)",
            200.0,
        )

        field(
            g,
            "hex_size",
            "Hexagon pitch (um)",
            200.0,
        )

        field(
            g,
            "xy_overlap",
            "XY overlap (um)",
            2.0,
        )

        field(
            g,
            "rotation",
            "Rotation (degrees)",
            0.0,
        )

        field(
            g,
            "offset_x",
            "Offset X (um)",
            0.0,
        )

        field(
            g,
            "offset_y",
            "Offset Y (um)",
            0.0,
        )

        choice(
            g,
            "order",
            "Block order",
            [
                "Row by row",
                "Nearest neighbor",
                "Center outward",
            ],
            "Row by row",
        )

        g = group("Z writing blocks")

        field(
            g,
            "block_height",
            "Z block height (um)",
            109.0,
        )

        field(
            g,
            "z_overlap",
            "Z overlap (um)",
            1.0,
        )

        g = group("Writing parameters")

        field(
            g,
            "laser_power",
            "Laser power",
            55.0,
        )

        field(
            g,
            "scan_speed",
            "Scan speed (um/s)",
            85000.0,
        )

        g = group("Multiprocessing")

        count = os.cpu_count() or 1

        ttk.Label(
            g,
            text=(
                f"Logical CPUs detected: {count}"
            ),
        ).pack(
            anchor="w",
        )

        check(
            g,
            "multicore",
            "Enable multiprocessing",
            True,
        )

        field(
            g,
            "cores",
            "Worker processes",
            max(1, count-1),
            True,
        )

        g = group("Actions")

        ttk.Button(
            g,
            text="Update preview",
            command=self.preview,
        ).pack(
            fill="x",
            pady=2,
        )

        self.export_button = ttk.Button(
            g,
            text="EXPORT DESCRIBE JOB",
            command=self.start_export,
        )

        self.export_button.pack(
            fill="x",
            pady=2,
        )

        self.progress = ttk.Progressbar(
            g,
            maximum=100,
        )

        self.progress.pack(
            fill="x",
            pady=4,
        )

        self.status = tk.StringVar(
            value="Ready"
        )

        ttk.Label(
            g,
            textvariable=self.status,
            wraplength=315,
        ).pack(
            anchor="w",
        )

        self.canvas = tk.Canvas(
            right,
            bg="white",
        )

        self.canvas.pack(
            fill="both",
            expand=True,
        )

        self.canvas.bind(
            "<Configure>",
            lambda e: self.schedule_preview(),
        )

        # Preview-only zoom and pan controls.
        self.canvas.bind("<MouseWheel>", self.zoom_preview)
        self.canvas.bind("<Button-4>", lambda e: self.zoom_preview(e, 1))
        self.canvas.bind("<Button-5>", lambda e: self.zoom_preview(e, -1))
        self.canvas.bind("<ButtonPress-1>", self.start_preview_pan)
        self.canvas.bind("<B1-Motion>", self.pan_preview)
        self.canvas.bind("<ButtonRelease-1>", self.stop_preview_pan)

        bottom = ttk.Frame(
            right
        )

        bottom.pack(
            fill="x",
        )

        self.z_value = tk.DoubleVar(
            value=0
        )

        self.z_slider = tk.Scale(
            bottom,
            from_=0,
            to=100,
            resolution=0.1,
            orient="horizontal",
            variable=self.z_value,
            label="Preview Z (um)",
        )

        self.z_slider.pack(
            fill="x",
        )

        self.root.after(
            150,
            lambda: self.load(path),
        )

    def config(self):
        cfg = {
            key: var.get()
            for key, var in self.vars.items()
        }

        for key in ("job_overlap", "job_wait"):
            if not math.isfinite(cfg[key]) or cfg[key] < 0:
                raise ValueError(f"{key} must be finite and nonnegative.")

        positive = (
            "z_min",
            "z_max",
            "z_fixed",
            "shell_pitch",
            "hatch_pitch",
            "wall_pitch",
            "floor_pitch",
            "skin_layer_height",
            "skin_hatch_pitch",
            "block_x",
            "block_y",
            "hex_size",
            "block_height",
        )

        for key in positive:
            if cfg[key] <= 0:
                raise ValueError(
                    f"{key} must be positive."
                )

        if cfg["z_min"] > cfg["z_max"]:
            raise ValueError(
                "Adaptive minimum exceeds maximum."
            )

        if cfg["shell_count"] < 0:
            raise ValueError(
                "Shell count cannot be negative."
            )

        if (
            cfg["top_skin_thickness"] < 0
            or cfg["bottom_skin_thickness"] < 0
        ):
            raise ValueError(
                "Skin thickness cannot be negative."
            )

        if (
            cfg["xy_overlap"] < 0
            or cfg["xy_overlap"] >= min(
                cfg["block_x"],
                cfg["block_y"],
                cfg["hex_size"],
            )
        ):
            raise ValueError(
                "Invalid XY overlap."
            )

        if (
            cfg["z_overlap"] < 0
            or cfg["z_overlap"] >= cfg["block_height"]
        ):
            raise ValueError(
                "Invalid Z overlap."
            )

        if not (
            0 <= cfg["laser_power"] <= 100
        ):
            raise ValueError(
                "Laser power must be 0 to 100."
            )

        if cfg["scan_speed"] <= 0:
            raise ValueError(
                "Scan speed must be positive."
            )

        if not (
            1 <= cfg["cores"] <= (os.cpu_count() or 1)
        ):
            raise ValueError(
                "Invalid CPU worker count."
            )

        cfg["floor_levels"] = []

        if self.doc is not None:
            cfg["skin_origin"] = float(
                self.doc["bounds"]["min"][2]
            )
        else:
            cfg["skin_origin"] = 0.0

        return cfg

    def open_model(self):
        path = filedialog.askopenfilename(
            title="Open TinyWiny build",
            filetypes=[
                (
                    "TinyWiny Build",
                    "*.twbuild",
                )
            ],
        )

        if path:
            self.load(path)

    def load(self, path):
        if not path:
            return

        try:
            doc = load_twbuild(
                path
            )

            self.doc = doc
            self.path = Path(path)

            z0 = float(
                doc["bounds"]["min"][2]
            )

            z1 = float(
                doc["bounds"]["max"][2]
            )

            self.z_slider.configure(
                from_=z0,
                to=z1,
            )

            self.z_value.set(
                float(
                    doc["model"]["substrate"]["thickness"]
                )
            )

            self.model_label.configure(
                text=(
                    f"{self.path.name}\n"
                    f"{doc['model']['substrate']['type']}\n"
                    f"Pillars: {len(doc['_placements']):,}\n"
                    f"Z: {z0:g} to {z1:g} um"
                )
            )

            self.preview()

        except Exception as exc:
            messagebox.showerror(
                "Load failed",
                str(exc),
            )

    def schedule_preview(self):
        if self.preview_pending is not None:
            self.root.after_cancel(
                self.preview_pending
            )

        self.preview_pending = self.root.after(
            300,
            self.preview,
        )

    def zoom_preview(self, event, direction=None):
        if direction is None:
            direction = 1 if event.delta > 0 else -1
        old_zoom = self.preview_zoom
        self.preview_zoom = max(0.1, min(100.0, old_zoom * (1.2 if direction > 0 else 1/1.2)))
        # Keep the point under the mouse stationary while zooming.
        factor = self.preview_zoom / old_zoom
        cx = self.canvas.winfo_width() / 2
        cy = self.canvas.winfo_height() / 2
        self.preview_pan_x = event.x - cx - factor * (event.x - cx - self.preview_pan_x)
        self.preview_pan_y = event.y - cy - factor * (event.y - cy - self.preview_pan_y)
        self.schedule_preview()

    def start_preview_pan(self, event):
        self.preview_drag_start = (event.x, event.y)

    def pan_preview(self, event):
        if self.preview_drag_start is None:
            return
        x, y = self.preview_drag_start
        self.preview_pan_x += event.x - x
        self.preview_pan_y += event.y - y
        self.preview_drag_start = (event.x, event.y)
        self.schedule_preview()

    def stop_preview_pan(self, event):
        self.preview_drag_start = None

    def preview(self):
        self.preview_pending = None

        if self.doc is None or self.exporting:
            return

        try:
            cfg = self.config()
            z = float(
                self.z_value.get()
            )

            shape = geometry_at(
                self.doc,
                z,
            )

            self.canvas.delete(
                "all"
            )

            xmin, ymin = map(
                float,
                self.doc["bounds"]["min"][:2],
            )

            xmax, ymax = map(
                float,
                self.doc["bounds"]["max"][:2],
            )

            width = max(
                100,
                self.canvas.winfo_width(),
            )

            height = max(
                100,
                self.canvas.winfo_height(),
            )

            scale = min(
                (width-50)/max(xmax-xmin, 1),
                (height-50)/max(ymax-ymin, 1),
            )
            scale *= self.preview_zoom

            def screen(point):
                x, y = point

                return (
                    (
                        x-(xmin+xmax)/2
                    )*scale+width/2+self.preview_pan_x,
                    height/2+self.preview_pan_y-(
                        y-(ymin+ymax)/2
                    )*scale,
                )

            for poly in polygons(shape):
                for ring in [
                    poly.exterior,
                    *poly.interiors,
                ]:
                    flat = [
                        v
                        for p in ring.coords
                        for v in screen(p)
                    ]

                    if len(flat) >= 4:
                        self.canvas.create_line(
                            *flat,
                            fill="#333333",
                            width=2,
                        )

            if (
                cfg["show_toolpaths"]
                and shape.area < 1e7
            ):
                skin = (
                    skin_region(
                        self.doc,
                        shape,
                        z,
                        cfg,
                    )
                    if is_skin_layer(z, cfg)
                    else None
                )

                paths = toolpaths(
                    shape,
                    0,
                    z,
                    cfg,
                    skin,
                )

                colors = {
                    "shell": "#c43b3b",
                    "scaffold": "#078a80",
                    "solid": "#2367b7",
                    "skin": "#dc8a00",
                }

                for kind, coords in paths[:3500]:
                    flat = [
                        v
                        for p in coords
                        for v in screen(p)
                    ]

                    if len(flat) >= 4:
                        self.canvas.create_line(
                            *flat,
                            fill=colors[kind],
                        )

            block_count = 0

            if cfg["show_blocks"]:
                blocks = make_blocks(
                    self.doc,
                    cfg,
                )

                block_count = len(blocks)

                for i, block in enumerate(
                    blocks,
                    1,
                ):
                    name, center, poly, ij = block

                    flat = [
                        v
                        for p in poly.exterior.coords
                        for v in screen(p)
                    ]

                    self.canvas.create_line(
                        *flat,
                        fill="#7a35c4",
                        width=1.8,
                        dash=(6, 3),
                    )

                    if (
                        cfg["show_block_numbers"]
                        and i <= 500
                    ):
                        x, y = screen(center)

                        self.canvas.create_text(
                            x,
                            y,
                            text=str(i),
                            fill="#55248b",
                            font=(
                                "Arial",
                                9,
                                "bold",
                            ),
                        )

            for i, sector in enumerate(job_sectors(self.doc, cfg)):
                visible = sector.intersection(box(xmin,ymin,xmax,ymax))
                for poly in polygons(visible):
                    self.canvas.create_line(*[v for p in poly.exterior.coords for v in screen(p)], fill="#e07819", width=2, dash=(5,3))
                    self.canvas.create_text(*screen(poly.representative_point().coords[0]), text=f"Job {i+1}", fill="#b35400", font=("Arial",12,"bold"))

            self.status.set(
                f"Z={z:.2f} um | "
                f"Area={shape.area:,.1f} um² | "
                f"XY blocks={block_count}"
            )

        except Exception as exc:
            self.status.set(
                "Preview error: "
                + str(exc)
            )

    def start_export(self):
        if self.doc is None:
            return

        if self.exporting:
            return

        try:
            cfg = self.config()

            folder = filedialog.askdirectory(
                title="Choose GWL export folder"
            )

            if not folder:
                return

            self.exporting = True

            self.export_button.configure(
                state="disabled"
            )

            self.progress["value"] = 0

            self.status.set(
                "Preparing export..."
            )

            self.events = queue.Queue()

            thread = threading.Thread(
                target=self.export_worker,
                args=(cfg, folder),
                daemon=True,
            )

            thread.start()

            self.root.after(
                100,
                self.poll_export,
            )

        except Exception as exc:
            messagebox.showerror(
                "Export error",
                str(exc),
            )

    def export_worker(self, cfg, folder):
        try:
            result = export_job(
                self.doc,
                cfg,
                self.path,
                folder,
                lambda done, total: self.events.put(
                    (
                        "progress",
                        (done, total),
                    )
                ),
            )

            self.events.put(
                ("done", result)
            )

        except Exception:
            self.events.put(
                (
                    "error",
                    traceback.format_exc(),
                )
            )

    def poll_export(self):
        try:
            while True:
                kind, payload = (
                    self.events.get_nowait()
                )

                if kind == "progress":
                    done, total = payload

                    self.progress["value"] = (
                        100*done/max(total, 1)
                    )

                    self.status.set(
                        f"Exporting: {done}/{total}"
                    )

                elif kind == "done":
                    self.exporting = False

                    self.export_button.configure(
                        state="normal"
                    )

                    self.progress["value"] = 100

                    message = (
                        f"Export complete.\n\n"
                        f"Jobs: {payload.get('jobs', 1)}\n"
                        f"Layers: {payload['layers']}\n"
                        f"Block placements: {payload['blocks']}\n"
                        f"Unique GWL files: {payload['unique']}\n"
                        f"CPU workers: {payload['workers']}\n\n"
                        f"{payload['folder']}\n\n"
                        f"Verify in DeScribe before machine use."
                    )

                    self.status.set(
                        message
                    )

                    messagebox.showinfo(
                        "TinyWiny V13",
                        message,
                    )

                    return

                elif kind == "error":
                    self.exporting = False

                    self.export_button.configure(
                        state="normal"
                    )

                    self.status.set(
                        "Export failed"
                    )

                    messagebox.showerror(
                        "Export error",
                        payload,
                    )

                    return

        except queue.Empty:
            pass

        self.root.after(
            100,
            self.poll_export,
        )


# ============================================================
# ENTRY POINT
# ============================================================

def main():
    root = tk.Tk()

    root.withdraw()

    path = filedialog.askopenfilename(
        title="Select TinyWiny model",
        filetypes=[
            (
                "TinyWiny model",
                "*.twbuild",
            )
        ],
    )

    if not path:
        root.destroy()
        return

    root.deiconify()

    Application(
        root,
        path,
    )

    root.mainloop()


if __name__ == "__main__":
    main()
