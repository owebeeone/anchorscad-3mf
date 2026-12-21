# AnchorSCAD 3MF

Read and write portable 3MF assemblies with NumPy and XDataTrees. Edit part names
and filament slots in existing OrcaSlicer projects without a CAD runtime.

## Install from a checkout

Python 3.10 or later is required. From this directory run:

```sh
uv sync --extra test
uv run python examples/portable.py sample.3mf
```

For a shared virtual environment use `uv pip install -e .`. The distribution
is `anchorscad-3mf` and its Python namespace is `anchorscad_lib.threemf`.
The library has no dependency on AnchorSCAD, Python OpenSCAD or Manifold.

## Make and inspect a portable file

```python
from anchorscad_lib.threemf import Region, read_model, write_3mf

vertices = [[0, 0, 0], [10, 0, 0], [0, 10, 0], [0, 0, 10]]
faces = [[0, 2, 1], [0, 1, 3], [1, 2, 3], [2, 0, 3]]
body = Region(vertices, faces, "Body", "#4169E1")
write_3mf([body], "body.3mf", name="Housing")
model = read_model("body.3mf")
print(model.resources.materials.entries[0].name)
print(model.resources.objects[0].mesh.vertices.vertices)
```

Pass one region per mesh using a common millimetre coordinate frame. Supply
finite XYZ triples and zero-based integer triangle indices with outward winding.
The writer checks array shapes and indices. The caller is responsible for
closed surfaces and non-overlapping materials. The writer replaces the target
file. Use a new path to keep previous output.

The file has one build item. Repeated material names share a resource and must
have the same RGB display colour. Distinct names may use the same colour.
An unnamed region has no binding. Display colours do not select filament slots.
See [the two-region example](examples/portable.py).

The XDataTrees schema adapts the mesh collectors from XDataTrees tests.
The reader targets this writer's single-build core subset. It does not evaluate
external meshes, apply transforms or preserve arbitrary vendor extensions
through model reserialization. Use the project editor to retain slicer data.

## Inspect and edit an OrcaSlicer project

Use an unsliced Orca project with model and project settings. First list
the object IDs, part IDs and one-based palette slots. For a file containing
object 5, part 1 and slot 2, the second command creates an edited copy.

```sh
uv run python examples/orca.py original.3mf
uv run python examples/orca.py original.3mf --assign 5 1 2 --output edited.3mf
```

```python
from anchorscad_lib.threemf.orca import OrcaProject

project = OrcaProject("original.3mf")
print(project.colors, project.parts())
part = project.parts()[0]
project.set_part(part.object_id, part.part_id, name="Body", filament=2)
project.save("new-project.3mf")
```

Open the copy as a project and check the filament assignments before slicing.
This editor changes only part metadata in the model settings XML. It preserves
other archive contents including unknown entries and existing thumbnails.
Thumbnails may still show the previous colours. It does not replace meshes,
recompute previews, match physical materials or operate on sliced G-code.
Only open trusted project files. The editor does not limit archive expansion.

## Development

```sh
uv run --locked --extra test python -m pytest -q
uv build
```

See [release instructions](RELEASE.md) and [Gearu configuration](gearu.toml).

## Create a new model from an Orca template

Use a trusted, unsliced project saved by OrcaSlicer. A single placeholder
is enough. The template must contain a filament palette and printable area.
Using the regions in the portable example:

```python
from anchorscad_lib.threemf.orca import OrcaProject

template = OrcaProject("printer.3mf")
slots = template.write_model(regions, "fresh.3mf", name="Sample",
                             filament_by_material={"Body": 1}, match_colors=True)
print(slots)
```

This creates a new single-plate project. The printer, filament and process
settings come from the project profile. All meshes come from the caller.
The assembly is centred on the bounding rectangle of the printable area
and lowered to the bed. Check fit, printer settings and filament suitability
in Orca before slicing. Old thumbnails, plate overrides and transforms are
discarded. The source application and version markers identify the dialect.

Explicit names win. Unambiguous matching part names in the template come
next. By default any remaining names cause an error. With `match_colors=True`
the writer greedily pairs the closest RGB colours, preferring previously
unused colours and slots. It never checks polymer compatibility or physical
spool availability. Use explicit mappings to share a slot between names.
Repeated regions with the same name share a slot. Slots are one-based.

From Python OpenSCAD use the same template with
`write_3mf(model, "fresh.3mf", template=template, match_colors=True)` from
`pythonopenscad.threemf`. Pass the original lazy union with named materials.

## Convert several STLs to one 3MF

Install the package or prefix the commands with `uv run`. The equivalent
module entry point is `python -m anchorscad_lib.threemf.stl_to_3mf`.

```sh
stl-to-3mf body.stl cap.stl assembly.3mf
stl-to-3mf body.stl cap.stl named.3mf --name Housing --material body.stl=Rigid --material cap.stl=Seal --color "Rigid=#4169E1" --color "Seal=#DC143C"
stl-to-3mf body.stl cap.stl project.3mf --map materials.json --template printer.3mf --filament Rigid=1 --match-colors
```

Example `materials.json`:

```json
{
  "materials": {"body.stl": "Rigid", "cap.stl": "Seal"},
  "colors": {"Rigid": "#4169E1", "Seal": "#DC143C"},
  "filaments": {"Rigid": 1}
}
```

Each ASCII or binary STL becomes a mesh in its original coordinates, assumed
to be millimetres. Exact duplicate coordinates are indexed within each file.
This keeps triangle order and winding. Supply aligned inputs. The command
does not repair geometry or test for intersections. Existing outputs are refused.

Without a map the file stem names each material and display colours are generated.
Use the input path or an unambiguous filename as a key. Assign several files to
one material by explicitly giving them the same label. Repeated options override
matching JSON keys. Filaments require a template. When matching colours, supply
actual colours or explicit slots for all materials. Generated preview colours
are never used for automated allocation. British spelling is accepted for
`--colour` and `--match-colours`.

For Python callers, import `stl_to_3mf` from `anchorscad_lib.threemf.stl_to_3mf`
and pass a sequence of paths, an output path and optional `materials`, `colors`
and `filaments` dictionaries. The optional `template` is an `OrcaProject`.

### Optional overlap validation

```sh
uv run --extra validation stl-to-3mf body.stl cap.stl checked.3mf --check-overlap
```

Install `.[validation]` to use this feature outside uv. Python callers pass
`check_overlap=True`. Manifold 4 checks the input solids before writing.
Different materials may touch. A positive intersection volume fails conversion
with both filenames, material names and the shared volume in cubic millimetres.
The check skips pairs assigned to the same material. It neither unions them
nor repairs them. Results are subject to mesh precision and Manifold's
geometric tolerance. Without this flag, conversion does not import Manifold.
