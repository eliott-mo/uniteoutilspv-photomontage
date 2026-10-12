#!/usr/bin/env python3
"""Exporte la scene du projet vers un JSON que Blender saura monter.

Le partage des roles est celui-ci et il ne doit pas bouger :

  - CE script connait le plan, le terrain et la pose. Il produit de la geometrie
    en metres, dans le repere local (E, N, Up) centre sous la camera, plus les
    parametres de prise de vue et d'eclairage.
  - `blender_rendu.py`, execute DANS Blender, ne connait rien du photovoltaique.
    Il monte des maillages, applique des materiaux et rend une image a fond
    transparent.
  - la composition sur la photo se fait ensuite, en numpy.

Le SOL est exporte comme capteur d'ombre : invisible au rendu, mais il recoit
les ombres portees, qui sont alors les seuls pixels opaques. C'est ce qui permet
de poser des ombres sur la vraie photo sans repeindre le terrain.

Usage :
    python exporter_blender.py 10 sortie.json
"""
import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image

import lecture_dxf
import montage as M
import terrain
from camera import Camera

HERE = Path(__file__).resolve().parent
DOSSIER = HERE / "exemples" / "sarnois-B" / "reportage-BE"

#: Maille du capteur d'ombre, en metres.
#: ⚠️ 6 m NE SUFFIT PAS, ET LE DEFAUT EST UNE INDETERMINATION DE RAYON. En
#: visee rasante, deux surfaces quasi paralleles separees de quelques
#: centimetres ne se departagent plus de facon fiable sur un maillage de 400 m
#: de portee : le moteur attrape tantot l'une tantot l'autre, et le capteur —
#: qui est transparent — gagne une fois sur deux. Mesure du 09/10/2026 sur
#: Sarnois vue 11, bande 7-12 m, grave et capteur SEULS en scene :
#:
#:     jeu 0,10 / pas 6 m : 41,2 % de la piste transparente
#:     jeu 0,10 / pas 2 m : 26,9 %
#:     jeu 0,30 / pas 3 m : 18,7 %
#:     jeu 0,20 / pas 2 m : 18,9 %
#:     jeu 0,40 / pas 6 m : 18,7 %
#:
#: 18,7 % est le PLANCHER : ce sont les lignes qui, dans la fenetre mesuree,
#: sont au-dessus de la piste. Deux reglages y arrivent ; on prend celui qui
#: enfonce le moins le capteur, parce que c'est l'enfoncement qui deplace les
#: ombres portees sur le sol de la PHOTO — 0,20 m valent 29 px a 7 m et 4 px a
#: 50 m, contre 57 px et 8 px pour 0,40 m.
PAS_SOL = 2.0

#: De combien le capteur d'ombre est ENFONCE sous le terrain, en metres.
#:
#: ⚠️⚠️ SANS CE JEU, LE CAPTEUR D'OMBRE EFFACE LA PISTE. Il echantillonne le
#: MNT tous les `PAS_SOL` metres et interpole DROIT entre ses noeuds : la corde
#: repasse au-dessus du terrain reel de 2,8 cm au neuvieme decile et jusqu'a
#: 7,5 cm (mesure du 08/10/2026 sur Sarnois, 4 000 tirages a moins de 150 m).
#: Or les surfaces dures ne sont posees qu'a `EPAISSEUR_SURFACE` = 4 cm. La
#: marge est donc de l'ordre du centimetre, et elle ne tient pas.
#:
#: ⚠️ ET L'ERREUR N'EST PAS LOCALE : EN VISEE RASANTE, UN OBSTACLE QUI DEPASSE
#: D'UN CENTIMETRE MASQUE TOUT CE QUI EST DERRIERE LUI le long du rayon. C'est
#: pourquoi le defaut ne se lit pas comme des taches mais comme une disparition
#: complete. Mesure sur la vue 11 de Sarnois, bande 7-12 m : la grave rendait
#: un alpha moyen de 0,155 ; le capteur retire, 0,985 — et le bloc rendu SEUL
#: donnait 123 623 px pleinement opaques, teinte (134, 125, 102). Le chef de
#: projet a vu « la piste n'est pas dessinee », et elle ne l'etait en effet sur
#: aucun montage.
#:
#: Le capteur est INVISIBLE : l'enfoncer ne coute que le deplacement des ombres
#: qu'il recoit, soit 29 px a 7 m et 4 px a 50 m. Et la ou il y a une piste,
#: c'est la grave elle-meme qui recoit l'ombre, pas lui.
#:
#: ⚠️ ET IL EST REDESCENDU A 5 cm DEPUIS QUE LE CAPTEUR EST PERCE. Enfonce de
#: 0,20 m il degageait bien la piste, mais il deplacait toutes les ombres
#: portees sur le sol de la photo — 0,50 m de decalage lateral sous un soleil a
#: 21,7 deg, une vingtaine de pixels a trente metres, et le local technique
#: paraissait leviter. La separation se fait maintenant EN PLAN (voir `trous`
#: dans `capteur_ombre`) et non plus en hauteur ; il ne reste qu'a ecarter les
#: deux nappes la ou elles se jouxtent.
JEU_CAPTEUR = 0.05
#: ⚠️ PLANCHER, PAS PLAFOND. Ce rayon etait un PLAFOND code en dur, et il
#: tronquait le capteur d'ombre a 260 m quand les ouvrages vont plus loin.
#: Mesure du 03/10/2026, Saint-Aubin vue 4 : les modules s'etendent de 152 a
#: 384 m, le capteur s'arretait a 268 m, et LA OU IL S'ARRETE LES DOS DE
#: MODULES CESSENT DE VOIR LE TERRAIN et s'eclaircissent d'un coup. La
#: correlation est parfaite :
#:
#:     part des modules au-dela du capteur :  95%  81%  65%  42%   5%   0%
#:     clarte rendue                       :  173  131   86   83   78   75
#:
#: Le chef de projet a vu « grosse diff de couleur entre les panneaux du fond
#: et les autres » : c'etait le contour du capteur d'ombre, dessine en clair en
#: travers du parc. Meme faute que les portees codees en dur que `portee_scene`
#: a corrigees — ce qui est rendu doit l'etre EN ENTIER, capteur compris.
RAYON_SOL = 260.0             # m, rayon MINIMAL du capteur d'ombre


def _quad(v, a, b, c, d):
    n = len(v)
    v.extend([a, b, c, d])
    return [n, n + 1, n + 2, n + 3]


def _boite(bloc, centre, ex, ey, demi_x, demi_y, hauteur):
    """Un pave pose sur `centre`, monte de `hauteur`. Six quads, normales dehors.

    `ex` et `ey` sont unitaires et horizontaux ; le parcours de la base est
    anti-horaire vu de dessus, et chaque flanc s'extrude de son arete dans cet
    ordre — c'est ce qui met les normales dehors sans avoir a les calculer.
    """
    a, b = np.asarray(ex, float) * demi_x, np.asarray(ey, float) * demi_y
    c = np.asarray(centre, float)
    base = [c - a - b, c + a - b, c + a + b, c - a + b]
    haut = [p + (0.0, 0.0, hauteur) for p in base]
    bloc["f"].append(_quad(bloc["v"], *[list(p) for p in haut]))
    bloc["f"].append(_quad(bloc["v"], *[list(p) for p in reversed(base)]))
    for i in range(4):
        j = (i + 1) % 4
        bloc["f"].append(_quad(bloc["v"], list(base[i]), list(base[j]),
                               list(haut[j]), list(haut[i])))


LARGEUR_CADRE = 0.04          # m, aile du cadre aluminium d'un module


#: Portee minimale d'export, et marge au-dela de la table la plus lointaine.
PORTEE_MINI, MARGE_PORTEE = 400.0, 60.0

#: Au-dela de cette distance, la camera n'est pas dans la scene qu'on monte.
#: Large a dessein : la vue la plus eloignee du depot est a 470 m
#: (Joux-la-Ville) et un panorama de vallee peut porter a quelques kilometres.
#: Ce n'est pas un critere de qualite, c'est un detecteur de BON PROJET.
PORTEE_ABSURDE = 5000.0


def verifier_scene_et_pose(scn, est, nord, limite=PORTEE_ABSURDE):
    """Leve si la camera n'appartient pas a la scene qu'on s'apprete a monter.

    ⚠️ `exporter` RETOMBE SUR LE DXF DE SARNOIS quand on ne lui passe pas de
    scene — le module y etait cloue a l'origine, et le defaut a survecu a
    l'ajout du parametre `scn`. Le 12/10/2026 cela a monte la scene de Sarnois
    avec la camera de Bray-Saint-Aignan, a 207 km l'une de l'autre.

    RIEN NE L'A SIGNALE, et le symptome n'avait pas l'air d'une erreur : la
    chaine « tournait ». `portee_scene` a simplement rendu 207 346 m, et
    `capteur_ombre` a pris ce rayon au pas de 2 m — soit une boucle de 21,5
    MILLIARDS d'iterations. Une heure de calcul pour 0,25 % du travail, 6 Go
    de RAM, et pas une ligne de sortie pour le dire ; il a fallu un py-spy sur
    le processus vivant pour voir le rayon dans les variables locales.

    Le cout d'un mauvais appariement est donc une machine bloquee sans message.
    On le refuse ici, avec les deux distances en clair.
    """
    tables = getattr(scn, "tables", None) or []
    if not tables:
        return
    q = np.asarray([t.q for t in tables], float).reshape(-1, 3)
    d = np.hypot(q[:, 0] - float(est), q[:, 1] - float(nord))
    if float(d.min()) <= float(limite):
        return
    raise ValueError(
        f"la camera est a {d.min() / 1000:.1f} km de la table la plus proche "
        f"({len(tables)} tables, centre {q[:, 0].mean():.0f} "
        f"{q[:, 1].mean():.0f} ; camera {float(est):.0f} {float(nord):.0f}). "
        "Ce n'est pas la meme scene : `exporter` retombe sur le DXF de Sarnois "
        "quand on ne lui passe pas `scn`. Passer la scene du projet.")


