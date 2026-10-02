#!/usr/bin/env python3
"""Ce que le RELIEF cache, et pourquoi la chaine ne le savait pas.

⚠️ `sol_ombre` EST UN CAPTEUR D'OMBRE, PAS UN ECRAN. Dans Cycles, un
`is_shadow_catcher` est transparent aux rayons camera : il recoit les ombres et
ne masque rien. La chaine dessinait donc tout le parc, qu'un talus soit devant
ou non.

Tant que le point de vue domine le site, le defaut ne se voit pas : sur la vue
eloignee de Joux-la-Ville, le relief ne cachait que 3 tables sur 60. Mais depuis
le chemin au sud, l'oeil est 5,3 m SOUS le parc et le merlon de la carriere
monte a +2,90 deg a 106 m quand le sol du parc est a +1,25 deg : il faudrait une
table de 6,08 m pour emerger, et le point haut est a 2,34 m.

    45 tables sur 60 totalement masquees, 7 a demi, 8 entieres
    cloture visible a 48 %

Sans ce masque, le montage montrerait une centrale la ou le terrain n'en laisse
rien voir — une erreur dans le sens qui trompe le public.
"""
import math

import numpy as np
import pytest

import masque_avant_plan as MA
from camera import Camera


class _Mnt:
    """Relief synthetique : un plateau plat avec une crete a `d_crete` metres."""

    def __init__(self, z0=100.0, d_crete=100.0, haut=10.0, large=20.0, E0=0.0, N0=0.0):
        self.z0, self.d, self.h, self.l, self.E0, self.N0 = z0, d_crete, haut, large, E0, N0

    def altitude(self, E, N):
        E, N = np.atleast_1d(np.asarray(E, float)), np.atleast_1d(np.asarray(N, float))
        r = np.hypot(E - self.E0, N - self.N0)
        return self.z0 + self.h * np.exp(-((r - self.d) / self.l) ** 2)


def _cam(f=1500.0, tangage=0.0):
    c = Camera(1000, 800, azimut=0.0, tangage=tangage, roulis=0.0, hauteur_oeil=1.6)
    c.f_px = f
    return c


def test_une_crete_remonte_la_ligne_d_horizon():
    """Sans crete l'horizon est a l'horizontale ; avec, il monte."""
    plat = _Mnt(haut=0.0)
    bosse = _Mnt(haut=10.0)
    c = _cam()
    h_plat = MA.horizon_relief(c, 0.0, 0.0, plat, portee=600.0)
    h_bosse = MA.horizon_relief(c, 0.0, 0.0, bosse, portee=600.0)
    assert h_plat.shape == (1000,)
    assert np.nanmedian(h_bosse) < np.nanmedian(h_plat) - 20, (
        "une crete de 10 m a 100 m doit remonter l'horizon de plus de 20 px")


def test_l_horizon_d_un_plateau_plat_tombe_a_hauteur_d_oeil():
    """Sol plat : la crete vue est l'horizon vrai, au centre optique."""
    c = _cam()
    h = MA.horizon_relief(c, 0.0, 0.0, _Mnt(haut=0.0), portee=800.0)
    assert abs(float(np.nanmedian(h)) - c.cy) < 6.0


def test_le_masque_cache_ce_qui_est_sous_la_crete():
    c = _cam()
    m = MA.masque_relief(c, 0.0, 0.0, _Mnt(haut=10.0), portee=600.0)
    assert m.shape == (800, 1000)
    hz = MA.horizon_relief(c, 0.0, 0.0, _Mnt(haut=10.0), portee=600.0)
    y = int(np.nanmedian(hz))
    assert m[min(y + 40, 799), 500] > 0.5, "sous la crete, c'est masque"
    assert m[max(y - 40, 0), 500] < 0.5, "au-dessus de la crete, c'est visible"


def test_la_portee_borne_la_recherche():
    """Au-dela de la portee on ne cherche pas : une crete lointaine est ignoree."""
    c = _cam()
    loin = _Mnt(d_crete=5000.0, haut=200.0)
    h = MA.horizon_relief(c, 0.0, 0.0, loin, portee=600.0)
    assert abs(float(np.nanmedian(h)) - c.cy) < 6.0
