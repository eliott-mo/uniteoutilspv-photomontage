#!/usr/bin/env python3
"""Des moutons a l'echelle, pour que le public lise la hauteur des tables.

Demande du chef de projet le 03/10/2026. Sur une centrale agri-compatible en
pature ovine, rien ne dit mieux la taille d'une table qu'un animal connu de
tous, pose a cote. Une legende ne le fait pas, et une silhouette humaine fait
« rendu d'agence » ; le mouton est l'echelle du site lui-meme.

⚠️⚠️ TROIS VERSIONS ONT ETE REFUSEES, ET CHAQUE FOIS POUR UNE AUTRE RAISON.
D'abord des prismes — « les moutons sont des cubes ». Puis une surface de
revolution trop ramassee, qui lisait comme un CHAMPIGNON PALE SUR TIGES parce
que son tronc avait un elancement de 1,57 quand une brebis est a 2,3. Puis la
meme, allongee : « on dirait encore des formes geometriques assemblees telles
des lego ». Ce dernier reproche ne portait plus sur les proportions mais sur les
COUTURES — un animal n'a pas d'arete a l'epaule.

La bete est donc construite dans `mouton.py` comme un CHAMP DE DISTANCE SIGNEE
reuni par minimum adouci, puis polygonise : une seule peau, sans bord ni
raccord. Les tests portent sur ce qui se voit a la taille ou ces betes arrivent
— mesure sur Saint-Aubin, photo 2 : 32 px de long pour la plus proche, 5 px
pour la plus lointaine.
"""
import math

import numpy as np
import pytest

import exporter_blender as EB
import mouton as MO


def _sol(x, y):
    return np.zeros_like(np.asarray(x, float))


class _Scn:
    """Un parc carre de 100 m avec deux rangees de tables."""

    def __init__(self):
        from types import SimpleNamespace
        self.tables = [SimpleNamespace(q=[(10, 10, 1.5), (40, 10, 1.5),
                                          (40, 17, 3.4), (10, 17, 3.4)]),
                       SimpleNamespace(q=[(10, 40, 1.5), (40, 40, 1.5),
                                          (40, 47, 3.4), (10, 47, 3.4)])]
        self.lignes = {"cloture": [{"pts": [(0, 0), (100, 0), (100, 100), (0, 100)],
                                    "fermee": True}]}


def _troupeau(**kw):
    kw.setdefault("dmax", 400.0)
    return EB.geometrie_moutons(_Scn(), _sol, 50.0, 50.0, **kw)


def _tout(blocs):
    """Tous les sommets du troupeau, toison et parties sombres confondues."""
    return np.vstack([np.asarray(b["v"], float) for b in blocs.values() if b["v"]])


def _peau(broute=True, pas=None):
    v, fl, ft = MO.maillage(broute) if pas is None else MO.maillage(broute, pas=pas)
    return v, fl, ft, np.vstack([fl, ft])


# ------------------------------------------------------------------ la peau
def test_la_peau_est_fermee():
    """⚠️⚠️ C'EST LA PROPRIETE DONT TOUT LE RESTE DEPEND.

    Une peau trouee laisse voir son interieur, qui sort en POINTS NOIRS sur la
    toison. Le 03/10/2026, les triangles en lame de rasoir que marching cubes
    pose la ou l'isosurface frole un noeud de grille — 40 sur 12 784, contre
    163 mm2 d'aire mediane — ont ete pris pour la cause de ces points et
    retires. Ils ne couvrent aucune surface, mais ils PORTENT DES ARETES : les
    jeter a ouvert 405 aretes libres, soit 155 trous. Le remede fabriquait le
    symptome.

    Une arete d'un maillage ferme appartient a exactement deux faces.
    """
    for broute in (True, False):
        _, _, _, f = _peau(broute)
        e = np.sort(np.vstack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), axis=1)
        _, cnt = np.unique(e, axis=0, return_counts=True)
        assert (cnt == 1).sum() == 0, (
            f"{(cnt == 1).sum()} aretes libres : la peau est trouee")
        assert (cnt > 2).sum() == 0, "arete partagee par plus de deux faces"


