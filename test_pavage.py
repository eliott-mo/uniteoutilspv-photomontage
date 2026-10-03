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


# ------------------------------------------------- le bord, qui n'est pas droit
def test_le_bord_ondule_vraiment():
    """⚠️ LE BORD AU CORDEAU EST CE QUI RESTAIT DE « DALLE POSEE ».

    Une fois l'echelle du grain, l'albedo et le pavage corriges, la piste de
    Saint-Aubin lisait encore comme du beton coule : son bord gauche etait une
    droite parfaite sur toute la diagonale de l'image. On mesure la distance des
    sommets du bord ondule a la frontiere d'origine : sur un buffer elle est
    nulle partout.
    """
    u = _ruban_coude()
    q = OT.bord_irregulier(u, graine=3)
    pts = np.asarray(q.exterior.coords)
    d = np.array([u.exterior.distance(__import__("shapely").geometry.Point(p))
                  for p in pts])
    assert d.max() > 0.5 * OT.BORD_AMPLITUDE, (
        f"ecart maximal {d.max():.3f} m : le bord est reste droit")
    assert d.max() < 2.0 * OT.BORD_AMPLITUDE, (
        f"ecart maximal {d.max():.3f} m : l'ondulation part en vrille")
    assert np.mean(d > 0.1) > 0.5, "l'ondulation ne touche qu'une poignee de sommets"


def test_l_ondulation_ne_change_pas_la_surface():
    """Elle deplace le bord, elle ne cree ni ne detruit de la grave."""
    for forme in (_ruban_coude(), _boucle_avec_trou()):
        q = OT.bord_irregulier(forme, graine=5)
        assert q.area == pytest.approx(forme.area, rel=0.12), (
            f"{q.area:.0f} m2 au lieu de {forme.area:.0f} : l'aire a derive")


def test_une_piste_ondulee_reste_d_un_seul_tenant():
    """⚠️ UN BORD QUI ONDULE PEUT SE CROISER SUR UN RUBAN ETROIT.

    Une piste tronconnee serait pire que le defaut qu'on corrige : on garde
    alors le bord droit. Le resultat doit rester valide et connexe.
    """
    for largeur in (1.6, 2.5, 5.0):
        u = LineString([(0, 0), (150, 0), (150, 60)]).buffer(
            largeur, cap_style=2, join_style=2)
        q = OT.bord_irregulier(u, graine=11)
        assert q.is_valid, f"largeur {largeur} : geometrie invalide"
        assert len(list(getattr(q, "geoms", [q]))) == 1, (
            f"largeur {largeur} m : la piste a ete coupee en morceaux")


def test_le_bord_ondule_reste_pavable():
    """Les deux corrections doivent tenir ensemble."""
    q = OT.bord_irregulier(_boucle_avec_trou(), graine=2)
    couvert = unary_union(OT.trianguler_surface(q))
    assert q.difference(couvert).area < 1e-6 * q.area
    assert couvert.difference(q).area < 1e-6 * q.area


class _ScnMixte:
    """Un plan qui porte a la fois une piste et une aire reglementaire."""

    def __init__(self):
        self.tables = []
        self.lignes = {
            "piste": [{"pts": [(0, 0), (200, 0), (200, 120)], "fermee": False,
                       "couche": "piste_lourde_a_creer"}],
            "sdis": [{"pts": [(300, 0), (308, 0), (308, 4), (300, 4)],
                      "fermee": True, "couche": "aire_aspiration"}],
        }


def test_l_ondulation_ne_perce_pas_la_piste():
    """⚠️⚠️ ONDULER PUIS UNIR PERCE LA SURFACE ; IL FAUT UNIR PUIS ONDULER.

    Deux pistes qui se recouvrent, ondulees separement, voient leurs bords
    diverger a la jonction et laissent un CHAPELET DE BRECHES. Mesure du
    03/10/2026 sur Saint-Aubin : 575 trous parasites de 0,04 a 0,3 m2, sortis
    au rendu comme des triangles noirs perces dans la grave.
    """
    from shapely.geometry import Polygon
    scn = _ScnDeuxPistes()
    u = unary_union(OT._polygones_durs(scn, 100.0, 0.0, 500.0))
    petits = [r for r in u.interiors if Polygon(r).area < OT.BRECHE_MAX]
    assert not petits, (
        f"{len(petits)} breches de {sum(Polygon(r).area for r in petits):.2f} m2 "
        f"a la jonction : la piste est percee")


def test_les_breches_de_calcul_sont_bouchees_pas_les_vrais_trous():
    """Le seuil doit separer une lucarne de calcul de l'interieur d'une boucle."""
    from shapely.geometry import Polygon
    boucle = _boucle_avec_trou()
    assert OT.boucher_brechettes(boucle).area == pytest.approx(boucle.area), (
        "l'interieur de la boucle a ete rempli : 20 000 m2 de grave inventes")
    perce = Polygon([(0, 0), (60, 0), (60, 60), (0, 60)],
                    [[(10, 10), (11, 10), (11, 11), (10, 11)]])
    assert OT.boucher_brechettes(perce).area == pytest.approx(3600.0), (
        "la brechette de 1 m2 n'a pas ete bouchee")


class _ScnDeuxPistes:
    """Deux pistes qui se recouvrent, comme il est d'usage sur un plan."""

    def __init__(self):
        self.tables = []
        self.lignes = {"piste": [
            {"pts": [(0, 0), (200, 0), (200, 6), (0, 6)], "fermee": True,
             "couche": "piste_a_creer"},
            {"pts": [(100, -60), (106, -60), (106, 60), (100, 60)], "fermee": True,
             "couche": "piste_a_creer"},
        ]}


def test_une_cote_reglementaire_n_est_pas_ondulee():
    """⚠️ UNE AIRE D'ASPIRATION FAIT 8 x 4 m PARCE QUE LE SDIS L'EXIGE.

    Le bord d'une piste est une convention de dessin, et le faire serpenter le
    rapproche du reel. La cote d'une aire reglementaire, non : elle est
    verifiee a l'instruction, et quarante centimetres d'ondulation en feraient
    une surface non conforme sur le montage meme qui sert a l'instruire.

    Les deux cas se separent au nombre de sommets : une piste dilatee depuis
    son axe en a des centaines, un rectangle d'ouvrage en a quatre.
    """
    polys = OT._polygones_durs(_ScnMixte(), 100.0, 60.0, 500.0)
    aire = [p for p in polys if p.area < 100]
    piste = [p for p in polys if p.area >= 100]
    assert len(aire) == 1 and len(piste) == 1, f"{[round(p.area) for p in polys]}"
    assert aire[0].area == pytest.approx(32.0, rel=1e-9), (
        f"l'aire d'aspiration fait {aire[0].area:.2f} m2 au lieu de 32 : "
        f"une cote verifiee a l'instruction a ete deformee")
    assert len(aire[0].exterior.coords) == 5, "l'aire a ete reechantillonnee"
    assert len(piste[0].exterior.coords) > 100, "la piste n'a pas ondule"
