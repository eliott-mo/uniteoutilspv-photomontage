#!/usr/bin/env python3
"""Tests de l'audit de dossier de projets.

L'AUDIT DOIT VOIR LES DEUX ENTREES, ET IL N'EN VOYAIT QU'UNE.

Il a ete ecrit quand un projet arrivait avec un DXF, et il est reste muet sur
les deux premiers projets dont l'entree est le CONTRAT de `generateur-dp` :
« 45. Bray-Saint-Aignan » et « 45. Saint-Cyr-en-Val » sortaient sans tables,
sans categories de lignes et sans tableau de verdicts — alors que
`lecture_contrat.lire` rend la meme `Scene` qu'un DXF et que tout l'aval la
consomme sans savoir d'ou elle vient.

Pire, un export HelioScope brut traine au dossier apres que le contrat a ete
ecrit — c'est le cas de Gannay et de Saint-Aubin —, et l'audit demandait de
« passer par le lot 2 de generateur-dp », qui avait deja fait son travail.
Un faux signalement coute un aller-retour, exactement ce que cet audit sert
a eviter.

Les contrats de ces tests sont ECRITS ICI, en synthetique : `projets/` porte
des donnees de client et n'est pas dans le depot, et un test qui a besoin des
dossiers reels ne tourne qu'une fois, sur un poste.
"""
import json

import ezdxf
import fiona
import numpy as np
import pytest

import auditer_projets as A
import terrain

#: Un point de vue plausible du Loiret. Le site se plante au nord de lui, de
#: sorte que la vue le regarde de face a `D_SITE` metres.
LON, LAT = 2.3492, 47.8405
D_SITE = 100.0

#: Le repere du contrat. `lecture_contrat` refuse tout le reste.
CRS = "EPSG:2154"


def _ecrire(gpkg, couche, type_geom, geometries, calque=None):
    """Ajoute une couche au `geometries.gpkg`."""
    with fiona.open(gpkg, "w", driver="GPKG", layer=couche, crs=CRS,
                    schema={"geometry": type_geom,
                            "properties": {"calque": "str"} if calque else {}}
                    ) as dst:
        for g in geometries:
            dst.write({"geometry": g,
                       "properties": {"calque": calque} if calque else {}})


def _contrat(dossier, est, nord, couches=()):
    """Un contrat de `generateur-dp` : une enceinte de tables au nord de l'oeil.

    Le bord le plus proche de la cloture est a `D_SITE` metres de (est, nord).
    Les tables portent leur Z : un contrat PLAT se reconstruirait depuis le
    modele de terrain, donc par le reseau, et un test n'a pas a y toucher.
    """
    dossier.mkdir(parents=True, exist_ok=True)
    (dossier / "projet.json").write_text(json.dumps(
        {"version_contrat": 2, "origine": "test",
         "parametres": {"structures": {"format_table": "2V26"}}}),
        encoding="utf-8")
    gpkg = dossier / "geometries.gpkg"
    y0, y1 = nord + D_SITE, nord + D_SITE + 200.0
    x0, x1 = est - 100.0, est + 100.0
    tables = [{"type": "Polygon", "coordinates": [[
        (x, y + 2, 100.0), (x + 20, y + 2, 100.0),
        (x + 20, y, 97.0), (x, y, 97.0), (x, y + 2, 100.0)]]}
        for y in np.arange(y0 + 10, y1 - 10, 20.0)
        for x in np.arange(x0 + 10, x1 - 10, 40.0)]
    _ecrire(gpkg, "tables_pv", "3D Polygon", tables)
    _ecrire(gpkg, "cloture", "LineString",
            [{"type": "LineString",
              "coordinates": [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]}],
            calque="UNI_CLOTURE")
    for c in couches:
        _ecrire(gpkg, c, "LineString",
                [{"type": "LineString", "coordinates": [(x0, y1), (x1, y1)]}],
                calque=c)
    return dossier


#: Le nombre de tables que `_contrat` plante, a verrouiller : c'est lui que
#: l'audit doit ressortir.
TABLES = 45


def _rapport(dossier, commentaire="Photomontage", cap=0.0, nom="IMG_0001.jpeg"):
    """La carte photos-geoloc, reduite a ce que l'audit y lit."""
    (dossier / "Photos geolocalisees.html").write_text(
        '<html><body><script id="donnees-carte" type="application/json">'
        + json.dumps({"version": 6, "points": [
            {"nom": nom, "lon": LON, "lat": LAT, "cap": cap,
             "commentaire": commentaire, "ordre": 1, "masque": False}]})
        + "</script></body></html>", encoding="utf-8")


def _helioscope(dossier):
    """Un export HelioScope brut : ses deux couches, et rien que `lecture_dxf`
    sache lire."""
    d = ezdxf.new()
    for couche, cote in (("Modules", 5.0), ("Field_Segments", 50.0)):
        d.modelspace().add_lwpolyline(
            [(0, 0), (cote, 0), (cote, cote), (0, cote)], close=True,
            dxfattribs={"layer": couche})
    chemin = dossier / "helioscope_design_10465241.dxf"
    d.saveas(chemin)
    return chemin


