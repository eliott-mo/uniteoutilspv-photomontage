#!/usr/bin/env python3
"""Les pistes, et le calque PVcase qui les porte.

POURQUOI CE FICHIER EXISTE
---------------------------
PVcase ecrit ses voies sur `PVcase Road`, un nom que les motifs maison —
« piste », « voirie » — n'attrapaient pas. La piste etait donc LUE PUIS JETEE,
en silence : 2 370 m2 sur Joux-la-Ville (89), 454 sommets, et rien dans la
sortie pour le dire. On ne s'en apercoit qu'en comptant les calques non mappes.

PVcase est un outil standard. Ce nom reviendra sur tous les projets qui en
sortent — il est deja sur Joux, Bedarieux et Sarnois — et on ne va pas demander
a un bureau d'etudes de renommer un calque que son logiciel genere.
"""
import pytest

import lecture_dxf as LD


# ------------------------------------------------- le calque que PVcase ecrit
@pytest.mark.parametrize("couche", [
    "PVcase Road",
    # Un plan qui reference un fond topo prefixe ses calques du nom du xref.
    # Mesure sur Sarnois IND10a.
    "26171 - PLAN TOPOGRAPHIQUE - SARNOIS|PVcase Road",
])
def test_le_calque_road_de_pvcase_est_une_piste(couche):
    assert LD._categorie(couche) == "piste"


# ----------------------------------------------------------------- LE PIEGE
@pytest.mark.parametrize("couche", [
    "PVcase Road Center Line",
    "26171 - PLAN TOPOGRAPHIQUE - SARNOIS|PVcase Road Center Line",
])
def test_l_axe_d_une_piste_n_est_pas_une_piste(couche):
    """⚠️ CELUI-LA DECIDE DU MOTIF, comme les cables l'ont fait pour le BESS.

    A cote de `PVcase Road`, PVcase ecrit `PVcase Road Center Line` : l'AXE de
    la voie, une polyligne sans largeur. Sarnois IND10a en porte seize entites
    contre onze pour la voie elle-meme. Un motif « road » nu les prend toutes,
    et la chaine monte un axe comme une surface : une piste de largeur nulle,
    ou pire, un ruban pose en travers de celles qui existent.

    La categorie `piste` est dans `SURFACES` cote montage — ce qui y tombe
    devient du sol. Un trait n'est pas du sol.
    """
    assert LD._categorie(couche) is None


def test_les_autres_axes_de_pvcase_restent_ecartes():
    """Le rejet porte sur l'axe, pas sur le mot « road » : il vaut partout."""
    for couche in ("PVcase Corridor Center Line",
                   "PVcase Multiple Rows Center Line"):
        assert LD._categorie(couche) is None, couche


# ----------------------------------------- ce qui marchait doit marcher encore
@pytest.mark.parametrize("couche,attendu", [
    ("UNI_VRD_Piste_lourde_existante", "piste"),
    ("UNI_VRD_Piste_lourde_à_créer", "piste"),
    ("UNI_VRD_Pistes lourdes", "piste"),
    ("UNI_SDIS_Piste", "piste"),
    ("UNI_VRD_Voirie", "voirie"),
    ("UNI_VRD_Voirie à créer", "voirie"),
    ("UNI_VRD_Plateforme", "plateforme"),
])
def test_les_motifs_maison_ne_bougent_pas(couche, attendu):
    assert LD._categorie(couche) == attendu


def test_le_calque_des_modules_n_est_pas_attrape():
    """`PVcase PV Modules (optimised)` ne doit tomber dans aucune categorie."""
    assert LD._categorie("PVcase PV Modules (optimised)") is None
