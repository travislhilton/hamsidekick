"""HAM Sidekick Station's QGIS plugin: received maps shown by themselves, and the offline area map (see plugin.py)."""


def classFactory(iface):  # noqa: N802 - QGIS's name
    from .plugin import HamSidekickPlugin
    return HamSidekickPlugin(iface)
