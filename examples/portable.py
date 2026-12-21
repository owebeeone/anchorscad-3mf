"""Run with a new output path, e.g. python examples/portable.py sample.3mf."""
import sys
import numpy as np
from anchorscad_lib.threemf import Region, read_model, write_3mf

points = np.array([[0, 0, 0], [10, 0, 0], [0, 10, 0], [0, 0, 10]])
faces = np.array([[0, 2, 1], [0, 1, 3], [1, 2, 3], [2, 0, 3]])
regions = [
    Region(points, faces, "Body", "#4169E1"),
    Region(points + [15, 0, 0], faces, "Seal", "#DC143C"),
]
write_3mf(regions, sys.argv[1], name="Sample")
for material in read_model(sys.argv[1]).resources.materials.entries:
    print(material.name, material.displaycolor)
