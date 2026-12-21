import json
from zipfile import ZipFile
from lxml import etree
import numpy as np
import pytest
from anchorscad_lib.threemf import Region, read_model, write_3mf
from anchorscad_lib.threemf.orca import OrcaProject, SETTINGS, PROJECT

V = np.array([[0,0,0], [2,0,0], [0,2,0], [0,0,2]])
F = np.array([[0,2,1], [0,1,3], [1,2,3], [2,0,3]])


@pytest.fixture
def template(tmp_path):
    path = tmp_path / "template.3mf"
    with ZipFile(path, "w") as z:
        z.writestr(SETTINGS, b"""<config><object id="9">
            <part id="7"><metadata key="name" value="Body"/>
            <metadata key="extruder" value="2"/></part></object></config>""")
        z.writestr(PROJECT, json.dumps({"filament_colour": ["#000000", "#FFFFFF"],
                                      "printable_area": ["0x0", "220x0", "220x200", "0x200"]}))
        z.writestr("3D/3dmodel.model", b"""<model xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">
          <metadata name="BambuStudio:3mfVersion">1</metadata>
          <resources><object id="9" name="Placeholder"/></resources>
          <build><item objectid="9" transform="1 0 0 0 1 0 0 0 1 17 91 99"/></build></model>""")
        z.writestr("Metadata/plate_1.png", b"stale")
    return OrcaProject(path)


