#!/usr/bin/env python3
"""Tests du lecteur de contrat.

DEUX NIVEAUX, ET LE SECOND NE TOURNE PAS PARTOUT.

Les tests de forme — analyse des formats de table, ordre des sommets, refus
nommés — ne dépendent d'aucune donnée et tournent toujours.

Le test de FOND compare le contrat au DXF sur le même projet. C'est le seul qui
prouve quelque chose, et il a besoin des deux sources : le dossier de sortie de
`generateur-dp` et le DXF correspondant, dont aucun n'est dans ce dépôt. Il se
saute proprement quand ils manquent, plutôt que d'échouer et de faire croire à
une régression.
"""
import math
from pathlib import Path

import numpy as np
import pytest

import lecture_contrat as LC

HERE = Path(__file__).resolve().parent

#: Le couple de référence : le dossier de sortie et le DXF du même projet.
#: Chemins hors dépôt, sur OneDrive.
CONTRAT = (HERE.parent / "generateur-dp" / "sortie" / "PV-Sarnois-IND10B")
DXF = HERE / "exemples" / "sarnois-B" / "2026_08_27-IMP-DEV-Fixe-IND10b_V2.dxf"

besoin_donnees = pytest.mark.skipif(
    not (CONTRAT / "geometries.gpkg").exists() or not DXF.exists(),
    reason="contrat et DXF de reference absents (hors depot)")


# ---------------------------------------------------------------- forme

def test_formats_lit_un_seul_format():
    p = {"parametres": {"structures": {"format_table": "2V26"}}}
    assert LC._formats(p) == [(2, 26)]


def test_formats_lit_deux_longueurs():
    p = {"parametres": {"structures": {"format_table": "2V26/2V13"}}}
    assert LC._formats(p) == [(2, 26), (2, 13)]


def test_formats_absent_ne_leve_pas():
    assert LC._formats({}) == []


def test_quad_garde_l_ordre_haut_haut_bas_bas():
    q = LC._quad([(0, 0, 10), (5, 0, 10), (5, 3, 8), (0, 3, 8), (0, 0, 10)])
    assert [p[2] for p in q] == [10, 10, 8, 8]


def test_quad_reordonne_un_anneau_inverse():
    """Un anneau écrit bas, bas, haut, haut doit ressortir dans le bon ordre.

    `lecture_dxf` lève si les deux premiers sommets ne sont pas les plus hauts.
    Le contrat les écrit bien, mais rien ne le garantit pour un producteur à
    venir — et un anneau retourné ferait une table penchée à l'envers, ce qui
    se verrait au rendu sans qu'on sache pourquoi.
    """
    q = LC._quad([(0, 3, 8), (5, 3, 8), (5, 0, 10), (0, 0, 10), (0, 3, 8)])
    assert [p[2] for p in q] == [10, 10, 8, 8]


def test_attribution_des_formats_par_la_longueur():
    """Deux tables deux fois plus longues l'une que l'autre reçoivent 26 et 13.

    L'attribution ne lit que la géométrie : le contrat déclare les formats du
    projet mais jamais lequel s'applique à quelle table.
    """
    longue = LC.lecture_dxf.Table(q=[(0, 0, 3), (30, 0, 3), (30, 5, 1), (0, 5, 1)])
    courte = LC.lecture_dxf.Table(q=[(0, 0, 3), (15, 0, 3), (15, 5, 1), (0, 5, 1)])
    LC._attribuer_formats([longue, courte], [(2, 26), (2, 13)], verbose=False)
    assert (longue.rows, longue.cols) == (2, 26)
    assert (courte.rows, courte.cols) == (2, 13)


def test_refus_si_dossier_sans_projet_json(tmp_path):
    with pytest.raises(LC.ErreurContrat, match="projet.json"):
        LC.parametres(tmp_path)


def test_refus_si_version_trop_recente(tmp_path):
    (tmp_path / "projet.json").write_text(
        '{"version_contrat": 99}', encoding="utf-8")
    with pytest.raises(LC.ErreurVersionContrat, match="version 99"):
        LC.parametres(tmp_path)


