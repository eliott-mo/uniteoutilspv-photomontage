#!/usr/bin/env python3
"""La portee d'export : jusqu'ou l'on monte la cloture et les ouvrages.

⚠️ CE QUI EST RENDU DOIT L'ETRE EN ENTIER. Les portees etaient codees en dur
aux points d'appel — 300 m pour la cloture, 400 m pour les ouvrages — et
taillees pour des vues proches. Sur la vue eloignee de Joux-la-Ville, prise a
470 m de la carriere, la chaine a monte les soixante tables et laisse tomber
la cloture et les cinq locaux techniques, SANS RIEN DIRE.

Un parc sans cloture ne se voit pas forcement sur une vignette ; sur la
planche il manque.
"""
import numpy as np
import pytest

import exporter_blender as EB


class _Table:
    def __init__(self, q):
        self.q = np.asarray(q, float)


class _Scn:
    def __init__(self, tables):
        self.tables = tables
        self.lignes = {}


def _table(e, n):
    return _Table([[e, n, 0.0], [e + 10, n, 0.0], [e + 10, n + 5, 1.0], [e, n + 5, 1.0]])


def test_la_portee_couvre_la_table_la_plus_lointaine():
    scn = _Scn([_table(0.0, 100.0), _table(0.0, 460.0)])
    p = EB.portee_scene(scn, 0.0, 0.0)
    assert p >= 465.0, f"portee {p:.0f} m : elle coupe la table la plus loin"


def test_la_portee_garde_une_marge():
    """La cloture et les pistes debordent les tables : la marge les couvre."""
    scn = _Scn([_table(0.0, 300.0)])
    p = EB.portee_scene(scn, 0.0, 0.0)
    assert p >= 305.0 + 40.0, f"portee {p:.0f} m : pas de marge au-dela des tables"


def test_une_vue_proche_ne_fait_pas_exploser_la_portee():
    """Le plancher reste celui d'avant : on ne rallonge que si besoin."""
    scn = _Scn([_table(0.0, 50.0)])
    assert EB.portee_scene(scn, 0.0, 0.0) <= 400.0


def test_une_scene_sans_table_rend_le_defaut():
    assert EB.portee_scene(_Scn([]), 0.0, 0.0) == pytest.approx(400.0)


def test_les_materiaux_de_la_pose_ne_sont_pas_perdus():
    """⚠️ LA POSE PORTE LES REGLAGES CALES, ET L'EXPORT LES EFFACAIT.

    `exporter` reconstruit `materiaux` a partir de la photo — couleur du sol,
    couleur de haie — et ecrasait ce que la pose y mettait. Un module cale sur
    les references repartait donc au defaut, SANS UN MOT. Constat du 03/10/2026
    sur Saint-Aubin : la pose portait `module_base` a [38, 33, 20] et la scene
    est sortie au defaut [84, 74, 44].
    """
    m = EB.materiaux_scene({"materiaux": {"module_base": [38, 33, 20],
                                          "herbe_rgb": [1, 2, 3]}},
                           herbe=[9, 9, 9], haie=[8, 8, 8])
    assert m["module_base"] == [38, 33, 20], "le reglage de la pose doit survivre"
    assert m["herbe_rgb"] == [1, 2, 3], "la pose prime sur la mesure"
    assert m["haie_rgb"] == [8, 8, 8], "ce que la pose ne dit pas vient de la photo"


def test_sans_materiaux_dans_la_pose_on_garde_la_mesure():
    m = EB.materiaux_scene({}, herbe=[9, 9, 9], haie=[8, 8, 8])
    assert m == {"herbe_rgb": [9, 9, 9], "haie_rgb": [8, 8, 8]}


def test_le_sol_de_pature_peut_etre_laisse_a_la_photo():
    """⚠️ L'IMAGE EST DEJA EN HERBE. Instruction du chef de projet, 03/10/2026 :
    « on pourrait ne mettre aucune couleur au sol pour la partie pature, l'image
    est deja en herbe donc ce n'est pas utile, on peut se contenter de mettre
    juste la piste ».

    C'est juste chaque fois que le couvert ne change pas : une pature ovine
    reste de l'herbe, et la photo en montre une meilleure que tout materiau.

    ⚠️ CE N'EST PAS LE DEFAUT, et le texte doit dire pourquoi. Le sol du site
    bouche aussi les jeux entre tables, qui se superposent d'une rangee a
    l'autre et font paraitre les panneaux translucides — 39 % des pixels rendus
    a Gannay avaient un alpha entre 0,05 et 0,95. Sur une vue rasante a travers
    plusieurs rangees, le retirer rouvre ce defaut.
    """
    assert EB.veut_sol_site({}) is True, "sans rien dire, on garde le sol"
    assert EB.veut_sol_site({"sol_site": False}) is False
    assert EB.veut_sol_site({"sol_site": True}) is True


