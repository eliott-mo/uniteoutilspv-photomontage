#!/usr/bin/env python3
"""Une brebis d'une seule peau, et non des primitives assemblees.

⚠️ « ON DIRAIT ENCORE DES FORMES GEOMETRIQUES ASSEMBLEES TELLES DES LEGO » — le
chef de projet, 03/10/2026, apres deux versions faites d'un tronc de revolution,
d'une tete posee devant et de quatre prismes dessous. Il avait raison, et le
defaut n'etait pas dans les proportions : c'etait les COUTURES. Un animal n'a
pas d'arete a l'epaule ni de raccord au col ; la ou deux volumes se rencontrent,
il y a un conge de chair.

On ne construit donc plus des surfaces, mais un CHAMP DE DISTANCE SIGNEE : une
fonction qui, en tout point de l'espace, dit a quelle distance on se trouve de
la bete. Chaque morceau — corps, poitrail, croupe, encolure, tete, museau,
oreilles, pattes, queue — y apporte sa propre fonction, et on les reunit par un
MINIMUM ADOUCI. La ou deux morceaux se rejoignent, le minimum adouci creuse un
conge dont le rayon est son parametre `k` : l'epaule devient un epaulement,
l'attache du col une gorge. La peau est alors l'isosurface zero de ce champ,
polygonisee par marching cubes — UNE SEULE SURFACE, sans bord ni couture.

⚠️ `k` SE CHOISIT PAR JONCTION. A 9 cm au tronc, les masses se fondent ; a 3 cm
aux pattes, elles restent des pattes. Fondre les pattes au meme rayon que le
poitrail les ferait avaler par le corps — c'est le defaut classique des
metaballes, et c'est pour cela qu'on ne somme pas des potentiels.

A QUELLE TAILLE TOUT CELA ARRIVE-T-IL ? Mesure sur Saint-Aubin, photo 2 : la
bete la plus proche fait 32 px de long, la plus lointaine 5. Le conge d'epaule
n'y pese qu'un pixel ou deux — mais c'est exactement ce pixel-la qui separe un
animal d'un assemblage, parce que l'oeil lit une silhouette avant de lire un
detail.
"""
import math

import numpy as np

#: Cotes d'une brebis de race rustique, en metres. Le garrot a 0,78 m et la
#: longueur hors-tout a 1,25 m sont les deux mesures qui donnent l'echelle ;
#: le reste suit. Voir `test_moutons` pour l'elancement du tronc, qui est la
#: grandeur dont une erreur se voit a vingt pixels.
GARROT, LONGUEUR = 0.78, 1.25

#: Rayons de conge, en metres, par famille de jonction. ⚠️ VOIR L'EN-TETE : un
#: rayon unique fait disparaitre les pattes dans le ventre.
CONGE_MASSES, CONGE_COL, CONGE_PATTES, CONGE_OREILLES = 0.085, 0.055, 0.028, 0.018

#: Pas de la grille de polygonisation, en metres. A 2 cm une brebis sort avec
#: environ quatre mille triangles, ce qui suffit largement : a trente pixels,
#: un triangle de 2 cm est tres au-dessous du pixel.
PAS_GRILLE = 0.020

#: Relief de la toison : amplitude et periode, en metres. ⚠️ CE N'EST PAS UN
#: DETAIL DE SURFACE, C'EST LA SILHOUETTE. Une peau lisse se lit comme un galet
#: des que la bete depasse quinze pixels ; ce sont les bosses du BORD qu'on
#: voit, pas celles du milieu.
TOISON_PERIODE = 0.13

