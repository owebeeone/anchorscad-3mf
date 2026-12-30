"""Edit geometry-only Orca projects while retaining unknown settings and binary entries."""
from copy import copy
from dataclasses import dataclass
import json
from pathlib import Path
from shutil import copyfileobj
from zipfile import ZipFile

from lxml import etree

from . import parse_xml

SETTINGS = "Metadata/model_settings.config"
PROJECT = "Metadata/project_settings.config"


@dataclass(frozen=True)
class Part:
    object_id: int
    part_id: int
    name: str
    filament: int


def _get(node, key, fallback):
    field = node.find(f"metadata[@key='{key}']")
    return field.get("value") if field is not None else fallback


def _set(node, key, value):
    field = node.find(f"metadata[@key='{key}']")
    if field is None:
        field = etree.Element("metadata", key=key)
        node.insert(0, field)
    field.set("value", str(value))


class OrcaProject:
    """Read an existing project and save targeted changes to a new archive."""

    def __init__(self, filename):
        self.source = Path(filename).resolve()
        with ZipFile(self.source) as archive:
            names = archive.namelist()
            if len(names) != len(set(names)):
                raise ValueError("Duplicate archive entry")
            if any(n.lower().endswith((".gcode", ".bgcode")) for n in names):
                raise ValueError("Edit an unsliced project")
            self._original = archive.read(SETTINGS)
            self._root = parse_xml(self._original)
            self.colors = tuple(json.loads(archive.read(PROJECT))["filament_colour"])
        self._dirty = False

    def _nodes(self):
        for obj in self._root.findall("object"):
            for part in obj.findall("part"):
                yield obj, part

    def parts(self):
        return [Part(int(o.get("id")), int(p.get("id")), _get(p, "name", ""),
                     int(_get(p, "extruder", _get(o, "extruder", "1"))))
                for o, p in self._nodes()]

    def set_part(self, object_id, part_id, *, filament=None, name=None):
        """Use one-based slots from this project's palette. Never guess a material."""
        matches = [p for o, p in self._nodes()
                   if (int(o.get("id")), int(p.get("id"))) == (object_id, part_id)]
        if len(matches) != 1:
            raise ValueError("Expected exactly one matching object and part")
        if filament is not None and (type(filament) is not int or not 1 <= filament <= len(self.colors)):
            raise ValueError("Filament slot outside project palette")
        if name is not None:
            _set(matches[0], "name", name)
        if filament is not None:
            _set(matches[0], "extruder", filament)
        self._dirty |= name is not None or filament is not None

    def save(self, destination):
        """Create a new file. Untouched entries retain their decompressed bytes."""
        with ZipFile(self.source) as src:
            if src.read(SETTINGS) != self._original:
                raise ValueError("Source settings changed since opening")
            with ZipFile(destination, "x") as dst:
                dst.comment = src.comment
                for entry in src.infolist():
                    if self._dirty and entry.filename == SETTINGS:
                        dst.writestr(entry, etree.tostring(self._root.getroottree(),
                                     encoding="utf-8", xml_declaration=True))
                    else:
                        with src.open(entry) as inp, dst.open(copy(entry), "w") as out:
                            copyfileobj(inp, out)

    def _assign(self, materials, explicit, match_colors):
        """Reserve overrides, then unique template names, then unused RGB matches."""
        mapping = dict(explicit or {})
        if mapping.keys() - materials.keys():
            raise ValueError("Assignment references an unknown material")
        for name in materials.keys() - mapping.keys():
            choices = {p.filament for p in self.parts() if p.name == name and p.filament}
            if len(choices) == 1:
                mapping[name] = choices.pop()
            elif choices:
                raise ValueError(f"Ambiguous template slots for {name}")
        if any(type(i) is not int or not 1 <= i <= len(self.colors) for i in mapping.values()):
            raise ValueError("Filament slot outside project palette")
        available = set(range(1, len(self.colors) + 1)) - set(mapping.values())
        pending = {n: c for n, c in materials.items() if n not in mapping}
        if pending and not match_colors:
            raise ValueError(f"Unassigned materials: {list(pending)}")
        if len(pending) > len(available):
            raise ValueError("Too few slots. Assign shared slots explicitly.")

        def distance(name, slot):
            a = bytes.fromhex(pending[name][1:])
            b = bytes.fromhex(self.colors[slot - 1].removeprefix("#")[:6])
            if len(b) != 3:
                raise ValueError("Expected RGB filament color")
            return sum((x - y) ** 2 for x, y in zip(a, b))

        used_colors = {self.colors[i - 1] for i in mapping.values()}
        while pending:
            choices = {s for s in available if self.colors[s - 1] not in used_colors}
            _, name, slot = min((distance(n, s), n, s) for n in pending for s in (choices or available))
            used_colors.add(self.colors[slot - 1])
            mapping[name] = slot
            del pending[name]
            available.remove(slot)
        return mapping

    def write_model(self, regions, destination, *, name="Model",
                    filament_by_material=None, match_colors=False):
        """Replace placeholders with one fresh assembly. Return material-to-slot choices."""
        import numpy as np
        from . import make_model, schema, _write_package

        model = make_model(regions, name=name, slicer_references=True)
        objects = {o.id: o for o in model.resources.objects}
        # This template replacement writes one assembly and optional helpers.
        printable = [item for item in model.build.items if item.printable != 0]
        if len(printable) != 1:
            raise ValueError("Orca template replacement requires one printable assembly")
        assembly = objects[printable[0].objectid]
        parts = [objects[c.objectid] for c in assembly.components.entries]
        if any(p.pid is None for p in parts):
            raise ValueError("Each Orca region needs a material name")
        colors = {m.name: m.displaycolor for m in model.resources.materials.entries}
        slots = self._assign(colors, filament_by_material, match_colors)
        with ZipFile(self.source) as archive:
            settings = archive.read(PROJECT)
            template = parse_xml(archive.read("3D/3dmodel.model"))
        profile = json.loads(settings)
        if tuple(profile["filament_colour"]) != self.colors:
            raise ValueError("Template palette changed since opening")
        # Centre the whole model on the new plate. Region vertices are already aligned.
        bed = np.array([list(map(float, p.split("x"))) for p in profile["printable_area"]])
        low = np.min([p.mesh.vertices.vertices.min(axis=0) for p in parts], axis=0)
        high = np.max([p.mesh.vertices.vertices.max(axis=0) for p in parts], axis=0)
        x, y = (bed.min(axis=0) + bed.max(axis=0) - low[:2] - high[:2]) / 2
        transform = f"1 0 0 0 1 0 0 0 1 {x} {y} {-low[2]}"
        for item in model.build.items:
            item.transform = transform
        generated = schema.SPEC.serialize(model)
        root = etree.Element("model", generated.attrib, nsmap={
            None: schema.ns.xml, "BambuStudio": "http://schemas.bambulab.com/package/2021"})
        root.extend(generated)
        # Orca detects its project dialect from the source application's marker.
        for node in template.findall("{*}metadata"):
            if node.get("name") in ("Application", "BambuStudio:3mfVersion"):
                root.insert(0, copy(node))
        config = etree.Element("config")
        oid = str(assembly.id)
        obj = etree.SubElement(config, "object", id=oid)
        _set(obj, "name", name)
        _set(obj, "extruder", slots[parts[0].name])
        for part in parts:
            entry = etree.SubElement(obj, "part", id=str(part.id), subtype="normal_part")
            _set(entry, "name", part.name)
            _set(entry, "extruder", slots[part.name])
            _set(entry, "matrix", "1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1")
        plate = etree.SubElement(config, "plate")
        _set(plate, "plater_id", 1)
        _set(plate, "locked", "false")
        assemble = etree.SubElement(config, "assemble")
        for index, item in enumerate(model.build.items, 1):
            ident = str(item.objectid)
            if item.printable == 0:
                ref = etree.Element("object", id=ident)
                config.insert(config.index(plate), ref)
                _set(ref, "name", objects[item.objectid].name)
                entry = etree.SubElement(ref, "part", id=ident, subtype="normal_part")
                _set(entry, "name", objects[item.objectid].name)
            instance = etree.SubElement(plate, "model_instance")
            _set(instance, "object_id", ident)
            _set(instance, "instance_id", 0)
            _set(instance, "identify_id", index)
            etree.SubElement(assemble, "assemble_item", object_id=ident,
                             instance_id="0", transform=transform, offset="0 0 0")
        _write_package(root, destination, extras={
            PROJECT: settings, SETTINGS: etree.tostring(config, encoding="utf-8", xml_declaration=True)})
        return slots
