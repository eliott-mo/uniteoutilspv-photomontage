#!/usr/bin/env python3
"""Des moutons a l'echelle, pour que le public lise la hauteur des tables.

Demande du chef de projet le 03/10/2026. Sur une centrale agri-compatible en
pature ovine, rien ne dit mieux la taille d'une table qu'un animal connu de
tous, pose a cote. Une legende ne le fait pas, et une silhouette humaine fait
« rendu d'agence » ; le mouton est l'echelle du site lui-meme.

LES COTES SONT CELLES D'UNE BREBIS DE RACE RUSTIQUE, debout, tete baissee :
1,10 m du museau a la queue, 0,75 m au garrot, 0,40 m de large. Ce sont des
ordres de grandeur, pas une morphologie : a cinquante metres l'animal fait
quinze pixels, et ce qui compte est qu'il en fasse quinze et non trente.

⚠️ A QUELLE TAILLE CES BETES ARRIVENT-ELLES VRAIMENT ? Mesure du 03/10/2026
sur Saint-Aubin, photo 2, f_px 1022 : elles sont a 35 m pour la plus proche et
240 m pour la plus lointaine, soit 32 px et 5 px de long. C'est ce qui decide
de tout ce qui suit — devant les modeles sculptes du commerce, cites par le
chef de projet, la toison poil a poil ne depose aucun pixel, tandis que la
SILHOUETTE et le CONTRASTE TETE/CORPS en deposent des le quinzieme de metre.
"""
import numpy as np
import pytest

import exporter_blender as EB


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
    """Tous les sommets de la bete, laine et parties sombres confondues.

    ⚠️ LE TROUPEAU SORT EN DEUX BLOCS depuis le 03/10/2026, un par materiau :
    la toison est creme, la face et les pattes sont sombres. Les mesures de
    forme portent sur l'animal ENTIER, donc sur la reunion.
    """
    return np.vstack([np.asarray(b["v"], float) for b in blocs.values()
                      if b["v"]])


def test_un_mouton_a_la_taille_d_un_mouton():
    v = _tout(_troupeau(nombre=1, graine=1))
    assert len(v), "aucun mouton monte"
    # ⚠️ LA BETE EST TOURNEE AU HASARD : sa boite englobante en x/y sous-estime
    # la longueur. On mesure le long de son axe principal.
    p2 = v[:, :2] - v[:, :2].mean(0)
    _, _, vt = np.linalg.svd(p2, full_matrices=False)
    lon = float(np.ptp(p2 @ vt[0]))
    lat = float(np.ptp(p2 @ vt[1]))
    assert 0.9 < lon < 1.4, f"longueur {lon:.2f} m"
    assert 0.30 < lat < 0.60, f"largeur {lat:.2f} m"
    assert 0.6 < float(np.ptp(v[:, 2])) < 1.05, f"hauteur {np.ptp(v[:, 2]):.2f} m"


def test_les_moutons_restent_dans_l_enceinte():
    v = _tout(_troupeau(nombre=12, graine=3))
    assert v[:, 0].min() > -1.0 and v[:, 0].max() < 101.0
    assert v[:, 1].min() > -1.0 and v[:, 1].max() < 101.0


def test_le_nombre_est_respecte():
    for n in (1, 5, 9):
        b = _troupeau(nombre=n, graine=7)
        # une bete pose le meme nombre de faces dans chaque bloc, quelle que
        # soit sa pose : les deux comptes doivent etre divisibles par n.
        for nom, bl in b.items():
            assert len(bl["f"]) % n == 0, (
                f"{len(bl['f'])} faces de {nom} pour {n} moutons")


def test_la_graine_rend_le_tirage_reproductible():
    a = _tout(_troupeau(nombre=6, graine=11))
    c = _tout(_troupeau(nombre=6, graine=11))
    assert np.allclose(a, c)
    d = _tout(_troupeau(nombre=6, graine=12))
    assert not np.allclose(a, d)


