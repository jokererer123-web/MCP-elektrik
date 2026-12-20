"""The ``elec`` package: the Turkish electrical application package.

Added to the AutoCAD MCP Pro fork (MIT, U-C4N/Autocad-MCP) as a vertical tool
pack alongside ``arch``, ``mech`` and ``pid``. It follows the same pattern as
those packs: a symbol catalogue authored in code that becomes real blocks with
a TAG attribute, placement and line engines that read a plan, a load schedule
whose every number is computed and tested, and a single-line diagram kept
consistent with that schedule.

Everything configurable - layer names, symbol sizes, the plot scale, the
heights and the electrical limits - lives in :mod:`engineering.elec.config`,
the one configuration file, because a workplace's layer standard and symbol
style differ from job to job.

The standards this package cites are listed in :mod:`engineering.elec.standards`
with the source each article was checked against. Nothing here is a substitute
for the signed project: see the README section "Elektrik paketi".
"""
