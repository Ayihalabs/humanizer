"""aitells: expose the features of a text that AI-writing detectors key on."""

from importlib.metadata import PackageNotFoundError, version

from aitells.report import Report, analyze

try:
    __version__ = version("aitells")
except PackageNotFoundError:  # running from a source tree that is not installed
    __version__ = "0.0.0"

__all__ = ["Report", "__version__", "analyze"]
