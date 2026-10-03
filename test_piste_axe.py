#!/usr/bin/env python3
"""Une piste dessinee comme un AXE FERME n'est pas une piste de cette surface.

⚠️ CERTAINS PLANS TRACENT LA PISTE PAR SON AXE, PAS PAR SON RUBAN. La polyligne
fait alors le tour du parc et se referme. La remplir comme un polygone donne
l'aire du CONTOUR — c'est-a-dire le site entier — et non celle de la voie.

Mesure du 03/10/2026 sur Saint-Aubin-sur-Loire, contrat `generateur-dp` :

    piste #0   2 751 m2 declare 2 757   2.aire/perimetre =  4,9 m   ruban
    piste #1  24 627 m2 declare 2 998                      80,1 m   AXE
    piste #2  21 635 m2 declare   585                      74,2 m   AXE
    piste #3     439 m2 declare   440                       4,4 m   ruban

La scene sortait 2,72 ha de grave pour 0,68 ha de pistes declarees, et le chef
de projet a vu « beaucoup trop de beton apparent » la ou il n'attendait qu'une
piste et de l'herbe partout ailleurs.

LE CRITERE est `2 x aire / perimetre` : pour un ruban long et mince, c'est sa
LARGEUR. Une piste d'engins fait 3 a 6 m ; au-dela de quinze metres on ne tient
plus un ruban mais un contour, et il faut dilater l'axe au lieu de le remplir.
"""
import math

import numpy as np
import pytest

import ouvrages_techniques as OT


def _ruban(longueur=200.0, largeur=5.0):
    """Polygone d'un ruban droit : aller sur un bord, retour sur l'autre."""
    h = largeur / 2.0
    return [(0.0, -h), (longueur, -h), (longueur, h), (0.0, h)]


def _boucle(cote=150.0):
    """Axe ferme : un carre parcouru une fois, qui enclot tout le site."""
    return [(0.0, 0.0), (cote, 0.0), (cote, cote), (0.0, cote)]


def test_un_ruban_est_reconnu_comme_tel():
    assert OT.largeur_effective(_ruban(200.0, 5.0)) == pytest.approx(5.0, abs=0.3)
    assert not OT.est_un_axe(_ruban(200.0, 5.0))


def test_une_boucle_fermee_est_reconnue_comme_un_axe():
    assert OT.largeur_effective(_boucle(150.0)) == pytest.approx(75.0, abs=1.0)
    assert OT.est_un_axe(_boucle(150.0))


def test_une_piste_large_mais_vraie_reste_un_ruban():
    """Une voirie de 10 m est large, mais ce n'est pas un contour."""
    assert not OT.est_un_axe(_ruban(300.0, 10.0))


def test_le_seuil_est_nomme_et_pas_un_nombre_magique():
    assert OT.LARGEUR_PISTE_MAX >= 10.0
    assert OT.LARGEUR_PISTE_MAX <= 25.0


def test_un_contour_minuscule_ne_passe_pas_pour_un_ruban():
    """Un petit carre de 12 m de cote : 2A/P = 6 m, mais ce n'est pas une voie.

    Le critere seul ne suffit donc pas a tout trancher, et le texte le dit :
    il ecarte les CONTOURS DE SITE, pas les petites aires. Celles-ci sont
    legitimement des surfaces dures — une aire d'aspiration fait 8 x 4 m.
    """
    assert not OT.est_un_axe([(0, 0), (12, 0), (12, 12), (0, 12)])


class _Scn:
    def __init__(self, pistes):
        self.tables = []
        self.lignes = {"piste": [{"pts": p, "fermee": True, "couche": "piste_a_creer"}
                                 for p in pistes]}


def test_un_axe_ferme_est_dilate_et_non_rempli():
    """La surface rendue doit etre celle de la VOIE, pas celle du contour."""
    axe = _boucle(150.0)
    polys = OT._polygones_durs(_Scn([axe]), 75.0, 75.0, 400.0)
    aire = sum(p.area for p in polys)
    contour = 150.0 ** 2
    voie = 4 * 150.0 * OT.LARGEUR_PISTE_DEFAUT
    assert aire < 0.25 * contour, (
        f"{aire:.0f} m2 rendus pour un contour de {contour:.0f} : on remplit encore")
    assert 0.6 * voie < aire < 1.6 * voie, (
        f"{aire:.0f} m2 pour une voie attendue autour de {voie:.0f} m2")


def test_un_ruban_est_rempli_tel_quel():
    polys = OT._polygones_durs(_Scn([_ruban(200.0, 5.0)]), 100.0, 0.0, 400.0)
    assert sum(p.area for p in polys) == pytest.approx(1000.0, rel=0.05)