def portee_scene(scn, E0, N0, mini=PORTEE_MINI, marge=MARGE_PORTEE):
    """Jusqu'ou monter la cloture et les ouvrages, vu de (E0, N0).

    ⚠️ CE QUI EST RENDU DOIT L'ETRE EN ENTIER. Les portees etaient codees en
    dur aux points d'appel — 300 m pour la cloture, 400 m pour les ouvrages —
    et taillees pour des vues proches. Sur la vue eloignee de Joux-la-Ville,
    prise a 470 m de la carriere, la chaine montait les soixante tables et
    laissait tomber la cloture ET les cinq locaux techniques, sans rien dire.

    La portee suit donc la scene : la table la plus lointaine, plus une marge
    pour la cloture et les pistes qui la debordent. Le plancher garde le
    comportement d'avant sur les vues proches.
    """
    d = [math.hypot(float(p[0]) - E0, float(p[1]) - N0)
         for t in getattr(scn, "tables", []) for p in np.asarray(t.q, float)]
    return max(mini, max(d) + marge) if d else mini


#: Les deux facons de poser une structure, et il n'y en a pas de troisieme.
FONDATIONS = ("pieux", "longrines")

#: Un portique a un pied ou deux. Le second est de loin le plus courant pour
#: une table fixe dont le bord bas est a 1,10 m et le bord haut a 3,00 m.
STRUCTURES = ("monopieu", "bipieu")


def geometrie_tables(scn, mnt, sol_abs, fondation="pieux", structure="monopieu"):
    """Modules, cadres aluminium, panne, et le pied : pieux battus ou longrines.

    Les CADRES ne sont pas un detail decoratif : vus en rasant le long des
    rangees, chaque rangee masque la suivante et la nappe devient une tache
    uniforme. Ce sont les ailes d'aluminium, plus claires que le verre, qui
    dessinent les lignes entre rangees et rendent la nappe lisible.

    ⚠️ LA FONDATION N'EST PAS UN DETAIL DE CHANTIER, C'EST UNE DECLARATION.
    Sur la couverture finale d'un casier de dechets, la notice DP interdit
    l'ancrage profond : « aucun pieu ni ancrage profond n'est prevu afin de ne
    pas perforer la couverture » (Bray-Saint-Aignan, 45). Rendre des pieux la
    ou le dossier declare des longrines dessine ce qu'il dit impossible — un
    defaut qu'aucun controle de pose ne rattrape, parce que la geometrie, elle,
    est juste.

    La longrine est TRANSVERSALE : un pave pose a plat qui court dans le sens
    de la pente et PORTE LES DEUX PIEDS d'un portique, la ou le pieu se repete
    le long de la rangee. Elle se voit donc de flanc et disparait en enfilade.

    ⚠️ NI LA FONDATION NI LE NOMBRE DE PIEDS NE SONT AU CONTRAT. Les dix-sept
    couches du `geometries.gpkg` portent toutes les memes cinq champs — calque,
    categorie, z_reel, z_min, z_max — et `parametres.structures` s'arrete au
    point bas et au point haut. `generateur-dp` le dit de son cote :
    `fondation_longrines` et `fondation_mono_pieu` y sont deux booleens DECLARES
    au projet, « le choix ne se lit nulle part ». Ils ne traversent pas le
    contrat : ils se redeclarent donc ici, dans la pose.
    """
    if fondation not in FONDATIONS:
        raise ValueError(
            f"fondation {fondation!r} inconnue : attendu "
            + " ou ".join(repr(f) for f in FONDATIONS) + ".")
    if structure not in STRUCTURES:
        raise ValueError(
            f"structure {structure!r} inconnue : attendu "
            + " ou ".join(repr(s) for s in STRUCTURES) + ".")
    sur_longrines = fondation == "longrines"
    if sur_longrines and structure == "monopieu":
        # Le refus est repris mot pour mot de `generateur-dp`, qui s'oppose a
        # la meme combinaison : les deux outils dessinent le meme ouvrage.
        raise ValueError(
            "Fondation contradictoire : une longrine est une poutre qui porte "
            "DEUX poteaux ; sous un poteau unique, ce n'est plus une longrine "
            "mais une semelle. Choisissez le bipieu, ou les pieux battus.")
    fractions = (M.FRACTIONS_BIPIEU if structure == "bipieu"
                 else (M.FRACTION_PIEU,))
    mod, met = {"v": [], "f": []}, {"v": [], "f": []}
    cadre, longrines = {"v": [], "f": []}, {"v": [], "f": []}
    for t in scn.tables:
        q = M._ordonner(t.q)
        b0, b1, h1, h0 = q
        long_vec = b1 - b0
        L = float(np.linalg.norm(long_vec[:2]))
        pente = h0 - b0
        # plan de modules : 2 rangees x cols, avec le jeu reel
        cols = max(6, int(round(L / 1.15)))
        g = 0.01 / max(L, 1e-6)          # 2 cm entre modules, pas 20
        for i in range(cols):
            s0, s1 = i / cols + g, (i + 1) / cols - g
            for j in range(2):
                t0, t1 = j / 2 + 0.002, (j + 1) / 2 - 0.002
                p = [(b0 + long_vec * s) * (1 - tt) + (h0 + (h1 - h0) * s) * tt
                     for s, tt in ((s0, t0), (s1, t0), (s1, t1), (s0, t1))]
                mod["f"].append(_quad(mod["v"], *[list(x) for x in p]))
        # cadres : une aile le long du bord haut et du bord bas, plus les
        # montants lateraux de chaque module
        eh = pente / np.linalg.norm(pente) * LARGEUR_CADRE
        for bord, sens in ((h0, -1.0), (b0, 1.0)):
            d0 = bord
            d1 = bord + long_vec
            cadre["f"].append(_quad(cadre["v"], list(d0), list(d1),
                                    list(d1 + eh * sens), list(d0 + eh * sens)))
        el = long_vec / L * LARGEUR_CADRE
        for i in range(cols + 1):
            sM = min(max(i / cols, 0.0), 1.0)
            a0 = b0 + long_vec * sM
            a1 = h0 + (h1 - h0) * sM
            cadre["f"].append(_quad(cadre["v"], list(a0), list(a0 + el),
                                    list(a1 + el), list(a1)))
        # une panne par file de poteaux : une panne sans pied dessous flotte,
        # un pied qui ne porte rien ne tient rien
        ep = np.array([0.0, 0.0, 0.18])
        for fr in fractions:
            pa0, pa1 = b0 + pente * fr, b1 + (h1 - b1) * fr
            met["f"].append(_quad(met["v"], list(pa0 - ep), list(pa1 - ep),
                                  list(pa1), list(pa0)))
        # poteaux verticaux, a l'aplomb de leur panne
        ex = long_vec / L
        lat = np.array([-ex[1], ex[0], 0.0]) * (M.LARGEUR_PIEU / 2)
        # l'axe de la pente, pris au sol : c'est celui de la longrine
        av = np.array([pente[0], pente[1], 0.0])
        prof = float(np.linalg.norm(av))
        u = av / prof if prof > 1e-9 else np.array([-ex[1], ex[0], 0.0])
        if sur_longrines:
            exh = np.array([ex[0], ex[1], 0.0])
            # UN PORTIQUE, UNE LONGRINE : le pas est celui du lestage, pas
            # celui des modules — rien au contrat ne dit ou sont les portiques.
            nb = max(2, int(round(L / M.PAS_LONGRINE)))
            # la poutre va d'un pied a l'autre, et deborde de chacun
            avant, arriere = min(fractions), max(fractions)
            milieu = (avant + arriere) / 2 * prof
            demi = (arriere - avant) / 2 * prof + M.DEBORD_LONGRINE
        else:
            nb = max(2, int(round(L / M.ESPACEMENT_PIEUX)) + 1)
        for k in range(nb):
            pied = b0 + long_vec * ((k + 0.5) / nb)
            if sur_longrines:
                # UNE SEULE ALTITUDE POUR LA POUTRE, celle du sol a son milieu :
                # une longrine prefabriquee est rigide, elle ne se vrille pas.
                c = pied + u * milieu
                zl = sol_abs(c[0], c[1])
                _boite(longrines, (c[0], c[1], zl), exh, u,
                       M.LARGEUR_LONGRINE / 2, demi, M.HAUTEUR_LONGRINE)
            colliers = []
            for fr in fractions:
                haut = pied + pente * fr
                # le poteau part du DESSUS de sa longrine, sinon on voit les deux
                zs = (zl + M.HAUTEUR_LONGRINE if sur_longrines
                      else sol_abs(haut[0], haut[1]))
                for signe in (1, -1):           # deux faces, suffisant a cette echelle
                    a = haut + lat * signe
                    b = haut - lat * signe
                    met["f"].append(_quad(met["v"],
                                          [a[0], a[1], zs], [b[0], b[1], zs],
                                          [b[0], b[1], haut[2]], [a[0], a[1], haut[2]]))
                colliers.append(np.array([haut[0], haut[1],
                                          zs + (haut[2] - zs) * M.HAUTEUR_COLLIER]))
            if structure == "bipieu":
                # le triangle de contreventement, qui tient la table au vent
                g = pied + pente * M.GOUSSET_RAMPANT - ep
                dia = np.array([-ex[1], ex[0], 0.0]) * (M.LARGEUR_DIAGONALE / 2)
                for col in colliers:
                    for signe in (1, -1):
                        met["f"].append(_quad(
                            met["v"], list(g + dia * signe), list(g - dia * signe),
                            list(col - dia * signe), list(col + dia * signe)))
    return mod, met, cadre, longrines


