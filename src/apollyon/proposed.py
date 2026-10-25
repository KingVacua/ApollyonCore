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

COMPONENTS = {
    "seel": {"status": PROPOSED, "implementation": NOT_BUILT},
    "ap_con": {"status": PROPOSED, "implementation": NOT_BUILT},
    "recordkeeper": {"status": PROPOSED, "implementation": NOT_BUILT},
    "qcore": {"status": PROPOSED, "implementation": NOT_BUILT},
    "energy_manager": {"status": PROPOSED, "implementation": NOT_BUILT},
    "operations_board": {
        "status": PROPOSED,
        "implementation": NOT_BUILT,
        "binding": "UNBOUND",
    },
}


def component_record() -> dict:
    return {
        "status_vocabulary": PROPOSED,
        "kernels": [
            {"name": name, "status": PROPOSED, "implementation": NOT_BUILT}
            for name in KERNELS
        ],
        "components": COMPONENTS,
        "executes": False,
    }