@pytest.fixture
def projet(tmp_path):
    """Un dossier de projet sur CONTRAT, avec sa carte photos-geoloc."""
    base = tmp_path / "45. Bray-Saint-Aignan"
    est, nord = (float(v) for v in terrain.l93(LON, LAT))
    _contrat(base / "contrat" / "PV-Bray-Saint-Aignan", est, nord)
    _rapport(base)
    return base


# ------------------------------------- le contrat vaut un plan, et le dit
def test_le_contrat_donne_les_tables_et_les_categories(projet):
    """Ce qu'un projet sur DXF affiche, un projet sur contrat l'affiche aussi."""
    c = A.auditer(projet)
    assert c["anomalies"] == []
    assert c["plan"] == "contrat/PV-Bray-Saint-Aignan"
    assert c["tables"] == TABLES
    assert c["lignes"] == {"cloture": 1}
    assert c["lambert93"], "un contrat est en Lambert 93 par construction"


def test_le_contrat_se_trouve_hors_d_un_dossier_contrat(tmp_path):
    """Saint-Cyr l'a decompresse en `PV-...- contrat/`, a la racine du projet.

    C'est pour cela que le contrat se CHERCHE : les deux arborescences sortent
    du meme zip, selon la facon dont on l'a ouvert.
    """
    base = tmp_path / "45. Saint-Cyr-en-Val"
    est, nord = (float(v) for v in terrain.l93(LON, LAT))
    _contrat(base / "PV-Saint-Cyr-en-Val-IND07- contrat", est, nord)
    c = A.auditer(base)
    assert c["plan"] == "PV-Saint-Cyr-en-Val-IND07- contrat"
    assert c["tables"] == TABLES


def test_les_vues_du_rapport_sont_jugees_sur_un_contrat(projet):
    """Le tableau de verdicts est la raison d'etre de l'audit."""
    c = A.auditer(projet)
    assert c["rapport"] == "Photos geolocalisees.html"
    assert len(c["vues"]) == 1
    v = c["vues"][0]
    assert v["phom"] is True, "le commentaire designe une vue de photomontage"
    assert v["cap_connu"] is True
    assert v["d"] == pytest.approx(D_SITE, abs=2.0)
    assert v["ok"] is True, v["motifs"]


def test_l_audit_imprime_le_tableau_pour_un_contrat(projet, capsys):
    """Un constat qui ne s'imprime pas ne sert a rien : c'est ce qu'on lit."""
    A.imprimer(A.auditer(projet))
    sortie = capsys.readouterr().out
    assert "contrat/PV-Bray-Saint-Aignan" in sortie
    assert f"{TABLES} tables" in sortie
    assert "cloture:1" in sortie
    assert "verdict" in sortie
    assert "IMG_0001.jpeg" in sortie
    assert "1 vue(s) de photomontage, 1 exploitable(s)" in sortie


def test_une_vue_qui_tourne_le_dos_au_site_s_imprime_quand_meme(projet, capsys):
    """Le tableau levait sur elle, et Bray en porte plusieurs sur trente-deux.

    Une vue dont le cap regarde ailleurs n'a PAS de distance au premier
    ouvrage ni de part de cadre : le garde-fou rend son verdict sans mesures.
    Le tableau doit dire le verdict et laisser les colonnes vides — c'est une
    ligne a lire, pas une pile d'appels.
    """
    _rapport(projet, cap=180.0)                   # plein sud, le site est au nord
    c = A.auditer(projet)
    assert c["vues"][0]["d"] is None, "rien a mesurer hors du cadre"
    A.imprimer(c)
    ligne = [l for l in capsys.readouterr().out.splitlines()
             if "IMG_0001.jpeg" in l][0]
    assert "A REPRENDRE" in ligne
    assert "180" in ligne, "le cap, lui, est connu"


# --------------------------------- reconnaitre la vue de PHOTOMONTAGE
#: Les ecritures RELEVEES le 11/10/2026 sur les dix rapports du dossier
#: `projets/`, et ce qu'elles doivent valoir. Le motif « photomontage » n'en
#: reconnaissait que les deux premieres, et laissait donc quatre projets sur
#: dix sans la ligne qui conclut l'audit.
ECRITURES = [
    ("Photomontage", "IMG_0001.jpeg", True),            # Bedarieux, Saint-Aubin
    ("Photomontages", "IMG_0001.jpeg", True),           # Gannay
    ("PHOM", "IMG_0001.jpeg", True),                    # Auzainvilliers n6
    ("Phom intermediaire", "IMG_0001.jpeg", True),      # Joux
    ("phom lointain", "IMG_0001.jpeg", True),           # Joux
    ("", "DP 6 (PHOM) + DP 7", True),                   # Bray : l'usage est au NOM
    ("DP7", "IMG_0001.jpeg", False),                    # piece DP 7
    ("DP8", "IMG_0001.jpeg", False),                    # piece DP 8
    ("", "IMG_0001.jpeg", False),                       # rien de dit
]