def test_aucun_mouton_sous_une_table():
    """Ils paissent l'inter-rang, pas sous les modules : on les verrait a peine."""
    from shapely.geometry import MultiPoint, Polygon
    v = _tout(_troupeau(nombre=20, graine=5))
    tables = [Polygon([(10, 10), (40, 10), (40, 17), (10, 17)]),
              Polygon([(10, 40), (40, 40), (40, 47), (10, 47)])]
    dedans = sum(1 for p in v[:, :2] if any(t.contains(MultiPoint([p]).centroid)
                                            for t in tables))
    assert dedans == 0, f"{dedans} sommets de mouton sous une table"


def test_sans_cloture_on_ne_monte_rien():
    """Faute d'enceinte, on ne sait pas ou est la pature : mieux vaut rien."""
    from types import SimpleNamespace
    scn = SimpleNamespace(tables=_Scn().tables, lignes={})
    assert EB.geometrie_moutons(scn, _sol, 50.0, 50.0, dmax=400.0, nombre=5) is None


# ------------------------------------------------- la forme, pas que les cotes
def _un_mouton():
    b = _troupeau(nombre=1, graine=2)
    return _tout(b), b


def _axe(v):
    """(origine, direction du corps, sommets projetes le long de cet axe)."""
    p = v[:, :2] - v[:, :2].mean(0)
    _, _, vt = np.linalg.svd(p, full_matrices=False)
    return v[:, :2].mean(0), vt[0], p @ vt[0], p @ vt[1]


def _anneau_median(v):
    """Les sommets d'UN SEUL anneau du tronc, celui du milieu.

    ⚠️ NE PAS MESURER SUR UNE TRANCHE DE CORPS. Une tranche de +/-0,12 m
    couvre quatre anneaux, et le tronc change de section de l'un a l'autre : on
    melange alors le FUSELAGE de la bete avec le relief de sa toison, et toute
    mesure de rondeur est faussee de quelques pour cent — assez pour faire
    echouer un test sur une geometrie parfaitement saine.

    Les anneaux etant poses a u constant, ils se retrouvent en groupant les
    sommets par leur abscisse le long de l'axe.

    ⚠️ LA HAUTEUR SERT A TROUVER LE NIVEAU, PAS A CHOISIR LES SOMMETS. Le bas
    du tronc descend a 0,34 m, sous le seuil qui ecarte les pattes : filtrer
    les sommets par z rend l'anneau TRONQUE, son demi-axe vertical trop petit,
    et toute mesure de rondeur part de travers. Une fois le niveau connu, on
    reprend tous les sommets qui s'y trouvent — les pattes sont a d'autres
    abscisses et ne s'y melangent pas.
    """
    _, _, t, lat = _axe(v)
    z = v[:, 2]
    tronc = z > z.min() + 0.40            # sert a reperer le tronc, rien de plus
    niveaux = np.unique(np.round(t[tronc], 4))
    cible = niveaux[np.argmin(np.abs(niveaux - np.median(t[tronc])))]
    k = np.abs(t - cible) < 1e-3
    return k, lat, z


