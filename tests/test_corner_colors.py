from zipfile import ZipFile
from xml.etree import ElementTree as ET

import numpy as np
import pytest
from anchorscad_lib.threemf import Region, read_model, write_3mf


def test_reference_corner_colors_preserve_topology_and_build(tmp_path):
    points = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]])
    faces = np.array([[0, 2, 1], [0, 1, 3], [1, 2, 3], [2, 0, 3]])
    rgb = np.arange(36, dtype=np.uint8).reshape(4, 3, 3)
    dest = tmp_path / "preview.3mf"
    ref = Region(points, faces, "anchor", printable=False, corner_colors=rgb)
    write_3mf(iter([ref, Region(points + 2, faces, "plate")]), dest)
    with ZipFile(dest) as archive:
        root = ET.fromstring(archive.read("3D/3dmodel.model"))
    group, = root.findall(".//{http://schemas.microsoft.com/3dmanufacturing/material/2015/02}colorgroup")
    anchor = root.find(".//{*}object[@name='anchor']")
    assert anchor.get("type") == "other"
    for i, tri in enumerate(anchor.findall(".//{*}triangle")):
        assert tri.get("pid") == group.get("id")
        for j in range(3):
            color = group[int(tri.get(f"p{j+1}"))].get("color")
            assert color == "#" + rgb[i, j].tobytes().hex().upper()
    model = read_model(dest)
    assert len(model.build.items) == 1
    assert model.build.item.objectid != int(anchor.get("id"))
    np.testing.assert_array_equal(model.resources.objects[-1].mesh.triangles.triangles, faces)
    with pytest.raises(ValueError, match="triangle corner"):
        write_3mf([Region(points, faces, corner_colors=rgb[:-1])], dest)


def test_shared_material_and_flat_reference_have_independent_palettes(tmp_path):
    points = np.eye(3)
    faces = np.array([[0, 1, 2]])
    red = np.array([[[255, 0, 0]] * 3], dtype=np.uint8)
    blue = red[..., ::-1]
    dest = tmp_path / "colors.3mf"
    write_3mf([Region(points, faces, "body", corner_colors=red),
               Region(points + 3, faces, "body", corner_colors=blue),
               Region(points + 6, faces, "anchor", printable=False, corner_colors=red)], dest)
    with ZipFile(dest) as archive:
        root = ET.fromstring(archive.read("3D/3dmodel.model"))
    resources = root.find("{*}resources")
    by_id = {r.get("id"): r for r in resources}
    assert len(by_id) == len(resources)
    assert len(root.findall(".//{*}base")) == 1
    triangles = root.findall(".//{*}triangle")
    assert len(triangles) == 3
    for tri, expected in zip(triangles, ["#FF0000", "#0000FF", "#FF0000"]):
        assert by_id[tri.get("pid")][int(tri.get("p1"))].get("color") == expected
        assert tri.get("p2") is None and tri.get("p3") is None
