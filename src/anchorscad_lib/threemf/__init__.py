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


def make_model(regions, *, name="Model"):
    """One assembly, sharing material resources by name."""
    palette, objects = {}, []
    for region in regions:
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
    return xml.Model(xml.Resources(materials, [*objects, assembly]), xml.Build(xml.Component(assembly.id)))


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
    if root.get("requiredextensions") or len(root.findall("{*}build/{*}item")) != 1:
        raise ValueError("Expected a single build item without required extensions")
    return xml.SPEC.deserialize(root)[0]


def write_3mf(regions, filename, *, name="Model"):
    """Write a portable package with coordinates in millimetres."""
    root = xml.SPEC.serialize(make_model(regions, name=name))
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
