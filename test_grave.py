#!/usr/bin/env python3
"""La grave d'une piste lourde, et pourquoi elle ne doit pas faire du bitume.

Constat du chef de projet le 03/10/2026, valable POUR TOUTES LES CENTRALES :
« la piste fait tres bitume, alors que les pistes lourdes sont plutot de la
grave compactee, un plus clair je dirais ».

Une piste d'engins est un concasse calcaire compacte : elle est claire, seche
et poussiereuse. Un enrobe est a 45-70 de luminance ; une plateforme en grave
0/31,5 compactee est a 150-210 au soleil. La palette doit rester du cote clair,
sinon le montage annonce une route la ou il n'y aura qu'une piste.
"""
import numpy as np

import materiaux_proc as MP


def _lum(c):
    return float(np.mean(c))


def test_la_palette_de_grave_est_claire():
    pal = [c for _, c in MP.PALETTE_GRAVE]
    moy = np.mean([_lum(c) for c in pal])
    assert moy > 165.0, (
        f"luminance moyenne {moy:.0f} : c'est un enrobe, pas de la grave")


def test_le_caillou_le_plus_sombre_n_est_pas_du_bitume():
    sombre = min(_lum(c) for _, c in MP.PALETTE_GRAVE)
    assert sombre > 95.0, f"le plus sombre a {sombre:.0f} : trop proche d'un enrobe"


def test_la_palette_garde_du_contraste():
    """Un aplat clair se lit comme du beton lisse : il faut des cailloux."""
    lums = [_lum(c) for _, c in MP.PALETTE_GRAVE]
    assert max(lums) - min(lums) > 55.0, "palette trop plate, la grave fera du beton"


def test_la_poussiere_est_plus_claire_que_le_caillou_moyen():
    """La poussiere de concassage blanchit les creux ; c'est ce qui se voit."""
    moy = np.mean([_lum(c) for _, c in MP.PALETTE_GRAVE])
    assert _lum(MP.POUSSIERE_GRAVE) > moy * 0.95
