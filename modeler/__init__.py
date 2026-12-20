"""Пакет ядра редактора 3D-моделей."""

from .core import ModelObject, load_file, save_object, solid_to_object, solid_to_mesh
from . import ops, generators

__all__ = [
    "ModelObject",
    "load_file",
    "save_object",
    "solid_to_object",
    "solid_to_mesh",
    "ops",
    "generators",
]
