"""Named components that are not implemented in this package.

Status is PROPOSED. Importing this module does not install a host,
authenticate an operator, call a model, or connect a dashboard.
"""
from __future__ import annotations

PROPOSED = "PROPOSED"
NOT_BUILT = "NOT_BUILT"

KERNELS = (
    "identity",
    "intake",
    "routing",
    "recordkeeping",
    "policy",
    "forensics",
    "retrieval",
    "trust",
    "recovery",
    "qcore",
)

_COMPONENT_SPECS = (
    ("seel", None),
    ("ap_con", None),
    ("recordkeeper", None),
    ("qcore", None),
    ("energy_manager", None),
    ("operations_board", "UNBOUND"),
)

COMPONENTS = {
    name: {
        "status": PROPOSED,
        "implementation": NOT_BUILT,
        **({"binding": binding} if binding is not None else {}),
    }
    for name, binding in _COMPONENT_SPECS
}


def component_record(*args: object, **kwargs: object) -> dict:
    if args:
        raise ValueError("component_record takes no positional arguments")
    if kwargs:
        raise ValueError(
            "unknown field(s): " + ", ".join(sorted(str(key) for key in kwargs))
        )
    components = {
        name: {
            "status": PROPOSED,
            "implementation": NOT_BUILT,
            **({"binding": binding} if binding is not None else {}),
        }
        for name, binding in _COMPONENT_SPECS
    }
    return {
        "status_vocabulary": PROPOSED,
        "kernels": [
            {"name": name, "status": PROPOSED, "implementation": NOT_BUILT}
            for name in KERNELS
        ],
        "components": components,
        "executes": False,
    }
