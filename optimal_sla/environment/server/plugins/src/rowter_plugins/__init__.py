"""Official Rowter plugins. Manifests + icons under rowter_plugins.plugins."""
from importlib.resources import files
from pathlib import Path


def _resource_path(package_path: str, source_path: str):
    resource = files("rowter_plugins").joinpath(package_path)
    if resource.is_dir() or resource.is_file():
        return resource
    return Path(__file__).resolve().parents[2] / source_path


PLUGINS_ROOT = _resource_path("plugins", "plugins")
SCHEMA_PATH = _resource_path("schema/plugin.schema.json", "schema/plugin.schema.json")

__all__ = ["PLUGINS_ROOT", "SCHEMA_PATH"]
