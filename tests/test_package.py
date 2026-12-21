import json
from zipfile import ZipFile
from lxml import etree
import numpy as np
import pytest
from anchorscad_lib.threemf import Region, read_model, write_3mf
from anchorscad_lib.threemf.orca import OrcaProject, SETTINGS, PROJECT

V = np.array([[0,0,0], [2,0,0], [0,2,0], [0,0,2]])
F = np.array([[0,2,1], [0,1,3], [1,2,3], [2,0,3]])


def test_roundtrip(tmp_path):
    path = tmp_path / "two.3mf"
    write_3mf([Region(V, F, "A & B", "#123456"), Region(V + 3, F, "Seal"),
               Region(V + 6, F, "Seal")], path, name="Part")
    model = read_model(path)
    assert model.unit == "millimeter"
    bases = model.resources.materials.entries
    assert [(b.name, b.displaycolor) for b in bases] == [("A & B", "#123456"), ("Seal", "#B0B0B0")]
    a, b, c, assembly = model.resources.objects
    assert [a.pindex, b.pindex, c.pindex] == [0, 1, 1]
    assert assembly.id == model.build.item.objectid
    assert [p.objectid for p in assembly.components.entries] == [a.id, b.id, c.id]
    np.testing.assert_array_equal(b.mesh.vertices.vertices, V + 3)
    np.testing.assert_array_equal(a.mesh.triangles.triangles, F)


def test_no_material(tmp_path):
    path = tmp_path / "plain.3mf"
    write_3mf([Region(V, F)], path)
    assert read_model(path).resources.materials is None


@pytest.mark.parametrize("regions", [
    [], [Region(V, F + 1)], [Region(V, F - 1)], [Region(V, F.astype(float))],
    [Region(V * np.nan, F)], [Region(V, F, "A", "blue")],
    [Region(V, F, "A"), Region(V, F, "A", "#333333")],
])
def test_invalid_input(tmp_path, regions):
    path = tmp_path / "invalid.3mf"
    with pytest.raises(ValueError):
        write_3mf(regions, path)
    assert not path.exists()


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "source.3mf"
    with ZipFile(path, "w") as z:
        z.writestr(SETTINGS, b"""<config><object id="5">
          <metadata key="extruder" value="2"/>
          <part id="1"><metadata key="name" value="Body"/><unknown a="1"/></part>
          <part id="2"><metadata key="extruder" value="1"/></part>
        </object></config>""")
        z.writestr(PROJECT, json.dumps({"filament_colour": ["#000000", "#FFFFFF"]}))
        z.writestr("Metadata/other.bin", bytes(range(256)))
    return path


def test_edit(source, tmp_path):
    out = tmp_path / "copy.3mf"
    project = OrcaProject(source)
    assert project.parts()[0].filament == 2
    project.set_part(5, 1, filament=1, name="New & improved")
    project.save(out)
    a, b = OrcaProject(out).parts()
    assert (a.name, a.filament, b.filament) == ("New & improved", 1, 1)
    with ZipFile(out) as z, ZipFile(source) as orig:
        assert z.namelist() == orig.namelist()
        assert all(z.read(k) == orig.read(k) for k in z.namelist() if k != SETTINGS)
        assert etree.fromstring(z.read(SETTINGS)).find(".//unknown").get("a") == "1"
    with pytest.raises(FileExistsError):
        project.save(source)


@pytest.mark.parametrize("part,slot", [(1,0), (1,3), (99,1)])
def test_bad_slot_or_id(source, part, slot):
    with pytest.raises(ValueError):
        OrcaProject(source).set_part(5, part, filament=slot)


def test_replace_template(template, tmp_path):
    path = tmp_path / "fresh.3mf"
    regions = [Region(V, F, "Body"), Region(V + 4, F, "Seal", "#111111"),
               Region(V + 8, F, "Seal", "#111111")]
    slots = template.write_model(regions, path, match_colors=True)
    assert slots == {"Body": 2, "Seal": 1}
    assert [p.filament for p in OrcaProject(path).parts()] == [2, 1, 1]
    assert len(template.parts()) == 1
    with ZipFile(path) as z, ZipFile(template.source) as original:
        assert z.read(PROJECT) == original.read(PROJECT)
        assert "Metadata/plate_1.png" not in z.namelist()
        doc = etree.fromstring(z.read("3D/3dmodel.model"))
        assert not doc.findall(".//*[@name='Placeholder']")
        assert len(doc.findall(".//{*}mesh")) == 3
        transform = doc.find("{*}build/{*}item").get("transform")
        assert list(map(float, transform.split()[-3:])) == [105, 95, 0]
        assert not doc.findall(".//{*}component[@transform]")


def test_explicit_mapping_and_missing(template, tmp_path):
    regions = [Region(V, F, "Body"), Region(V + 4, F, "Other")]
    path = tmp_path / "fresh.3mf"
    with pytest.raises(ValueError, match="Unassigned"):
        template.write_model(regions, path)
    assert template.write_model(regions, path, filament_by_material={"Body": 1, "Other": 1}) == {
        "Body": 1, "Other": 1}


def test_slot_shortage(template, tmp_path):
    with pytest.raises(ValueError, match="Too few"):
        template.write_model([Region(V, F, n) for n in "ABC"], tmp_path / "out.3mf", match_colors=True)


@pytest.mark.parametrize("mode", ["portable", "slicer", "template"])
def test_references(tmp_path, template, mode):
    path = tmp_path / "refs.3mf"
    refs = [Region(V + n, F, f"Anchor {n}", printable=False) for n in (4, 12)]
    regions = [refs[0], Region(V, F, "Body"), refs[1]]
    if mode == "template":
        assert template.write_model(regions, path) == {"Body": 2}
        with ZipFile(path) as archive:
            cfg = etree.fromstring(archive.read(SETTINGS))
            assert len(cfg.findall("plate/model_instance")) == 3
            assert len(cfg.findall("assemble/assemble_item")) == 3
            assert len(cfg.findall("object")) == 3
    else:
        write_3mf(regions, path, slicer_references=mode == "slicer")
    doc = read_model(path)
    part, assembly, a, b = doc.resources.objects
    assert [c.objectid for c in assembly.components.entries] == [part.id]
    assert doc.build.item.objectid == assembly.id
    assert a.pid is b.pid is None
    assert [a.name, b.name] == ["Anchor 4", "Anchor 12"]
    assert len(doc.resources.materials.entries) == 1
    if mode == "portable":
        assert a.type == b.type == "other"
        assert len(doc.build.items) == 1
    else:
        assert [(item.objectid, item.printable) for item in doc.build.items[1:]] == [
            (a.id, 0), (b.id, 0)]
        assert all(i.transform == doc.build.item.transform for i in doc.build.items)
        if mode == "template":
            assert list(map(float, doc.build.item.transform.split()[-3:])) == [109, 99, 0]
    with pytest.raises(ValueError, match="No printable"):
        write_3mf(refs, path)