def geometrie_cloture(scn, sol_abs, E0, N0, dmax=300.0, ouvertures=()):
    """Poteaux d'acacia (cylindres a 8 faces) et nappe de grillage.

    `ouvertures` : suite de (est, nord, demi_longueur, cap) — ou (est, nord,
    rayon) pour l'ancien disque. Le segment dont le milieu y tombe n'est pas
    monte, ni ses piquets. SANS CELA LE GRILLAGE TRAVERSE LE VANTAIL : sur la
    vue 4 de Saint-Cyr, le portail se lisait derriere sa propre cloture, a un
    metre du photographe.

    ⚠️ L'OUVERTURE SUIT LE SEGMENT DU PORTAIL, PAS UN DISQUE. Un disque de
    rayon 4,10 m est raisonnable EN PLAN pour un portail de 7 m, mais il mord
    aussi tout brin de cloture qui passe a moins de 4,10 m du centre — or une
    enceinte se replie a l'angle, et le brin voisin y passe. Mesure du
    05/10/2026, Auzainvilliers n°6 : l'ouverture faisait **417 px** dans
    l'image pour un portail qui n'en occupe que 229, et le chef de projet a vu
    le trou — « entre le poteau gauche du portail et le premier poteau de
    cloture on dirait vraiment qu'il n'y a pas de cloture ».

    Un rayon PAR portail, et non un rayon commun cale sur le plus large :
    `exporter_gannay` avait deja releve qu'un rayon commun ouvre trop la
    cloture aux petits portails.
    """
    #: Tolerance LATERALE de l'ouverture, en metres : de quoi couvrir le jeu de
    #: pose entre le vantail et le brin de cloture, pas un brin voisin.
    LARGEUR_OUVERTURE = 1.0

    def _ouvert(x, y):
        for o in ouvertures:
            if len(o) >= 4:
                e, n, demi, cap = o[0], o[1], o[2], o[3]
                # ⚠️ LE TRAVERS AUSSI SE DECLARE, quand l'ouverture n'est pas
                # celle d'un portail. Un portail est pose SUR l'enceinte : un
                # metre de tolerance laterale suffit. Un local se tient a cote,
                # et l'enceinte en fait le tour — il faut alors que l'ouverture
                # ait l'EMPRISE de l'ouvrage dans les deux sens, sans quoi elle
                # deborde. Mesure du 09/10/2026, Boisne vue 9 : le piquet a
                # 1,0 m du pignon sud du poste, pourtant hors de son emprise,
                # tombait dans l'ouverture du brin voisin et la travee de droite
                # disparaissait — « on ne voit plus du tout de cloture a droite
                # du poste, il manque une travee ».
                travers = o[4] if len(o) >= 5 else LARGEUR_OUVERTURE
                ca, sa = math.cos(math.radians(cap)), math.sin(math.radians(cap))
                dx, dy = x - e, y - n
                le_long = dx * sa + dy * ca          # cap compas : (sin, cos)
                en_travers = dx * ca - dy * sa
                if abs(le_long) < demi and abs(en_travers) < travers:
                    return True
            else:
                e, n, r = o[0], o[1], o[2]
                if math.hypot(x - e, y - n) < r:
                    return True
        return False

    bois = {"v": [], "f": []}
    # le grillage porte des UV EN METRES : la maille se dessine ensuite par une
    # texture procedurale, faute de quoi le quad est un mur plein.
    grillage = {"v": [], "f": [], "uv": []}
    for c in scn.lignes.get("cloture", []):
        pts = [(a, b) for a, b in c["pts"]]
        s0 = 0.0
        for i in range(len(pts) - 1):
            a = np.array(pts[i], float); b = np.array(pts[i + 1], float)
            L = math.hypot(*(b - a))
            if L < 0.2:
                continue
            # ⚠️ LE GRILLAGE SE DECOUPE PANNEAU PAR PANNEAU, de piquet a piquet.
            #
            # Il a longtemps fait UN quad par segment de polyligne, ce qui ne
            # se voyait pas tant que les plans venaient d'un DXF : la cloture
            # de Sarnois y est tracee en cinquante-quatre segments d'une
            # dizaine de metres. Un contrat reconstitue depuis un plan PDF, lui,
            # rend une enceinte PROPRE — celle de Gannay est un quadrilatere de
            # quatre segments de 170 a 190 m. Deux defauts sortaient alors
            # ensemble, et aucun des deux ne se lisait sur un rendu :
            #
            #   - LE GRILLAGE SE DETACHAIT DE SES PIQUETS. Les piquets prennent
            #     le sol un par un tous les trois metres ; la nappe, elle,
            #     interpolait en ligne droite d'un bout a l'autre. Mesure sur
            #     Gannay, pourtant plat (201,4 a 201,9 m sur l'enceinte) :
            #     jusqu'a 0,49 m d'ecart, soit le QUART de la hauteur de
            #     cloture, et toujours vers le haut.
            #   - UN PORTAIL EFFACAIT TOUT SON SEGMENT. L'ouverture se testait
            #     sur le MILIEU du segment : un portail de 3,4 m tombant au
            #     milieu d'un segment de 170 m en supprimait les 170 metres, et
            #     un portail tombant ailleurs n'ouvrait rien du tout. Sur cette
            #     enceinte de quatre cotes, il n'en restait que trois.
            #
            # Decoupe au pas des piquets, les deux disparaissent : chaque
            # panneau prend le sol a ses deux bouts, comme le piquet qui le
            # porte, et l'ouverture ne retire que les panneaux qu'elle couvre.
            # ⚠️ L'OUVERTURE SE TESTE AU PAS FIN, PAS AU PANNEAU ENTIER. Le
            # test portait sur le MILIEU de chaque panneau de 3 m : un panneau
            # dont le centre tombe dans l'ouverture disparaissait en entier,
            # alors que le portail n'en couvre qu'une partie. Mesure du
            # 06/10/2026, Auzainvilliers n°6 : le panneau centre a x=569 dans
            # l'image s'etendait de 473 a 665, le portail n'occupant que
            # 546-775 — il restait un trou franc de 73 px a sa gauche, et le
            # chef de projet a releve « il n'y a pas de cloture a cet endroit ».
            # On decoupe donc au DIXIEME de panneau pour le seul test
            # d'ouverture, et l'on recolle les morceaux voisins qui restent.
            panneaux = max(1, int(math.ceil(L / M.PAS_PIQUET)))
            # ⚠️ L'OUVERTURE SE TESTE AU PAS FIN, DANS CHAQUE PANNEAU. Le test
            # portait sur le MILIEU du panneau de 3 m : un panneau dont le
            # centre tombe dans l'ouverture disparaissait en entier, alors que
            # le portail n'en couvre qu'une partie. Mesure du 06/10/2026,
            # Auzainvilliers n°6 : le panneau centre a x=569 dans l'image
            # s'etendait de 473 a 665, le portail n'occupant que 546-775 — il
            # restait un trou franc de 73 px a sa gauche, releve par le chef de
            # projet (« il n'y a pas de cloture a cet endroit »).
            #
            # ⚠️ ET LE DECOUPAGE AU PAS DES PIQUETS RESTE. On n'affine QUE dans
            # le panneau : un morceau garde reste borne par son panneau, donc il
            # prend le sol a ses deux bouts comme avant. Recoller les morceaux a
            # travers plusieurs panneaux ecartait la nappe du sol de 2,00 m —
            # c'est ce que `test_la_nappe_suit_le_sol` surveille.
            FIN = 10
            morceaux = []
            for j in range(panneaux):
                t0, t1 = j / panneaux, (j + 1) / panneaux
                garde = []
                for i in range(FIN):
                    ua, ub = t0 + (t1 - t0) * i / FIN, t0 + (t1 - t0) * (i + 1) / FIN
                    qa, qb = a + (b - a) * ua, a + (b - a) * ub
                    mx, my = (qa[0] + qb[0]) / 2, (qa[1] + qb[1]) / 2
                    garde.append(not (_ouvert(mx, my)
                                      or math.hypot(mx - E0, my - N0) >= dmax))
                k = 0
                while k < FIN:
                    if not garde[k]:
                        k += 1
                        continue
                    d0 = k
                    while k < FIN and garde[k]:
                        k += 1
                    morceaux.append((t0 + (t1 - t0) * d0 / FIN,
                                     t0 + (t1 - t0) * k / FIN))
            for ta, tb in morceaux:
                pa, pb = a + (b - a) * ta, a + (b - a) * tb
                if math.hypot(*(pb - pa)) < 0.05:
                    continue
                za, zb = sol_abs(*pa), sol_abs(*pb)
                sa, sb = s0 + L * ta, s0 + L * tb
                grillage["f"].append(_quad(grillage["v"],
                                           [pa[0], pa[1], za], [pb[0], pb[1], zb],
                                           [pb[0], pb[1], zb + M.HAUTEUR_CLOTURE],
                                           [pa[0], pa[1], za + M.HAUTEUR_CLOTURE]))
                grillage["uv"] += [[sa, 0.0], [sb, 0.0],
                                   [sb, M.HAUTEUR_CLOTURE], [sa, M.HAUTEUR_CLOTURE]]
            depart = math.ceil(s0 / M.PAS_PIQUET) * M.PAS_PIQUET - s0
            for s in np.arange(max(depart, 0.0), L, M.PAS_PIQUET):
                q = a + (b - a) * (s / L)
                if math.hypot(q[0] - E0, q[1] - N0) > dmax or _ouvert(*q):
                    continue
                zs = sol_abs(q[0], q[1])
                r = M.DIAM_POTEAU / 2
                n = 8
                for k in range(n):
                    t0 = 2 * math.pi * k / n
                    t1 = 2 * math.pi * (k + 1) / n
                    p0 = (q[0] + r * math.cos(t0), q[1] + r * math.sin(t0))
                    p1 = (q[0] + r * math.cos(t1), q[1] + r * math.sin(t1))
                    bois["f"].append(_quad(bois["v"],
                                           [p0[0], p0[1], zs - 0.05], [p1[0], p1[1], zs - 0.05],
                                           [p1[0], p1[1], zs + M.HAUTEUR_CLOTURE + 0.12],
                                           [p0[0], p0[1], zs + M.HAUTEUR_CLOTURE + 0.12]))
            s0 += L
    return bois, grillage


