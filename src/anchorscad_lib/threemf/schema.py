"""Minimal portable 3MF model, separate from the packaging and rendering code."""
from xdatatrees import Attribute, Element, XmlNamespaces, XmlSerializationSpec, xdatatree, xfield

# Mesh types adapted from XDataTrees tests/xdatatree_test.py.
from lxml import etree
import numpy as np
from datatrees import datatree, dtfield
from xdatatrees import ValueCollector

# The "ad" namespace is AnchorSCAD's own. Other programs must ignore it.
ns = XmlNamespaces(xml="http://schemas.microsoft.com/3dmanufacturing/core/2015/02",
                   ad="https://github.com/owebeeone/anchorscad-3mf/components/1")
attr = xfield(ftype=Attribute, xmlns=None)
child = xfield(ftype=Element, xmlns=ns.xml)


@xdatatree
class Vertex:
    x: float = xfield(ftype=Attribute, doc='X coordinate of the vertex')
    y: float = xfield(ftype=Attribute, doc='Y coordinate of the vertex')
    z: float = xfield(ftype=Attribute, doc='Z coordinate of the vertex')

    def get_array(self):
        return np.array([self.x, self.y, self.z])


@xdatatree
class Triangle:
    v1: int = xfield(ftype=Attribute, doc='V1 of the triangle')
    v2: int = xfield(ftype=Attribute, doc='V2 of the triangle')
    v3: int = xfield(ftype=Attribute, doc='V3 of the triangle')

    def get_array(self):
        return np.array([self.v1, self.v2, self.v3])


@datatree
class ArrayCollector(ValueCollector):
    """Adapt the test schema's NumPy converters to unpainted 3MF meshes."""
    rows: list = dtfield(default_factory=list)

    def append(self, item):
        self.rows.append(item.get_array())

    def get(self):
        return np.asarray(self.rows)

    @classmethod
    def to_contained_type(cls, rows):
        return (cls.CONTAINED_TYPE(*row) for row in rows)


class VertexCollector(ArrayCollector):
    CONTAINED_TYPE = Vertex


class TriangleCollector(ArrayCollector):
    CONTAINED_TYPE = Triangle


@xdatatree
class Vertices:
    vertices: np.ndarray = child(ename="vertex", builder=VertexCollector)


@xdatatree
class Triangles:
    triangles: np.ndarray = child(ename="triangle", builder=TriangleCollector)


@xdatatree
class Mesh:
    vertices: Vertices = child(ename="vertices")
    triangles: Triangles = child(ename="triangles")


@xdatatree
class Base:
    name: str = attr()
    displaycolor: str = attr(default="#B0B0B0")


@xdatatree
class BaseMaterials:
    id: int = attr()
    entries: list[Base] = child(ename="base")


@xdatatree
class ComponentLabel:
    """Describes a component. Data is JSON text."""
    id: str = attr()
    label: str = attr(default=None)
    data: str = attr(default=None)


@xdatatree
class OntologyNode:
    name: str = attr()
    data: str = attr()


@xdatatree
class OntologyEdge:
    """A name and one that is broader."""
    name: str = attr()
    broader: str = attr()


@xdatatree
class Annotations:
    components: list[ComponentLabel] = xfield(ftype=Element, xmlns=ns.ad, ename="component")
    nodes: list[OntologyNode] = xfield(ftype=Element, xmlns=ns.ad, ename="node")
    edges: list[OntologyEdge] = xfield(ftype=Element, xmlns=ns.ad, ename="edge")
    ontology: int = attr(default=None)


@xdatatree
class Component:
    objectid: int = attr()
    transform: str = attr(default=None)


@xdatatree
class Components:
    entries: list[Component] = child(ename="component")


# XDataTrees 0.1.3 requires concrete XML types. Missing values default to None.
@xdatatree
class Object:
    id: int = attr()
    name: str = attr()
    type: str = attr(default="model")
    pid: int = attr(default=None)
    pindex: int = attr(default=None)
    mesh: Mesh = child(ename="mesh", default=None)
    components: Components = child(ename="components", default=None)
    component: str = xfield(ftype=Attribute, xmlns=ns.ad, default=None, doc="Component id")
    part: str = xfield(ftype=Attribute, xmlns=ns.ad, default=None, doc="Name of the physical piece")


@xdatatree
class Resources:
    materials: BaseMaterials = child(ename="basematerials")
    annotations: Annotations = xfield(ftype=Element, xmlns=ns.ad, ename="annotations", default=None)
    objects: list[Object] = child(ename="object")


@xdatatree
class BuildItem:
    objectid: int = attr()
    printable: int = attr(default=None)
    transform: str = attr(default=None)


@xdatatree
class Build:
    items: list[BuildItem] = child(ename="item")

    @property
    def item(self):
        """The first build item, regardless of printability."""
        return self.items[0]


@xdatatree
class Model:
    resources: Resources = child(ename="resources")
    build: Build = child(ename="build")
    unit: str = attr(default="millimeter")


class _Spec(XmlSerializationSpec):
    def serialize(self, *args, **kwds):
        root = super().serialize(*args, **kwds)
        etree.cleanup_namespaces(root)  # Only models with components or parts need "ad".
        return root


SPEC = _Spec(Model, "model", ns)
