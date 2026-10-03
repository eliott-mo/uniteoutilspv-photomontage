#!/usr/bin/env python3
"""Une surface dure doit etre PAVEE, et elle ne l'etait pas.

⚠️⚠️ `shapely.ops.triangulate` EST UNE DELAUNAY SUR LES SOMMETS. Elle ne recoit
qu'un nuage de points : elle triangule son enveloppe convexe et ignore les
aretes du polygone. Sur un ruban etroit — une piste fait cinq metres de large —
des triangles enjambent la voie d'un bord a l'autre, et les ecarter parce que
leur centre tombe dehors laisse des MANQUES DANS LA SURFACE.

Mesure du 03/10/2026 sur Saint-Aubin-sur-Loire :

    union des surfaces dures      9 059 m2
    triangles effectivement poses 8 491 m2
    surface non maillee             568 m2   soit 6 %

Le chef de projet a signale deux fois une piste « qui n'a pas une forme de
piste et n'est meme pas continue », puis « toujours discontinue le long de la
cloture ». Ce n'etait ni le plan ni un z-fighting : il manquait vraiment des
morceaux de surface.
"""
import math

import numpy as np
import pytest
from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union

import ouvrages_techniques as OT


def _ruban_coude():
    """Une piste en L : etroite, longue, et non convexe — le cas qui echouait."""
    axe = LineString([(0, 0), (120, 0), (120, 90)])
    return axe.buffer(2.5, cap_style=2, join_style=2)


def _boucle_avec_trou():
    """Une piste qui fait le tour du site : l'interieur n'est PAS de la piste."""
    return LineString([(0, 0), (150, 0), (150, 150), (0, 150), (0, 0)]).buffer(
        2.5, cap_style=2, join_style=2)


@pytest.mark.parametrize("forme", ["ruban", "boucle", "carre"])
def test_la_surface_est_entierement_pavee(forme):
    u = {"ruban": _ruban_coude(), "boucle": _boucle_avec_trou(),
         "carre": Polygon([(0, 0), (40, 0), (40, 40), (0, 40)])}[forme]
    tris = OT.trianguler_surface(u)
    assert tris, "aucun triangle"
    couvert = unary_union(tris)
    manque = u.difference(couvert).area
    assert manque < 1e-6 * max(u.area, 1.0), (
        f"{manque:.1f} m2 non mailles sur {u.area:.1f} : la surface aura des trous")


@pytest.mark.parametrize("forme", ["ruban", "boucle"])
def test_la_surface_ne_deborde_pas(forme):
    """Le symetrique : de la grave la ou le plan n'en porte pas."""
    u = {"ruban": _ruban_coude(), "boucle": _boucle_avec_trou()}[forme]
    deborde = unary_union(OT.trianguler_surface(u)).difference(u).area
    assert deborde < 1e-6 * u.area, f"{deborde:.1f} m2 de grave hors du plan"


def test_le_trou_d_une_boucle_reste_un_trou():
    """⚠️ L'INTERIEUR D'UNE BOUCLE DE PISTE EST LE SITE, PAS DE LA PISTE.

    Un pavage qui « bouche » les trous rendrait 22 500 m2 de grave la ou le
    plan en porte 1 500 : l'erreur inverse, et bien pire.
    """
    u = _boucle_avec_trou()
    assert len(u.interiors) == 1, "la boucle n'enclot rien : cas de test invalide"
    couvert = unary_union(OT.trianguler_surface(u))
    trou = Polygon(u.interiors[0])
    assert couvert.intersection(trou).area < 1e-6 * trou.area, (
        f"{couvert.intersection(trou).area:.0f} m2 de grave dans le trou")


def test_les_triangles_ne_se_recouvrent_pas():
    """Deux triangles coplanaires qui se recouvrent clignotent au rendu."""
    u = _ruban_coude()
    tris = OT.trianguler_surface(u)
    assert sum(t.area for t in tris) == pytest.approx(u.area, rel=1e-6), (
        "la somme des aires depasse celle de la surface : il y a recouvrement")


def test_une_piste_reelle_est_pavee_sans_manque():
    """Le cas qui a declenche le constat, reduit a sa geometrie.

    Deux axes de piste dilates qui se rejoignent, comme sur Saint-Aubin : la
    jonction est exactement l'endroit ou les triangles enjambaient la voie.
    """
    a = LineString([(0, 0), (200, 0)]).buffer(2.5, cap_style=2, join_style=2)
    b = LineString([(100, -80), (100, 80)]).buffer(2.5, cap_style=2, join_style=2)
    u = unary_union([a, b])
    couvert = unary_union(OT.trianguler_surface(u))
    assert u.difference(couvert).area < 1e-6 * u.area
    assert couvert.difference(u).area < 1e-6 * u.area
