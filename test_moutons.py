#!/usr/bin/env python3
"""Des moutons a l'echelle, pour que le public lise la hauteur des tables.

Demande du chef de projet le 03/10/2026. Sur une centrale agri-compatible en
pature ovine, rien ne dit mieux la taille d'une table qu'un animal connu de
tous, pose a cote. Une legende ne le fait pas, et une silhouette humaine fait
« rendu d'agence » ; le mouton est l'echelle du site lui-meme.

LES COTES SONT CELLES D'UNE BREBIS DE RACE RUSTIQUE, debout, tete baissee :
1,10 m du museau a la queue, 0,75 m au garrot, 0,40 m de large. Ce sont des
ordres de grandeur, pas une morphologie : a cinquante metres l'animal fait
quinze pixels, et ce qui compte est qu'il en fasse quinze et non trente.
"""
import numpy as np
import pytest

import exporter_blender as EB


def _sol(x, y):
    return np.zeros_like(np.asarray(x, float))


class _Scn:
    """Un parc carre de 100 m avec deux rangees de tables."""

    def __init__(self):
        from types import SimpleNamespace
        self.tables = [SimpleNamespace(q=[(10, 10, 1.5), (40, 10, 1.5),
                                          (40, 17, 3.4), (10, 17, 3.4)]),
                       SimpleNamespace(q=[(10, 40, 1.5), (40, 40, 1.5),
                                          (40, 47, 3.4), (10, 47, 3.4)])]
        self.lignes = {"cloture": [{"pts": [(0, 0), (100, 0), (100, 100), (0, 100)],
                                    "fermee": True}]}


def test_un_mouton_a_la_taille_d_un_mouton():
    b = EB.geometrie_moutons(_Scn(), _sol, 50.0, 50.0, dmax=400.0, nombre=1, graine=1)
    v = np.asarray(b["v"], float)
    assert len(v), "aucun mouton monte"
    taille = v.max(0) - v.min(0)
    assert 0.9 < max(taille[0], taille[1]) < 1.4, f"longueur {taille[:2]} m"
    assert 0.6 < taille[2] < 0.95, f"hauteur {taille[2]:.2f} m"


def test_les_moutons_restent_dans_l_enceinte():
    b = EB.geometrie_moutons(_Scn(), _sol, 50.0, 50.0, dmax=400.0, nombre=12, graine=3)
    v = np.asarray(b["v"], float)
    assert v[:, 0].min() > -1.0 and v[:, 0].max() < 101.0
    assert v[:, 1].min() > -1.0 and v[:, 1].max() < 101.0


def test_le_nombre_est_respecte():
    for n in (1, 5, 9):
        b = EB.geometrie_moutons(_Scn(), _sol, 50.0, 50.0, dmax=400.0,
                                 nombre=n, graine=7)
        # un mouton = un nombre fixe de faces ; on compte par le volume monte
        assert len(b["f"]) % n == 0, f"{len(b['f'])} faces pour {n} moutons"


def test_la_graine_rend_le_tirage_reproductible():
    a = EB.geometrie_moutons(_Scn(), _sol, 50.0, 50.0, dmax=400.0, nombre=6, graine=11)
    c = EB.geometrie_moutons(_Scn(), _sol, 50.0, 50.0, dmax=400.0, nombre=6, graine=11)
    assert np.allclose(np.asarray(a["v"], float), np.asarray(c["v"], float))
    d = EB.geometrie_moutons(_Scn(), _sol, 50.0, 50.0, dmax=400.0, nombre=6, graine=12)
    assert not np.allclose(np.asarray(a["v"], float), np.asarray(d["v"], float))


def test_aucun_mouton_sous_une_table():
    """Ils paissent l'inter-rang, pas sous les modules : on les verrait a peine."""
    b = EB.geometrie_moutons(_Scn(), _sol, 50.0, 50.0, dmax=400.0, nombre=20, graine=5)
    from shapely.geometry import MultiPoint, Polygon
    v = np.asarray(b["v"], float)
    tables = [Polygon([(10, 10), (40, 10), (40, 17), (10, 17)]),
              Polygon([(10, 40), (40, 40), (40, 47), (10, 47)])]
    dedans = sum(1 for p in v[:, :2] if any(t.contains(MultiPoint([p]).centroid)
                                            for t in tables))
    assert dedans == 0, f"{dedans} sommets de mouton sous une table"


def test_sans_cloture_on_ne_monte_rien():
    """Faute d'enceinte, on ne sait pas ou est la pature : mieux vaut rien."""
    from types import SimpleNamespace
    scn = SimpleNamespace(tables=_Scn().tables, lignes={})
    assert EB.geometrie_moutons(scn, _sol, 50.0, 50.0, dmax=400.0, nombre=5) is None
