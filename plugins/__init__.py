"""Souk by Moovma: Tunisian parts, prices and a priced BOM, inside the KiCad PCB editor."""

import os

import pcbnew


class SoukPlugin(pcbnew.ActionPlugin):
    def defaults(self):
        self.name = "Souk by Moovma"
        self.category = "BOM"
        self.description = "Find your board's parts in Tunisian shops and build a priced BOM"
        self.show_toolbar_button = True
        self.icon_file_name = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icon.png")

    def Run(self):
        from .window import show

        show(pcbnew.GetBoard())


SoukPlugin().register()