def test_la_section_du_corps_est_ronde():
    """⚠️ « LES MOUTONS SONT DES CUBES » — le chef de projet, 03/10/2026.

    Un corps en prisme se lit comme une caisse des qu'il fait dix pixels. Le
    test porte sur une TRANCHE au milieu du corps, pattes et tete exclues :
    dans un cylindre a section ronde, la distance des sommets a l'axe est
    presque constante. Un prisme rectangulaire donne deux distances dans un
    rapport superieur a 1,3.
    """
    v, _ = _un_mouton()
    k, lat, z = _anneau_median(v)
    assert k.sum() >= 8, f"{k.sum()} sommets dans l'anneau : corps trop grossier"
    zc = (z[k].max() + z[k].min()) / 2.0
    ang = np.degrees(np.arctan2(z[k] - zc, lat[k])) % 360
    secteurs = len(np.unique(np.round(ang / 30)))
    assert secteurs >= 10, (
        f"{secteurs} secteurs de 30 deg occupes : la section est un polygone "
        f"grossier, pas une ellipse")
    # ⚠️ LA SECTION EST ELLIPTIQUE, PAS CIRCULAIRE : une brebis en toison est
    # plus haute que large. Le rapport des rayons vaut donc l'elancement de
    # l'ellipse, autour de 1,2 — ce qu'on refuse, c'est un rapport d'angle
    # droit. La toison bosselee en ajoute un peu : voir le test suivant.
    r = np.hypot(lat[k], z[k] - zc)
    r = r[r > 1e-3]
    assert r.max() / r.min() < 1.45, (
        f"rapport de rayons {r.max()/r.min():.2f} : trop anguleux")


def test_la_toison_n_est_pas_lisse():
    """⚠️ UNE ELLIPSE PARFAITE SE LIT COMME UN GALET, PAS COMME UNE BETE.

    C'est ce qui restait de « cube » dans la deuxieme version : la surface de
    revolution etait exacte, donc son contour etait une courbe lisse. Une
    toison est bosselee, et a trente pixels c'est le seul detail de surface qui
    depose encore quelque chose.

    On mesure l'ECART AU RAYON MOYEN dans une tranche du tronc : sur une
    ellipse exacte il est nul a l'arrondi pres ; sur une toison il doit valoir
    quelques pour cent, sans aller jusqu'a defigurer la section.
    """
    v, _ = _un_mouton()
    k, lat, z = _anneau_median(v)
    zc = (z[k].max() + z[k].min()) / 2.0
    # on normalise par l'ellipse nominale pour ne pas compter son elancement
    a, b = np.ptp(lat[k]) / 2.0, (z[k].max() - z[k].min()) / 2.0
    rho = np.hypot(lat[k] / a, (z[k] - zc) / b)
    ecart = float(np.std(rho) / np.mean(rho))
    assert ecart > 0.012, (
        f"ecart au rayon moyen {ecart:.4f} : la surface est lisse, c'est un galet")
    # La modulation est bornee par construction : deux sinusoides d'amplitudes
    # 0,035 et 0,022 donnent un ecart-type de 0,029. On plafonne juste au-dessus,
    # pour que le test morde si quelqu'un remonte les amplitudes sans y penser.
    assert ecart < 0.06, (
        f"ecart au rayon moyen {ecart:.4f} : la section n'est plus une ellipse")


