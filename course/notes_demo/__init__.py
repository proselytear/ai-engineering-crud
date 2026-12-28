"""Учебная модель принятия решений в Notes. Не входит в CLI платформы."""
from .runtime import Hooks, decision, read_spec, run, spec_path

__all__ = ["Hooks", "decision", "read_spec", "run", "spec_path"]
