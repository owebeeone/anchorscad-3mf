"""Read and write portable meshes without a CAD or slicer runtime."""
from dataclasses import dataclass
import json
import re
from zipfile import ZipFile, ZIP_DEFLATED

from lxml import etree
import numpy as np

from . import schema as xml
from .instances import mesh_instances


@dataclass(frozen=True)
class Region:
    vertices: np.ndarray
    triangles: np.ndarray
    material: str | None = None
    color: str = "#B0B0B0"
    printable: bool = True
    component: str | None = None  # The id of the thing that it is part of.

    # Optional sRGB bytes indexed by triangle, corner and RGB channel.
    corner_colors: np.ndarray | None = None
    part: str | None = None  # The name of the physical piece that it belongs to.

    def mesh(self):
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", self.color):
            raise ValueError("Expected #RRGGBB color")
        points = np.asarray(self.vertices, dtype=float)
        faces = np.asarray(self.triangles)
        for array in (points, faces):
            if array.ndim != 2 or array.shape[1] != 3 or not len(array):
                raise ValueError("Expected non-empty arrays of triples")
        if not np.isfinite(points).all():
            raise ValueError("Non-finite vertex")
        if faces.dtype.kind not in "iu" or faces.min() < 0 or faces.max() >= len(points):
            raise ValueError("Invalid triangle index")
        return xml.Mesh(xml.Vertices(points), xml.Triangles(faces))


def make_model(regions, *, name="Model", slicer_references=False, annotations=None):
    """One assembly, sharing material resources by name.

    With ``annotations``, each component is an object that holds its regions. See
    ``read_annotations`` for their form.
    """
    labels = (annotations or {}).get("components", {})
    palette, objects, references, groups = {}, [], [], {}
    for region in regions:
        if not region.printable:
            references.append(region)
            continue
        label = region.material
        obj = xml.Object(len(objects) + 2, label or f"Region {len(objects)+1}", mesh=region.mesh(),
                         component=region.component, part=region.part)
        if label:
            index, color = palette.setdefault(label, (len(palette), region.color))
            if color != region.color:
                raise ValueError(f"Conflicting display colors for {label}")
            obj.pid, obj.pindex = 1, index
        objects.append(obj)
        nested = annotations is not None and region.component is not None
        groups.setdefault(region.component if nested else obj.id, []).append(obj.id)
    if not objects:
        raise ValueError("No printable geometry for 3MF export")
    bases = [xml.Base(label, color) for label, (_, color) in palette.items()]
    materials = xml.BaseMaterials(1, bases) if bases else None
    parts = []
    for key, ids in groups.items():
        if isinstance(key, str):
            label = labels.get(key, {}).get("label") or key
            objects.append(xml.Object(len(objects) + 2, label, component=key,
                                      components=xml.Components([xml.Component(i) for i in ids])))
            ids = [objects[-1].id]
        parts.extend(xml.Component(i) for i in ids)
    parts = xml.Components(parts)
    assembly = xml.Object(len(objects) + 2, name, components=parts)
    objects.append(assembly)
    items = [xml.BuildItem(assembly.id)]
    for i, ref in enumerate(references, 1):
        obj = xml.Object(assembly.id + i, ref.material or f"Reference {i}",
                         type="model" if slicer_references else "other", mesh=ref.mesh(),
                         component=ref.component, part=ref.part)
        objects.append(obj)
        if slicer_references:
            items.append(xml.BuildItem(obj.id, printable=0))
    return xml.Model(xml.Resources(materials, _to_xml(annotations), objects), xml.Build(items))


def _to_xml(annotations):
    if not annotations:
        return None
    ontology = annotations.get("ontology")
    return xml.Annotations(
        [xml.ComponentLabel(key, value.get("label"), json.dumps(value["data"]) if "data" in value else None)
         for key, value in annotations.get("components", {}).items()],
        [xml.OntologyNode(key, json.dumps(value)) for key, value in (ontology or {}).get("nodes", {}).items()],
        [xml.OntologyEdge(*edge) for edge in (ontology or {}).get("edges", ())],
        None if ontology is None else 1)


def read_annotations(model):
    """What a model says about its components, as plain data, or None::

        {"components": {"power/C1": {"label": "C1", "data": {"value": "100nF"}}},
         "ontology": {"edges": [["power/C1", "capacitor"]],
                      "nodes": {"capacitor": {"symbol": "C"}}}}

    An edge leads from a name to a broader one. Every part of this is optional.
    """
    found = model.resources.annotations
    if found is None:
        return None
    result = {}
    if found.components:
        result["components"] = {
            c.id: ({} if c.label is None else {"label": c.label})
            | ({} if c.data is None else {"data": json.loads(c.data)}) for c in found.components}
    if found.ontology:
        result["ontology"] = {"edges": [[e.name, e.broader] for e in found.edges or ()],
                              "nodes": {n.name: json.loads(n.data) for n in found.nodes or ()}}
    return result


