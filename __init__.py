def classFactory(iface):
    from .preflight_check import PreFlightCheckPlugin
    return PreFlightCheckPlugin(iface)