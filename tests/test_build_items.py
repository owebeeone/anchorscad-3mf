from zipfile import ZipFile

import pytest

from anchorscad_lib.threemf import read_model, schema

MOVE = "1 0 0 0 1 0 0 0 1 10 20 30"
TURN = "0 1 0 -1 0 0 0 0 1 0 0 0"


def read_build(tmp_path, items, attributes=""):
    path = tmp_path / "instances.3mf"
    with ZipFile(path, "w") as archive:
        archive.writestr("3D/3dmodel.model", f"""
        <model xmlns="{schema.ns.xml}" unit="inch" {attributes}>
          <resources>
            <object id="1"><mesh>
              <vertices><vertex x="0" y="0" z="0"/><vertex x="1" y="0" z="0"/>
              <vertex x="0" y="1" z="0"/><vertex x="0" y="0" z="1"/></vertices>
              <triangles><triangle v1="0" v2="2" v3="1"/><triangle v1="0" v2="1" v3="3"/>
              <triangle v1="1" v2="2" v3="3"/><triangle v1="2" v2="0" v3="3"/></triangles>
            </mesh></object>
            <object id="2"><components><component objectid="1" transform="{TURN}"/></components></object>
          </resources>
          <build>{items}</build>
        </model>""")
    return read_model(path)


def test_read_build_preserves_order_instances_and_transforms(tmp_path):
    model = read_build(tmp_path, f"""
        <item objectid="1" printable="0"/>
        <item objectid="2" transform="{MOVE}"/>
        <item objectid="2" printable="1"/>""")
    assert model.unit == "inch"
    assert [(i.objectid, i.printable, i.transform) for i in model.build.items] == [
        (1, 0, None), (2, None, MOVE), (2, 1, None)]
    assert model.build.item is model.build.items[0]
    component, = model.resources.objects[1].components.entries
    assert (component.objectid, component.transform) == (1, TURN)
    root = schema.SPEC.serialize(model)
    assert root.find(".//{*}component").get("transform") == TURN
    assert root.findall("{*}build/{*}item")[1].get("transform") == MOVE


def test_nonprintable_only(tmp_path):
    assert read_build(tmp_path, '<item objectid="1" printable="0"/>').build.item.printable == 0


def test_unsupported_required_extension(tmp_path):
    with pytest.raises(ValueError, match="required extension"):
        read_build(tmp_path, '<item objectid="1"/>', 'xmlns:ext="urn:example" requiredextensions="ext"')


def test_single_assembly_rule_belongs_to_orca(template, tmp_path, monkeypatch):
    import anchorscad_lib.threemf as threemf

    model = read_build(tmp_path, '<item objectid="2"/><item objectid="2"/>')
    monkeypatch.setattr(threemf, "make_model", lambda *args, **kwargs: model)
    with pytest.raises(ValueError, match="one printable assembly"):
        template.write_model([], tmp_path / "out.3mf")


def test_empty_build(tmp_path):
    assert read_build(tmp_path, "").build.items == []


def test_xml_boolean_flags(tmp_path):
    model = read_build(tmp_path, '<item objectid="1" printable="false"/><item objectid="2" printable="true"/>')
    assert [item.printable for item in model.build.items] == [0, 1]


def test_transformed_instances(tmp_path):
    from anchorscad_lib.threemf import mesh_instances

    model = read_build(tmp_path, f'<item objectid="2" transform="{MOVE}"/><item objectid="2" printable="0"/>')
    first, second = mesh_instances(model)
    assert first[1] is second[1] is model.resources.objects[0]
    assert (first[2] @ [1, 0, 0, 1]).tolist() == [10, 21, 30, 1]
    assert (second[2] @ [1, 0, 0, 1]).tolist() == [0, 1, 0, 1]
    assert second[0].printable == 0


@pytest.mark.parametrize("item,reason", [
    ('<item objectid="3"/>', "Missing"),
    ('<item objectid="2" transform="1 2"/>', "transform"),
])
def test_invalid_instance(tmp_path, item, reason):
    from anchorscad_lib.threemf import mesh_instances

    with pytest.raises(ValueError, match=reason):
        list(mesh_instances(read_build(tmp_path, item)))


def test_cycle(tmp_path):
    from anchorscad_lib.threemf import mesh_instances

    model = read_build(tmp_path, '<item objectid="2"/>')
    model.resources.objects[1].components.entries[0].objectid = 2
    with pytest.raises(ValueError, match="Cyclic"):
        list(mesh_instances(model))
