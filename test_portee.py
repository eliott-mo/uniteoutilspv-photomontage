#!/usr/bin/env python3
"""La portee d'export : jusqu'ou l'on monte la cloture et les ouvrages.

⚠️ CE QUI EST RENDU DOIT L'ETRE EN ENTIER. Les portees etaient codees en dur
aux points d'appel — 300 m pour la cloture, 400 m pour les ouvrages — et
taillees pour des vues proches. Sur la vue eloignee de Joux-la-Ville, prise a
470 m de la carriere, la chaine a monte les soixante tables et laisse tomber
la cloture et les cinq locaux techniques, SANS RIEN DIRE.

Un parc sans cloture ne se voit pas forcement sur une vignette ; sur la
planche il manque.
"""
import numpy as np
import pytest

import exporter_blender as EB


class _Table:
    def __init__(self, q):
        self.q = np.asarray(q, float)


class _Scn:
    def __init__(self, tables):
        self.tables = tables
        self.lignes = {}


def _table(e, n):
    return _Table([[e, n, 0.0], [e + 10, n, 0.0], [e + 10, n + 5, 1.0], [e, n + 5, 1.0]])


def test_la_portee_couvre_la_table_la_plus_lointaine():
    scn = _Scn([_table(0.0, 100.0), _table(0.0, 460.0)])
    p = EB.portee_scene(scn, 0.0, 0.0)
    assert p >= 465.0, f"portee {p:.0f} m : elle coupe la table la plus loin"


def test_la_portee_garde_une_marge():
    """La cloture et les pistes debordent les tables : la marge les couvre."""
    scn = _Scn([_table(0.0, 300.0)])
    p = EB.portee_scene(scn, 0.0, 0.0)
    assert p >= 305.0 + 40.0, f"portee {p:.0f} m : pas de marge au-dela des tables"


def test_une_vue_proche_ne_fait_pas_exploser_la_portee():
    """Le plancher reste celui d'avant : on ne rallonge que si besoin."""
    scn = _Scn([_table(0.0, 50.0)])
    assert EB.portee_scene(scn, 0.0, 0.0) <= 400.0


def test_une_scene_sans_table_rend_le_defaut():
    assert EB.portee_scene(_Scn([]), 0.0, 0.0) == pytest.approx(400.0)