def test_le_dos_est_bombe_et_non_plat():
    """Le dos d'une brebis est une courbe, pas une arete horizontale.

    ⚠️ NE PAS MESURER SUR « LES SOMMETS LES PLUS HAUTS » : en ne gardant que le
    quart superieur on aplatit precisement le profil qu'on veut juger. On prend
    donc le MAXIMUM de z par tranche le long du corps, qui est la ligne de dos.
    """
    v, b = _un_mouton()
    _, u, _, _ = _axe(v)
    # ⚠️ MESURER SUR LA LAINE SEULE, ET SUR UNE FENETRE RELATIVE. La tete est
    # dans l'autre bloc ; quand la bete la releve, elle culmine plus haut que
    # le dos. Une fenetre en metres absolus (+/-0,40) la laissait entrer des
    # que le tronc a ete allonge a 0,92 m, et le test annoncait un dos « plat »
    # a 0,748 contre 0,759 — en comparant le dos au sommet du crane.
    laine = np.asarray(b["laine"]["v"], float)
    t = (laine[:, :2] - v[:, :2].mean(0)) @ u
    z = laine[:, 2]
    lim = 0.36 * np.ptp(t)          # bien dans le tronc, encolure exclue
    bornes = np.linspace(-lim, lim, 9)
    dos = []
    for a, b in zip(bornes[:-1], bornes[1:]):
        k = (t >= a) & (t < b)
        if k.sum():
            dos.append(z[k].max())
    assert len(dos) >= 5, "corps trop court pour juger le dos"
    milieu = max(dos[len(dos)//2 - 1:len(dos)//2 + 2])
    bords = max(dos[0], dos[-1])
    # ⚠️ LE SEUIL DE 2 cm ETAIT CALIBRE SUR LE CORPS TROP PROFOND. Une brebis
    # en toison a le dos presque droit ; c'est le CORPS TROP COURT qui la
    # faisait lire comme un champignon, pas un dos insuffisamment bombe. Sur
    # le tronc interieur la montee vaut 2 cm pour une bete correcte, et c'est
    # le test d'elancement ci-dessous qui garde le vrai defaut.
    assert milieu > bords + 0.015, (
        f"dos a {milieu:.3f} au milieu contre {bords:.3f} aux bouts : il est plat")


def test_le_tronc_est_elance_et_non_une_boule():
    """⚠️ LE DEFAUT QUI FAISAIT DES « CHAMPIGNONS PALES SUR TIGES ».

    Rendu du 03/10/2026, Saint-Aubin : les betes du fond, a vingt pixels,
    lisaient comme des champignons. Le tronc faisait 0,74 m de long pour 0,47 m
    de profondeur — un ELANCEMENT DE 1,57, alors qu'une brebis est a 2,3-2,4
    (tronc 0,92 m, profondeur 0,39 m).

    C'est la seule mesure qui comptait : a cette taille la silhouette fait
    tout, et aucune bosse de toison ne rattrape des proportions fausses.

    ⚠️ LA LONGUEUR SE PREND ENTIERE, LA PROFONDEUR SUR L'ANNEAU CENTRAL. Un
    fenetrage du tronc en rogne les deux bouts et sous-estime l'elancement de
    30 % ; et prendre la profondeur sur toute la laine y fait entrer
    l'encolure, qui descend sous le ventre quand la bete broute.
    """
    v, b = _un_mouton()
    _, u, _, _ = _axe(v)
    laine = np.asarray(b["laine"]["v"], float)
    longueur = float(np.ptp((laine[:, :2] - v[:, :2].mean(0)) @ u))
    k, _, z = _anneau_median(v)
    profondeur = float(np.ptp(z[k]))
    elan = longueur / profondeur
    assert elan > 2.0, (
        f"elancement {elan:.2f} (tronc {longueur:.2f} m pour {profondeur:.2f} m "
        f"de profondeur) : c'est une boule sur pattes, pas une brebis")
    assert elan < 3.2, f"elancement {elan:.2f} : la bete est devenue un tube"


def test_une_bete_a_assez_de_facettes_pour_ne_pas_facetter():
    v, b = _un_mouton()
    n = sum(len(bl["f"]) for bl in b.values())
    assert n >= 120, f"{n} faces : la silhouette restera anguleuse"


def test_la_tete_est_plus_etroite_que_le_corps():
    """Une tete aussi large que le corps donne une saucisse.

    ⚠️ LES OREILLES COMPTENT DANS « L'AVANT » : ecartees a l'horizontale, elles
    portent la silhouette a plus de trente centimetres alors que le museau en
    fait moins de vingt. On mesure donc le MUSEAU — le dernier centile vers
    l'avant — qui est le vrai juge de la saucisse, et on laisse aux oreilles la
    marge qui leur revient.
    """
    v, _ = _un_mouton()
    _, _, t, lat = _axe(v)
    museau = t > np.percentile(t, 97)
    corps = np.abs(t) < 0.25
    lm = float(np.ptp(lat[museau]))
    lc = float(np.ptp(lat[corps]))
    assert lm < 0.55 * lc, f"museau {lm:.2f} m contre corps {lc:.2f} m : pas de tete"


def test_les_oreilles_depassent_de_la_tete():
    """⚠️ RIEN D'AUTRE DANS UN PRE N'A CETTE SILHOUETTE-LA.

    A quinze pixels, deux pointes ecartees de part et d'autre d'une tache
    sombre suffisent a nommer l'animal. Elles doivent donc deborder NETTEMENT
    du crane, sans atteindre la largeur du corps.
    """
    v, b = _un_mouton()
    _, _, t, lat = _axe(v)
    corps = float(np.ptp(lat[np.abs(t) < 0.25]))
    # l'avant de la bete : tete, oreilles et museau
    avant = t > np.percentile(t, 88)
    museau = t > np.percentile(t, 97)
    assert np.ptp(lat[avant]) > 1.45 * np.ptp(lat[museau]), (
        "l'avant n'est pas plus large que le museau : pas d'oreilles")
    assert np.ptp(lat[avant]) < corps, (
        "les oreilles depassent la largeur du corps : ce n'est plus un mouton")


def test_la_face_et_les_pattes_sortent_dans_un_bloc_distinct():
    """⚠️ LE SIGNE LE PLUS FORT A QUINZE PIXELS, et il demande DEUX materiaux.

    Une brebis rustique a la face et les pattes sombres sur une toison creme.
    Monter toute la bete en laine la rend uniforme, et a cette taille une bete
    uniforme se lit comme un caillou clair. Les deux blocs doivent donc exister,
    et les parties sombres se trouver EN BAS (les pattes) et EN AVANT (la tete).
    """
    b = _troupeau(nombre=1, graine=2)
    assert set(b) == {"laine", "tete"}, f"blocs {sorted(b)}"
    assert b["tete"]["f"], "aucune face sombre : la bete est uniforme"
    laine = np.asarray(b["laine"]["v"], float)
    sombre = np.asarray(b["tete"]["v"], float)
    # les pattes sont les points les plus bas de toute la bete
    assert sombre[:, 2].min() <= laine[:, 2].min() + 1e-6, (
        "la laine descend plus bas que les pattes")
    # et la toison porte l'essentiel du volume
    assert len(laine) > len(sombre), "plus de sommets sombres que de laine"


def test_les_pattes_sont_fines():
    """Quatre batonnets, pas quatre piliers."""
    v, _ = _un_mouton()
    z = v[:, 2]
    bas = v[z < z.min() + 0.08]
    assert len(bas) >= 12, "moins de quatre pattes"
    # chaque patte tient dans un carre de 12 cm
    from scipy.cluster.hierarchy import fcluster, linkage
    g = fcluster(linkage(bas[:, :2], "single"), 0.15, criterion="distance")
    assert len(set(g)) == 4, f"{len(set(g))} groupes au sol au lieu de 4"
    for k in set(g):
        c = bas[g == k][:, :2]
        assert np.ptp(c, axis=0).max() < 0.14, "patte trop epaisse"


def test_le_troupeau_n_est_pas_fige():
    """⚠️ UN TROUPEAU ENTIER TETE BAISSEE FAIT DECOR, pas pature.

    Une part des betes releve la tete. On le voit a la hauteur du point le plus
    AVANCE de chaque bete : museau au sol pour celle qui broute, museau au
    niveau du dos pour celle qui guette.
    """
    b = _troupeau(nombre=24, graine=4)
    v = np.asarray(b["tete"]["v"], float)
    n = 24
    assert len(v) % n == 0, "les betes n'ont pas toutes le meme nombre de sommets"
    hauts = [float(bloc[:, 2].max()) for bloc in np.split(v, n)]
    assert np.ptp(hauts) > 0.15, (
        f"toutes les tetes a la meme hauteur (etendue {np.ptp(hauts):.3f} m)")
    # ni tout l'un ni tout l'autre
    seuil = (max(hauts) + min(hauts)) / 2.0
    part = sum(1 for h in hauts if h > seuil) / n
    assert 0.10 < part < 0.70, f"{part:.0%} de tetes hautes : le tirage est degenere"
