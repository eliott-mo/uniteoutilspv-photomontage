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
    # ⚠️ AMPLITUDE EXPLICITE : l'ondulation est desactivee par defaut depuis le
    # 03/10/2026. Ce test porte sur la FONCTION, qui doit rester juste pour le
    # jour ou un trace trop geometrique la redemanderait.
    u = _ruban_coude()
    q = OT.bord_irregulier(u, amplitude=0.35, graine=3)
    pts = np.asarray(q.exterior.coords)
    d = np.array([u.exterior.distance(__import__("shapely").geometry.Point(p))
                  for p in pts])
    assert d.max() > 0.5 * 0.35, (
        f"ecart maximal {d.max():.3f} m : le bord est reste droit")
    assert d.max() < 2.0 * 0.35, (
        f"ecart maximal {d.max():.3f} m : l'ondulation part en vrille")
    assert np.mean(d > 0.1) > 0.5, "l'ondulation ne touche qu'une poignee de sommets"


def test_le_bord_ondule_sans_faire_de_dents_de_scie():
    """⚠️ C'EST LA PENTE DU BORD QU'ON VOIT, PAS SON AMPLITUDE.

    Une sinusoide d'amplitude A et de longueur d'onde L a une pente A.2.pi/L.
    Le premier reglage — 0,45 m sur un pas de 2,2 m, plus une harmonique de
    rang cinq — donnait 0,73, c'est-a-dire un bord montant a 36 deg : des dents
    de scie, soulignees au rendu par l'ombre des quatre centimetres
    d'epaisseur de la surface. L'amplitude etait pourtant tenue.

    On mesure sur un DISQUE, qui n'a aucun angle a lui : toute cassure vient
    alors de l'ondulation et d'elle seule.
    """
    from shapely.geometry import Point as P
    disque = P(0, 0).buffer(40.0, quad_segs=64)
    q = OT.bord_irregulier(disque, amplitude=0.35, graine=4)
    p = np.asarray(q.exterior.coords)[:-1]
    v = np.roll(p, -1, 0) - p
    v /= np.maximum(np.hypot(*v.T), 1e-9)[:, None]
    ang = np.degrees(np.arccos(np.clip((v * np.roll(v, -1, 0)).sum(1), -1, 1)))
    # le disque lui-meme casse de 360/256 = 1,4 deg par segment : on vise large
    assert np.percentile(ang, 99) < 20.0, (
        f"cassure au 99e centile : {np.percentile(ang, 99):.1f} deg — dents de scie")
    assert 0.35 * 2 * math.pi / OT.BORD_PAS < 0.35, (
        "la pente nominale du bord depasse 0,35 : il fera des pointes")


def test_l_ondulation_ne_change_pas_la_surface():
    """Elle deplace le bord, elle ne cree ni ne detruit de la grave."""
    for forme in (_ruban_coude(), _boucle_avec_trou()):
        q = OT.bord_irregulier(forme, amplitude=0.35, graine=5)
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
        q = OT.bord_irregulier(u, amplitude=0.35, graine=11)
        assert q.is_valid, f"largeur {largeur} : geometrie invalide"
        assert len(list(getattr(q, "geoms", [q]))) == 1, (
            f"largeur {largeur} m : la piste a ete coupee en morceaux")


def test_le_bord_ondule_reste_pavable():
    """Les deux corrections doivent tenir ensemble."""
    q = OT.bord_irregulier(_boucle_avec_trou(), amplitude=0.35, graine=2)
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
    # ⚠️ L'ONDULATION EST DESACTIVEE depuis le 03/10/2026 : ce qui est verifie
    # ici est que la REGLE tient — la categorie decide, et non la geometrie —
    # et elle tiendra encore si l'on rallume `BORD_AMPLITUDE`.
    assert "sdis" not in OT.CATEGORIES_A_BORD_IRREGULIER
    assert "piste" in OT.CATEGORIES_A_BORD_IRREGULIER


