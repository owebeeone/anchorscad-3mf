import json
import numpy as np
import pytest
from stl import Mode, mesh
from anchorscad_lib.threemf import read_model
from anchorscad_lib.threemf.stl_to_3mf import main, indexed_mesh
from anchorscad_lib.threemf.orca import OrcaProject
from conftest import V, F


@pytest.fixture
def inputs(tmp_path):
    paths = [tmp_path / "body.stl", tmp_path / "cap.stl"]
    for i, path in enumerate(paths):
        solid = mesh.Mesh(np.zeros(len(F), dtype=mesh.Mesh.dtype))
        solid.vectors[:] = V[F] + i * 3
        solid.save(str(path), mode=(Mode.ASCII, Mode.BINARY)[i])
    return [str(p) for p in paths]


def test_indexing_preserves_winding_and_near_points():
    data = V[F].astype(float)
    data[0,0,0] = 1e-10
    points, faces = indexed_mesh(data)
    assert len(points) == 5
    np.testing.assert_array_equal(points[faces], data)


def test_cli(inputs, tmp_path):
    out = tmp_path / "one.3mf"
    main([*inputs, str(out)])
    model = read_model(out)
    body, cap, assembly = model.resources.objects
    assert (body.name, cap.name, assembly.name) == ("body", "cap", "one")
    for i, obj in enumerate((body, cap)):
        points = obj.mesh.vertices.vertices
        assert len(points) == 4
        np.testing.assert_array_equal(points[obj.mesh.triangles.triangles], V[F] + i * 3)
    with pytest.raises(SystemExit):
        main([*inputs, str(out)])


def test_shared_mapping(inputs, tmp_path):
    path = tmp_path / "map.json"
    path.write_text(json.dumps({"materials": {"body.stl":"PLA", "cap.stl":"PLA"},
                                "colors": {"PLA": "#FFFFFF"}}))
    out = tmp_path / "shared.3mf"
    main([*inputs, str(out), "--map", str(path), "--colour", "PLA=#123456"])
    m = read_model(out)
    base, = m.resources.materials.entries
    assert (base.name, base.displaycolor) == ("PLA", "#123456")
    assert [o.pindex for o in m.resources.objects[:-1]] == [0, 0]


def test_orca(inputs, tmp_path, template):
    out = tmp_path / "orca.3mf"
    main([*inputs, str(out), "--template", str(template.source), "--material", "body.stl=Core",
          "--filament", "Core=2", "--color", "cap=#000000", "--match-colors"])
    assert [(p.name, p.filament) for p in OrcaProject(out).parts()] == [("Core", 2), ("cap", 1)]


@pytest.mark.parametrize("args", [
    ["--material", "absent.stl=X"], ["--color", "cap=blue"], ["--filament", "body=2"],
    ["--color", "missing=#112233"], ["--material", "body.stl=X", "--material", "body.stl=Y"],
])
def test_bad_map(inputs, tmp_path, args):
    out = tmp_path / "bad.3mf"
    with pytest.raises(SystemExit) as exc:
        main([*inputs, str(out), *args])
    assert exc.value.code == 2 and not out.exists()


def _box(path, start, end):
    import manifold3d as m
    shape = m.Manifold.cube([end - start, 2, 2]).translate([start, 0, 0]).to_mesh()
    data = mesh.Mesh(np.zeros(len(shape.tri_verts), dtype=mesh.Mesh.dtype))
    data.vectors[:] = shape.vert_properties[shape.tri_verts, :3]
    data.save(str(path))


@pytest.mark.parametrize("start", [2, 3])
def test_contact_or_gap(tmp_path, start):
    a, b, out = [str(tmp_path / f) for f in ("a.stl", "b.stl", "ok.3mf")]
    _box(a, 0, 2)
    _box(b, start, start + 2)
    main([a, b, out, "--check-overlap"])
    assert len(read_model(out).resources.objects) == 3


def test_overlap_is_optional(tmp_path, capsys):
    a, b, out = [str(tmp_path / f) for f in ("a.stl", "b.stl", "bad.3mf")]
    _box(a, 0, 2)
    _box(b, 1, 3)
    with pytest.raises(SystemExit):
        main([a, b, out, "--check-overlap"])
    error = capsys.readouterr().err
    assert "a.stl (a)" in error and "b.stl (b)" in error and "4 mm^3" in error
    assert not (tmp_path / "bad.3mf").exists()
    main([a, b, out])
    main([a, b, str(tmp_path / "same.3mf"), "--check-overlap",
          "--material", "a.stl=Body", "--material", "b.stl=Body"])


def test_open_surface(tmp_path, capsys):
    data = mesh.Mesh(np.zeros(1, dtype=mesh.Mesh.dtype))
    data.vectors[:] = V[F[:1]]
    path = tmp_path / "open.stl"
    data.save(str(path))
    with pytest.raises(SystemExit):
        main([str(path), str(tmp_path / "open.3mf"), "--check-overlap"])
    assert "closed" in capsys.readouterr().err
