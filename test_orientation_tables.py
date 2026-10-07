#!/usr/bin/env python3
"""L'orientation des quads de table, et pourquoi elle ne peut pas flotter.

⚠️ UN MODULE A DEUX FACES TRES DIFFERENTES. L'avant est un verre bleu sombre,
l'arriere un film polymere BLANC — 206/206/201. Si la normale d'une table
pointe vers le bas, Blender montre son dos a la camera, et la table sort trois
fois plus claire que ses voisines.

Mesure du 02/10/2026 sur Joux-la-Ville, vue `Lointain.jpg` : 21 des 60 tables
avaient leur normale vers le bas. Le montage portait deux teintes franches
separees par une diagonale nette — 16,6 % des pixels du rendu etaient du dos de
module — et `panneau_luminance_sur_ciel` sortait a 0,430 pour une mediane de
reference a 0,266. Supprimer entierement le speculaire n'y changeait que 3 % :
ce n'etait pas un reglage de matiere, c'etait une geometrie retournee.

LA CAUSE : `_ordonner` choisit le premier coin bas par `argsort` sur z. Quand
les deux coins bas sont a des altitudes voisines — ce qui est le cas de toute
table posee a flanc — l'ordre bascule d'une table a l'autre, et l'enroulement
avec lui. Un plan PVcase, qui ecrit chaque table en quatre LINE independantes,
n'impose aucun sens de parcours.
"""
import math

import numpy as np
import pytest

import montage as M


def _quad_incline(e=0.0, n=0.0, z=0.0, sens=+1):
    """Table de 10 x 7 m inclinee vers le sud, parcourue dans un sens ou l'autre."""
    q = [[e, n, z], [e + 10.0, n, z], [e + 10.0, n + 7.0, z + 1.25],
         [e, n + 7.0, z + 1.25]]
    return np.array(q if sens > 0 else q[::-1], float)


def _nz(q):
    o = M._ordonner(q)
    nor = np.cross(o[1] - o[0], o[3] - o[0])
    return nor[2] / np.linalg.norm(nor)


def test_la_normale_monte_quel_que_soit_le_sens_de_parcours():
    for sens in (+1, -1):
        assert _nz(_quad_incline(sens=sens)) > 0, (
            f"parcours {sens:+d} : la normale pointe vers le bas, donc Blender "
            f"montre le DOS BLANC du module")


def test_la_normale_monte_quel_que_soit_le_coin_de_depart():
    """Quatre LINE independantes peuvent arriver dans n'importe quel ordre."""
    q = _quad_incline()
    for k in range(4):
        assert _nz(np.roll(q, k, axis=0)) > 0, f"depart au coin {k}"


def test_une_table_a_plat_reste_orientee_vers_le_haut():
    q = np.array([[0, 0, 10.0], [10, 0, 10.0], [10, 7, 10.0], [0, 7, 10.0]])
    assert _nz(q) > 0


def test_le_bord_bas_reste_le_bord_bas():
    """La correction d'enroulement ne doit pas defaire ce que `_ordonner` fait."""
    o = M._ordonner(_quad_incline())
    assert o[0][2] == o[1][2] < o[2][2] == o[3][2], (
        "les deux premiers sommets doivent porter les z les plus faibles")
    assert np.linalg.norm(o[3] - o[0]) < np.linalg.norm(o[2] - o[0]), (
        "le quatrieme sommet est le coin haut voisin du premier")


def _rangee_a_flanc(L=167.0, prof=6.92, devers=1.85, chute=3.8):
    """Une LONGUE rangee sur un terrain qui descend LE LONG de la rangee.

    ⚠️ LE PIEGE : la chute du sol d'un bout a l'autre (3,8 m sur 167 m) depasse
    le devers propre de la table (1,85 m sur 6,92 m). Les deux coins les plus
    BAS ne sont alors plus les deux coins du bord bas — ce sont les deux coins
    du BOUT bas, et `argsort` sur z prend la rangee pour la pente.

    Mesuree sur la rangee 7 de Bray-Saint-Aignan (45), ou le contrat donne un
    rectangle de 167 x 6,92 m. La table y ressortait avec `largeur_pente`
    167 m : trame de modules transposee, une seule panne de 6,92 m au milieu
    de 167 m de rangee, deux poteaux pour la porter — et, des qu'on pose des
    longrines, deux poutres beton de 166 m en travers du montage.
    """
    return np.array([[0.0, 0.0,  10.0],
                     [L,   0.0,  10.0 - chute],
                     [L,   prof, 10.0 - chute + devers],
                     [0.0, prof, 10.0 + devers]], float)


def test_le_bord_bas_d_une_longue_rangee_a_flanc_est_le_bord_LONG():
    o = M._ordonner(_rangee_a_flanc())
    assert np.linalg.norm(o[1] - o[0]) > np.linalg.norm(o[3] - o[0]), (
        "le bord bas doit etre le bord LONG de la rangee, pas sa profondeur")


def test_la_pente_d_une_longue_rangee_a_flanc_est_la_ligne_de_plus_grande_pente():
    """La pente d'un plan de modules se reconnait a sa RAIDEUR : 15 deg, soit
    0,26 de denivele par metre, quand un terrain de casier en fait 0,02."""
    o = M._ordonner(_rangee_a_flanc())
    pente = o[3] - o[0]
    assert np.hypot(pente[0], pente[1]) == pytest.approx(6.92, abs=0.01)
    raideur = abs(pente[2]) / np.hypot(pente[0], pente[1])
    assert raideur == pytest.approx(math.sin(math.radians(15.0)), abs=0.01)


def test_une_longue_rangee_a_flanc_garde_sa_normale_en_l_air():
    for q in (_rangee_a_flanc(), _rangee_a_flanc()[::-1]):
        assert _nz(q) > 0
