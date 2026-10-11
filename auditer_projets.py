#!/usr/bin/env python3
"""Passe en revue un dossier de projets, avant d'en monter un seul.

CE QUE CET AUDIT SERT A EVITER
-------------------------------
Le pilote de Saint-Cyr a coûté quatre allers-retours et n'a rien livré, pour
une raison qu'un contrôle d'une seconde aurait donnée : les photos étaient
prises trop près. Et chaque plan apporte ses conventions — `VAL-PDL` doublant
`UNI_PDL`, une aire VRD lue comme un conteneur, des tables tantôt en blocs,
tantôt en polylignes 3D, tantôt en quatre segments. Chacune coûte un
aller-retour la première fois qu'on la rencontre, et rien la fois suivante.

Cet audit les fait toutes remonter **d'un coup**, sur tous les projets, avant
qu'on ait passé du temps sur aucun. Il ne rend rien, ne cale rien, n'écrit
rien : il lit et il dit.

CE QU'IL REGARDE
----------------
  - le PLAN : se lit-il, combien de tables, quelles couches ne sont mappées
    par rien, et le repère est-il bien du Lambert 93 ;
  - les POINTS DE VUE du rapport photo, passés au garde-fou de prise de vue ;
  - ce qui MANQUE : plan, rapport, tableau bilan.

⚠️ LE CONTRAT PASSE AVANT LE PLAN, et c'est le même audit. Un projet dont
l'entrée est le contrat de `generateur-dp` se lit par `lecture_contrat.lire`,
qui rend la même `Scene` qu'un DXF ; tout ce qui suit est commun. Tant que
l'audit ne savait lire qu'un DXF, deux projets sur contrat sortaient MUETS —
ni tables, ni catégories, ni tableau de verdicts — et l'export HelioScope resté
au dossier se faisait réclamer pour un lot 2 qui avait déjà tourné.

⚠️ LA FOCALE EST SUPPOSEE quand les photos elles-mêmes ne sont pas au dossier.
Le rapport ne porte que des vignettes. Un 26 mm équivalent sur un capteur 4:3
est le cas courant, et le critère décisif — la distance au premier ouvrage
visible — n'en dépend pas. Les pourcentages, eux, en dépendent : à vérifier
sur les photos d'origine avant de conclure sur une vue limite.

Usage :
    python auditer_projets.py projets
"""
import argparse
import io
import json
import re
import sys
import tempfile
import zipfile
from pathlib import Path

import numpy as np

import camera
import dossiers
import garde_prise_de_vue as G
import lecture_contrat
import lecture_dxf
import terrain

#: Taille et focale supposees quand la photo n'est pas au dossier.
LARGEUR_SUPPOSEE, HAUTEUR_SUPPOSEE, EQ35_SUPPOSEE = 4032, 3024, 26.0

#: Ce qui marque un export HelioScope brut : il n'est ni georeference, ni
#: nomme comme un plan PVcase. Il doit passer par `generateur-dp` (lot 2), qui
#: reconstitue le georeferencement par la resolution de l'entite IMAGE.
COUCHES_HELIOSCOPE = {"Modules", "Field_Segments"}