def test_refus_si_geometries_absent(tmp_path):
    (tmp_path / "projet.json").write_text(
        '{"version_contrat": 2}', encoding="utf-8")
    with pytest.raises(LC.ErreurContrat, match="geometries.gpkg"):
        LC.lire(tmp_path, verbose=False)


# ------------------------------------------- ce que le contrat dit EXISTANT

#: Un coin de Lambert 93 quelconque : seul le repere est controle.
E0, N0 = 600_000.0, 6_800_000.0


def _carre(cx, cy, cote):
    h = cote / 2.0
    return [(cx - h, cy - h), (cx + h, cy - h), (cx + h, cy + h),
            (cx - h, cy + h), (cx - h, cy - h)]


def _contrat_avec_pistes(dossier, calque_existante="Piste lourde"):
    """Un contrat minimal : une table, la piste existante de Rai, une a creer.

    La piste existante est un ANNEAU de 5 m — un polygone a trou, comme a
    Rai —, la piste a creer un ruban de 40 x 5 m a trente metres de la.
    """
    import fiona

    (dossier / "projet.json").write_text(
        '{"version_contrat": 2, "origine": "test"}', encoding="utf-8")
    gpkg = dossier / "geometries.gpkg"

    def ecrire(couche, type_geom, geom, calque=None):
        with fiona.open(gpkg, "w", driver="GPKG", layer=couche,
                        crs=LC.CRS_ATTENDU,
                        schema={"geometry": type_geom,
                                "properties": {"calque": "str",
                                               "categorie": "str"}}) as dst:
            dst.write({"geometry": geom,
                       "properties": {"calque": calque, "categorie": couche}})

    ecrire("tables_pv", "3D Polygon", {"type": "Polygon", "coordinates": [[
        (E0, N0 + 2, 100.0), (E0 + 20, N0 + 2, 100.0),
        (E0 + 20, N0, 97.0), (E0, N0, 97.0), (E0, N0 + 2, 100.0)]]},
        calque="Modules")
    ecrire("piste_lourde_existante", "Polygon", {"type": "Polygon",
           "coordinates": [_carre(E0, N0, 60.0), _carre(E0, N0, 50.0)]},
           calque=calque_existante)
    ecrire("piste_lourde_a_creer", "Polygon", {"type": "Polygon",
           "coordinates": [[(E0 + 60, N0 - 2.5), (E0 + 100, N0 - 2.5),
                            (E0 + 100, N0 + 2.5), (E0 + 60, N0 + 2.5),
                            (E0 + 60, N0 - 2.5)]]},
           calque="Piste lourde à créer")
    return dossier


def test_une_piste_existante_le_reste_quel_que_soit_son_calque(tmp_path):
    """⚠️ EXISTANT VEUT DIRE QUE LA PHOTO LE PORTE DEJA, et c'est le contrat
    qui le dit — pas le calque.

    Rai, contrat du 25/11/2026 : la couche `piste_lourde_existante` porte un
    anneau de 2 986 m2, la piste de 5 m deja en place autour du site, avec
    `calque = "Piste lourde"`. `lire` gardait le calque seul, le mot
    « existant » se perdait, et `ouvrages_techniques` posait de la grave neuve
    sur la vraie piste de la photo. Le calque doit rester lisible — c'est lui
    que `montage.SOL_TEINTES` interroge —, mais le statut de la couche doit
    survivre a la lecture.
    """
    import montage
    import ouvrages_techniques as OT
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    scn = LC.lire(_contrat_avec_pistes(tmp_path), verbose=False)

    # la teinte de revetement se lit toujours dans le calque
    for o in scn.lignes["piste"]:
        lay = OT._sans_accents(o["couche"]).lower()
        assert next(m for m, _, _ in montage.SOL_TEINTES if m in lay) == "lourde"

    durs = OT._polygones_durs(scn, E0, N0, dmax=400.0)
    assert durs, "la piste a creer doit, elle, etre rendue"
    rendu = unary_union(durs)
    existante = Polygon(_carre(E0, N0, 60.0)[:-1], [_carre(E0, N0, 50.0)[:-1]])
    a_creer = Polygon([(E0 + 60, N0 - 2.5), (E0 + 100, N0 - 2.5),
                       (E0 + 100, N0 + 2.5), (E0 + 60, N0 + 2.5)])
    assert rendu.intersection(existante).area < 1.0, (
        f"{rendu.intersection(existante).area:.0f} m2 de grave neuve posee sur "
        f"une piste de {existante.area:.0f} m2 que la photo porte deja")
    assert rendu.intersection(a_creer).area == pytest.approx(a_creer.area, rel=0.02)