def test_le_capteur_d_ombre_couvre_tout_ce_qui_est_rendu():
    """⚠️⚠️ LA OU LE CAPTEUR S'ARRETE, LES OMBRES ET L'OCCULTATION S'ARRETENT.

    `RAYON_SOL` etait un PLAFOND code en dur a 260 m. Sur la vue 4 de
    Saint-Aubin, les modules s'etendent de 152 a 384 m : au-dela de 268 m leurs
    DOS cessaient de voir le terrain et s'eclaircissaient d'un coup. La
    correlation entre la clarte rendue et la part de modules hors capteur est
    parfaite :

        part au-dela du capteur :  95%  81%  65%  42%   5%   0%
        clarte rendue           :  173  131   86   83   78   75

    Le contour du capteur se dessinait donc en clair EN TRAVERS DU PARC, et le
    chef de projet l'a vu comme « une grosse difference de couleur entre les
    panneaux du fond et les autres ».

    C'est la meme faute que les portees codees en dur corrigees par
    `portee_scene` : ce qui est rendu doit l'etre EN ENTIER.
    """
    import exporter_blender as EB
    rayon = max(EB.RAYON_SOL, 384.0)
    sol = EB.capteur_ombre(lambda x, y: 0.0, rayon=rayon, pas=20.0)
    v = np.asarray(sol["v"], float)
    porte = float(np.hypot(v[:, 0], v[:, 1]).max())
    assert porte >= 384.0 - 20.0, (
        f"le capteur porte a {porte:.0f} m pour des ouvrages a 384 m")


def test_le_rayon_du_capteur_est_un_plancher_et_non_un_plafond():
    import exporter_blender as EB
    assert max(EB.RAYON_SOL, 500.0) == 500.0, "RAYON_SOL est encore un plafond"
    petit = EB.capteur_ombre(lambda x, y: 0.0, rayon=max(EB.RAYON_SOL, 100.0), pas=20.0)
    v = np.asarray(petit["v"], float)
    assert np.hypot(v[:, 0], v[:, 1]).max() >= EB.RAYON_SOL - 20.0, (
        "une scene proche ne doit pas retrecir le capteur sous son plancher")


def test_le_capteur_dombre_passe_sous_les_surfaces_dures():
    """⚠️ SINON IL EFFACE LA PISTE, et pas localement : en visee rasante un
    obstacle qui depasse d'un centimetre masque tout ce qui est derriere lui.

    Mesure du 08/10/2026, Sarnois vue 11, bande 7-12 m : la grave rendait un
    alpha moyen de 0,155 ; le capteur retire, 0,985. Le bloc rendu SEUL donnait
    123 623 px pleinement opaques — la geometrie et le materiau etaient bons,
    c'est le capteur qui passait devant.

    Le capteur echantillonne le MNT au pas de `PAS_SOL` et interpole DROIT :
    sa corde repasse au-dessus du terrain de 2,8 cm au neuvieme decile et
    jusqu'a 7,5 cm. Les surfaces dures, elles, ne sont qu'a 4 cm.
    """
    import exporter_blender as EB
    import ouvrages_techniques as OT

    # un terrain bombe, pour que la corde de la maille passe au-dessus
    def sol(x, y):
        return -0.004 * (x * x + y * y) ** 0.5

    v = np.asarray(EB.capteur_ombre(sol, rayon=60.0, pas=EB.PAS_SOL)["v"], float)
    corde = v[:, 2] - np.array([sol(x, y) for x, y in v[:, :2]])
    assert corde.max() <= -EB.JEU_CAPTEUR + 1e-9, (
        f"le capteur devrait etre enfonce de {EB.JEU_CAPTEUR} m, il remonte a {corde.max():+.3f}")
    assert EB.JEU_CAPTEUR > OT.EPAISSEUR_SURFACE, (
        f"le jeu du capteur ({EB.JEU_CAPTEUR} m) ne couvre pas l'epaisseur des "
        f"surfaces dures ({OT.EPAISSEUR_SURFACE} m) : la piste repassera dessous")


def test_le_ral_de_la_bache_se_declare_dans_la_pose():
    """La notice de Lihons impose RAL 6003 aux citernes, pas le 6011 du depot.

    `materiaux_scene` est le seul endroit ou la pose prime : si elle n'y passe
    pas, le rendu garde son vert reseda et la bache sort deux tons trop claire.
    """
    m = EB.materiaux_scene({"materiaux": {"ral_bache": "6003"}},
                           herbe=[9, 9, 9], haie=[8, 8, 8])
    assert m["ral_bache"] == "6003"
    assert "ral_bache" not in EB.materiaux_scene({}, herbe=[9, 9, 9], haie=[8, 8, 8])
