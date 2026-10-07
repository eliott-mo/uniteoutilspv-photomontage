#!/usr/bin/env python3
"""Tests des fondations sur longrines beton.

Les valeurs viennent du dossier de Bray-Saint-Aignan (45), une centrale posee
sur la COUVERTURE FINALE d'un casier de dechets. La notice DP11 y est
explicite : « aucun pieu ni ancrage profond n'est prevu afin de ne pas perforer
la couverture, ni endommager le reseau de captage du biogaz et les dispositifs
de gestion des lixiviats. Les structures reposent sur des longrines en beton
posees en surface, sans terrassement. »

⚠️ CE N'EST PAS UNE OPTION D'AGREMENT. L'exporteur ne savait monter QUE des
pieux battus : rendre ce dossier sans rien changer aurait dessine ce que la
notice declare impossible.
"""
import math

import numpy as np
import pytest

import exporter_blender as EB
import lecture_dxf
import montage as M

#: Une rangee courte, pour que le compte de longrines se lise a l'oeil.
L_RANGEE = 21.0
#: Empreinte au sol de la table le long de la pente, et son devers.
PROFONDEUR, BAS, HAUT = 6.92, 1.10, 2.95


def _table(L=L_RANGEE, z_sol=0.0):
    """Une rangee qui court vers l'EST, module face au SUD.

    Une table face au sud MONTE vers le nord : le bord bas est au sud (y = 0),
    le bord haut au nord (y = +PROFONDEUR). C'est la geometrie de Bray, ou
    l'axe des rangees est a 85 deg.
    """
    b0 = (0.0, 0.0, z_sol + BAS)
    b1 = (L, 0.0, z_sol + BAS)
    h1 = (L, PROFONDEUR, z_sol + HAUT)
    h0 = (0.0, PROFONDEUR, z_sol + HAUT)
    return lecture_dxf.Table(q=[h0, h1, b1, b0])


def _scene(tables=None):
    return lecture_dxf.Scene(tables=tables or [_table()], lignes={})


def _plat(x, y):
    return 0.0


class _MntNul:
    """`geometrie_tables` ne demande au MNT que ce que `sol_abs` lui rend."""

    def altitude(self, x, y):
        return 0.0


def _boites(bloc):
    """Les longrines, une par une : `_quad` pose quatre sommets par face."""
    v = np.asarray(bloc["v"], float)
    assert len(v) % 24 == 0, "une boite fait six quads, donc 24 sommets"
    return v.reshape(-1, 24, 3)


# --------------------------------------------------------------------------
# ce qui ne doit pas bouger


def _sur_longrines(**kw):
    """⚠️ UNE LONGRINE PORTE DEUX POTEAUX : elle va donc toujours avec le
    bipieu. `generateur-dp` refuse l'autre combinaison dans les memes termes —
    « sous un poteau unique, ce n'est plus une longrine mais une semelle »."""
    return EB.geometrie_tables(_scene(), _MntNul(), kw.pop("sol", _plat),
                               fondation="longrines", structure="bipieu", **kw)


def test_sans_declaration_le_projet_reste_sur_pieux():
    """⚠️ QUATORZE AUTRES DOSSIERS SONT SUR PIEUX BATTUS. La longrine est une
    exception de site — couverture de casier, ancrage profond interdit — et
    non le nouveau defaut."""
    *_, longrines = EB.geometrie_tables(_scene(), _MntNul(), _plat)
    assert longrines["f"] == []


def test_sur_pieux_l_acier_descend_jusqu_au_sol():
    _mod, met, _cadre, _lo = EB.geometrie_tables(_scene(), _MntNul(), _plat)
    assert min(v[2] for v in met["v"]) == pytest.approx(0.0, abs=1e-6)


def test_une_longrine_sous_un_poteau_unique_est_refusee():
    """Ce n'est plus une longrine, c'est une semelle — et la dessiner comme
    une poutre decrirait un ouvrage qui n'existe pas."""
    with pytest.raises(ValueError, match="semelle|longrine"):
        EB.geometrie_tables(_scene(), _MntNul(), _plat,
                            fondation="longrines", structure="monopieu")


# --------------------------------------------------------------------------
# la longrine elle-meme


def test_la_longrine_est_posee_au_sol_et_depasse_de_ce_qu_on_declare():
    """« posees en surface, sans terrassement » : elle ne s'enterre pas."""
    *_, lo = _sur_longrines()
    v = np.asarray(lo["v"], float)
    assert v[:, 2].min() == pytest.approx(0.0, abs=1e-6)
    assert v[:, 2].max() == pytest.approx(M.HAUTEUR_LONGRINE, abs=1e-6)


