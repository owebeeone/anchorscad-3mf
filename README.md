# AnchorSCAD 3MF

AnchorSCAD 3MF is a **Python library and command-line tool** for working with
multi-material 3MF files. Use the library to read and write meshes, build
assemblies from NumPy arrays and edit OrcaSlicer projects. Use the
`stl-to-3mf` command to combine aligned STL files into one printable assembly
with named material regions.

## Quick start

**Command line** â€” create a portable file from two STLs that share an origin and use millimetres.

```sh
stl-to-3mf body.stl cap.stl assembly.3mf
```

**Python** â€” inspect the meshes in a portable file created by the library.

```python
from anchorscad_lib.threemf import read_model

model = read_model("assembly.3mf")
for obj in model.resources.objects:
    if obj.mesh is not None:
        print(obj.name, len(obj.mesh.triangles.triangles), "triangles")
```

The result is one build item with two aligned meshes. Choose the output
that fits your workflow.

| Goal | Use |
| --- | --- |
| Share geometry, material names and colours | Portable 3MF |
| Preselect filament slots for new geometry | OrcaSlicer template |
| Change an existing project's part names or slots | OrcaSlicer project editor |

## Installation

Requires **Python 3.10 or later**. CI tests Python 3.10, 3.12 and 3.15.
The library runs independently of AnchorSCAD
and Python OpenSCAD. Manifold 4 is optional for overlap checking.

Install a published version into a Python environment with pip, or install
the command as a standalone uv tool. Choose one.

```sh
python -m pip install anchorscad-3mf
uv tool install anchorscad-3mf
```

For overlap checking, use `"anchorscad-3mf[validation]"` as the package name.
For an unreleased checkout, run these commands from the repository root.

```sh
python -m pip install -e ".[validation]"
stl-to-3mf --help
```

## Python API