# ------------------------------------------- le fondu au contact de l'herbe
class _ScnPisteSeule:
    def __init__(self, pts):
        self.tables = []
        self.lignes = {"piste": [{"pts": pts, "fermee": True,
                                  "couche": "piste_lourde_a_creer"}]}


def _bloc_piste():
    pts = [(0, 0), (200, 0), (200, 6), (0, 6)]
    return OT.surfaces(_ScnPisteSeule(pts), lambda x, y: 0.0, 100.0, 3.0,
                       400.0, verbose=False)


def test_le_bord_porte_un_fondu_et_le_coeur_non():
    """⚠️ « UN EFFET UN PEU FONDU/ESTOMPE AU NIVEAU DE LA JONCTION PISTE-HERBE »

    Demande du chef de projet le 03/10/2026. Une piste ne s'arrete pas sur un
    trait : la grave s'epand, les touffes avancent. On eteint donc la grave a
    l'approche du bord et la photo, qui porte la vraie herbe, reprend la main.
    """
    b = _bloc_piste()
    f = np.asarray(b["fondu"], float)
    assert len(f) == len(b["v"]), "un fondu par sommet, ou rien"
    assert f.min() == pytest.approx(0.0, abs=1e-6), "aucun sommet pleinement opaque"
    assert f.max() == pytest.approx(1.0, abs=1e-6), "aucun sommet sur la rive"
    assert 0.15 < (f > 0.98).mean() < 0.75, (
        f"{(f > 0.98).mean():.0%} de la piste sur la rive : proportion invraisemblable")


def test_le_fondu_est_une_transparence_et_non_une_opacite():
    """⚠️⚠️ UN NOEUD ATTRIBUTE REND ZERO QUAND L'ATTRIBUT N'EXISTE PAS.

    En stockant l'opacite, tout maillage qui ne porte pas l'attribut — une
    scene exportee avant le 03/10/2026, un bloc fusionne — sortirait
    ENTIEREMENT TRANSPARENT, c'est-a-dire une piste invisible, sans que rien ne
    le signale. En stockant la transparence, l'absence vaut « opaque », donc le
    comportement d'avant.

    ⚠️ NE PAS MESURER CELA PAR UNE CORRELATION : la valeur est ECRETEE au-dela
    de `FONDU_BORD`, donc la relation est un plateau et non une droite. Un
    coefficient de Pearson y tombe a -0,65 sur une geometrie pourtant juste, et
    ne dit rien. On interroge la fonction la ou la convention se decide.
    """
    from shapely.geometry import Polygon
    carre = Polygon([(0, 0), (20, 0), (20, 20), (0, 20)])
    sur_le_bord = [[0.0, 10.0, 0.0], [20.0, 5.0, 0.0]]
    au_milieu = [[10.0, 10.0, 0.0], [5.0, 5.0, 0.0]]
    f_bord = OT._distance_au_bord(carre, sur_le_bord)
    f_coeur = OT._distance_au_bord(carre, au_milieu)
    assert all(x == pytest.approx(1.0) for x in f_bord), (
        f"sur la rive, le fondu vaut {f_bord} au lieu de 1 : convention inversee, "
        f"et tout maillage sans l'attribut rendrait une piste invisible")
    assert all(x == pytest.approx(0.0) for x in f_coeur), (
        f"au coeur, le fondu vaut {f_coeur} au lieu de 0")
    # a mi-chemin, une valeur intermediaire : c'est bien un degrade
    mi = OT._distance_au_bord(carre, [[OT.FONDU_BORD / 2.0, 10.0, 0.0]])[0]
    assert 0.3 < mi < 0.7, f"a mi-rive, fondu {mi} : la transition n'est pas lineaire"