def test_la_bete_a_la_taille_d_une_brebis():
    v, _, _, _ = _peau(True)
    assert 1.15 < np.ptp(v[:, 0]) < 1.45, f"longueur {np.ptp(v[:, 0]):.2f} m"
    assert 0.30 < np.ptp(v[:, 1]) < 0.50, f"largeur {np.ptp(v[:, 1]):.2f} m"
    assert 0.70 < np.ptp(v[:, 2]) < 0.92, f"garrot {np.ptp(v[:, 2]):.2f} m"
    assert abs(v[:, 2].min()) < 0.05, "la bete ne touche pas le sol"


def test_le_tronc_est_elance_et_non_une_boule():
    """⚠️ LE DEFAUT QUI FAISAIT DES « CHAMPIGNONS PALES SUR TIGES ».

    Le tronc faisait 0,74 m de long pour 0,47 m de profondeur — un elancement
    de 1,57, quand une brebis est a 2,3-2,4. A vingt pixels la silhouette fait
    tout, et aucun detail de surface ne rattrape des proportions fausses.

    La profondeur se mesure sur une TRANCHE VERTICALE au milieu du tronc, la
    longueur sur l'emprise de la toison seule : la tete et les pattes sont dans
    l'autre bloc et fausseraient les deux cotes du rapport.
    """
    v, fl, _, _ = _peau(True)
    laine = v[np.unique(fl)]
    longueur = float(np.ptp(laine[:, 0]))
    tranche = laine[np.abs(laine[:, 0] - np.median(laine[:, 0])) < 0.05]
    profondeur = float(np.ptp(tranche[:, 2]))
    elan = longueur / profondeur
    assert elan > 2.0, (
        f"elancement {elan:.2f} (tronc {longueur:.2f} m pour {profondeur:.2f} m "
        f"de profondeur) : c'est une boule sur pattes")
    assert elan < 3.4, f"elancement {elan:.2f} : la bete est devenue un tube"


def test_les_jonctions_sont_des_conges_et_non_des_aretes():
    """⚠️ « ON DIRAIT DES FORMES GEOMETRIQUES ASSEMBLEES TELLES DES LEGO. »

    C'est la raison d'etre du minimum adouci : la ou deux morceaux se
    rejoignent, il creuse un raccord continu au lieu de laisser une arete vive.
    On le verifie sur le CHAMP lui-meme, le long d'un segment qui va du flanc a
    la patte avant. Une union par `min` y laisse une CASSURE DE PENTE, c'est-a-
    dire un pic de derivee seconde ; un conge donne une bosse etalee.
    """
    s = np.linspace(0.0, 1.0, 400)
    a, b = np.array([0.20, 0.0, 0.52]), np.array([0.24, 0.105, 0.30])
    P = a + (b - a) * s[:, None]
    doux = np.diff(MO.champ(P, True), 2)
    # le meme assemblage, mais par un minimum FRANC : la reference a battre
    def dur(Q):
        d = MO._ellipsoide(Q, (-0.02, 0.0, 0.565), (0.44, 0.183, 0.200))
        return np.minimum(d, MO._capsule(Q, (0.24, 0.105, 0.0),
                                         (0.24 * 0.92, 0.105 * 0.86, 0.46),
                                         0.029, 0.062))
    franc = np.diff(dur(P), 2)
    pic_doux = np.abs(doux).max() / (np.abs(doux).mean() + 1e-12)
    pic_franc = np.abs(franc).max() / (np.abs(franc).mean() + 1e-12)
    assert pic_doux < 0.5 * pic_franc, (
        f"pic de courbure {pic_doux:.0f} contre {pic_franc:.0f} pour un `min` "
        f"franc : la jonction est une arete, pas un conge")


