"""Resolve core 3MF object references without imposing a print policy."""
import numpy as np


def _placement(text):
    matrix = np.eye(4)
    if text is None:
        return matrix
    values = np.asarray(text.split(), dtype=float)
    if values.size != 12 or not np.isfinite(values).all():
        raise ValueError("A 3MF transform needs 12 finite numbers")
    # 3MF stores four rows of three values for row-vector multiplication.
    # Transpose once so callers can use ordinary column-vector transforms.
    matrix[:3] = values.reshape(4, 3).T
    return matrix


def mesh_instances(model):
    """Yield (build item, mesh object, local-to-world matrix) in build order.

    Matrices are 4x4, act on column vectors and retain the model's units.
    Each occurrence has its own placement. Unbuilt resources are ignored.
    """
    objects = {}
    for obj in model.resources.objects or ():
        if obj.id in objects:
            raise ValueError(f"Duplicate 3MF object ID {obj.id}")
        objects[obj.id] = obj

    def visit(reference, parent, ancestors):
        ident = reference.objectid
        if ident in ancestors:
            raise ValueError(f"Cyclic 3MF component reference to {ident}")
        if ident not in objects:
            raise ValueError(f"Missing 3MF object {ident}")
        obj = objects[ident]
        transform = parent @ _placement(reference.transform)
        if (obj.mesh is None) == (obj.components is None):
            raise ValueError(f"Expected either mesh or components on 3MF object {ident}")
        if obj.mesh is not None:
            yield obj, transform
        else:
            for child in obj.components.entries or ():
                yield from visit(child, transform, ancestors | {ident})

    for item in model.build.items:
        for obj, transform in visit(item, np.eye(4), set()):
            yield item, obj, transform