The distribution is `anchorscad-3mf`. Import the library as
`anchorscad_lib.threemf`. The examples below cover
[building a model](#make-and-inspect-a-portable-file),
[using a template](#create-a-new-model-from-an-orca-template) and
[editing an existing project](#inspect-and-edit-an-orcaslicer-project).

| Module | Call | Result |
| --- | --- | --- |
| `anchorscad_lib.threemf` | `Region(vertices, triangles, material=None, color="#B0B0B0", printable=True, component=None, corner_colors=None, part=None)` | One indexed mesh with optional material identity, component id and part name |
| | `region.mesh()` | Validated vertex and index arrays wrapped in a schema mesh |
| | `make_model(regions, name="Model", slicer_references=False, annotations=None)` | An in-memory XDataTrees model |
| | `write_3mf(regions, filename, name="Model", slicer_references=False, annotations=None)` | A portable archive at the supplied path or binary stream |
| | `read_model(filename)` | A model with resources and all build items |
| | `read_annotations(model)` | What the file says about its components, as plain data, or `None`. Pass the same form to `annotations` to write it |
| `.stl_to_3mf` | `indexed_mesh(triangles)` | Unique points and face indices from an array shaped `(N, 3, 3)` |
| | `validate_regions(paths, regions)` | Checks solids and cross-material intersections, raising `ValueError` on failure |
| | `stl_to_3mf(stl_files, output, **options)` | Writes an assembly and returns a slot map for Orca output |
| `.orca` | `OrcaProject(filename)` | An unsliced project with a `colors` palette |
| | `project.parts()` | Part records with `object_id`, `part_id`, `name` and `filament` |
| | `project.set_part(object_id, part_id, name=..., filament=...)` | Changes either or both fields in memory |
| | `project.save(destination)` | A new copy with edited settings and original geometry |
| | `project.write_model(regions, destination, **options)` | A new project with replacement geometry and a returned slot map |

### Convert STL files from Python

```python
from anchorscad_lib.threemf.stl_to_3mf import stl_to_3mf

stl_to_3mf(
    ["body.stl", "cap.stl"], "housing.3mf",
    name="Housing",
    materials={"body.stl": "Rigid", "cap.stl": "Seal"},
    colors={"Rigid": "#4169E1", "Seal": "#DC143C"},
)
```

For direct XML access, `anchorscad_lib.threemf.schema.SPEC.serialize(model)`
returns an lxml element. Its `deserialize(element)` counterpart returns a
model and parser status. The mesh collectors expose NumPy arrays through
`obj.mesh.vertices.vertices` and `obj.mesh.triangles.triangles`.
For output from this writer, the first build item references the assembly by `model.build.item.objectid`.
Each component references a mesh object by ID. Material bindings use a
resource ID (`pid`) and a zero-based entry index (`pindex`).

## Convert several STLs to one 3MF

Use `stl-to-3mf` or `python -m anchorscad_lib.threemf.stl_to_3mf`.
Put the output filename after all inputs. The command refuses to overwrite
existing files. Each input becomes a mesh, with matching coordinates stored
once per file. Triangle order and winding are preserved.

The first command uses filenames as material names. The second assigns names
and colours. The third uses the JSON map below and an existing Orca project.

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

Both ASCII and binary STLs are supported. The converter preserves coordinates
and assumes millimetres. It does not arrange, scale or repair meshes.

Without a map the file stem names each material and display colours are generated.
Use the input path or an unambiguous filename as a key. Assign several files to
one material by explicitly giving them the same label. Command-line options override
matching JSON keys. Filaments require a template. When matching colours, supply
actual colours or explicit slots for all materials. Generated preview colours
are never used for automated allocation. British spelling is accepted for
`--colour` and `--match-colours`.

For Python callers, import `stl_to_3mf` from `anchorscad_lib.threemf.stl_to_3mf`
and pass a sequence of paths, an output path and optional `materials`, `colors`
and `filaments` dictionaries. The optional `template` is an `OrcaProject`.

### Optional overlap validation

```sh
stl-to-3mf body.stl cap.stl checked.3mf --check-overlap
```

Install the `validation` extra to use this feature. Python callers pass
`check_overlap=True`. Manifold 4 checks the input solids before writing.
Different materials may touch. A positive intersection volume fails conversion
with both filenames, material names and the shared volume in cubic millimetres.
The check skips pairs assigned to the same material. It neither unions them
nor repairs them. Results are subject to mesh precision and Manifold's
geometric tolerance. Without this flag, conversion does not import Manifold.

## Make and inspect a portable file

```python
from anchorscad_lib.threemf import Region, read_model, write_3mf

vertices = [[0, 0, 0], [10, 0, 0], [0, 10, 0], [0, 0, 10]]
faces = [[0, 2, 1], [0, 1, 3], [1, 2, 3], [2, 0, 3]]
body = Region(vertices, faces, "Body", "#4169E1")
seal = Region([[x + 15, y, z] for x, y, z in vertices], faces, "Seal", "#DC143C")
regions = [body, seal]
write_3mf(regions, "body.3mf", name="Housing")
model = read_model("body.3mf")
print(model.resources.materials.entries[0].name)
print(model.resources.objects[0].mesh.vertices.vertices)
```

Pass one region per mesh using a common millimetre coordinate frame. Supply
finite XYZ triples and zero-based integer triangle indices with outward winding.
The writer checks array shapes and indices. The caller is responsible for
closed surfaces and non-overlapping materials. The writer replaces the target
file. Use a new path to keep previous output.

The writer creates one printable build item. Repeated material names share a resource and must
have the same RGB display colour. Distinct names may use the same colour.
An unnamed region has no binding. Display colours do not select filament slots.
See [the two-region example](https://github.com/owebeeone/anchorscad-3mf/blob/main/examples/portable.py).

For a multicolour surface, pass `corner_colors` to `Region` as a NumPy
`uint8` array of shape `(triangle_count, 3, 3)`. Each triangle has three
sRGB triples in vertex order. For example, `vertex_rgb[faces]` gives the
corner colours for a mesh with one RGB value per vertex. Adjacent triangles
can use different colours at a shared vertex without splitting the geometry.

`write_3mf` stores these colours in [3MF Materials colour groups](https://github.com/3MFConsortium/spec_materials/blob/master/3MF%20Materials%20Extension.md)
for printable and reference meshes. Viewers without this extension may show
only the base colour. The core geometry reader, in-memory schema and Orca
template workflow do not round-trip these optional colour groups.

The XDataTrees schema adapts the mesh collectors from XDataTrees tests.
The reader returns every build item in document order, including repeated
instances and nonprintable references. Use `model.build.items` for the full list.
`model.build.item` is a convenience for the first entry, which can be nonprintable.
An omitted `printable` flag is represented by `None` and defaults to printable.
Build items and nested components retain their `transform` strings. Consumers
choose which instances to use and apply placements to the referenced meshes.

Use `mesh_instances(model)` to resolve nested components without flattening
the original model. It yields the build item, referenced mesh object and
a 4×4 placement matrix for each occurrence, including nonprintable items.
The matrix multiplies column vectors and uses the model's units.

```python
from anchorscad_lib.threemf import mesh_instances, read_model

model = read_model("assembly.3mf")
for item, obj, matrix in mesh_instances(model):
    points = obj.mesh.vertices.vertices
    placed = points @ matrix[:3, :3].T + matrix[:3, 3]
    print(obj.id, model.unit, placed.min(axis=0), placed.max(axis=0))
```

The reader follows the package's model relationship, falling back to
`3D/3dmodel.model`, and rejects unsupported required extensions. It does not resolve external meshes or preserve arbitrary vendor extensions
through model reserialization. Use the project editor to retain slicer data.

## Nonprintable references

Add `Region(vertices, faces, "Anchor", printable=False)` beside the printable
regions. The name labels a helper, with no material or filament assignment.
At least one printable region is required. Helpers never become assembly components.

By default, helpers are stored as unbuilt objects of type `other`. For
OrcaSlicer and PrusaSlicer, pass `slicer_references=True` to `write_3mf`
or `make_model` to include them as separate items with `printable="0"`.
Orca templates do this automatically and apply the assembly placement to
every helper. Read all items via `model.build.items`. The primary assembly
remains accessible via `model.build.item`.

Other readers may ignore the flag and print these objects. Verify the
slice preview and move the objects together to retain alignment.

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

Explicit slot assignments win. Unambiguous matching part names in the template come
next. By default any remaining names cause an error. With `match_colors=True`
the writer greedily pairs the closest RGB colours, preferring previously
unused colours and slots. It never checks polymer compatibility or physical
spool availability. Use explicit mappings to share a slot between names.
Repeated regions with the same name share a slot. Slots are one-based.

With a Python OpenSCAD version that supports template export, use
`write_3mf(model, "fresh.3mf", template=template, match_colors=True)` from
`pythonopenscad.threemf`. Pass the original lazy union with named materials.

## Inspect and edit an OrcaSlicer project

Use an unsliced Orca project with model and project settings. From a source checkout, first list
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
uv run python examples/portable.py sample.3mf
uv build
```

See [release instructions](https://github.com/owebeeone/anchorscad-3mf/blob/main/RELEASE.md) and [Gearu configuration](https://github.com/owebeeone/anchorscad-3mf/blob/main/gearu.toml).

## Licence

[GNU Lesser General Public License, version 2.1 or later](https://github.com/owebeeone/anchorscad-3mf/blob/main/LICENSE).
