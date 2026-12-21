"""Combine aligned STL files into a single multi-material 3MF assembly."""
import argparse
from colorsys import hsv_to_rgb
import json
from pathlib import Path
import re
from zipfile import BadZipFile

import numpy as np
from stl import mesh

from . import Region, write_3mf
from .orca import OrcaProject


def indexed_mesh(triangles):
    """Index exact XYZ matches within a single region, preserving triangle winding."""
    triangles = np.asarray(triangles)
    if triangles.ndim != 3 or triangles.shape[1:] != (3, 3) or not len(triangles):
        raise ValueError("Expected a non-empty STL triangle array")
    vertices, inverse = np.unique(triangles.reshape(-1, 3), axis=0, return_inverse=True)
    return vertices, inverse.reshape(-1, 3)


def _label(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Expected a non-empty material name")
    return value


def _palette(index):
    rgb = hsv_to_rgb((0.60 + index * 0.61803398875) % 1, 0.75, 0.92)
    return "#" + bytes(round(x * 255) for x in rgb).hex().upper()


def _resolve(paths, materials):
    labels = [p.stem for p in paths]
    assigned = set()
    for key, label in materials.items():
        matches = [i for i, p in enumerate(paths) if p == Path(key)]
        if not matches:
            matches = [i for i, p in enumerate(paths) if p.name == key]
        if len(matches) != 1 or matches[0] in assigned:
            raise ValueError(f"Missing, ambiguous or repeated STL mapping: {key}")
        assigned.add(matches[0])
        labels[matches[0]] = _label(label)
    for i, label in enumerate(labels):
        if i not in assigned and labels.count(label) > 1:
            raise ValueError(f"Explicitly map duplicate material name: {label}")
    return labels


def validate_regions(paths, regions):
    """Require closed solids and reject positive-volume intersections across materials."""
    from itertools import combinations
    try:
        import manifold3d as m
    except ImportError as exc:
        raise ValueError("Install anchorscad-3mf[validation] for --check-overlap") from exc

    solids = []
    for path, region in zip(paths, regions, strict=True):
        if not np.isfinite(region.vertices).all():
            raise ValueError(f"{path}: non-finite coordinates")
        try:
            points = np.ascontiguousarray(region.vertices, dtype=np.float64)
            faces = np.ascontiguousarray(region.triangles, dtype=np.uint64)
            solid = m.Manifold(m.Mesh64(points, faces))
        except m.ManifoldError as exc:
            raise ValueError(f"{path} ({region.material}): expected a closed solid: {exc}") from exc
        if solid.status() != m.Error.NoError or solid.is_empty() or solid.volume() <= 0:
            raise ValueError(f"{path} ({region.material}): expected a closed, outward-oriented solid")
        solids.append((path, region.material, solid, solid.bounding_box()))

    problems = []
    for (a, ma, left, la), (b, mb, right, rb) in combinations(solids, 2):
        if ma == mb or any(la[i+3] <= rb[i] or rb[i+3] <= la[i] for i in range(3)):
            continue
        try:
            common = left ^ right
            volume = common.volume()
        except m.ManifoldError as exc:
            raise ValueError(f"Intersection failed for {a} and {b}: {exc}") from exc
        if common.status() != m.Error.NoError:
            raise ValueError(f"Intersection failed for {a} and {b}: {common.status()}")
        if volume > 0:
            problems.append(f"{a} ({ma}) and {b} ({mb}) overlap by {volume:.9g} mm^3")
    if problems:
        raise ValueError("\n".join(problems))


def stl_to_3mf(stl_files, output, *, materials=None, colors=None, template=None,
               filaments=None, match_colors=False, name="Model", check_overlap=False):
    """Convert STL paths in their shared millimetre frame. Return selected Orca slots."""
    paths = [Path(p) for p in stl_files]
    labels = _resolve(paths, materials or {})
    colors = colors or {}
    if colors.keys() - set(labels):
        raise ValueError("Color references an unknown material")
    if template is None and (filaments or match_colors):
        raise ValueError("Filament mapping requires --template")
    if match_colors and set(labels) - colors.keys() - (filaments or {}).keys():
        raise ValueError("Supply real colors or explicit slots for color matching")
    palette = {label: colors.get(label, _palette(i))
               for i, label in enumerate(dict.fromkeys(labels))}
    if any(not isinstance(c, str) or not re.fullmatch("#[0-9a-fA-F]{6}", c)
           for c in palette.values()):
        raise ValueError("Expected colors in #RRGGBB format")
    regions = []
    for path, label in zip(paths, labels):
        if path.suffix.lower() != ".stl":
            raise ValueError(f"Expected STL input: {path}")
        try:
            data = mesh.Mesh.from_file(str(path), calculate_normals=False)
            points, faces = indexed_mesh(data.vectors)
        except (AssertionError, ValueError, EOFError, IndexError) as error:
            raise ValueError(f"Invalid STL: {path}: {error}") from error
        regions.append(Region(points, faces, label, palette[label]))
    if check_overlap:
        validate_regions(paths, regions)
    if template is None:
        return write_3mf(regions, output, name=name)
    return template.write_model(regions, output, name=name,
                                filament_by_material=filaments, match_colors=match_colors)


def _pairs(entries, convert=str):
    result = {}
    for entry in entries:
        key, sep, value = entry.rpartition("=")
        if not sep or not key or not value or key in result:
            raise ValueError(f"Expected unique KEY=VALUE pairs: {entry}")
        result[key] = convert(value)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path, nargs="+", metavar="INPUT.stl")
    parser.add_argument("output", type=Path, metavar="OUTPUT.3mf")
    parser.add_argument("--name", help="Assembly name (default: output stem)")
    parser.add_argument("--map", type=Path, help="JSON with materials, colors and filaments maps")
    parser.add_argument("--material", action="append", default=[], metavar="FILE=NAME")
    parser.add_argument("--color", "--colour", action="append", default=[], metavar="NAME=#RRGGBB")
    parser.add_argument("--template", type=Path, help="Orca project supplying the palette")
    parser.add_argument("--filament", action="append", default=[], metavar="NAME=SLOT")
    parser.add_argument("--match-colors", "--match-colours", action="store_true",
                        help="Match remaining supplied display colors to unused filament slots")
    parser.add_argument("--check-overlap", action="store_true",
                        help="Require closed solids and reject shared volume across materials")
    args = parser.parse_args(argv)
    try:
        if args.output.suffix.lower() != ".3mf":
            raise ValueError("Output must end in .3mf")
        if args.output.exists():
            raise ValueError(f"Output already exists: {args.output}")
        settings = json.loads(args.map.read_text(encoding="utf-8-sig")) if args.map else {}
        if not isinstance(settings, dict) or settings.keys() - {"materials", "colors", "filaments"}:
            raise ValueError("Expected a JSON object containing materials, colors or filaments")
        if not all(isinstance(obj, dict) for obj in settings.values()):
            raise ValueError("Each mapping must be a JSON object")
        slots = stl_to_3mf(
            args.inputs, args.output, name=args.name or args.output.stem,
            materials={**settings.get("materials", {}), **_pairs(args.material)},
            colors={**settings.get("colors", {}), **_pairs(args.color)},
            filaments={**settings.get("filaments", {}), **_pairs(args.filament, int)},
            template=OrcaProject(args.template) if args.template else None,
            match_colors=args.match_colors, check_overlap=args.check_overlap)
    except (OSError, ValueError, KeyError, BadZipFile) as error:
        parser.error(str(error))
    print(f"Wrote {args.output} from {len(args.inputs)} STL files")
    for label, slot in (slots or {}).items():
        print(f"{label}: filament {slot}")


if __name__ == "__main__":
    main()