def _brume(pose, photo, bande=0.06):
    """Bloc de brume pour la scene, ou None. La couleur d'air vient de la PHOTO.

    ⚠️ LA LUMIERE D'AIR N'EST PAS UN GRIS CHOISI : c'est le ciel de cette
    photo-la, pris juste AU-DESSUS de l'horizon, la ou il est le plus proche de
    ce que voit un rayon rasant. Un gris fixe ferait virer le montage des que
    le temps change, et c'est precisement ce qu'une brume doit suivre.
    """
    b = pose.get("brume")
    if not b:
        return None
    portee = b.get("portee_m")
    if not portee and b.get("visibilite_km"):
        portee = float(b["visibilite_km"]) * 1000.0 / 3.912
    if not portee:
        return None
    couleur = b.get("couleur")
    if couleur is None:
        a = np.asarray(Image.open(photo).convert("RGB"), float)
        H = a.shape[0]
        y = int(np.clip(pose.get("horizon", H / 2), 0, H - 1))
        h = max(2, int(bande * H))
        bandeau = a[max(0, y - h):max(1, y), :, :].reshape(-1, 3)
        # ⚠️ LE BANDEAU AU-DESSUS DE L'HORIZON N'EST PAS FORCEMENT DU CIEL.
        # La mediane brute suppose que le ciel y est majoritaire. Sur la vue
        # Street View d'Auzainvilliers, l'horizon passe DANS la ligne d'arbres :
        # le bandeau est aux trois quarts du feuillage, et la mediane rendait
        # (82, 93, 71) — un vert sombre — la ou le ciel est a (206, 216, 229).
        # La brume y aurait ASSOMBRI le lointain au lieu de l'eclaircir. A 124 m
        # l'ecart ne vaut que 2 %, mais a 1,5 km il vaut 27 niveaux de gris.
        # On ne garde donc que ce qui peut etre du ciel : clair, et jamais plus
        # rouge que bleu. Si la vue n'en montre pas assez — brouillard, cadre
        # entierement ferme — on retombe sur la mediane brute et on le dit.
        lum = bandeau.mean(1)
        garde = (bandeau[:, 2] >= bandeau[:, 0]) & (lum >= np.median(lum))
        if garde.sum() >= 0.05 * len(bandeau):
            couleur = [float(np.median(bandeau[garde, i])) for i in range(3)]
        else:
            couleur = [float(np.median(bandeau[:, i])) for i in range(3)]
            print(f"    brume : {100*garde.mean():.0f} % de ciel au-dessus de "
                  f"l'horizon — couleur d'air prise sur tout le bandeau")
    return {"portee_m": float(portee), "couleur": couleur}


def couleur_du_sol(chemin_photo, horizon, bande=0.18):
    """Teinte du sol du site, relevee sur la photo SOUS l'horizon.

    `montage.couleur_prairie` ne retient que les pixels VERTS. C'est juste sur
    un cliche d'ete ; sur un cliche d'hiver il n'en trouve pas assez et retombe
    sur son defaut, un vert de prairie d'ete — mesure a Saint-Cyr : le sol
    rendu sortait a RGB 58/74/61 quand le sol reel de la photo est a 78/79/75
    pour l'herbe du talus et 137/112/95 pour la friche. Une nappe verte au
    milieu d'un paysage gris-brun se lit comme une pelouse peinte, et c'est ce
    qu'a vu le chef de projet.

    On prend donc la MEDIANE du sol tel qu'il est, quelle que soit sa couleur :
    l'herbe rase d'un site suit la saison du reste de l'image.
    """
    a = np.asarray(Image.open(chemin_photo).convert("RGB"), dtype=float)
    H = a.shape[0]
    v0 = int(min(H - 2, max(0, horizon)))
    v1 = int(min(H, v0 + bande * H))
    if v1 - v0 < 8:
        return [104.0, 116.0, 76.0]
    return [float(x) for x in np.median(a[v0:v1].reshape(-1, 3), axis=0)]


#: Retrait applique sous les surfaces dures avant de decouper le sol, pour que
#: les deux ne se touchent pas exactement au bord.
JEU_DECOUPE = 0.05


def decouper_sol(emprise, durs, jeu=JEU_DECOUPE):
    """Retire du sol du site ce que les surfaces dures recouvrent.

    ⚠️ DEUX SURFACES COPLANAIRES AU MEME Z SE BATTENT POUR CHAQUE PIXEL. Le sol
    du site et les pistes suivent tous deux le MNT : la ou ils se recouvrent
    ils sont a la meme altitude, et le moteur choisit l'un ou l'autre sans
    regle. Mesure du 03/10/2026 sur Saint-Aubin-sur-Loire : 4 918 m2 de
    recouvrement, soit 58 % de la piste. Le chef de projet a vu une piste
    « qui n'a pas une forme de piste et n'est meme pas continue », et du brun
    qui ressortait par plaques au milieu de la grave.

    Ni le materiau ni l'ordre de montage n'y peuvent rien : il faut que les
    deux surfaces ne se recouvrent plus.
    """
    from shapely.ops import unary_union
    if emprise is None or emprise.is_empty:
        return emprise
    durs = [d for d in (durs or []) if d is not None and not d.is_empty]
    if not durs:
        return emprise
    reste = emprise.difference(unary_union(durs).buffer(jeu))
    return reste if not reste.is_empty else emprise


def sol_du_site(scn, sol_abs, marge=6.0, verbose=True, durs=None):
    """Sol OPAQUE sous la NAPPE, et pas sur toute l'emprise.

    A QUOI IL SERT, ET DONC JUSQU'OU IL DOIT ALLER. Sa seule raison d'etre est
    de boucher ce qui, sinon, laisserait passer la photo : les jeux entre
    tables, qui se superposent d'une rangee a l'autre — elles ont toutes la
    meme phase — et font paraitre les panneaux translucides. Mesure a Gannay :
    39 % des pixels rendus avaient un alpha entre 0,05 et 0,95.

    Il n'a donc besoin de couvrir que l'emprise des TABLES, elargie de quelques
    metres. Etendu a toute l'enceinte, il pose au premier plan une grande
    surface lisse d'une seule teinte, que l'oeil lit comme une piste ou une
    plateforme — c'est ce qu'a vu le chef de projet sur PM4 de Saint-Cyr, ou le
    point de vue est a quatre metres de la cloture et ou l'enceinte occupe la
    moitie basse du cadre.

    Ni la teinte ni le grain n'y changent rien : le defaut n'est pas dans le
    materiau mais dans l'ETENDUE. Un sol qui s'arrete sous les tables laisse le
    premier plan a la photo, qui montre deja le couvert reel.

    L'emprise est l'enveloppe convexe des tables, dilatee de `marge`, puis
    RECOUPEE PAR LA CLOTURE : le sol du site ne deborde jamais de son site.
    """
    from shapely.geometry import MultiPoint, Polygon
    from shapely.ops import triangulate as _trianguler

    if not scn.tables:
        return None
    coins = [(float(p[0]), float(p[1])) for t in scn.tables for p in t.q]
    emprise = MultiPoint(coins).convex_hull.buffer(marge)
    lignes = scn.lignes.get("cloture") or []
    if lignes:
        cl = Polygon([(float(a), float(b)) for a, b in lignes[0]["pts"]])
        if cl.is_valid and cl.area > 0:
            emprise = emprise.intersection(cl)
    emprise = decouper_sol(emprise, durs)
    if emprise.is_empty:
        return None

    bloc = {"v": [], "f": []}
    for tri in _trianguler(emprise):
        # `triangulate` travaille sur l'enveloppe convexe : les triangles qui
        # sortent de l'emprise sont ecartes, sinon le sol deborde.
        if not emprise.contains(tri.centroid):
            continue
        n0 = len(bloc["v"])
        for x, y in list(tri.exterior.coords)[:3]:
            bloc["v"].append([float(x), float(y), sol_abs(x, y)])
        bloc["f"].append([n0, n0 + 1, n0 + 2])
    if verbose:
        print(f"  sol du site    {len(bloc['v']):6d} sommets, "
              f"{len(bloc['f']):6d} faces  ({emprise.area / 10000:.2f} ha, "
              f"emprise des tables + {marge:.0f} m)")
    return bloc if bloc["f"] else None


def capteur_ombre(sol_rel, rayon=RAYON_SOL, pas=PAS_SOL, jeu=JEU_CAPTEUR,
                  trous=None):
    """Nappe de terrain qui ne sert qu'a recevoir les ombres.

    ⚠️ ELLE EST PERCEE SOUS LES SURFACES DURES, ET C'EST LA VRAIE REPONSE. Le
    capteur et la grave sont deux nappes quasi paralleles a quelques
    centimetres : en visee rasante le moteur ne les departage plus, et le
    capteur — qui est transparent — efface la piste. On l'a d'abord ENFONCE de
    20 cm, ce qui marchait, mais deplacait toutes les ombres portees sur le sol
    de la photo : 0,20 m sous un soleil a 21,7 deg, c'est 0,50 m de decalage
    lateral, une vingtaine de pixels a trente metres, et le chef de projet a vu
    le local technique « leviter », son ombre decollee de son pied.

    On ne les separe donc plus en hauteur mais en PLAN : la ou il y a une
    surface dure, le capteur n'existe pas, et c'est la grave elle-meme qui
    recoit l'ombre — a sa vraie altitude. `jeu` retombe a quelques centimetres,
    de quoi ecarter les deux nappes la ou elles se jouxtent encore.
    """
    sol = {"v": [], "f": []}
    n = int(rayon / pas)

    def z(x, y):
        return sol_rel(x, y) - jeu

    for i in range(-n, n):
        for j in range(-n, n):
            x0, y0 = i * pas, j * pas
            x1, y1 = x0 + pas, y0 + pas
            if math.hypot(x0, y0) > rayon:
                continue
            if trous is not None and trous.intersects(
                    __import__("shapely").geometry.box(x0, y0, x1, y1)):
                continue
            sol["f"].append(_quad(sol["v"],
                                  [x0, y0, z(x0, y0)], [x1, y0, z(x1, y0)],
                                  [x1, y1, z(x1, y1)], [x0, y1, z(x0, y1)]))
    return sol


# ----------------------------------------------------------------------- haies
# Les 19 dossiers HOCH ne dessinent AUCUNE haie plantee dans leurs
# photomontages — verifie sur les 35 paires avant/apres. Il n'y a donc rien a
# copier, comme pour les locaux techniques. Ce qui fait lire une haie a 100 ou
# 400 m, ce n'est ni la feuille ni la branche, c'est :
#   - une CIME DECHIQUETEE : un volume extrude lisse se lit comme un objet en
#     forme de haie, pas comme une haie ;
#   - de fortes variations de valeur par touffes ;
#   - une silhouette qui laisse passer le ciel par endroits ;
#   - et surtout la TEINTE DE LA VEGETATION DE LA PHOTO, pas une couleur
#     choisie : c'est elle qui porte la lumiere et la saison du cliche.
PROFIL_HAIE = ((0.50, 0.00), (0.52, 0.22), (0.50, 0.44), (0.45, 0.64),
               (0.37, 0.80), (0.24, 0.93), (0.0, 1.0))


