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
    # ⚠️ LA BETE EST TOURNEE AU HASARD : sa boite englobante en x/y sous-estime
    # la longueur. On mesure le long de son axe principal.
    p2 = v[:, :2] - v[:, :2].mean(0)
    _, _, vt = np.linalg.svd(p2, full_matrices=False)
    lon = float(np.ptp(p2 @ vt[0]))
    lat = float(np.ptp(p2 @ vt[1]))
    assert 0.9 < lon < 1.4, f"longueur {lon:.2f} m"
    assert 0.30 < lat < 0.55, f"largeur {lat:.2f} m"
    assert 0.6 < float(np.ptp(v[:, 2])) < 0.95, f"hauteur {np.ptp(v[:, 2]):.2f} m"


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


# ------------------------------------------------- la forme, pas que les cotes
def _un_mouton():
    b = EB.geometrie_moutons(_Scn(), _sol, 50.0, 50.0, dmax=400.0, nombre=1, graine=2)
    return np.asarray(b["v"], float), b["f"]


def _axe(v):
    """(origine, direction du corps, sommets projetes le long de cet axe)."""
    p = v[:, :2] - v[:, :2].mean(0)
    _, _, vt = np.linalg.svd(p, full_matrices=False)
    return v[:, :2].mean(0), vt[0], p @ vt[0], p @ vt[1]


def test_la_section_du_corps_est_ronde():
    """⚠️ « LES MOUTONS SONT DES CUBES » — le chef de projet, 03/10/2026.

    Un corps en prisme se lit comme une caisse des qu'il fait dix pixels. Le
    test porte sur une TRANCHE au milieu du corps, pattes et tete exclues :
    dans un cylindre a section ronde, la distance des sommets a l'axe est
    presque constante. Un prisme rectangulaire donne deux distances dans un
    rapport superieur a 1,3.
    """
    v, _ = _un_mouton()
    _, _, t, lat = _axe(v)
    z = v[:, 2]
    # tranche centrale, au-dessus des pattes
    k = (np.abs(t) < 0.12) & (z > z.min() + 0.40)
    assert k.sum() >= 8, f"{k.sum()} sommets dans la tranche : corps trop grossier"
    zc = (z[k].max() + z[k].min()) / 2.0
    ang = np.degrees(np.arctan2(z[k] - zc, lat[k])) % 360
    secteurs = len(np.unique(np.round(ang / 30)))
    assert secteurs >= 10, (
        f"{secteurs} secteurs de 30 deg occupes : la section est un polygone "
        f"grossier, pas une ellipse")
    # ⚠️ LA SECTION EST ELLIPTIQUE, PAS CIRCULAIRE : une brebis en toison est
    # plus haute que large. Le rapport des rayons vaut donc l'elancement de
    # l'ellipse, autour de 1,2 — ce qu'on refuse, c'est un rapport d'angle
    # droit.
    r = np.hypot(lat[k], z[k] - zc)
    r = r[r > 1e-3]
    assert r.max() / r.min() < 1.45, (
        f"rapport de rayons {r.max()/r.min():.2f} : trop anguleux")


def test_le_dos_est_bombe_et_non_plat():
    """Le dos d'une brebis est une courbe, pas une arete horizontale.

    ⚠️ NE PAS MESURER SUR « LES SOMMETS LES PLUS HAUTS » : en ne gardant que le
    quart superieur on aplatit precisement le profil qu'on veut juger. On prend
    donc le MAXIMUM de z par tranche le long du corps, qui est la ligne de dos.
    """
    v, _ = _un_mouton()
    _, _, t, _ = _axe(v)
    z = v[:, 2]
    # la fenetre doit couvrir tout le tronc : sur +/-0,30 on ne voit que le
    # haut du dome et le dos parait plat.
    bornes = np.linspace(-0.40, 0.40, 9)
    dos = []
    for a, b in zip(bornes[:-1], bornes[1:]):
        k = (t >= a) & (t < b)
        if k.sum():
            dos.append(z[k].max())
    assert len(dos) >= 5, "corps trop court pour juger le dos"
    milieu = max(dos[len(dos)//2 - 1:len(dos)//2 + 2])
    bords = max(dos[0], dos[-1])
    assert milieu > bords + 0.02, (
        f"dos a {milieu:.3f} au milieu contre {bords:.3f} aux bouts : il est plat")


def test_une_bete_a_assez_de_facettes_pour_ne_pas_facetter():
    v, f = _un_mouton()
    assert len(f) >= 120, f"{len(f)} faces : la silhouette restera anguleuse"


def test_la_tete_est_plus_etroite_que_le_corps():
    """Une tete aussi large que le corps donne une saucisse."""
    v, _ = _un_mouton()
    _, _, t, lat = _axe(v)
    avant = t > np.percentile(t, 90)
    corps = np.abs(t) < 0.25
    lt = float(np.ptp(lat[avant]))
    lc = float(np.ptp(lat[corps]))
    assert lt < 0.70 * lc, f"avant {lt:.2f} m contre corps {lc:.2f} m : pas de tete"


def test_les_pattes_sont_fines():
    """Quatre batonnets, pas quatre piliers."""
    v, _ = _un_mouton()
    z = v[:, 2]
    bas = v[z < z.min() + 0.08]
    assert len(bas) >= 12, "moins de quatre pattes"
    # chaque patte tient dans un carre de 12 cm
    from scipy.cluster.hierarchy import fcluster, linkage
    g = fcluster(linkage(bas[:, :2], "single"), 0.15, criterion="distance")
    assert len(set(g)) == 4, f"{len(set(g))} groupes au sol au lieu de 4"
    for k in set(g):
        c = bas[g == k][:, :2]
        assert np.ptp(c, axis=0).max() < 0.14, "patte trop epaisse"