@pytest.mark.parametrize("commentaire,nom,attendu", ECRITURES)
def test_les_ecritures_relevees_de_phom_designent_la_vue(projet, commentaire,
                                                         nom, attendu):
    """⚠️ L'USAGE N'EST PAS TOUJOURS DANS LE COMMENTAIRE.

    Bray ne commente aucun de ses trente-deux points : son operateur a mis
    l'usage dans le NOM du fichier. L'audit cherche la vue de photomontage, il
    n'a pas a exiger ou l'usage est ecrit.

    Les pieces DP 7 et DP 8, elles, ne doivent PAS etre relevees : une vue
    rapprochee y est normale, et la recaler serait un faux signal.
    """
    _rapport(projet, commentaire=commentaire, nom=nom)
    assert A.auditer(projet)["vues"][0]["phom"] is attendu


def test_la_vue_relevee_conclut_l_audit_du_projet(projet, capsys):
    """La ligne de conclusion est ce qu'on lit en dernier, et elle manquait."""
    _rapport(projet, commentaire="PHOM proche")
    A.imprimer(A.auditer(projet))
    assert "-> 1 vue(s) de photomontage, 1 exploitable(s)" in capsys.readouterr().out


# ------------------------------------- une surface qui existe deja au sol
def test_le_chemin_existant_est_une_categorie_connue(tmp_path):
    """⚠️ EXISTANT VEUT DIRE QUE LA PHOTO LE PORTE DEJA.

    `chemin_existant` est, chez `generateur-dp`, la surface deja en place que
    le tableau bilan ne compte pas. L'audit la signalait comme inconnue —
    c'etait juste, rien ici ne la connaissait — et la reprendre en piste
    peindrait de la grave neuve sur un sol que le cliche montre tel qu'il est.
    Elle est donc ECARTEE avec sa raison, et ne se dessine pas.
    """
    base = tmp_path / "71. Saint-Aubin-sur-Loire"
    est, nord = (float(v) for v in terrain.l93(LON, LAT))
    _contrat(base / "contrat", est, nord, couches=("chemin_existant",))
    c = A.auditer(base)
    assert c["non_mappees"] == []
    assert "piste" not in c["lignes"], "ecartee, donc pas dessinee"


def test_une_couche_du_contrat_que_rien_ne_prend_est_signalee(tmp_path):
    """Une categorie nouvelle du contrat ne doit pas disparaitre en silence.

    Celles que `lecture_contrat.ECARTEES` ecarte SCIEMMENT, elles, ne sont pas
    un defaut : les signaler serait le faux signal que cet audit sert a eviter.
    """
    base = tmp_path / "45. Bray-Saint-Aignan"
    est, nord = (float(v) for v in terrain.l93(LON, LAT))
    _contrat(base / "contrat" / "PV-Bray", est, nord,
             couches=("mur_antibruit", "base_vie"))
    assert A.auditer(base)["non_mappees"] == ["mur_antibruit"]


def test_un_contrat_illisible_se_dit_au_lieu_de_sortir_muet(tmp_path):
    """Le silence est le defaut qu'on corrige : il ne doit pas revenir par la.

    Un contrat en version trop recente, c'est le cas que `lecture_contrat`
    refuse expres — une colonne a pu changer de sens sans prevenir. L'audit
    n'a alors pas de scene, et c'est precisement ce qu'il doit dire.
    """
    base = tmp_path / "45. Bray-Saint-Aignan"
    ctr = base / "contrat" / "PV-Bray"
    ctr.mkdir(parents=True)
    (ctr / "geometries.gpkg").write_bytes(b"")
    (ctr / "projet.json").write_text('{"version_contrat": 99}',
                                     encoding="utf-8")
    c = A.auditer(base)
    assert "plan" not in c
    assert any("version 99" in a for a in c["anomalies"]), c["anomalies"]


# ------------------------------- l'export HelioScope brut qui traine encore
def test_un_export_helioscope_n_est_plus_signale_quand_le_contrat_est_la(projet):
    """Le lot 2 a deja tourne : le reclamer est un aller-retour pour rien."""
    _helioscope(projet)
    c = A.auditer(projet)
    assert c["anomalies"] == []
    assert "helioscope" not in c
    assert c["plan"] == "contrat/PV-Bray-Saint-Aignan"


def test_sans_contrat_l_export_helioscope_reste_signale(tmp_path):
    """Garde-fou : la correction ne doit pas emporter le vrai signalement."""
    base = tmp_path / "03. Gannay-sur-Loire"
    base.mkdir()
    _helioscope(base)
    c = A.auditer(base)
    assert c["helioscope"] == "helioscope_design_10465241.dxf"
    assert any("lot 2 de generateur-dp" in a for a in c["anomalies"])