def test_le_decoupage_coeur_rive_cree_les_sommets_qui_manquaient():
    """⚠️ UNE TRIANGULATION CONTRAINTE N'A PAS DE SOMMET INTERIEUR.

    Sur un ruban de cinq metres, elle n'emploie que les sommets du contour :
    TOUS sont a distance nulle du bord. Mesure du 03/10/2026 : 3 240 sommets,
    tous a zero, donc aucun fondu possible. Il faut decouper la surface en un
    coeur et une bande de rive pour qu'existent des sommets interieurs.
    """
    b = _bloc_piste()
    f = np.asarray(b["fondu"], float)
    assert (f < 0.02).sum() > 0, (
        "aucun sommet loin du bord : le decoupage coeur/rive n'a pas eu lieu")


def test_une_piste_trop_etroite_pour_un_coeur_reste_entiere():
    """Deux fois 45 cm de rive sur une voie de 80 cm : il n'y a plus de coeur.

    La surface ne doit pas disparaitre pour autant — mieux vaut une piste
    entierement estompee qu'une piste absente.
    """
    b = OT.surfaces(_ScnPisteSeule([(0, 0), (120, 0), (120, 0.8), (0, 0.8)]),
                    lambda x, y: 0.0, 60.0, 0.4, 400.0, verbose=False)
    assert b and b["f"], "la piste etroite a disparu"
    assert len(b["fondu"]) == len(b["v"])


def test_la_largeur_du_fondu_est_nommee():
    assert 0.2 <= OT.FONDU_BORD <= 1.0, (
        f"{OT.FONDU_BORD} m : hors du domaine d'une frange herbe/grave")


# ------------------------------- deux rives qui ne font qu'une seule piste
def _anneau_de(rayon, n=64, cx=0.0, cy=0.0):
    t = np.linspace(0, 2 * math.pi, n, endpoint=False)
    return [(cx + rayon * math.cos(a), cy + rayon * math.sin(a)) for a in t]


class _ScnDeuxRives:
    """Une piste en anneau dessinee par ses DEUX BORDS, comme sur un plan."""

    def __init__(self, r_ext=80.0, r_int=75.0):
        self.tables = []
        self.lignes = {"piste": [
            {"pts": _anneau_de(r_ext), "fermee": True, "couche": "piste_a_creer"},
            {"pts": _anneau_de(r_int), "fermee": True, "couche": "piste_a_creer"},
        ]}


def test_deux_rives_imbriquees_font_une_seule_piste():
    """⚠️⚠️ CHAQUE BORD, PRIS SEPAREMENT, « ENCLOT » TOUT LE SITE.

    `est_un_axe` les reconnait donc tous les deux comme des axes et dilate
    chacun a cinq metres : la piste sort deux fois trop large la ou les bords
    sont voisins, et de travers la ou ils divergent.

    Mesure du 03/10/2026 sur Saint-Aubin, en coupe perpendiculaire a l'axe de
    visee : 11,1 m de grave a 10, 40 et 80 m pour une piste que `projet.json`
    declare a 5 m. Le chef de projet a vu « une irregularite dans la largeur de
    la piste au loin », et l'ecart etait reel.
    """
    scn = _ScnDeuxRives(80.0, 75.0)
    aire = sum(p.area for p in OT._polygones_durs(scn, 0.0, 0.0, 500.0))
    attendu = math.pi * (80.0 ** 2 - 75.0 ** 2)
    assert aire == pytest.approx(attendu, rel=0.03), (
        f"{aire:.0f} m2 au lieu de {attendu:.0f} : les deux rives ont ete "
        f"dilatees chacune de son cote")


def test_la_largeur_rendue_est_celle_de_l_entre_deux():
    scn = _ScnDeuxRives(80.0, 75.0)
    u = unary_union(OT._polygones_durs(scn, 0.0, 0.0, 500.0))
    coupe = LineString([(0, 0), (200, 0)]).intersection(u)
    assert coupe.length == pytest.approx(5.0, abs=0.3), (
        f"{coupe.length:.1f} m traverses au lieu de 5")


