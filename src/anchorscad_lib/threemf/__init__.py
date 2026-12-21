"""Read and write single-build portable meshes without a CAD or slicer runtime."""
from dataclasses import dataclass
import re
from zipfile import ZipFile, ZIP_DEFLATED

from lxml import etree
import numpy as np

from . import schema as xml


@dataclass(frozen=True)
class Region:
    vertices: np.ndarray
    triangles: np.ndarray
    material: str | None = None
    color: str = "#B0B0B0"
    printable: bool = True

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


def make_model(regions, *, name="Model", slicer_references=False):
    """One assembly, sharing material resources by name."""
    palette, objects, references = {}, [], []
    for region in regions:
        if not region.printable:
            references.append(region)
            continue
        label = region.material
        obj = xml.Object(len(objects) + 2, label or f"Region {len(objects)+1}", mesh=region.mesh())
        if label:
            index, color = palette.setdefault(label, (len(palette), region.color))
            if color != region.color:
                raise ValueError(f"Conflicting display colors for {label}")
            obj.pid, obj.pindex = 1, index
        objects.append(obj)
    if not objects:
        raise ValueError("No printable geometry for 3MF export")
    bases = [xml.Base(label, color) for label, (_, color) in palette.items()]
    materials = xml.BaseMaterials(1, bases) if bases else None
    parts = xml.Components([xml.Component(o.id) for o in objects])
    assembly = xml.Object(len(objects) + 2, name, components=parts)
    objects.append(assembly)
    items = [xml.BuildItem(assembly.id)]
    for i, ref in enumerate(references, 1):
        obj = xml.Object(assembly.id + i, ref.material or f"Reference {i}",
                         type="model" if slicer_references else "other", mesh=ref.mesh())
        objects.append(obj)
        if slicer_references:
            items.append(xml.BuildItem(obj.id, printable=0))
    return xml.Model(xml.Resources(materials, objects), xml.Build(items))


def parse_xml(data):
    root = etree.fromstring(data, etree.XMLParser(resolve_entities=False, no_network=True))
    if root.getroottree().docinfo.doctype:
        raise ValueError("Unexpected document type")
    return root


def read_model(filename):
    """Read the portable single-build subset emitted by write_3mf."""
    with ZipFile(filename) as archive:
        root = parse_xml(archive.read("3D/3dmodel.model"))
    if root.tag != f"{{{xml.ns.xml}}}model":
        raise ValueError("Expected a 3MF core model")
    items = root.findall("{*}build/{*}item")
    if (root.get("requiredextensions") or not items or items[0].get("printable") == "0"
            or any(item.get("printable") != "0" for item in items[1:])):
        raise ValueError("Expected a single printable build item without required extensions")
    return xml.SPEC.deserialize(root)[0]


def write_3mf(regions, filename, *, name="Model", slicer_references=False):
    """Write a portable package with coordinates in millimetres."""
    root = xml.SPEC.serialize(make_model(regions, name=name, slicer_references=slicer_references))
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
