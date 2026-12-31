import numpy as np
import pytest
from zipfile import ZipFile

from anchorscad_lib.threemf import Region, read_annotations, read_model, write_3mf

V = np.array([[0,0,0], [2,0,0], [0,2,0], [0,0,2]])
F = np.array([[0,2,1], [0,1,3], [1,2,3], [2,0,3]])
NOTES = {"components": {"a/1": {"label": 'R1 "x" & é', "data": {"n": [1, None, "two\nlines"]}}, "a/2": {}},
         "ontology": {"edges": [["a/1", "resistor"], ["resistor", "part"]], "nodes": {"part": {"k": 1}}}}


def regions():
    return [Region(V, F, "Body", component="a/1"), Region(V + 3, F, "Lead", component="a/1"),
            Region(V + 6, F, "Body", component="a/2"), Region(V + 9, F)]


def test_round_trip(tmp_path):
    write_3mf(regions(), tmp_path / "a.3mf", annotations=NOTES)
    model = read_model(tmp_path / "a.3mf")
    assert read_annotations(model) == NOTES
    objects = {o.id: o for o in model.resources.objects}
    assert len(objects) == 7
    top = [objects[c.objectid] for c in objects[model.build.item.objectid].components.entries]
    assert [(o.name, o.component) for o in top] == [
        ('R1 "x" & é', "a/1"), ("a/2", "a/2"), ("Region 4", None)]


def test_extension_comes_before_objects(tmp_path):
    # Where the core schema allows elements of other namespaces.
    from lxml import etree
    write_3mf(regions(), tmp_path / "a.3mf", annotations=NOTES)
    root = etree.fromstring(ZipFile(tmp_path / "a.3mf").read("3D/3dmodel.model"))
    names = [etree.QName(e).localname for e in root.find("{*}resources")]
    assert names == ["basematerials", "annotations"] + ["object"] * 7
    assert root.get("requiredextensions") is None


@pytest.mark.parametrize("notes", [
    None, {"ontology": {"edges": [], "nodes": {}}}, {"ontology": {"edges": [["a", "b"]], "nodes": {}}}])
def test_without_components(tmp_path, notes):
    write_3mf([Region(V, F, "Body")], tmp_path / "a.3mf", annotations=notes)
    model = read_model(tmp_path / "a.3mf")
    assert read_annotations(model) == notes
    assert len(model.resources.objects) == 2
    assert (b"xmlns:ad" in ZipFile(tmp_path / "a.3mf").read("3D/3dmodel.model")) == (notes is not None)


def test_parts(tmp_path):
    write_3mf([Region(V, F, "Body", part="base"), Region(V + 3, F, "Body", part='lid "é"'), Region(V + 6, F),
               Region(V + 9, F, "Guide", printable=False, part="lid")], tmp_path / "a.3mf")
    objects = [o for o in read_model(tmp_path / "a.3mf").resources.objects if o.mesh]
    assert [o.part for o in objects] == ["base", 'lid "é"', None, "lid"]
    root = ZipFile(tmp_path / "a.3mf").read("3D/3dmodel.model")
    assert b"requiredextensions" not in root