def geometrie_haie(scn, sol_abs, E0, N0, hauteur=2.0, largeur=1.5,
                   dmax=400.0, pas=0.35, graine=11, cartes=None,
                   densite=52.0, coeur=0.58, bois=None, espacement=1.05,
                   pied_coeur=0.09):
    """Haies du plan, en volume extrude a cime irreguliere.

    UV en metres : u le long de la haie, v l'abscisse du profil depuis le sol.
    Le materiau s'en sert pour eclaircir et trouer la cime.
    """
    rng = np.random.default_rng(graine)
    haie = {"v": [], "f": [], "uv": []}
    for c in scn.lignes.get("haie", []):
        pts = [np.array(p, float) for p in c["pts"]]
        # reechantillonnage a pas constant le long de la polyligne
        chemin, reste = [], 0.0
        for i in range(len(pts) - 1):
            a, b = pts[i], pts[i + 1]
            L = float(np.linalg.norm(b - a))
            if L < 1e-6:
                continue
            d = (b - a) / L
            s = reste
            while s < L:
                chemin.append((a + d * s, d))
                s += pas
            reste = s - L
        if len(chemin) < 2:
            continue
        # Cime bruitee. Les ECHELLES sont en METRES, pas en nombre de sections :
        # une periode de 5 sections faisait des bosses de 2,75 m, ce qui donne
        # un rocher. Une haie ondule lentement sur 8 a 20 m, et se herisse
        # finement tous les 0,6 a 1,2 m.
        n = len(chemin)
        s_m = np.arange(n) * pas
        h = np.ones(n)
        # BRUIT INTERPOLE, pas des sinusoides : une somme de sinus se repete et
        # donne un peigne regulier, qu'on reconnait immediatement pour du calcul.
        # Ici, des valeurs tirees au sort tous les `periode_m` metres, reliees
        # par une interpolation douce — donc irregulier a toutes les echelles.
        for periode_m, amp in ((0.8, 0.075), (2.4, 0.070), (9.0, 0.085), (24.0, 0.06)):
            noeuds = int(max(2, s_m[-1] / periode_m + 2))
            val = rng.normal(0, 1.0, noeuds)
            x = np.linspace(0, s_m[-1] if s_m[-1] > 0 else 1.0, noeuds)
            u = np.interp(s_m, x, val)
            # lissage en cosinus : evite les cassures aux noeuds.
            # Le noyau est BORNE par la longueur du brin : `np.convolve` en
            # mode "same" rend max(len(signal), len(noyau)) points, donc un
            # noyau plus long que le brin faisait echouer l'addition. Cela ne
            # se voyait pas a Sarnois, ou la haie fait 388 m d'un tenant ;
            # cela creve des qu'on la coupe en troncons de quelques metres.
            k = max(1, min(int(periode_m / pas / 3), (n - 1) // 2))
            noyau = np.hanning(2 * k + 1); noyau /= noyau.sum()
            h += amp * np.convolve(u, noyau, mode="same")
        h = np.clip(h, 0.55, 1.45)
        # DENSITE variable le long de la haie. Un semis uniforme rend un
        # crepi : un feuillage reel fait des masses denses et des trouees, a
        # l'echelle du metre. Meme procede que la cime.
        dens = np.ones(n)
        for periode_m, amp in ((1.4, 0.35), (4.5, 0.30), (13.0, 0.22)):
            noeuds = int(max(2, s_m[-1] / periode_m + 2))
            val = rng.normal(0, 1.0, noeuds)
            x = np.linspace(0, s_m[-1] if s_m[-1] > 0 else 1.0, noeuds)
            k = max(1, min(int(periode_m / pas / 3), (n - 1) // 2))
            noyau = np.hanning(2 * k + 1); noyau /= noyau.sum()
            dens += amp * np.convolve(np.interp(s_m, x, val), noyau, mode="same")
        dens = np.clip(dens, 0.15, 1.9)

        def section(k):
            q, d = chemin[k]
            lat = np.array([-d[1], d[0]])
            zs = sol_abs(q[0], q[1])
            out = []
            # Le coeur est fortement RETREci quand on seme des cartes : il ne
            # sert plus qu'a boucher la vue au travers. A 0,82 il englobait les
            # tiges plantees a +/- 0,45 de la largeur et les rendait invisibles ;
            # a 0,58 ce n'est plus qu'une echine derriere elles.
            r = coeur if cartes is not None else 1.0
            # Le coeur DEMARRE au-dessus du sol quand il y a des cartes : sinon
            # il forme, vu de cote, un mur continu sur toute la longueur, et les
            # tiges plantees devant lui s'y perdent faute de contraste. En le
            # relevant, elles se detachent sur le fond, comme au pied d'une
            # vraie haie encore jeune.
            v0 = pied_coeur if cartes is not None else 0.0
            for cote in (1, -1):
                for u, v in (PROFIL_HAIE if cote > 0 else PROFIL_HAIE[::-1]):
                    p = q + lat * (cote * u * largeur * r)
                    vv = v0 + v * (1.0 - v0)
                    out.append([p[0], p[1], zs + vv * hauteur * h[k] * r + v0 * 0.0])
            return out

        prec = None
        s_cum = 0.0
        for k in range(n):
            q, _ = chemin[k]
            if math.hypot(q[0] - E0, q[1] - N0) > dmax:
                prec = None
                s_cum += pas
                continue
            cur = section(k)
            if cartes is not None and k % max(1, int(0.40 / pas)) == 0:
                _semer_cartes(cartes, chemin[k], h[k], hauteur, largeur,
                              sol_abs, rng, densite * dens[k])
            if bois is not None and k % max(1, int(espacement / pas)) == 0:
                qq, dd = chemin[k]
                _plant(bois, qq, dd, sol_abs(qq[0], qq[1]), hauteur * h[k],
                       largeur, rng, baliveau=(rng.random() < 0.16),
                       cartes=cartes)
            if prec is not None:
                for j in range(len(cur) - 1):
                    haie["f"].append(_quad(haie["v"], prec[j], cur[j],
                                           cur[j + 1], prec[j + 1]))
                    vj = j / (len(cur) - 1)
                    vj1 = (j + 1) / (len(cur) - 1)
                    tj = 1.0 - abs(2 * vj - 1.0)       # 0 au sol, 1 a la cime
                    tj1 = 1.0 - abs(2 * vj1 - 1.0)
                    haie["uv"] += [[s_cum - pas, tj], [s_cum, tj],
                                   [s_cum, tj1], [s_cum - pas, tj1]]
            prec = cur
            s_cum += pas
    return haie


def _fut(bloc, a, b, r0, r1, n=5):
    """Fut effile entre deux points 3D, en prisme a `n` faces.

    Cinq faces suffisent : un tronc de haie fait 4 a 9 cm a 300 m, soit moins
    d'un demi-pixel de large. Ce qui compte est qu'il soit LA, pas qu'il soit rond.
    """
    a = np.asarray(a, float); b = np.asarray(b, float)
    axe = b - a
    L = float(np.linalg.norm(axe))
    if L < 1e-4:
        return
    axe /= L
    ref = np.array([0.0, 0.0, 1.0]) if abs(axe[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    e1 = np.cross(axe, ref); e1 /= np.linalg.norm(e1) or 1.0
    e2 = np.cross(axe, e1)
    for k in range(n):
        t0 = 2 * math.pi * k / n
        t1 = 2 * math.pi * (k + 1) / n
        p0 = e1 * math.cos(t0) + e2 * math.sin(t0)
        p1 = e1 * math.cos(t1) + e2 * math.sin(t1)
        bloc["f"].append(_quad(bloc["v"], list(a + p0 * r0), list(a + p1 * r0),
                               list(b + p1 * r1), list(b + p0 * r1)))


def _plant(bloc, q, d, zs, htot, largeur, rng, baliveau=False, cartes=None):
    """Un plant : une tige montante, ses charpentieres, et sa cime s'il s'agit
    d'un baliveau.

    Une haie champetre se plante en deux ou trois rangs decales, tous les metre
    environ. Un semis strictement regulier donne une PALISSADE, qu'on reconnait
    au premier coup d'oeil : il faut du jeu sur l'abscisse comme sur le rang.

    Un BALIVEAU est un petit arbre, pas une perche : sans couronne il rend un
    piquet mort au-dessus de la haie, et l'ensemble se lit comme un melange de
    haie basse et d'arbres morts sur tige.
    """
    lat = np.array([-d[1], d[0]])
    # jeu le long de la haie ET en travers : deux a trois rangs decales
    base = (q + d * rng.normal(0, 0.38)
            + lat * (rng.choice([-0.62, 0.0, 0.62]) + rng.normal(0, 0.24))
            * largeur * 0.5 + rng.normal(0, 0.05, 2))
    hf = htot * (rng.uniform(1.02, 1.22) if baliveau else rng.uniform(0.52, 0.78))
    r0 = (0.055 if baliveau else 0.028) * rng.uniform(0.75, 1.3)
    pied = np.array([base[0], base[1], zs - 0.05])

    # FUT EN PLUSIEURS TRONCONS, legerement devies. Un fut rigoureusement
    # rectiligne se lit comme un tuteur : c'etait le defaut des baliveaux, qui
    # montaient au-dessus de la haie comme des perches de chantier. Un tronc
    # reel serpente de quelques centimetres par metre.
    nseg = 5 if baliveau else 2
    derive = np.array([rng.normal(0, 0.10), rng.normal(0, 0.10)]) * hf / 3.0
    noeuds = [pied]
    for i in range(1, nseg + 1):
        t = i / nseg
        noeuds.append(np.array([
            base[0] + derive[0] * t + rng.normal(0, 0.030 * hf * t),
            base[1] + derive[1] * t + rng.normal(0, 0.030 * hf * t),
            zs + hf * t]))
    for i in range(nseg):
        _fut(bloc, noeuds[i], noeuds[i + 1],
             r0 * (1.0 - 0.60 * i / nseg), r0 * (1.0 - 0.60 * (i + 1) / nseg))
    sommet = noeuds[-1]

    def sur_fut(s):
        """Point du fut a l'abscisse relative `s`, en suivant ses troncons."""
        x = min(max(s, 0.0), 1.0) * nseg
        i = min(int(x), nseg - 1)
        return noeuds[i] + (noeuds[i + 1] - noeuds[i]) * (x - i)

    # charpentieres : elles partent du tiers superieur et s'ecartent, puis
    # se REDIVISENT. Une branche unique et droite reste un baton ; c'est la
    # bifurcation qui fait lire un arbre, meme a quelques pixels.
    # PORTEE des branches. Une charpentiere qui depasse l'enveloppe du
    # feuillage ne se lit pas comme une branche mais comme une RAYURE sur le
    # ciel : c'est ce qu'on voyait en haut a droite de la planche, ou une
    # secondaire filait a 3,9 m du tronc pour une couronne de 1,4 m de rayon.
    # On la borne donc au rayon de couronne pour un baliveau, et a la demi-
    # largeur de haie pour les autres.
    portee = hf * 0.26 if baliveau else min(hf * 0.26, largeur * 0.75)
    for _ in range(rng.integers(3, 6)):
        s = rng.uniform(0.42, 0.88)
        dep = sur_fut(s)
        ecart = np.array([rng.normal(0, 1.0), rng.normal(0, 1.0),
                          rng.uniform(0.5, 1.4)])
        ecart /= np.linalg.norm(ecart) or 1.0
        lg = portee * rng.uniform(0.45, 1.0)
        bout = dep + ecart * lg
        ra = r0 * 0.55 * (1 - s * 0.4)
        _fut(bloc, dep, bout, ra, ra * 0.38, n=4)
        for _ in range(rng.integers(1, 4)):
            e2 = ecart + np.array([rng.normal(0, 0.8), rng.normal(0, 0.8),
                                   rng.uniform(-0.1, 0.7)])
            e2 /= np.linalg.norm(e2) or 1.0
            d2 = dep + ecart * lg * rng.uniform(0.55, 0.90)
            _fut(bloc, d2, d2 + e2 * lg * rng.uniform(0.25, 0.45),
                 ra * 0.42, ra * 0.14, n=4)

    if baliveau and cartes is not None:
        # COURONNE. Une centaine de cartes reparties dans une sphere de 90 cm
        # donnait des pois isoles sur le ciel — c'est ce qu'on voyait sur la
        # planche a 17 m. Une couronne reelle est un AMAS DE MASSES, chacune
        # portee par une charpentiere et assez dense pour boucher le ciel.
        ray = hf * rng.uniform(0.20, 0.30)
        centre = sur_fut(rng.uniform(0.68, 0.80))
        for _ in range(int(rng.integers(3, 7))):
            o = rng.normal(0, 1.0, 3) * np.array([ray * 0.55, ray * 0.55, ray * 0.40])
            cm = centre + o
            rm = ray * rng.uniform(0.42, 0.70)
            for _ in range(int(rng.integers(110, 190))):
                u = rng.normal(0, 1.0, 3)
                u /= np.linalg.norm(u) or 1.0
                c = cm + u * rm * rng.uniform(0.25, 1.0) * np.array([1.0, 1.0, 0.78])
                _carte(cartes, c, rng, rng.uniform(0.09, 0.19))


ATLAS_METRES = 0.40
"""Cote reel de la planche de feuilles, en metres.

`textures/feuilles_touffe_*` couvre 40 x 40 cm et porte des feuilles de 12 cm,
soit 30 % de son cote. Une carte lit la planche ENTIERE : sa demi-taille fixe
donc la taille de feuille, a 0,30 x 2 x taille. La fourchette ci-dessous rend
des feuilles de 5 a 12 cm, ce qui est la dispersion d'une haie reelle.

Le materiau n'a pas besoin de ce nombre : les UV valent 0..1 par carte dans les
deux motifs, calcule comme photographie. Il est ici pour documenter d'ou sort
la fourchette de `_semer_cartes`.
"""


def _carte(bloc, c, rng, taille, n_biais=None):
    """Une carte de feuillage isolee, orientee au hasard autour de `c`.

    `taille` est la DEMI-taille : la carte mesure 2 x taille de cote. C'est le
    piege qui a fait rendre des feuilles de 46 cm — une carte a 0,20 fait
    40 cm de large, pas 20.

    Ses UV vont de 0 a 1, au besoin en miroir horizontal. Le materiau y trace
    une touffe a folioles, ou y lit la planche photographique entiere.
    """
    n = n_biais if n_biais is not None else rng.normal(0, 1.0, 3)
    n = np.asarray(n, float) + rng.normal(0, 0.45, 3)
    n /= np.linalg.norm(n) or 1.0
    ref = np.array([0.0, 0.0, 1.0]) if abs(n[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    e1 = np.cross(n, ref); e1 /= np.linalg.norm(e1) or 1.0
    e2 = np.cross(n, e1)
    # tour complet, et non un demi : une feuille pointe en bas ne se lit pas
    # comme la meme retournee, contrairement a une touffe calculee.
    a = rng.uniform(0, 2 * math.pi)
    f1 = e1 * math.cos(a) + e2 * math.sin(a)
    f2 = -e1 * math.sin(a) + e2 * math.cos(a)
    p = [c + f1 * taille * i + f2 * taille * j * rng.uniform(0.90, 1.10)
         for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    bloc["f"].append(_quad(bloc["v"], *[list(x) for x in p]))
    if rng.random() < 0.5:                       # miroir horizontal
        bloc["uv"] += [[1.0, 0.0], [0.0, 0.0], [0.0, 1.0], [1.0, 1.0]]
    else:
        bloc["uv"] += [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]


def _semer_cartes(bloc, etape, hk, hauteur, largeur, sol_abs, rng, densite):
    """Cartes de feuillage instanciees sur l'enveloppe de la haie.

    C'est LA difference entre un volume texture et un feuillage. Une carte est
    un petit quad oriente au hasard, porteur d'un alpha en touffe : la
    silhouette est alors reellement decoupee, les cartes s'ombrent entre elles
    et la lumiere passe entre elles. Blender ne demandait que cela ; le volume
    lisse d'avant ne lui laissait rien a rendre.
    """
    q, d = etape
    lat = np.array([-d[1], d[0]])
    zs = sol_abs(q[0], q[1])
    hh = hauteur * hk
    nb = max(1, int(densite))
    for _ in range(nb):
        # tirage sur l'enveloppe : hauteur biaisee vers le haut (la ou le
        # feuillage est dense), et un cote au hasard
        # on degage le pied : sans cela le feuillage descend jusqu'au sol
        # et masque les tiges qu'on vient de planter.
        # Une haie champetre a maturite est DENSE des 30 a 50 cm : degager
        # 80 cm de tiges nues en faisait une haie conduite en cepee, pas une
        # haie de protection. On ne degage plus que le tout premier pied,
        # et les tiges se devinent entre les cartes.
        tv = 0.08 + 0.92 * rng.beta(1.7, 1.25)
        cote = 1.0 if rng.random() < 0.5 else -1.0
        u = np.interp(tv, [p[1] for p in PROFIL_HAIE], [p[0] for p in PROFIL_HAIE])
        base = q + lat * (cote * u * largeur * rng.uniform(0.92, 1.22))
        z = zs + tv * hh
        c = np.array([base[0], base[1], z])
        c[:2] += rng.normal(0, 0.10, 2)
        # TAILLE : c'est une DEMI-taille, la carte mesure le double. Le piege a
        # coute un rendu de feuilles de 46 cm.
        #
        # Elle ne depend PAS de la hauteur de la haie : une feuille de charme
        # mesure 12 cm sur un plant de 1 m comme sur un baliveau de 5 m. Le
        # facteur en `hauteur / 2` d'avant gonflait les cartes sur la planche a
        # maturite, et le feuillage y lisait en erable de parc.
        taille = rng.uniform(0.09, 0.20)
        # orientation biaisee vers l'exterieur de la haie, puis `_carte` pose
        # le quad. UNE SEULE fabrique de carte, ici comme pour les couronnes de
        # baliveaux : deux copies finiraient par diverger.
        _carte(bloc, c, rng, taille,
               n_biais=[lat[0] * cote, lat[1] * cote, rng.uniform(-0.35, 0.75)])


def couleur_vegetation(chemin_photo, horizon_v):
    """Teinte de la vegetation DE LA PHOTO, lue juste au-dessus de l'horizon.

    C'est la ligne d'arbres du cliche : meme lumiere, meme saison, meme
    exposition. Une couleur choisie a la main ne peut pas s'y substituer.
    """
    from PIL import Image
    a = np.array(Image.open(chemin_photo).convert("RGB")).astype(float)
    v0 = int(max(0, horizon_v - 60))
    v1 = int(min(a.shape[0], horizon_v + 6))
    bande = a[v0:v1].reshape(-1, 3)
    # On garde la vegetation SOMBRE : les clairs de la bande sont du ciel
    # entre les branches et des cimes en pleine lumiere, qui tirent la
    # mediane vers un beige de paille.
    vert = (bande[:, 1] > bande[:, 2] + 4) & (bande[:, 1] > 25)
    if vert.sum() < 200:
        return [86, 94, 66]
    v = bande[vert]
    lim = np.percentile(v.mean(axis=1), 55)
    v = v[v.mean(axis=1) <= lim]
    return [float(x) for x in np.median(v, axis=0)]


# ------------------------------------------------------------------ moutons
#: Brebis de race rustique, debout, tete baissee. Longueur museau-queue,
#: hauteur au garrot, largeur. Ordres de grandeur, pas une morphologie.
#: Les cotes vivent desormais dans `mouton.py`, avec la peau qu'elles decrivent.
#: On garde ici l'encombrement, qui sert a espacer les betes dans la pature.
MOUTON_L, MOUTON_H, MOUTON_l = 1.25, 0.78, 0.40

#: Ecart minimal entre deux betes, et retrait du bord de l'enceinte.
MOUTON_ECART, MOUTON_RETRAIT = 3.0, 4.0

#: Distance, en metres, a laquelle une position vaut moitie moins qu'au pied de
#: l'objectif. ⚠️ UN TIRAGE UNIFORME SUR UNE GRANDE PATURE NE MET RIEN AU
#: PREMIER PLAN. Sur Saint-Aubin la pature libre monte a 1,4 m de l'oeil, et la
#: bete la plus proche est sortie a 43 m — par pur hasard de surface. Or une
#: bete lointaine ne remplit plus son office : elle est la pour DONNER
#: L'ECHELLE des tables, et a cinq pixels elle ne la donne plus.
BIAIS_PROXIMITE = 40.0

#: Part des betes qui relevent la tete. Un troupeau entier tete baissee fait
#: decor ; un tiers de tetes hautes suffit a le rendre vivant.
MOUTON_PART_TETE_HAUTE = 0.35


#: Bornes du pas de polygonisation d'une brebis, en metres. ⚠️ EN DESSOUS ON
#: PAIE POUR DES TRIANGLES SOUS LE PIXEL — a 2 cm, trente betes pesent 381 000
#: faces et une trentaine de megaoctets de JSON dans un dossier OneDrive. AU
#: DESSUS DE 4,5 cm LES OREILLES DISPARAISSENT : mesure du 03/10/2026, leur
#: envergure tombe de 0,37 a 0,15 m entre 40 et 55 mm de pas, et avec elles le
#: signe qui nomme l'animal a quinze pixels.
PAS_MOUTON_MIN, PAS_MOUTON_MAX = 0.015, 0.045

#: Cotes d'un triangle visees, en pixels, sur la bete la plus proche. ⚠️ VISER
#: LE PIXEL EST UN GASPILLAGE : a un triangle par pixel, trente betes a cinq
#: metres pesent un MILLION de faces. Ce qui se lit d'un animal a cette taille
#: est sa SILHOUETTE, et trois pixels suffisent a la porter.
PIXELS_PAR_TRIANGLE = 3.0


def _pas_utile(distance, f_px):
    """Pas de grille tel qu'un triangle fasse environ un pixel sur la bete la
    plus proche. Sans focale connue, on prend le pas le plus grossier utile."""
    if not f_px or not distance:
        return PAS_MOUTON_MAX
    return float(np.clip(PIXELS_PAR_TRIANGLE * distance / float(f_px),
                         PAS_MOUTON_MIN, PAS_MOUTON_MAX))


def _peaux(pas, graine=0):
    """Les deux peaux de reference, en coordonnees locales : broute, tete haute.

    ⚠️ ON NE CONSTRUIT PAS TRENTE FOIS LE MEME ANIMAL. Polygoniser un champ de
    distance coute une seconde ; trente betes couteraient une demi-minute pour
    rendre trente fois la meme chose. On en fait DEUX, qu'on place ensuite par
    rotation et translation — ce qui a aussi le merite de garder le maillage
    identique d'une bete a l'autre, donc comparable.
    """
    import mouton as MO
    return {b: MO.maillage(b, pas=pas) for b in (True, False)}


def geometrie_moutons(scn, sol_abs, E0, N0, dmax=400.0, nombre=14, graine=19,
                      f_px=None):
    """Des brebis a l'echelle, posees dans l'inter-rang.

    ⚠️ CE N'EST PAS UN ORNEMENT, C'EST UNE ECHELLE. Sur une centrale
    agri-compatible en pature ovine, rien ne dit mieux la taille d'une table
    qu'un animal connu de tous, pose a cote. Une legende ne le fait pas, et une
    silhouette humaine fait « rendu d'agence » ; le mouton est l'echelle du
    site lui-meme. Demande du chef de projet le 03/10/2026.

    Elles paissent l'INTER-RANG, jamais sous les modules — on les y verrait a
    peine — ni sur les surfaces dures, qui ne se paturent pas. Faute d'enceinte
    on ne monte rien : sans elle on ne sait pas ou est la pature.
    """
    from shapely.geometry import MultiPoint, Point, Polygon
    from shapely.ops import unary_union

    lignes = scn.lignes.get("cloture") if hasattr(scn, "lignes") else None
    if not lignes or not getattr(scn, "tables", None):
        return None
    cl = Polygon([(float(a), float(b)) for a, b, *_ in lignes[0]["pts"]]).buffer(0)
    if not cl.is_valid or cl.area <= 0:
        return None
    pature = cl.buffer(-MOUTON_RETRAIT)
    sous_tables = unary_union([Polygon([(float(p[0]), float(p[1])) for p in t.q])
                               .buffer(0.6) for t in scn.tables])
    import ouvrages_techniques as _OT
    dur = unary_union(_OT._polygones_durs(scn, E0, N0, dmax) or [])
    libre = pature.difference(sous_tables).difference(dur.buffer(1.0))
    if libre.is_empty:
        return None

    import mouton as MO

    rng = np.random.default_rng(graine)
    x0, y0, x1, y1 = libre.bounds
    blocs = {"laine": {"v": [], "f": []}, "tete": {"v": [], "f": []}}
    poses = []
    for _ in range(nombre * 400):
        if len(poses) >= nombre:
            break
        p = Point(rng.uniform(x0, x1), rng.uniform(y0, y1))
        if not libre.contains(p):
            continue
        if math.hypot(p.x - E0, p.y - N0) > dmax:
            continue
        if any(math.hypot(p.x - q[0], p.y - q[1]) < MOUTON_ECART for q in poses):
            continue
        # on prefere le premier plan, sans y entasser tout le troupeau
        dist = math.hypot(p.x - E0, p.y - N0)
        if rng.random() > 1.0 / (1.0 + (dist / BIAIS_PROXIMITE) ** 2):
            continue
        poses.append((p.x, p.y, bool(rng.random() > MOUTON_PART_TETE_HAUTE),
                      rng.uniform(0, 2 * math.pi)))
    if not poses:
        return None
    # ⚠️ LE PAS SE CHOISIT UNE FOIS LES BETES PLACEES, sur la plus proche :
    # c'est elle qui fixe la finesse necessaire, et elle seule.
    proche = min(math.hypot(x - E0, y - N0) for x, y, *_ in poses)
    peaux = _peaux(_pas_utile(proche, f_px))
    for p_x, p_y, broute, cap in poses:
        v, f_laine, f_tete = peaux[broute]
        w = np.round(MO.poser(v, p_x, p_y, float(sol_abs(p_x, p_y)), cap), 4).tolist()
        for nom, f in (("laine", f_laine), ("tete", f_tete)):
            b = blocs[nom]
            n0 = len(b["v"])
            b["v"].extend(w)
            b["f"].extend((f + n0).tolist())
    return blocs if blocs["laine"]["f"] else None


def _soleil_colore(soleil):
    """Ajoute au soleil de la pose la TEINTE de son faisceau direct.

    La couleur est calculee ici, en Python normal, et voyage dans la scene :
    `blender_rendu` tourne dans le Python de Blender et ne doit pas embarquer
    de modele atmospherique. Voir `preparer_vue.couleur_soleil`.
    """
    if not soleil or "elevation" not in soleil:
        return soleil
    from preparer_vue import couleur_soleil
    s = dict(soleil)
    s.setdefault("couleur", couleur_soleil(soleil["elevation"]))
    return s


def veut_sol_site(pose):
    """Dit si l'on monte le sol du site, ou si l'on laisse la photo.

    ⚠️ L'IMAGE EST DEJA EN HERBE. Instruction du chef de projet du 03/10/2026 :
    « on pourrait ne mettre aucune couleur au sol pour la partie pature, l'image
    est deja en herbe donc ce n'est pas utile, on peut se contenter de mettre
    juste la piste ». C'est juste chaque fois que le couvert ne change pas :
    une pature ovine reste de l'herbe, et la photo en montre une meilleure que
    tout materiau procedural.

    ⚠️ MAIS CE N'EST PAS LE DEFAUT. Le sol du site bouche aussi les jeux entre
    tables, qui se superposent d'une rangee a l'autre — elles ont toutes la
    meme phase — et font paraitre les panneaux translucides : 39 % des pixels
    rendus a Gannay avaient un alpha entre 0,05 et 0,95. Sur une vue rasante a
    travers plusieurs rangees, le retirer rouvre ce defaut. On le decide donc
    vue par vue, dans la pose.
    """
    return bool((pose or {}).get("sol_site", True))


def materiaux_scene(pose, herbe, haie):
    """Materiaux de la scene : ce que la photo mesure, puis ce que la pose impose.

    ⚠️ LA POSE PORTE LES REGLAGES CALES. L'export reconstruisait ce bloc a
    partir de la seule photo — couleur du sol, couleur de haie — et effacait ce
    que la pose y mettait. Un module cale sur les references repartait donc au
    defaut, SANS UN MOT. Constat du 03/10/2026 sur Saint-Aubin : la pose
    portait `module_base` a [38, 33, 20] et la scene est sortie au defaut
    [84, 74, 44].

    L'ordre est celui de la confiance : la photo donne ce qu'elle seule sait —
    la teinte du sol et du feuillage de CE cliche — et la pose prime sur tout,
    puisqu'elle est le lieu ou l'on ecrit un calage.
    """
    return dict({"herbe_rgb": herbe, "haie_rgb": haie},
                **((pose or {}).get("materiaux") or {}))


def exporter(num, sortie, pose=None, scn=None, dossier=None):
    """Exporte la scene d'une vue vers un JSON que Blender saura monter.

    `pose` et `scn` sont facultatifs et servent a sortir de Sarnois : le
    module y etait cloue par `DOSSIER` et `M.DXF`. Une `pose` peut etre un
    chemin ou un dictionnaire deja lu ; une `scn` vient de `lecture_dxf.lire`
    comme de `lecture_contrat.lire`, les deux rendant la meme `Scene`.
    """
    if pose is None:
        pose = DOSSIER / f"pose_PV{num}.json"
    # Le dossier de la POSE sert de racine a la photo : un chemin relatif dans
    # la pose se lit a cote d'elle, et non dans le dossier de Sarnois.
    if dossier is None:
        dossier = Path(pose).parent if not isinstance(pose, dict) else DOSSIER
    if not isinstance(pose, dict):
        pose = json.loads(Path(pose).read_text(encoding="utf-8"))
    if scn is None:
        scn = lecture_dxf.lire(M.DXF)
    # ⚠️ ET ON VERIFIE QUE CETTE SCENE EST BIEN CELLE DE LA POSE : le repli
    # ci-dessus est MUET, et monter Sarnois avec la camera d'un autre projet
    # bloque la machine une heure sans un mot. Voir `verifier_scene_et_pose`.
    verifier_scene_et_pose(scn, pose["est"], pose["nord"])

    # LA PHOTO DOIT FAIRE LA TAILLE QUE LA POSE ANNONCE. Sans ce controle,
    # une pose calee sur une image reduite mais pointant l'originale se lit
    # sans erreur : la focale et l'horizon sont alors rapportes a une autre
    # echelle, et tout ce qui echantillonne la photo — la teinte du sol, celle
    # de la haie — va chercher ses pixels au mauvais endroit. Constate a
    # Saint-Cyr : la couleur du sol a ete relevee dans le ciel.
    _photo = Path(dossier) / pose["photo"]
    _taille = Image.open(_photo).size
    if _taille != (pose["largeur"], pose["hauteur"]):
        raise ValueError(
            f"{_photo.name} fait {_taille[0]}x{_taille[1]} alors que la pose "
            f"annonce {pose['largeur']}x{pose['hauteur']}. La focale et "
            "l'horizon se rapportent a la taille declaree : lire l'une pour "
            "l'autre fausse tout sans rien signaler.")
    q = np.array([t.q for t in scn.tables])
    mnt = terrain.charger_mnt((q[:, :, 0].min(), q[:, :, 1].min(),
                               q[:, :, 0].max(), q[:, :, 1].max()), pas=5.0, marge=350.0)
    E0, N0 = pose["est"], pose["nord"]
    z0 = float(mnt.altitude(E0, N0))

    def sol_abs(X, Y):
        """Altitude NGF ABSOLUE.

        Les constructeurs travaillent tous en absolu ; c'est `local()` qui
        retranche l'origine, UNE SEULE FOIS. Melanger les deux avait envoye la
        cloture 192 m sous terre sans que rien ne le signale.
        """
        return float(mnt.altitude(X, Y))

    def sol_rel(x, y):
        """Altitude relative, pour la nappe deja exprimee en coordonnees locales."""
        return float(mnt.altitude(E0 + x, N0 + y)) - z0

    mod, met, cadre, longrines = geometrie_tables(
        scn, mnt, sol_abs, fondation=pose.get("fondation", "pieux"),
        structure=pose.get("structure", "monopieu"))
    cartes = {"v": [], "f": [], "uv": []}
    bois_haie = {"v": [], "f": []}
    # ⚠️ LA HAIE PAYSAGERE SE MONTE OU NE SE MONTE PAS, ET C'EST UNE DECISION.
    # Elle masque beaucoup : mesure du 09/10/2026 sur Boisne vue 9, rendue a
    # 2,00 m elle cache 68 % de la nappe. Une vue qui ne montre le parc que
    # derriere son ecran a maturite flatte le projet, et c'est ce qu'on
    # reproche a un montage. On fournit donc les deux etats, et la pose dit
    # lequel : `haie_paysagere: false` pour la vue sans ecran.
    haie = (geometrie_haie(scn, sol_abs, E0, N0,
                           hauteur=pose.get("hauteur_haie", M.HAUTEUR_HAIE),
                           cartes=cartes, bois=bois_haie)
            if pose.get("haie_paysagere", True) else None)
    if haie is None:
        print("  haie paysagere ECARTEE : la pose porte haie_paysagere=false")
    import ouvrages_techniques as OT
    portee = pose.get("portee_m") or portee_scene(scn, E0, N0)
    tech, ouvertures, registre = OT.ouvrages(scn, sol_abs, E0, N0,
                                             parametres=pose.get("parametres"),
                                             dmax=portee, f_px=pose.get("f_px"),
                                             portails_montes=pose.get(
                                                 "portails_montes", True))
    bois, grillage = geometrie_cloture(scn, sol_abs, E0, N0, dmax=portee,
                                       ouvertures=ouvertures)
    # ⚠️ LE CAPTEUR D'OMBRE DOIT COUVRIR TOUT CE QUI EST RENDU. Voir RAYON_SOL.
    # ⚠️ LE CAPTEUR EST PERCE SOUS LES SURFACES DURES : voir `capteur_ombre`.
    # Les polygones viennent en L93, le capteur travaille en local.
    from shapely.affinity import translate as _translate
    from shapely.ops import unary_union as _union
    _durs = OT._polygones_durs(scn, E0, N0, portee)
    _trous = (_translate(_union(_durs), xoff=-E0, yoff=-N0) if _durs else None)
    sol = capteur_ombre(sol_rel, rayon=max(RAYON_SOL, portee), trous=_trous)
    # ⚠️ LE SOL DU SITE NE DOIT PAS RECOUVRIR LES SURFACES DURES : coplanaires
    # et au meme z, elles se battent pour chaque pixel. Voir `decouper_sol`.
    herbe = (sol_du_site(scn, sol_abs,
                         durs=OT._polygones_durs(scn, E0, N0, portee))
             if veut_sol_site(pose) else None)
    # UNE ECHELLE, PAS UN ORNEMENT. Voir `geometrie_moutons`.
    moutons = (geometrie_moutons(scn, sol_abs, E0, N0, dmax=portee,
                                 nombre=int(pose.get("moutons", 0)),
                                 f_px=pose.get("f_px"))
               if pose.get("moutons") else None)
    # LES OUVRAGES TECHNIQUES FONT PARTIE DU RENDU, toujours. Ils manquaient
    # jusqu'au 23/09/2026 : le montage de Saint-Cyr montrait des poteaux la ou
    # le plan porte un portail a douze metres et une aire d'aspiration a un
    # degre de l'axe de visee.

    def local(bloc):
        bloc["v"] = [[v[0] - E0, v[1] - N0, v[2] - z0] for v in bloc["v"]]
        return bloc

    cam = Camera(pose["largeur"], pose["hauteur"], pose["azimut"], pose["tangage"],
                 pose.get("roulis", 0.0), 26.0, pose.get("hauteur_oeil", 1.60))
    cam.f_px = pose["f_px"]
    data = {
        "camera": {"largeur": cam.W, "hauteur": cam.H, "f_px": cam.f_px,
                   "position": [0.0, 0.0, cam.h],
                   "R": [[float(x) for x in ligne] for ligne in cam.R]},
        # Le registre voyage AVEC la scene : `conformite` doit pouvoir la
        # confronter au plan sans rejouer l'export.
        "registre": registre,
        "soleil": _soleil_colore(pose.get("soleil")),   # None sans date de photo
        "ciel": pose.get("ciel_rgb", [135, 156, 173]),
        # ⚠️ L'HEMISPHERE BAS N'ETAIT JAMAIS TRANSMIS : `blender_rendu` tombait
        # toujours sur son defaut [86,92,62], un sol VERT, alors que celui de
        # Saint-Aubin est un chaume a [105,87,67]. Un module, presque un
        # miroir, renvoie cet hemisphere-la.
        "sol_rgb": pose.get("sol_rgb", [86, 92, 62]),
        # PERSPECTIVE AERIENNE. Declaree a la pose, parce que la portee
        # d'extinction est une propriete du JOUR ou la photo a ete prise, et
        # qu'elle se mesure sur cette photo-la : prendre deux masses sombres de
        # meme nature a deux distances connues, et resoudre
        # portee = -d / ln(1 - (L_loin - L_proche) / (L_ciel - L_proche)),
        # ⚠️ AVEC DES LUMINANCES LINEARISEES. Le melange se fait en radiance,
        # pas en valeurs d'affichage : la meme mesure faite sur les octets de
        # l'image donne 1 742 m la ou le calcul juste donne 3 800 a 5 100 m sur
        # Saint-Cyr — un facteur trois, et un montage qui vire au gris.
        # On peut aussi declarer `visibilite_km`, la grandeur meteo courante :
        # portee = V / 3,912 (Koschmieder). Absente, il n'y a pas de brume.
        "brume": _brume(pose, _photo),
        # teinte du feuillage prise sur la photo elle-meme
        "materiaux": materiaux_scene(
            pose,
            herbe=couleur_du_sol(Path(dossier) / pose["photo"], pose["horizon"]),
            haie=couleur_vegetation(Path(dossier) / pose["photo"], pose["horizon"])),
        "objets": [
            # LE SOL D'ABORD, pour qu'il soit derriere tout le reste a la
            # lecture comme au rendu.
            *([{"materiau": "herbe", **local(herbe)}] if herbe else []),
            # LA FONDATION AVANT LA STRUCTURE : elle est au sol, et le reste
            # se dresse dessus.
            *([{"materiau": "longrine", **local(longrines)}]
              if longrines["f"] else []),
            {"materiau": "module", **local(mod)},
            {"materiau": "acier", **local(met)},
            {"materiau": "cadre", **local(cadre)},
            {"materiau": "bois", **local(bois)},
            {"materiau": "grillage", **local(grillage)},
            *([{"materiau": "laine", **local(moutons["laine"])},
               {"materiau": "tete_mouton", **local(moutons["tete"])}]
              if moutons else []),
            *([{"materiau": "haie", **local(haie)},
               {"materiau": "feuillage", **local(cartes)},
               {"materiau": "branche", **local(bois_haie)}] if haie else []),
            *[{"materiau": k, **local(v)} for k, v in sorted(tech.items())],
            {"materiau": "sol_ombre", **sol},
        ],
    }
    Path(sortie).write_text(json.dumps(data), encoding="utf-8")

    # CONFRONTATION AU PLAN, AVANT TOUT RENDU. Un rendu perspectif melange la
    # geometrie, la pose et l'occultation : quand il cloche, on ne sait pas
    # laquelle a lache, et l'on corrige a l'aveugle. Quatre allers-retours ont
    # ete perdus ainsi. Le controle, lui, dit ou regarder, et il ne se laisse
    # pas convaincre par une image qui a l'air correcte.
    import conformite
    for ligne in conformite.verifier(data, scn, E0, N0):
        print(f"  ! conformite au plan : {ligne}")
    for o in data["objets"]:
        print(f"  {o['materiau']:12s} {len(o['v']):7d} sommets, {len(o['f']):6d} faces")
    print(f"ecrit : {sortie}")
    return data


if __name__ == "__main__":
    num = sys.argv[1] if len(sys.argv) > 1 else "10"
    sortie = sys.argv[2] if len(sys.argv) > 2 else f"scene_PV{num}.json"
    exporter(num, sortie)
