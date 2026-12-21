"""Inspect a project or change one slot in a copy."""
from argparse import ArgumentParser
from anchorscad_lib.threemf.orca import OrcaProject

parser = ArgumentParser()
parser.add_argument("project")
parser.add_argument("--assign", nargs=3, type=int, metavar=("OBJECT", "PART", "SLOT"))
parser.add_argument("--output")
args = parser.parse_args()
project = OrcaProject(args.project)
print("Palette", list(enumerate(project.colors, 1)))
for part in project.parts():
    print(part)
if args.assign:
    if not args.output:
        parser.error("--assign requires --output")
    obj, part, slot = args.assign
    project.set_part(obj, part, filament=slot)
    project.save(args.output)
