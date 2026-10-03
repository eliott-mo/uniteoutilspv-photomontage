#!/usr/bin/env python3
"""Le soleil n'est blanc qu'au zenith, et la chaine le rendait blanc partout.

⚠️ BLENDER CREE LA LAMPE SUN EN BLANC PUR et rien ne lui donnait de couleur.
Consequence mesuree le 03/10/2026 sur Saint-Aubin, photo 2, soleil a 13,4 deg
de hauteur (11/09/2026, 8 h 40) : la piste rendue sortait a [122,129,124],
c'est-a-dire PLUS BLEUE QUE ROUGE, alors que le chaume ensoleille de la meme
photo est a [113,95,72]. Tout le montage se posait froid sur une image chaude.

Le modele est volontairement court : masse d'air de Kasten-Young, diffusion de
Rayleigh en lambda^-4, renormalisation sur le canal le plus fort. Il ne pretend
pas remplacer un ciel physique — il donne la TEINTE du faisceau direct, qui est
ce qui manquait. L'aerosol n'y est pas ; il rougirait davantage par temps
charge, jamais moins.
"""
import pytest

from preparer_vue import couleur_soleil


def test_le_soleil_de_midi_est_presque_blanc():
    r, v, b = couleur_soleil(90.0)
    assert r == 1.0
    assert b > 0.84, f"bleu a {b:.3f} : un soleil au zenith n'est pas orange"
    assert r / b < 1.25, "trop chaud pour un zenith"


def test_un_soleil_bas_est_franchement_chaud():
    """13,4 deg, c'est le cas de Saint-Aubin — et c'est tres loin du blanc."""
    r, v, b = couleur_soleil(13.4)
    assert r / b > 1.5, f"R/B = {r/b:.2f} : encore trop neutre pour 13 deg"
    assert r >= v >= b, "les canaux ne sont pas ordonnes : ce n'est pas un rougissement"


def test_plus_le_soleil_descend_plus_il_rougit():
    """La masse d'air croit quand le soleil baisse : le rougissement aussi."""
    chaud = [couleur_soleil(h) for h in (80, 60, 40, 25, 15, 8)]
    rb = [c[0] / c[2] for c in chaud]
    assert all(x < y for x, y in zip(rb, rb[1:])), (
        f"R/B non monotone le long de la hauteur : {[round(x, 2) for x in rb]}")


def test_la_teinte_est_normalisee_et_ne_change_pas_la_puissance():
    """⚠️ DEUX REGLAGES NE DOIVENT PAS AGIR SUR LA MEME CHOSE.

    L'attenuation globale du faisceau reste celle de `puissance`, qui se cale
    sur la photo. Si `couleur_soleil` rendait aussi l'extinction, caler l'un
    deplacerait l'autre. D'ou la renormalisation sur le canal le plus fort.
    """
    for h in (90, 45, 20, 10, 2):
        c = couleur_soleil(h)
        assert max(c) == pytest.approx(1.0), f"a {h} deg : max = {max(c)}"
        assert all(0.0 < v <= 1.0 for v in c), c


def test_un_soleil_sous_l_horizon_ne_fait_pas_exploser_le_modele():
    """La masse d'air diverge a l'horizon ; on borne plutot que de rendre du noir."""
    c = couleur_soleil(-3.0)
    assert max(c) == pytest.approx(1.0)
    assert c[2] > 0.0, "canal bleu annule : la lumiere deviendrait monochrome"


def test_la_scene_exportee_porte_la_couleur():
    """Le modele atmospherique vit en Python normal, pas dans Blender.

    `blender_rendu` tourne dans le Python de Blender et ne doit rien savoir de
    Kasten-Young : il applique une couleur qu'on lui donne. L'export doit donc
    la poser dans la scene.
    """
    import exporter_blender as EB
    s = EB._soleil_colore({"azimut": 97.7, "elevation": 13.4, "puissance": 3.0})
    assert s["couleur"] == couleur_soleil(13.4)
    assert s["azimut"] == 97.7 and s["puissance"] == 3.0
    # une pose sans date reste sans soleil, et sans couleur
    assert EB._soleil_colore(None) is None


def test_une_couleur_deja_choisie_n_est_pas_ecrasee():
    """Un reglage pose a la main dans la pose doit survivre a l'export."""
    import exporter_blender as EB
    s = EB._soleil_colore({"elevation": 13.4, "couleur": [1.0, 0.9, 0.8]})
    assert s["couleur"] == [1.0, 0.9, 0.8]