def test_les_pattes_ne_sont_pas_avalees_par_le_ventre():
    """⚠️ LE PIEGE CLASSIQUE DES VOLUMES FONDUS.

    Fondre les pattes au meme rayon que le poitrail les ferait disparaitre dans
    la masse — c'est pourquoi `k` se choisit par jonction.
    """
    assert MO.CONGE_PATTES < 0.5 * MO.CONGE_MASSES, (
        "le conge des pattes n'est pas plus serre que celui des masses")
    # ⚠️ SUR UNE BETE QUI BROUTE, LE MUSEAU EST A HAUTEUR DE PATTE : a 0,17 m
    # du sol il tombe dans la tranche et se fait compter comme un cinquieme
    # appui, large de vingt-deux centimetres. On mesure donc tete haute.
    v, _, _, _ = _peau(False)
    bas = v[(v[:, 2] > 0.10) & (v[:, 2] < 0.22)]
    from scipy.cluster.hierarchy import fcluster, linkage
    # ⚠️ LE SEUIL DOIT ETRE SOUS L'ECART ENTRE DEUX PATTES D'UNE MEME PAIRE :
    # elles sont a 0,21 m d'axe en axe pour 0,045 m de rayon, soit 0,12 m de
    # vide entre leurs surfaces. A 0,12 pile, le regroupement les fusionne.
    g = fcluster(linkage(bas[:, :2], "single"), 0.08, criterion="distance")
    assert len(set(g)) == 4, f"{len(set(g))} groupes a mi-patte au lieu de 4"
    for k in set(g):
        c = bas[g == k][:, :2]
        assert np.ptp(c, axis=0).max() < 0.17, "patte trop epaisse"


def _envergure_tete(v, ft):
    t = v[np.unique(ft)]
    t = t[(t[:, 0] > 0.45) & (t[:, 2] > 0.15) & (t[:, 2] < 0.45)]
    return float(np.ptp(t[:, 1])) if len(t) else 0.0


def test_les_oreilles_depassent_de_la_tete():
    """A quinze pixels, deux pointes ecartees nomment l'animal."""
    v, _, ft, _ = _peau(True)
    e = _envergure_tete(v, ft)
    assert e > 0.28, f"envergure {e:.3f} m a hauteur de tete : pas d'oreilles"
    assert e < 0.45, "oreilles plus larges que le corps"


def test_la_face_et_les_pattes_sont_dans_l_autre_bloc():
    """⚠️ LE CONTRASTE TETE/CORPS EST LE SIGNE LE PLUS FORT A QUINZE PIXELS.

    Une bete d'une seule couleur se lit comme un caillou clair. La peau reste
    une, seul le materiau change : les deux listes de faces indexent le MEME
    tableau de sommets.
    """
    v, fl, ft, _ = _peau(True)
    assert len(fl) and len(ft)
    assert fl.max() < len(v) and ft.max() < len(v), "les faces n'indexent pas la meme peau"
    sombre, claire = v[np.unique(ft)], v[np.unique(fl)]
    assert sombre[:, 2].min() <= claire[:, 2].min() + 1e-9, (
        "la toison descend plus bas que les pattes")
    assert sombre[:, 0].max() >= claire[:, 0].max(), "le museau n'est pas sombre"
    assert len(np.unique(fl)) > len(np.unique(ft)), "plus de sombre que de toison"


def test_la_toison_n_est_pas_lisse_mais_ne_se_replie_pas():
    """⚠️⚠️ C'EST LA PENTE DU RELIEF QU'IL FAUT BORNER, PAS SON AMPLITUDE.

    Un deplacement d'amplitude A et de periode L a une pente A.2.pi/L ; au-dela
    de 1 la surface se REPLIE SUR ELLE-MEME. Le premier reglage cumulait 2,47
    sur quatre octaves. La meme erreur a ete faite le meme jour sur l'ondulation
    du bord de piste et sur l'albedo de la grave : tenir la grandeur qu'on
    surveille, et manquer celle qui se voit.
    """
    assert 0.3 < MO.PENTE_TOISON < 1.0, (
        f"pente de toison {MO.PENTE_TOISON} : lisse en dessous, repliee au-dessus")
    v, _, _, _ = _peau(True)
    d = MO.champ(v, True)
    assert np.std(d) > 0.0012, f"ecart au champ {np.std(d):.5f} m : la peau est lisse"
    assert np.std(d) < 0.020, f"ecart au champ {np.std(d):.5f} m : la peau est bosselee"


# -------------------------------------------------------- le troupeau, en place
def test_les_moutons_restent_dans_l_enceinte():
    v = _tout(_troupeau(nombre=12, graine=3))
    assert v[:, 0].min() > -1.0 and v[:, 0].max() < 101.0
    assert v[:, 1].min() > -1.0 and v[:, 1].max() < 101.0


