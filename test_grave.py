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


def test_la_palette_de_grave_est_un_albedo_de_calcaire():
    """⚠️⚠️ CE TEST A ENCODE UNE CONFUSION, ET ELLE A COUTE UN RENDU.

    Il exigeait une moyenne « superieure a 165 » en citant une plateforme vue
    « a 150-210 au soleil ». Mais 150-210 est une APPARENCE dans une photo, et
    la palette est un ALBEDO : une photo expose la scene, si bien qu'une
    surface qui y parait a 205 a un albedo de 0,3 a 0,4, pas de 0,61.

    Regle sur l'apparence, l'albedo est monte a 0,61 et la piste est sortie a
    160 de clarte contre 86 pour le sol de la photo — une piste d'aeroport. Le
    test porte donc desormais sur l'ALBEDO LINEAIRE, seule grandeur que la
    palette fixe ; l'apparence se juge sur le rendu, pas ici.
    """
    alb = np.mean([(np.mean(c) / 255.0) ** 2.2 for _, c in MP.PALETTE_GRAVE])
    assert 0.22 < alb < 0.45, (
        f"albedo moyen {alb:.3f} : hors du domaine d'un concasse calcaire "
        f"(0,25 a 0,40 ; un enrobe est a 0,07, la neige a 0,8)")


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


# ------------------------------------------------- l'echelle, et non la couleur
def test_la_grave_est_chaude_et_non_grise():
    """⚠️ LES PHOTOS DE REFERENCE DU 03/10/2026 SONT FORMELLES.

    Deux vues aeriennes de centrales et une vue au sol, fournies par le chef de
    projet : la piste y est un ruban BEIGE SABLEUX, franchement chaud. Un gris
    neutre se lit comme du beton, et c'est ce que rendait la chaine — la piste
    sortait a [122,129,124], c'est-a-dire plus BLEUE que rouge.
    """
    for nom, c in (("poussiere", MP.POUSSIERE_GRAVE),
                   ("poussiere claire", MP.POUSSIERE_CLAIRE)):
        assert c[0] - c[2] >= 20, f"{nom} : R-B = {c[0]-c[2]}, c'est du gris"
    for _, c in MP.PALETTE_GRAVE:
        assert c[0] > c[2], f"caillou {c} plus bleu que rouge"


def test_les_fines_voilent_le_granulat_sans_le_noyer():
    """⚠️ LE REGLAGE QUI ARBITRE ENTRE DEUX DEFAUTS OPPOSES.

    Trop bas, le granulat scintille : a la distance MEDIANE de la piste de
    Saint-Aubin — 121 m — un caillou de 42 mm couvre 0,35 px, et un contraste
    fort entre cellules ne rend pas des cailloux mais du bruit sous-pixel.

    Trop haut, les fines noient tout et la surface se lit comme un SABLE : « on
    cherche vraiment a representer une piste en GNT » — le chef de projet,
    03/10/2026, photo de GNT 0/31,5 a l'appui, ou les cailloux se distinguent
    un a un. Pose a 0,50, le voile effacait precisement ce qui fait une GNT.

    Le premier plan tranche : la piste court de 3 a 290 m et l'essentiel de
    l'image est en deca de 40 m, ou un caillou fait 1 a 14 px. On regle donc
    pour le premier plan, et on compte sur la faible amplitude de la palette
    centrale pour tenir le lointain.
    """
    assert 0.25 <= MP.VOILE_FINES <= 0.55, (
        f"voile de fines {MP.VOILE_FINES} : hors du domaine d'une GNT compactee")


def test_les_echelles_rendues_sont_celles_qui_se_voient():
    """A cent metres, le granulat est sous le pixel ; le metre, non.

    A f_px 1022 et 121 m, un metre couvre 8,4 px et dix metres 84 px. Les deux
    bruits doivent se tenir dans cette plage-la, sinon on rend une variation
    qu'on ne verra pas (trop fine) ou des taches (trop large).
    """
    assert 1.0 <= MP.ECHELLE_PASSAGE <= 5.0, MP.ECHELLE_PASSAGE
    assert 6.0 <= MP.ECHELLE_FOND <= 25.0, MP.ECHELLE_FOND
    assert MP.ECHELLE_FOND > 2 * MP.ECHELLE_PASSAGE, (
        "les deux bruits sont a la meme echelle : le second n'apporte rien")


def test_la_plaque_de_fines_est_le_ton_le_plus_clair():
    assert _lum(MP.POUSSIERE_CLAIRE) > _lum(MP.POUSSIERE_GRAVE) > max(
        _lum(c) for _, c in MP.PALETTE_GRAVE) * 0.85