#: Ce qui, dans le COMMENTAIRE ou dans le NOM d'un point de vue, designe une
#: vue de PHOTOMONTAGE. Les autres servent aux pieces DP 7 et DP 8, ou une vue
#: rapprochee est normale : les recaler serait un faux signal.
#:
#: DEUX MOTIFS, PARCE QUE « phom » N'EST PAS UN PREFIXE DE « photomontage » :
#: le quatrieme caractere differe (pho-m contre pho-t). Releve du 11/10/2026
#: sur les dix rapports du dossier : cinq ecritures en circulation —
#: « Photomontage », « Photomontages », « PHOM », « Phom intermediaire »,
#: « phom lointain » —, et le seul motif « photomontage » n'en reconnaissait
#: que les deux premieres. Joux sortait donc sans aucune vue de photomontage
#: alors que ses trois premieres le sont, et Auzainvilliers en annoncait une
#: sur deux. Les deux motifs sont sans risque : sur 78 points de vue, ils ne
#: sortent nulle part ailleurs. « pho » seul, lui, releverait un fichier
#: nomme « photo 3.jpg ».
#:
#: ⚠️ ET DANS LE NOM, PAS SEULEMENT DANS LE COMMENTAIRE. Bray ne commente aucun
#: de ses trente-deux points : son operateur a mis l'usage dans le nom du
#: fichier (« DP 6 (PHOM) + DP 7 »). L'audit cherche la vue de photomontage, il
#: n'a pas a exiger ou l'usage est ecrit.
USAGES_PHOTOMONTAGE = ("phom", "photomontage")

#: Bornes du Lambert 93 metropolitain, pour reconnaitre un plan deja
#: georeference d'un export HelioScope en repere local.
L93_E = (99000.0, 1310000.0)
L93_N = (6000000.0, 7200000.0)


def _plans(dossier):
    """Chemins de DXF du projet, en extrayant ceux qui sont dans un zip."""
    out = [p for p in dossier.glob("*.dxf")]
    for z in dossier.glob("*.zip"):
        try:
            with zipfile.ZipFile(z) as arc:
                noms = [n for n in arc.namelist() if n.lower().endswith(".dxf")]
                if not noms:
                    continue
                tmp = Path(tempfile.mkdtemp(prefix="audit_"))
                for n in noms:
                    arc.extract(n, tmp)
                    out.append(tmp / n)
        except zipfile.BadZipFile:
            continue
    return out


def _contrat(dossier, c):
    """Le contrat du projet s'il y en a un seul, sinon None.

    `dossiers.contrat` leve dans les deux autres cas, parce que la chaine de
    montage doit s'arreter. L'audit, lui, continue : un projet sans contrat est
    le cas normal de ceux qui sont arrives par un DXF, et deux contrats
    cote a cote sont un constat a dire, pas une exception a lever.
    """
    trouves = dossiers.contrats_dans(dossier)
    if len(trouves) == 1:
        return trouves[0]
    if trouves:
        c["anomalies"].append(
            f"{len(trouves)} contrats sous le projet ("
            + ", ".join(d.relative_to(dossier).as_posix() for d in trouves)
            + ") : il faut trancher a la main lequel est le bon indice")
    return None


def _couches_hors_contrat(ctr):
    """Couches du contrat qu'aucune categorie ne prend, et que rien n'ecarte.

    Pendant exact des couches non mappees d'un DXF. Les `ECARTEES` de
    `lecture_contrat` sont, elles, un choix documente — les signaler ici serait
    le faux signal que cet audit sert justement a eviter.
    """
    return sorted(
        couche
        for couche in lecture_contrat.fiona.listlayers(ctr / "geometries.gpkg")
        if couche != "tables_pv"
        and couche not in lecture_contrat.CORRESPONDANCE
        and couche not in lecture_contrat.ECARTEES)


def _vues(dossier):
    """Points de vue VISIBLES du rapport photo, dans l'ordre de la carte."""
    for h in list(dossier.glob("*.html")) + list(dossier.glob("*.HTML")):
        s = io.open(h, encoding="utf-8", errors="replace").read()
        m = re.search(r'<script id="donnees-carte"[^>]*>(.*?)</script>', s, re.S)
        if not m:
            continue
        pts = json.loads(m.group(1)).get("points", [])
        vis = sorted((p for p in pts if not p.get("masque")),
                     key=lambda p: p.get("ordre", 0))
        return h.name, len(pts), vis
    return None, 0, []


def _repere(scn):
    """Dit si les tables sont en Lambert 93 metropolitain."""
    q = np.array([t.q for t in scn.tables])
    e, n = q[:, :, 0].mean(), q[:, :, 1].mean()
    return (L93_E[0] < e < L93_E[1]) and (L93_N[0] < n < L93_N[1]), e, n