def test_le_troupeau_monte_les_deux_materiaux():
    for n in (1, 5, 9):
        b = _troupeau(nombre=n, graine=7, f_px=1022.0)
        assert b["laine"]["f"] and b["tete"]["f"], f"{n} betes : un bloc est vide"
        for bl in b.values():
            assert max(max(f) for f in bl["f"]) < len(bl["v"]), "indice hors du bloc"


def test_la_graine_rend_le_tirage_reproductible():
    a = _tout(_troupeau(nombre=6, graine=11))
    c = _tout(_troupeau(nombre=6, graine=11))
    assert np.allclose(a, c)
    d = _tout(_troupeau(nombre=6, graine=12))
    assert a.shape != d.shape or not np.allclose(a, d)


def test_aucun_mouton_sous_une_table():
    """Ils paissent l'inter-rang, pas sous les modules : on les verrait a peine."""
    from shapely.geometry import Point, Polygon
    v = _tout(_troupeau(nombre=20, graine=5))
    tables = [Polygon([(10, 10), (40, 10), (40, 17), (10, 17)]),
              Polygon([(10, 40), (40, 40), (40, 47), (10, 47)])]
    dedans = sum(1 for p in v[::13, :2]
                 if any(t.contains(Point(p[0], p[1])) for t in tables))
    assert dedans == 0, f"{dedans} sommets de mouton sous une table"


def test_sans_cloture_on_ne_monte_rien():
    """Faute d'enceinte, on ne sait pas ou est la pature : mieux vaut rien."""
    from types import SimpleNamespace
    scn = SimpleNamespace(tables=_Scn().tables, lignes={})
    assert EB.geometrie_moutons(scn, _sol, 50.0, 50.0, dmax=400.0, nombre=5) is None


def test_le_troupeau_n_est_pas_fige():
    """⚠️ UN TROUPEAU ENTIER TETE BAISSEE FAIT DECOR, pas pature."""
    b = _troupeau(nombre=24, graine=4)
    v = np.asarray(b["tete"]["v"], float)
    assert np.ptp(v[:, 2]) > 0.55, (
        f"etendue verticale des parties sombres {np.ptp(v[:, 2]):.2f} m : "
        f"toutes les tetes sont a la meme hauteur")


# --------------------------------------- le cout, qui se regle sur la distance
def test_le_pas_de_grille_suit_la_distance():
    """⚠️ VISER LE PIXEL EST UN GASPILLAGE, ET LE DEPASSER TUE LES OREILLES.

    A un triangle par pixel, trente betes a cinq metres pesent un MILLION de
    faces et une trentaine de megaoctets de JSON dans un dossier synchronise.
    Au-dela de 45 mm de pas, l'envergure des oreilles tombe de 0,37 a 0,15 m et
    l'animal perd le signe qui le nomme.
    """
    assert EB._pas_utile(35.0, 1022.0) == pytest.approx(EB.PAS_MOUTON_MAX)
    assert EB._pas_utile(5.0, 1022.0) < EB.PAS_MOUTON_MAX
    assert EB._pas_utile(0.5, 3000.0) == pytest.approx(EB.PAS_MOUTON_MIN)
    assert EB._pas_utile(50.0, None) == pytest.approx(EB.PAS_MOUTON_MAX)


def test_le_pas_le_plus_grossier_garde_les_oreilles():
    """La borne haute est posee par l'envergure des oreilles, pas au hasard."""
    v, _, ft, _ = _peau(True, pas=EB.PAS_MOUTON_MAX)
    assert _envergure_tete(v, ft) > 0.28, (
        f"au pas maximal, envergure {_envergure_tete(v, ft):.3f} m : oreilles perdues")


def test_un_troupeau_lointain_ne_coute_pas_un_million_de_faces():
    # ⚠️ L'OBSERVATEUR DOIT ETRE DEHORS. Place au centre de l'enclos, il a des
    # betes a cinq metres, et le pas fin qu'elles meritent alors est le bon :
    # ce test-ci porte sur un troupeau VU DE LOIN, comme a Saint-Aubin.
    b = EB.geometrie_moutons(_Scn(), _sol, 50.0, -60.0, dmax=400.0,
                             nombre=30, graine=19, f_px=1022.0)
    n = len(b["laine"]["f"]) + len(b["tete"]["f"])
    assert n < 150_000, f"{n} faces pour trente betes a 35 m : maillage inutilement fin"