def parse_xml(data):
    root = etree.fromstring(data, etree.XMLParser(resolve_entities=False, no_network=True))
    if root.getroottree().docinfo.doctype:
        raise ValueError("Unexpected document type")
    return root


def read_model(filename):
    """Read core geometry and all build instances in document order.

    Transforms are retained on items and components, not applied to vertices.
    Consumers decide which instances to print, display or combine.
    """
    with ZipFile(filename) as archive:
        part = "3D/3dmodel.model"
        if "_rels/.rels" in archive.namelist():
            relationships = parse_xml(archive.read("_rels/.rels"))
            for rel in relationships:
                if rel.get("Type") == "http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel":
                    if rel.get("TargetMode") == "External":
                        raise ValueError("External 3MF model relationships are unsupported")
                    part = rel.get("Target", "").lstrip("/")
                    break
        if part not in archive.namelist():
            raise ValueError(f"Missing 3MF model part {part}")
        root = parse_xml(archive.read(part))
    if root.tag != f"{{{xml.ns.xml}}}model":
        raise ValueError("Expected a 3MF core model")
    if root.get("requiredextensions"):
        raise ValueError("Unsupported required extensions in 3MF model")
    build = root.find(f"{{{xml.ns.xml}}}build")
    if build is None:
        raise ValueError("Missing 3MF build")
    # The schema exposes integer flags. XML booleans also allow true/false.
    for item in build.findall(f"{{{xml.ns.xml}}}item"):
        flag = item.get("printable")
        if flag in ("true", "false"):
            item.set("printable", "1" if flag == "true" else "0")
    model = xml.SPEC.deserialize(root)[0]
    if model.build.items is None:
        model.build.items = []
    return model


def _add_corner_colors(root, regions):
    """Keep printable material assignments independent of surface colours."""
    ns = "http://schemas.microsoft.com/3dmanufacturing/material/2015/02"
    resources = root.find("{*}resources")
    # make_model emits the printable meshes first, then reference meshes.
    meshes = resources.findall("{*}object/{*}mesh")
    ordered = [r for r in regions if r.printable] + [r for r in regions if not r.printable]
    next_id = 1 + max(int(obj.get("id")) for obj in resources.findall("{*}object"))
    for region, mesh in zip(ordered, meshes, strict=True):
        if region.corner_colors is None:
            continue
        rgb = np.asarray(region.corner_colors)
        if rgb.dtype != np.uint8 or rgb.shape != (len(region.triangles), 3, 3):
            raise ValueError("Expected uint8 RGB for each triangle corner")
        # A palette per mesh avoids introducing extra seams in its topology.
        packed = rgb.astype(np.uint32) @ np.array([65536, 256, 1], dtype=np.uint32)
        palette, indices = np.unique(packed, return_inverse=True)
        group = etree.Element(f"{{{ns}}}colorgroup", id=str(next_id), nsmap={"m": ns})
        resources.insert(0, group)
        for color in palette:
            etree.SubElement(group, f"{{{ns}}}color", color=f"#{color:06X}")
        triangles = mesh.find("{*}triangles")
        for tri, (a, b, c) in zip(triangles, indices.reshape(-1, 3), strict=True):
            tri.set("pid", str(next_id))
            tri.set("p1", str(a))
            if a != b or a != c:
                tri.set("p2", str(b))
                tri.set("p3", str(c))
        next_id += 1


def write_3mf(regions, filename, *, name="Model", slicer_references=False, annotations=None):
    """Write a portable package with coordinates in millimetres."""
    regions = list(regions)
    root = xml.SPEC.serialize(make_model(regions, name=name, slicer_references=slicer_references,
                                         annotations=annotations))
    if any(r.corner_colors is not None for r in regions):
        _add_corner_colors(root, regions)
    _write_package(root, filename)


def _write_package(root, filename, *, extras=None):
    with ZipFile(filename, "x" if extras else "w", ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", """<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>
</Types>""")
        archive.writestr("_rels/.rels", """<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel" Target="/3D/3dmodel.model"/>
</Relationships>""")
        archive.writestr("3D/3dmodel.model", etree.tostring(root, encoding="utf-8", xml_declaration=True))
        for path, data in (extras or {}).items():
            archive.writestr(path, data)