def auditer(dossier, verbose=True):
    """Audite un projet. Rend un dictionnaire de constats."""
    dossier = Path(dossier)
    c = {"projet": dossier.name, "anomalies": []}

    # LE CONTRAT D'ABORD : c'est l'entree normale depuis que `generateur-dp`
    # l'ecrit, et le DXF qui traine a cote est souvent l'export brut dont il
    # est issu. Pas de verbose : l'audit imprime son propre resume, et le bloc
    # de `lecture_contrat` tomberait AVANT l'en-tete du projet.
    ctr = _contrat(dossier, c)
    scn, plans = None, []
    if ctr is not None:
        try:
            scn = lecture_contrat.lire(ctr, verbose=False)
            c["plan"] = ctr.relative_to(dossier).as_posix()
            c["non_mappees"] = _couches_hors_contrat(ctr)
        except Exception as e:                                # noqa: BLE001
            c["anomalies"].append(
                f"{ctr.name} : {type(e).__name__} {str(e)[:70]}")
    if scn is None:
        plans = _plans(dossier)
    for p in plans:
        try:
            scn = lecture_dxf.lire(p)
            c["plan"] = p.name
            break
        except Exception as e:                                # noqa: BLE001
            couches = {x.dxf.layer for x in lecture_dxf.ezdxf.readfile(p).modelspace()}
            if COUCHES_HELIOSCOPE <= couches:
                c["helioscope"] = p.name
                # ⚠️ PAS D'AVERTISSEMENT SI LE CONTRAT EST LA. Reclamer le lot 2
                # quand il a deja tourne est un aller-retour pour rien : c'est
                # le cas de Gannay et de Saint-Aubin, qui gardent leur export
                # d'origine a cote du contrat qui en est sorti.
                if ctr is None:
                    c["anomalies"].append(
                        f"{p.name} : export HelioScope brut (couches "
                        f"{', '.join(sorted(COUCHES_HELIOSCOPE))}). Il n'est pas "
                        f"georeference : il doit passer par le lot 2 de "
                        f"generateur-dp, qui ecrit le contrat, puis par "
                        f"lecture_contrat.")
            else:
                c["anomalies"].append(
                    f"{p.name} : {type(e).__name__} {str(e)[:70]}")
    if scn is None:
        return c

    c["tables"] = len(scn.tables)
    c["lignes"] = {k: len(v) for k, v in sorted(scn.lignes.items()) if v}
    l93, e, n = _repere(scn)
    c["lambert93"] = l93
    if not l93:
        c["anomalies"].append(
            f"plan hors Lambert 93 (centre {e:.0f}, {n:.0f}) : c'est un export "
            f"HelioScope en repere local, il faut passer par le contrat de "
            f"generateur-dp pour le georeferencer")

    d = lecture_dxf.ezdxf.readfile(plans[0]) if plans else None
    if d is not None:
        couches = {x.dxf.layer for x in d.modelspace()}
        c["non_mappees"] = sorted(
            l for l in couches
            if not lecture_dxf._categorie(l)
            and lecture_dxf.MOTIF_TABLES not in l
            and not l.startswith("-Topo") and l != "0")

    nom_html, total, vues = _vues(dossier)
    c["rapport"] = nom_html
    c["vues_total"], c["vues"] = total, []
    if vues and l93:
        f_px = camera.focale_px_depuis_exif(LARGEUR_SUPPOSEE,
                                            HAUTEUR_SUPPOSEE, EQ35_SUPPOSEE)[0]
        for i, v in enumerate(vues, 1):
            est, nord = (float(x) for x in terrain.l93(v["lon"], v["lat"]))
            cap = v.get("cap")
            try:
                r = G.evaluer(scn, est, nord, LARGEUR_SUPPOSEE, HAUTEUR_SUPPOSEE,
                              f_px, azimut=float(cap) if cap is not None else None,
                              sigma=G.SIGMA_RELEVE)
            except Exception as ex:                           # noqa: BLE001
                c["vues"].append({"n": i, "nom": v["nom"],
                                  "erreur": str(ex)[:60]})
                continue
            m = r.mesures
            com = (v.get("commentaire") or "").strip()
            c["vues"].append({
                "n": i, "nom": v["nom"], "commentaire": com,
                "phom": any(u in f"{v['nom']} {com}".lower()
                            for u in USAGES_PHOTOMONTAGE),
                "cap": cap, "cap_connu": r.cap_connu, "ok": r.exploitable,
                "d": m.get("distance_premier_ouvrage_visible_m"),
                "cloture_pct": m.get("part_ouvrage_proche_pct"),
                "cadre_pct": m.get("part_projet_dans_le_cadre_pct"),
                "motifs": r.motifs,
            })
    return c