#: ⚠️⚠️ C'EST LA PENTE DU RELIEF QU'IL FAUT BORNER, PAS SON AMPLITUDE. Un
#: deplacement d'amplitude A et de periode L a une pente A.2.pi/L ; au-dela de
#: 1, la surface se REPLIE SUR ELLE-MEME et le rendu montre son interieur par
#: petites taches sombres. Le premier reglage — 22 mm sur 13 cm, en quatre
#: octaves — cumulait 2,47, et la toison etait mouchetee de noir.
#:
#: La meme erreur a ete faite le meme jour sur l'ondulation du bord de piste et
#: sur l'albedo de la grave : tenir la grandeur qu'on surveille, et manquer
#: celle qui se voit.
PENTE_TOISON = 0.60


def _ellipsoide(P, centre, rayons):
    """Distance signee approchee a un ellipsoide.

    La distance exacte a un ellipsoide n'a pas de forme fermee ; celle-ci est
    l'approximation usuelle, exacte sur la surface et d'un gradient correct au
    voisinage. C'est tout ce dont le minimum adouci a besoin.
    """
    q = (P - np.asarray(centre)) / np.asarray(rayons)
    k0 = np.linalg.norm(q, axis=-1)
    k1 = np.linalg.norm(q / np.asarray(rayons), axis=-1)
    return np.where(k0 > 1e-9, k0 * (k0 - 1.0) / np.maximum(k1, 1e-9),
                    -float(min(rayons)))