def test_un_axe_isole_est_toujours_dilate():
    """Le garde-fou : sans jumeau, un trace ferme reste un axe a dilater."""
    class _Seule:
        tables = []
        lignes = {"piste": [{"pts": _anneau_de(80.0), "fermee": True,
                             "couche": "piste_a_creer"}]}
    aire = sum(p.area for p in OT._polygones_durs(_Seule(), 0.0, 0.0, 500.0))
    attendu = 2 * math.pi * 80.0 * OT.LARGEUR_PISTE_DEFAUT
    assert aire == pytest.approx(attendu, rel=0.08), (
        f"{aire:.0f} m2 : l'axe isole n'a pas ete dilate")


def test_deux_traces_trop_eloignes_ne_sont_pas_des_rives():
    """⚠️ SANS LE CRITERE DE LARGEUR, UNE PISTE AVALERAIT CE QU'ELLE ENTOURE.

    Deux anneaux distants de trente metres ne sont pas les bords d'une voie :
    les apparier rendrait 30 m de grave de large.
    """
    scn = _ScnDeuxRives(80.0, 50.0)
    aire = sum(p.area for p in OT._polygones_durs(scn, 0.0, 0.0, 500.0))
    anneau_large = math.pi * (80.0 ** 2 - 50.0 ** 2)
    dilates = 2 * math.pi * (80.0 + 50.0) * OT.LARGEUR_PISTE_DEFAUT
    assert aire == pytest.approx(dilates, rel=0.10), (
        f"{aire:.0f} m2 au lieu de {dilates:.0f} : les deux anneaux n'ont pas "
        f"ete traites comme deux axes independants")
    assert aire < 0.5 * anneau_large, (
        f"{aire:.0f} m2 : deux traces a 30 m l'un de l'autre ont ete apparies")


def test_le_bord_n_ondule_plus_par_defaut():
    """« Pas necessaire de faire des dents de scie, juste le fondu le long de
    tout le lineaire sera plus realiste » — le chef de projet, 03/10/2026."""
    assert OT.BORD_AMPLITUDE == 0.0
    u = _ruban_coude()
    assert OT.bord_irregulier(u).equals(u) or \
        OT.bord_irregulier(u).symmetric_difference(u).area < 1e-6 * u.area


def test_le_fondu_ne_mange_jamais_la_piste():
    """⚠️⚠️ UN FONDU QUI S'ELARGIT AVEC LA DISTANCE EFFACE LA PISTE LOINTAINE.

    Essaye le 03/10/2026 pour adoucir le BOUT de piste, il a efface tout le
    tiers lointain : plafonne a 1,9 m de part et d'autre d'une voie de 5 m, il
    ne laissait qu'un metre d'axe opaque. Mesure sur la grave rendue seule :

        y = 1290   alpha max 222   pixels opaques :   0
        y = 1300   alpha max 254   pixels opaques :  28  (sur 1574 de large)

    Le chef de projet l'a vu aussitot : « je ne parlais pas de le faire
    lateralement, on avait trouve la bonne largeur et le petit degrade etait
    satisfaisant ». Le fondu dit que la grave s'epand et que l'herbe avance ;
    il ne doit JAMAIS dire que la piste n'est pas la.

    Le garde-fou : quelle que soit la distance, l'axe de la voie reste opaque.
    """
    b = _bloc_piste()
    f = np.asarray(b["fondu"], float)
    assert (f < 0.02).mean() > 0.4, (
        f"seulement {(f < 0.02).mean():.0%} de sommets pleinement opaques : "
        f"le fondu mange la voie")
    # et la frange reste une frange : quelques dizaines de centimetres
    assert OT.FONDU_BORD <= 1.0
    if OT.FONDU_PIXELS:
        # si l'elargissement est rallume un jour, il doit rester borne par la
        # place disponible, et laisser au moins le tiers central opaque
        assert OT.PART_FONDUE <= 0.34, (
            "l'elargissement du fondu ne laisse pas un tiers d'axe opaque")