def _col(x, gabarit, unite=""):
    """Une colonne du tableau, ou un tiret quand la mesure n'existe pas.

    ⚠️ UNE VUE QUI TOURNE LE DOS AU SITE N'A AUCUNE MESURE, et le tableau
    levait sur elle : pas de premier ouvrage, pas de part de cadre, le
    garde-fou rend son verdict seul. Ce n'est pas un defaut de la vue — un
    rapport photo en porte pour les autres pieces du dossier —, et le cap, lui,
    reste connu. Bray en compte plusieurs sur trente-deux : l'audit s'arretait
    a la deuxieme ligne du premier projet sur contrat.
    """
    return (f"{x:{gabarit}}{unite}" if x is not None
            else "-".rjust(len(f"{0.0:{gabarit}}") + len(unite)))


def imprimer(c):
    print(f"\n=== {c['projet']}")
    if "plan" in c:
        print(f"  plan : {c['plan']} | {c.get('tables', 0)} tables | "
              + ", ".join(f"{k}:{v}" for k, v in (c.get("lignes") or {}).items()))
    if c.get("non_mappees"):
        print(f"  couches non mappees : {', '.join(c['non_mappees'])}")
    if c.get("rapport"):
        print(f"  rapport : {c['rapport']} | {len(c['vues'])} vues visibles "
              f"sur {c['vues_total']}")
    for a in c["anomalies"]:
        print(f"  ! {a}")
    if c.get("vues"):
        print(f"    {'':2s} {'fichier':26s} {'usage':13s} {'cap':>5s} "
              f"{'d_vis':>7s} {'clot':>6s} {'cadre':>6s}  verdict")
    for v in c.get("vues", []):
        if "erreur" in v:
            print(f"    {v['n']:2d} {v['nom'][:26]:26s} {v['erreur']}")
            continue
        marque = ">>" if v["phom"] else "  "
        print(f" {marque} {v['n']:2d} {v['nom'][:26]:26s} {v['commentaire'][:13]:13s} "
              f"{_col(v['cap'], '5.0f')} {_col(v['d'], '7.1f')} "
              f"{_col(v['cloture_pct'], '5.1f', '%')} "
              f"{_col(v['cadre_pct'], '5.0f', '%')}  "
              f"{'OK' if v['ok'] else 'A REPRENDRE'}")
    phom = [v for v in c.get("vues", []) if v.get("phom")]
    if phom:
        bons = sum(1 for v in phom if v["ok"])
        print(f"    -> {len(phom)} vue(s) de photomontage, {bons} exploitable(s)")


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("dossier", nargs="?", default="projets")
    a = p.parse_args()
    racine = Path(a.dossier)
    if not racine.is_dir():
        print(f"{racine} n'est pas un dossier")
        return 1
    for d in sorted(x for x in racine.iterdir() if x.is_dir()):
        imprimer(auditer(d))
    return 0


if __name__ == "__main__":
    sys.exit(main())