def test_une_piste_existante_a_renforcer_se_rend(tmp_path):
    """Une piste existante que le projet RENFORCE est un ouvrage, elle se rend.

    Saint-Aubin-sur-Loire : la couche `piste_lourde_existante` porte 439 m2
    sous le calque « Piste lourde a renforcer (3m) », a 96 % dans l'enceinte
    et raccordee aux pistes a creer. Le chantier y passe : le montage, qui
    montre l'etat acheve, doit la montrer en grave comme le reste du reseau.
    Le calque annonce les travaux, il l'emporte sur le statut de la couche.
    """
    import ouvrages_techniques as OT
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    scn = LC.lire(_contrat_avec_pistes(
        tmp_path, calque_existante="Piste lourde à renforcer (3m)"),
        verbose=False)
    rendu = unary_union(OT._polygones_durs(scn, E0, N0, dmax=400.0))
    existante = Polygon(_carre(E0, N0, 60.0)[:-1], [_carre(E0, N0, 50.0)[:-1]])
    assert rendu.intersection(existante).area == pytest.approx(
        existante.area, rel=0.02)


# ---------------------------------------------------------------- fond

@besoin_donnees
def test_le_contrat_donne_la_meme_geometrie_que_le_dxf():
    """LE test : deux sources indépendantes, la même centrale.

    Le DXF est lu par `lecture_dxf`, le contrat par `lecture_contrat`, et
    `generateur-dp` a fait son propre chemin entre les deux. Si les tables
    sortent identiques, c'est que rien ne s'est perdu en route.
    """
    import lecture_dxf
    d = lecture_dxf.lire(DXF)
    c = LC.lire(CONTRAT, verbose=False)

    assert len(c.tables) == len(d.tables)
    qd = np.array([t.q for t in d.tables])
    qc = np.array([t.q for t in c.tables])
    for axe in range(3):
        assert qc[:, :, axe].min() == pytest.approx(qd[:, :, axe].min(), abs=0.01)
        assert qc[:, :, axe].max() == pytest.approx(qd[:, :, axe].max(), abs=0.01)

    incl = lambda s: np.mean([t.inclinaison for t in s.tables])
    assert incl(c) == pytest.approx(incl(d), abs=0.01)
    assert c.azimut_modules()[0] == pytest.approx(d.azimut_modules()[0], abs=0.02)


@besoin_donnees
def test_les_formats_retrouvent_le_decompte_declare():
    """« 79 & 11 » au tableau bilan, retrouvé par la seule géométrie.

    `nb_tables_brut` porte ce décompte, et l'attribution ne le lit pas : elle
    mesure les longueurs. Les deux doivent tomber d'accord.
    """
    p = LC.parametres(CONTRAT)
    brut = str(p["parametres"]["structures"].get("nb_tables_brut", ""))
    attendu = sorted(int(n) for n in brut.replace("&", " ").split() if n.isdigit())
    if not attendu:
        pytest.skip("le projet ne declare pas de decompte par format")
    c = LC.lire(CONTRAT, verbose=False)
    compte = {}
    for t in c.tables:
        compte[t.cols] = compte.get(t.cols, 0) + 1
    assert sorted(compte.values()) == attendu


@besoin_donnees
def test_aucune_couche_peuplee_ne_disparait_en_silence():
    """Toute couche non vide est soit reprise, soit écartée avec une raison."""
    import fiona
    c = LC.lire(CONTRAT, verbose=False)
    for couche in fiona.listlayers(CONTRAT / "geometries.gpkg"):
        if couche == "tables_pv":
            continue
        with fiona.open(CONTRAT / "geometries.gpkg", layer=couche) as src:
            if not len(src):
                continue
        assert couche in LC.CORRESPONDANCE or couche in LC.ECARTEES, (
            f"couche '{couche}' peuplee et inconnue du lecteur : elle "
            "disparaitrait sans que rien ne le dise")
