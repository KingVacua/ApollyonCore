"""Apollyon // VacuaInterval Governed Intelligence Core — workflow kernel v0.1.

Local, recommendation-only foundation. Apollyon structures work and submits
recommendations; humans decide. This package contains no protected-execution
path by design.
"""
from apollyon.models import EvidenceStatus, Lifecycle, Task
from apollyon.workflow import WorkflowEngine

__all__ = ["EvidenceStatus", "Lifecycle", "Task", "WorkflowEngine"]
__version__ = "0.1.0"