def _capsule(P, a, b, ra, rb):
    """Distance signee a un troncon de cone aux bouts arrondis. Exacte."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    ab = b - a
    t = np.clip((P - a) @ ab / max(float(ab @ ab), 1e-12), 0.0, 1.0)
    d = np.linalg.norm(P - (a + t[..., None] * ab), axis=-1)
    return d - (ra + t * (rb - ra))


def _smin(a, b, k):
    """Minimum adouci : l'union qui pose un conge de rayon `k` a la jonction.

    ⚠️ C'EST TOUTE LA DIFFERENCE AVEC UN ASSEMBLAGE. `min(a, b)` colle deux
    volumes et laisse une arete vive ; cette version-ci creuse un raccord
    continu, qui est ce que fait la chair.
    """
    h = np.clip(0.5 + 0.5 * (b - a) / k, 0.0, 1.0)
    return b * (1.0 - h) + a * h - k * h * (1.0 - h)


def _pose(broute):
    """Les quelques points qui changent entre une bete qui broute et une qui guette."""
    if broute:
        return {"col_haut": (0.40, 0.0, 0.60), "col_bas": (0.54, 0.0, 0.33),
                "tete": (0.60, 0.0, 0.25), "museau": (0.68, 0.0, 0.17),
                "oreille": (0.57, 0.0, 0.30)}
    return {"col_haut": (0.38, 0.0, 0.64), "col_bas": (0.50, 0.0, 0.80),
            "tete": (0.54, 0.0, 0.86), "museau": (0.62, 0.0, 0.84),
            "oreille": (0.50, 0.0, 0.87)}


def champ(P, broute=True):
    """Distance signee a la brebis, en coordonnees locales (x vers l'avant).

    Negatif dedans, positif dehors, nul sur la peau. Le sol est a z = 0.
    """
    p = _pose(broute)
    # --- les masses du tronc : le corps, le poitrail, la croupe. Ce sont elles
    # qui portent l'elancement, et elles se fondent largement entre elles.
    d = _ellipsoide(P, (-0.02, 0.0, 0.565), (0.44, 0.183, 0.200))
    d = _smin(d, _ellipsoide(P, (0.26, 0.0, 0.570), (0.21, 0.172, 0.188)),
              CONGE_MASSES)
    # ⚠️ LE CORPS S'ARRETE AU NIVEAU DES PATTES ARRIERE. « Il a notamment un
    # arriere-train beaucoup trop gros » — le chef de projet, 03/10/2026, photo
    # de reference a l'appui. La croupe debordait de 26 cm DERRIERE les pattes,
    # ce qui donne une bete assise. Sur une brebis, le bord arriere du tronc
    # tombe juste derriere le gigot, et la croupe plonge vers la queue.
    d = _smin(d, _ellipsoide(P, (-0.31, 0.0, 0.558), (0.155, 0.168, 0.172)),
              CONGE_MASSES)
    # --- encolure : elle sort du poitrail et porte la tete. Conge plus serre,
    # sans quoi la bete n'a plus de cou.
    d = _smin(d, _capsule(P, p["col_haut"], p["col_bas"], 0.105, 0.062), CONGE_COL)
    d = _smin(d, _ellipsoide(P, p["tete"], (0.105, 0.062, 0.072)), CONGE_COL)
    d = _smin(d, _ellipsoide(P, p["museau"], (0.062, 0.042, 0.045)), CONGE_COL)
    # --- oreilles : deux palettes ecartees. Rien d'autre dans un pre n'a cette
    # silhouette, et elle tient a quinze pixels.
    ox, _, oz = p["oreille"]
    for sg in (+1.0, -1.0):
        d = _smin(d, _ellipsoide(P, (ox - 0.02, sg * 0.115, oz + 0.025),
                                 (0.042, 0.075, 0.022)), CONGE_OREILLES)
    # --- pattes : quatre fuseaux, conge serre pour qu'elles restent des pattes
    for du, dv in ((0.24, 0.105), (0.24, -0.105), (-0.35, 0.110), (-0.35, -0.110)):
        d = _smin(d, _capsule(P, (du, dv, 0.0), (du * 0.92, dv * 0.86, 0.46),
                              0.029, 0.062), CONGE_PATTES)
    # --- queue : courte et tombante, comme une brebis ecourtee
    d = _smin(d, _capsule(P, (-0.44, 0.0, 0.60), (-0.49, 0.0, 0.47), 0.040, 0.025),
              CONGE_COL)
    return d


def _toison(v, n, graine=12):
    """Bosses de la toison, posees le long de la normale.

    ⚠️ NE PAS MULTIPLIER DES SINUS DE MEME PERIODE : CELA FAIT UN DAMIER. La
    premiere version croisait trois sinusoides de periode commune, ce qui est la
    definition d'un RESEAU : la bete sortait matelassee, comme une balle de
    golf. Une toison n'a pas de maille.

    On somme donc des ondes planes de DIRECTIONS TIREES AU HASARD et de periodes
    sans rapport simple entre elles : la figure ne se referme jamais sur
    elle-meme et le relief parait quelconque. C'est deterministe — meme graine,
    meme toison — et continu sur toute la peau, ce qu'un bruit tire par sommet
    ne serait pas : il donnerait du grumeleux, pas des meches.
    """
    # ⚠️ PEU D'OCTAVES, ET PLUTOT LONGUES. Le budget de pente se partage entre
    # TOUTES les ondes : a douze ondes dont des courtes, l'onde principale
    # tombait a un millimetre et la bete sortait lisse comme un ballon. Trois
    # octaves, deux directions chacune, laissent cinq millimetres a la
    # principale — ce qui se voit comme des meches.
    octaves = ((TOISON_PERIODE * 1.70, 1.00), (TOISON_PERIODE * 1.08, 0.60),
               (TOISON_PERIODE * 0.69, 0.35))
    # ⚠️ LE BUDGET SE PREND EN VALEUR QUADRATIQUE, PAS EN SOMME. Sommer les
    # pentes revient a supposer que toutes les ondes atteignent leur maximum au
    # meme point et dans la meme direction — ce qui n'arrive jamais avec des
    # directions tirees au hasard. Pose ainsi, le budget etait divise par le
    # nombre d'ondes : l'onde principale tombait a 3,8 mm, soit un quart de
    # pixel sur une bete a dix metres, et la toison sortait lisse comme du
    # plastique. En quadratique, elle vaut 12 mm et la laine se voit.
    pentes = math.sqrt(sum(2 * (amp * 2.0 * math.pi / per) ** 2
                           for per, amp in octaves) / 2.0)
    k = PENTE_TOISON / pentes
    rng = np.random.default_rng(graine)
    f = np.zeros(len(v))
    for periode, amp in octaves:
        for _ in range(2):
            d = rng.normal(size=3)
            d /= np.linalg.norm(d)
            f += k * amp * np.sin(2.0 * math.pi * (v @ d) / periode
                                  + rng.uniform(0, 2 * math.pi))
    return v + n * f[:, None]


def _en_laine(c, broute):
    """Dit si une face est en toison, ou en poil sombre (face et pattes).

    ⚠️ LE CONTRASTE TETE/CORPS EST LE SIGNE LE PLUS FORT A QUINZE PIXELS. Une
    bete d'une seule couleur se lit comme un caillou clair. La frontiere est
    franche chez une brebis rustique : la toison s'arrete au milieu du col.
    """
    p = _pose(broute)
    bas = c[:, 2] < 0.33                       # sous le ventre : les pattes
    avant = ((c[:, 0] - p["col_bas"][0]) * (1.0 if broute else 0.6)
             + (p["col_bas"][2] - c[:, 2]) * (0.8 if broute else -0.8)) > 0.02
    return ~(bas | avant)


def maillage(broute=True, pas=PAS_GRILLE):
    """La peau de la bete : sommets PARTAGES et faces indexees, en local.

    Rend `(v, f_laine, f_tete)`. Les deux listes de faces indexent le meme
    tableau de sommets : la peau est continue, seul le materiau change.
    """
    from skimage.measure import marching_cubes

    lo = np.array([-0.62, -0.26, -0.03])
    hi = np.array([0.78, 0.26, 0.98])
    n = np.maximum(np.ceil((hi - lo) / pas).astype(int), 8)
    axes = [np.linspace(lo[i], lo[i] + n[i] * pas, n[i] + 1) for i in range(3)]
    G = np.stack(np.meshgrid(*axes, indexing="ij"), axis=-1)
    d = champ(G.reshape(-1, 3), broute).reshape(G.shape[:3])
    # ⚠️ LA GRILLE DOIT ENVELOPPER LA BETE. Si le champ est negatif sur un bord,
    # marching cubes y laisse un trou et la peau n'est plus fermee ; on force
    # donc du « dehors » tout autour, sauf sous les pieds ou la coupe est voulue.
    d[0, :, :] = d[-1, :, :] = np.maximum(d[0, :, :], pas)
    d[:, 0, :] = d[:, -1, :] = np.maximum(d[:, 0, :], pas)
    d[:, :, -1] = np.maximum(d[:, :, -1], pas)

    v, f, nrm, _ = marching_cubes(d, 0.0, spacing=(pas, pas, pas))
    v = v + lo
    v = _toison(v, -nrm)                    # la normale de marching_cubes pointe
                                            # vers l'interieur du champ
    # ⚠️⚠️ NE PAS RETIRER LES TRIANGLES EN LAME DE RASOIR. Marching cubes en
    # sort la ou l'isosurface frole un noeud de la grille — 40 sur 12 784 ici,
    # contre 163 mm2 d'aire mediane — et il est tentant de les jeter. C'est une
    # faute : ils ne couvrent aucune surface, mais ils PORTENT DES ARETES. Les
    # retirer a ouvert 405 aretes libres, c'est-a-dire 155 TROUS dans la peau,
    # qui sortent au rendu comme des points noirs. Mesure du 03/10/2026, apres
    # les avoir pris pour la cause du defaut qu'ils venaient de creer.
    c = v[f].mean(axis=1)
    laine = _en_laine(c, broute)
    return v, f[laine], f[~laine]


def poser(v, x, y, z, cap):
    """Place une peau locale sur le terrain : rotation de cap, puis translation."""
    co, si = math.cos(cap), math.sin(cap)
    out = np.empty_like(v)
    out[:, 0] = x + v[:, 0] * co - v[:, 1] * si
    out[:, 1] = y + v[:, 0] * si + v[:, 1] * co
    out[:, 2] = z + v[:, 2]
    return out