# --------------------------------- le sol du site et les surfaces dures
def test_le_sol_du_site_est_decoupe_par_les_surfaces_dures():
    """⚠️ DEUX SURFACES COPLANAIRES AU MEME Z SE BATTENT POUR CHAQUE PIXEL.

    Le sol du site et les pistes suivent tous deux le MNT : la ou ils se
    recouvrent, ils sont a la meme altitude et le moteur choisit l'un ou
    l'autre par pixel. Mesure du 03/10/2026 sur Saint-Aubin : 4 918 m2 de
    recouvrement, soit 58 % de la piste. Le chef de projet a vu une piste
    « qui n'a pas une forme de piste et n'est meme pas continue », et du brun
    qui ressortait par plaques.

    Le sol doit donc etre DECOUPE par ce qui se pose dessus.
    """
    import exporter_blender as EB
    from shapely.geometry import Polygon
    carre = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    bande = Polygon([(40, -10), (60, -10), (60, 110), (40, 110)])
    reste = EB.decouper_sol(carre, [bande])
    assert reste.area == pytest.approx(100*100 - 20*100, rel=0.01), (
        f"{reste.area:.0f} m2 : la bande n'a pas ete retiree")
    assert reste.intersection(bande).area < 1.0, "il reste du recouvrement"


def test_sans_surface_dure_le_sol_est_intact():
    import exporter_blender as EB
    from shapely.geometry import Polygon
    carre = Polygon([(0, 0), (50, 0), (50, 50), (0, 50)])
    assert EB.decouper_sol(carre, []).area == pytest.approx(2500.0)


# ------------------------------------- l'axe qui disparaissait sans rien dire
class _ScnPiste:
    def __init__(self, pts, fermee=True):
        self.tables = []
        self.lignes = {"piste": [{"pts": pts, "fermee": fermee,
                                  "couche": "piste_lourde_a_creer"}]}


def _aire(pts, fermee=True):
    return sum(p.area for p in OT._polygones_durs(_ScnPiste(pts, fermee),
                                                  100.0, 50.0, 500.0))


def test_un_axe_droit_ne_disparait_pas():
    """⚠️⚠️ LE CAS LE PLUS COURANT ETAIT LE SEUL A SE PERDRE EN SILENCE.

    Le critere « 2A/P > 15 m » ne reconnait que les axes qui ENCLOSENT quelque
    chose — une boucle autour du site. Un axe DROIT a une aire nulle, donc 2A/P
    nul : il tombait du cote « ruban », etait rempli comme un polygone
    degenere, et sortait a zero. Mesure du 03/10/2026 : 0 m2 rendu la ou le
    plan porte 1 000 m2 de voie.

    Une desserte rectiligne est pourtant ce qu'on trouve sur la moitie des
    plans. Sur une planche DP, la piste manquerait tout simplement.
    """
    assert _aire([(0, 0), (100, 0), (200, 0)], fermee=False) == pytest.approx(
        200.0 * OT.LARGEUR_PISTE_DEFAUT, rel=0.05)


def test_un_axe_presque_droit_ne_rend_pas_un_eclat():
    """Pire que de disparaitre : rendre faux.

    Avec un metre de fleche sur deux cents, 2A/P vaut 0,5 m. Le trace passait
    pour un ruban d'un demi-metre de large et rendait 104 m2 de grave en
    triangle la ou le plan porte une voie de 1 000 m2.
    """
    a = _aire([(0, 0), (100, 1), (200, 0)])
    assert a == pytest.approx(200.0 * OT.LARGEUR_PISTE_DEFAUT, rel=0.08), (
        f"{a:.0f} m2 : le trace a ete rempli au lieu d'etre dilate")


def test_une_polyligne_ouverte_est_toujours_un_axe():
    """Un ruban delimite une surface, donc il se referme. Ouvert, c'est un axe."""
    ouvert = [(0, 0), (200, 0), (200, 5), (0, 5)]
    assert _aire(ouvert, fermee=False) > 2.0 * _aire(ouvert, fermee=True), (
        "la meme suite de points donne la meme chose ouverte ou fermee")


def test_un_vrai_ruban_reste_rempli():
    """Le garde-fou de l'autre cote : on ne doit pas dilater ce qui est deja plein."""
    assert _aire([(0, 0), (200, 0), (200, 5), (0, 5)]) == pytest.approx(1000.0, rel=0.05)


@pytest.mark.parametrize("largeur,axe", [(0.4, True), (1.0, True), (3.0, False),
                                         (5.0, False), (12.0, False), (40.0, True)])
def test_les_deux_bouts_du_domaine_designent_un_axe(largeur, axe):
    """Trop mince pour etre une voie, ou trop large pour en etre une."""
    assert OT.est_un_axe(_ruban(300.0, largeur)) is bool(axe), (
        f"largeur effective {largeur} m : classement inattendu")