def test_la_longrine_est_transversale_pas_dans_l_axe_de_la_rangee():
    """⚠️ LE PIEGE EST LA, ET IL EST DU MEME GENRE QUE LE CAP COMPAS.

    Une longrine TRANSVERSALE porte le pied avant et le pied arriere d'un
    cadre : elle court dans le sens de la PENTE, en travers de la rangee.
    Montee dans l'axe de la rangee, elle ferait un trait continu sous chaque
    rangee la ou le dossier n'en veut qu'un pointille — et le defaut ne se
    verrait que sur la vue DP 8, qui prend les rangees de flanc.
    """
    *_, lo = _sur_longrines()
    for b in _boites(lo):
        le_long_de_la_rangee = np.ptp(b[:, 0])
        le_long_de_la_pente = np.ptp(b[:, 1])
        assert le_long_de_la_pente > le_long_de_la_rangee
        assert le_long_de_la_rangee == pytest.approx(M.LARGEUR_LONGRINE,
                                                     abs=1e-6)
        avant, arriere = sorted(M.FRACTIONS_BIPIEU)
        attendu = (arriere - avant) * PROFONDEUR + 2 * M.DEBORD_LONGRINE
        assert le_long_de_la_pente == pytest.approx(attendu, abs=1e-6)
        assert le_long_de_la_pente < PROFONDEUR, (
            "la poutre porte les poteaux, elle ne couvre pas toute la table")


def test_il_y_a_une_longrine_par_cadre_ni_une_par_rangee_ni_une_par_module():
    """1 530 modules de 1,13 m font 1 530 longrines si l'on confond cadre et
    module ; une seule par rangee si l'on confond cadre et rangee."""
    *_, lo = _sur_longrines()
    n = len(_boites(lo))
    assert n == max(2, round(L_RANGEE / M.PAS_LONGRINE))
    assert 4 <= n <= 8, f"{n} longrines sur 21 m de rangee"


def test_la_longrine_suit_le_terrain():
    """Chacune se pose sur SON sol. Une altitude unique par rangee les ferait
    flotter au haut du devers et s'enterrer au bas — meme defaut que la nappe
    de grillage avant qu'on la recoupe."""
    def pente(x, y):
        return 0.04 * x                      # 4 %, soit 84 cm sur la rangee

    *_, lo = _sur_longrines(sol=pente)
    for b in _boites(lo):
        attendu = pente(float(b[:, 0].mean()), 0.0)
        assert b[:, 2].min() == pytest.approx(attendu, abs=1e-6)
        assert b[:, 2].max() == pytest.approx(attendu + M.HAUTEUR_LONGRINE,
                                              abs=1e-6)


# --------------------------------------------------------------------------
# ce que la longrine change a la structure


def test_le_poteau_part_du_DESSUS_de_la_longrine():
    """⚠️ SINON ON VOIT LES DEUX. Le pieu descendait au sol ; laisse tel quel,
    il traverserait la longrine et rendrait un pied de 30 cm en double."""
    _mod, met, _cadre, _lo = _sur_longrines()
    assert min(v[2] for v in met["v"]) == pytest.approx(M.HAUTEUR_LONGRINE,
                                                        abs=1e-6)


def test_la_longrine_ne_touche_ni_aux_modules_ni_aux_cadres():
    """La fondation ne doit rien deplacer au-dessus d'elle : le bord bas reste
    a la hauteur du contrat, 1,10 m du SOL — pas 1,10 m de la longrine."""
    a = EB.geometrie_tables(_scene(), _MntNul(), _plat)
    b = _sur_longrines()
    for i in (0, 2):                                   # modules, cadres
        assert a[i]["v"] == b[i]["v"]
    # au jeu de 2 mm entre modules pres, qui releve le plan de 4 mm sur la pente
    assert min(v[2] for v in b[0]["v"]) == pytest.approx(BAS, abs=0.01)


def test_une_fondation_inconnue_est_refusee_bruyamment():
    """Une faute de frappe dans la pose ne doit pas retomber en silence sur
    les pieux : le dossier serait faux, et rien ne le dirait."""
    with pytest.raises(ValueError, match="fondation"):
        EB.geometrie_tables(_scene(), _MntNul(), _plat, fondation="semelles")
