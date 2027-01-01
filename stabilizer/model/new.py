"""Výchozí hodnoty nového dílu."""
from __future__ import annotations

from dataclasses import replace

from .material import find
from .project import Case, Girder, Panel, Part, Plate, Profile, Project, Web


def new_part(kind: str, name: str, case_name: str) -> Part:
    if kind == "plate":
        return Plate(name=name, material=find("2024-T3", 1.0), cases=(Case(case_name, (0.0, 0.0, 0.0, 20.0, 0.0)),),
                     a=180.0, b=120.0, t=1.0)
    if kind == "profile":
        return Profile(name=name, material=find("2024-T3", 1.6), cases=(Case(case_name, (10000.0, 0.0, 0.0)),), h=50.0, b1=25.0, tw=1.6,
                       length=400.0)
    if kind == "web":
        return Web(name=name, material=find("2024-T3", 1.0), cases=(Case(case_name, (20.0,)),), h=100.0, t=1.0, b=110.0, d=50.0)
    if kind == "girder":
        return Girder(name=name, material=find("2024-T3", 1.6), skin=find("2024-T3", 1.0), chord=find("2024-T3", 2.5),
                      cases=(Case(case_name, (50.0, 0.0)),), shape="L",
                      h=20.0, b1=16.0, tw=1.6, t=1.0, b=130.0, depth=200.0, length=186.0, clear=160.0, cap=250.0, stiff=25000.0, tf=2.5,
                      pitch=18.0)
    if kind == "panel":
        return Panel(name=name, material=find("2024-T3", 1.2), skin=find("2024-T3", 1.0), cases=(Case(case_name, (50.0, 0.0, 0.0)),),
                     shape="Z", h=30.0, b1=16.0, tw=1.2, length=400.0, t=1.0, b=100.0, pitch=20.0, d=4.0)
    raise KeyError(kind)


def new_project(part_name: str, case_name: str) -> Project:
    return Project((new_part("plate", part_name, case_name),))


def free_name(word: str, taken: set[str]) -> str:
    return next(name for n in range(1, len(taken) + 2) if (name := f"{word} {n}") not in taken)


def with_part(project: Project, index: int, part: Part) -> Project:
    return replace(project, parts=(*project.parts[:index], part, *project.parts[index + 1:]))
