#!/usr/bin/env python3
"""Script execute DANS Blender : monte la scene exportee et rend une image.

Ne connait rien du photovoltaique : il recoit des maillages, des noms de
materiaux, une pose de camera et un eclairage, et rend un PNG a fond
transparent, pret a etre compose sur la photo.

Deux points qui font tout l'interet par rapport au rendu vectoriel :
  - les materiaux sont physiques (verre, acier, bois), donc la reflexion et la
    variation interne sortent du calcul au lieu d'etre imitees ;
  - le sol est un CAPTEUR D'OMBRE : invisible, mais les ombres portees qui
    tombent dessus deviennent les seuls pixels opaques de cette zone. On pose
    donc des ombres sur la vraie photo sans repeindre le terrain.

Usage (via le shell, jamais depuis un sous-processus Python) :
    blender -b -P blender_rendu.py -- scene.json sortie.png [echantillons]
"""
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

# Blender ne met pas le dossier du script sur sys.path : sans cette ligne,
# l'import du module voisin echoue.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_camera import poser_camera
import materiaux_proc as MP


def _srgb_lin(c):
    """sRGB 0-255 vers lineaire. Cycles travaille en lineaire : donner du sRGB
    tel quel eclaircit et desature tout, et un rondin d'acacia vire au beton."""
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


#: Opacite du sol du site. La photo transparait du complement, ce qui ancre la
#: couverture dans le grain et la lumiere du terrain reel.
OPACITE_HERBE = 0.72


def _mat(nom, base, rugosite, metal=0.0, transmission=0.0, specular=0.5):
    m = bpy.data.materials.new(nom)
    m.use_nodes = True
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (*[_srgb_lin(c) for c in base], 1.0)
    p.inputs["Roughness"].default_value = rugosite
    p.inputs["Metallic"].default_value = metal
    if "Specular IOR Level" in p.inputs:
        p.inputs["Specular IOR Level"].default_value = specular
    if transmission and "Transmission Weight" in p.inputs:
        p.inputs["Transmission Weight"].default_value = transmission
    return m


def _mat_herbe(base, rugosite=0.94, opacite=OPACITE_HERBE):
    """Herbe rase du site, avec un grain — un aplat se lit comme une peinture.

    Le materiau plat convenait a Gannay, ou le sol du site ne servait qu'a
    boucher les jeux entre tables, a plus de cent metres. A quatre metres d'un
    point de vue, il couvre une grande surface et se lit alors comme une piste
    ou une pelouse peinte : c'est ce qu'a vu le chef de projet sur PM4.

    Deux octaves, aux deux echelles que l'oeil cherche sur une prairie fauchee :
    la touffe, autour de dix centimetres, et la trace de passage, autour du
    metre. Les coordonnees sont en metres — le sol est exporte dans le repere
    local — donc les echelles se lisent directement.
    """
    m = bpy.data.materials.new("herbe")
    m.use_nodes = True
    nt = m.node_tree
    p = nt.nodes["Principled BSDF"]
    p.inputs["Roughness"].default_value = rugosite
    p.inputs["Metallic"].default_value = 0.0
    # PARTIELLEMENT TRANSPARENT, ET C'EST LE POINT. Un sol opaque se lit comme
    # une piste : une surface lisse, d'une seule teinte, posee au milieu d'un
    # couvert qui, lui, a du grain, des accidents et sa propre lumiere. La
    # meme raison a conduit `montage._teinte_sol` a garder un quart de la
    # photo sous la couverture repeinte du cote Sarnois — « pour qu'elle reste
    # ancree dans la lumiere et les accidents du terrain reel, au lieu de
    # flotter comme un aplat peint ». Le rendu obtient la meme chose par son
    # alpha : la photo transparait d'autant.
    p.inputs["Alpha"].default_value = opacite

    coord = nt.nodes.new("ShaderNodeTexCoord")
    fin = nt.nodes.new("ShaderNodeTexNoise")
    fin.inputs["Scale"].default_value = 11.0        # ~ 9 cm
    fin.inputs["Detail"].default_value = 3.0
    large = nt.nodes.new("ShaderNodeTexNoise")
    large.inputs["Scale"].default_value = 0.8       # ~ 1,2 m
    large.inputs["Detail"].default_value = 2.0
    nt.links.new(coord.outputs["Object"], fin.inputs["Vector"])
    nt.links.new(coord.outputs["Object"], large.inputs["Vector"])

    melange = nt.nodes.new("ShaderNodeMixRGB")
    melange.blend_type = "MIX"
    melange.inputs["Fac"].default_value = 0.45
    nt.links.new(fin.outputs["Fac"], melange.inputs["Color1"])
    nt.links.new(large.outputs["Fac"], melange.inputs["Color2"])

    # RAMPE ETROITE AUTOUR DE 0,5 : le Fac d'un bruit de Perlin n'occupe pas
    # 0-1, il se serre autour du milieu. Une rampe large ecraserait le contraste
    # au lieu de l'etaler — piege deja rencontre sur le feuillage.
    rampe = nt.nodes.new("ShaderNodeValToRGB")
    # RAMPE PLUS ETROITE ENCORE : le Fac d'un Perlin se serre autour de 0,5,
    # et la premiere version a 0,40-0,60 ne rendait que 4 niveaux d'ecart-type
    # sur 255 — un aplat. A 0,44-0,56 elle en rend 11 a 16, ce qui se lit.
    rampe.color_ramp.elements[0].position = 0.44
    rampe.color_ramp.elements[1].position = 0.56
    clair = [min(1.0, _srgb_lin(c) * 1.28) for c in base]
    sombre = [_srgb_lin(c) * 0.74 for c in base]
    rampe.color_ramp.elements[0].color = (*sombre, 1.0)
    rampe.color_ramp.elements[1].color = (*clair, 1.0)
    nt.links.new(melange.outputs["Color"], rampe.inputs["Fac"])
    nt.links.new(rampe.outputs["Color"], p.inputs["Base Color"])
    return m


def _module_deux_faces(base, rugosite, specular, dos, dos_rugosite=0.62):
    """Un module a DEUX faces, et le materiau n'en decrivait qu'une.

    ⚠️ CE QUE SAINT-CYR A REVELE. Le calage du verre a ete fait sur une vue a
    78 degres d'incidence : on y voit la FACE AVANT en rasant, elle reflechit
    le ciel, et le rapport au ciel tombe a 0,265 comme la reference le veut.
    A Saint-Cyr, la camera regarde a l'est-sud-est des modules tournes au sud :
    l'incidence mediane vaut 94 degres, de 85 a 102 — ON VOIT LE DOS.

    Cycles appliquait alors le meme verre par l'arriere, ou il ne reflechit
    plus rien : rapport au ciel 0,062, soit quatre fois trop sombre, et
    au-dessous du plus sombre des trente-sept photomontages livres de la banque
    de references (0,089, mediane 0,266). Le chef de projet l'a vu a l'oeil.

    Le dos d'un module n'est pas du verre : c'est un film polymere clair tendu
    dans un cadre d'aluminium. On le decrit donc pour ce qu'il est, et on
    bascule sur la NORMALE GEOMETRIQUE — ce qui vaut pour toutes les vues, sans
    seuil ni reglage par site.
    """
    m = bpy.data.materials.new("module")
    m.use_nodes = True
    nt = m.node_tree
    avant = nt.nodes["Principled BSDF"]
    avant.inputs["Base Color"].default_value = (*[_srgb_lin(c) for c in base], 1.0)
    avant.inputs["Roughness"].default_value = rugosite
    if "Specular IOR Level" in avant.inputs:
        avant.inputs["Specular IOR Level"].default_value = specular

    arriere = nt.nodes.new("ShaderNodeBsdfPrincipled")
    arriere.inputs["Base Color"].default_value = (*[_srgb_lin(c) for c in dos], 1.0)
    arriere.inputs["Roughness"].default_value = dos_rugosite
    if "Specular IOR Level" in arriere.inputs:
        arriere.inputs["Specular IOR Level"].default_value = 0.20

    geo = nt.nodes.new("ShaderNodeNewGeometry")
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(geo.outputs["Backfacing"], mix.inputs["Fac"])
    nt.links.new(avant.outputs["BSDF"], mix.inputs[1])
    nt.links.new(arriere.outputs["BSDF"], mix.inputs[2])
    sortie = nt.nodes["Material Output"]
    nt.links.new(mix.outputs["Shader"], sortie.inputs["Surface"])
    return m


def _brumer_materiau(m, air):
    """Mele de la LUMIERE D'AIR au materiau, en fonction de la distance.

    ⚠️ CE QUI MANQUAIT, ET QUE LA PHOTO CHIFFRE ELLE-MEME. Un objet sombre
    s'eclaircit avec la distance parce que l'air entre lui et l'objectif diffuse
    de la lumiere. Mesure sur le cliche de Saint-Cyr, qui porte de la vegetation
    sombre a plusieurs distances : L = 57 vers 25 m, L = 88 vers 400 m, pour un
    ciel a 208. Soit une part d'air de (88-57)/(208-57) = 0,205 a 400 m, donc
    une portee d'extinction de -400/ln(0,795) = 1 742 m.

    Sans cela, les tables de Saint-Cyr ressortaient a 0,062 fois la luminance
    du ciel, quand les trente-sept photomontages livres de la banque vont de
    0,089 a 0,444. Le chef de projet a vu « trop sombre » avant la mesure.

    LE MODELE EST CELUI DE BEER-LAMBERT, pas un fondu vers le blanc :
    L = T.L_objet + (1-T).L_air avec T = exp(-d/portee). La part d'air est
    portee par sommet dans l'attribut `brume`, et la couleur d'air est celle du
    ciel de la PHOTO pres de l'horizon — c'est elle qui fait que le montage
    reste dans la lumiere du jour ou il a ete pris.

    ⚠️ ON NE BRUME PAS LE CAPTEUR D'OMBRE. Il n'est pas un objet : il porte les
    ombres portees sur le sol reel, et les eclaircir les ferait disparaitre.
    """
    nt = m.node_tree
    # ⚠️ ON CHERCHE LE NOEUD PAR SON TYPE, PAS PAR SON NOM. « Material Output »
    # est le nom par defaut en anglais ; un materiau procedural peut le renommer,
    # et la recherche par nom rendait alors None en silence — zero materiau brume
    # sur vingt et un, sans la moindre erreur.
    sortie = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"), None)
    if sortie is None or not sortie.inputs["Surface"].links:
        return False
    source = sortie.inputs["Surface"].links[0].from_socket
    att = nt.nodes.new("ShaderNodeAttribute")
    att.attribute_name = "brume"
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (*[_srgb_lin(c) for c in air], 1.0)
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(att.outputs["Color"], mix.inputs["Fac"])
    nt.links.new(source, mix.inputs[1])
    nt.links.new(em.outputs["Emission"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], sortie.inputs["Surface"])
    return True


def _grillage(maille=(0.20, 0.05), fil=0.0045, metallique=0.25,
              reglage_couleur=(112, 116, 110)):
    """Grillage rigide : opaque sur les fils, transparent entre eux.

    Un quad plein a 3,8 m de l'objectif fait un mur de beton en travers du
    cadre. La maille se dessine par l'alpha, a partir d'UV exprimes en metres :
    modulo la maille, on est sur un fil si on est a moins d'un diametre du bord.

    ⚠️ LA MAILLE EST RECTANGULAIRE, 200 x 50 mm. Un panneau rigide de parc
    photovoltaique n'est pas un carre de 200 : ses fils horizontaux sont tous
    les 50 mm. La difference n'est pas cosmetique — elle fait la part de pixels
    couverts, donc la VISIBILITE de la cloture. A 200 x 200 avec un fil de
    6 mm, la maille ne couvre que 6 % : vue de face a dix metres elle
    disparait, et le chef de projet a signale « il n'y a plus de grillage du
    tout a cet endroit ». A 200 x 50 avec 4,5 mm elle en couvre 11 %, soit un
    voile gris qu'on voit.

    ⚠️ LE FIL EST GRIS MOYEN, PAS GRIS CLAIR. Un fil de 6 mm a sept metres fait
    UN DEMI-PIXEL : il ne se dessine pas, il se moyenne. Ce qui decide alors de
    sa visibilite n'est pas sa couleur propre mais son CONTRASTE avec le fond.
    A (158, 160, 155) sur de l'herbe claire a 160, un voile couvrant 15 % ne
    deplace la photo que de deux niveaux, et la cloture disparait — releve du
    06/10/2026 : « il n'y a pas de cloture a cet endroit », alors que la maille
    etait bien rendue sur 18 % des pixels. A (112, 116, 110) le meme voile en
    deplace sept, et la cloture se lit sur fond clair comme sur fond sombre.

    ⚠️ ET ELLE N'EST PAS UN MIROIR. Le metallique etait a 0,65 : sous un ciel
    diffus, vu en incidence rasante, un miroir ne renvoie rien et sort NOIR.
    C'est le defaut deja corrige sur les ferrures de citerne puis sur l'acier
    de structure, et jamais reporte ici — d'ou « ces marques noires au niveau
    du haut de la cloture ». Un fil galvanise porte une couche d'oxyde mate.
    """
    mx_, my_ = (maille, maille) if isinstance(maille, (int, float)) else maille
    m = bpy.data.materials.new("grillage")
    m.use_nodes = True
    m.blend_method = "BLEND" if hasattr(m, "blend_method") else m.blend_method
    nt = m.node_tree
    p = nt.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (
        *[_srgb_lin(c) for c in reglage_couleur], 1.0)
    p.inputs["Roughness"].default_value = 0.62
    p.inputs["Metallic"].default_value = metallique
    uv = nt.nodes.new("ShaderNodeUVMap")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(uv.outputs["UV"], sep.inputs["Vector"])
    sorties = []
    for axe, pas in (("X", mx_), ("Y", my_)):
        mod = nt.nodes.new("ShaderNodeMath"); mod.operation = "WRAP"
        mod.inputs[1].default_value = pas
        mod.inputs[2].default_value = 0.0
        nt.links.new(sep.outputs[axe], mod.inputs[0])
        seuil = nt.nodes.new("ShaderNodeMath"); seuil.operation = "LESS_THAN"
        seuil.inputs[1].default_value = fil
        nt.links.new(mod.outputs["Value"], seuil.inputs[0])
        sorties.append(seuil.outputs["Value"])
    mx = nt.nodes.new("ShaderNodeMath"); mx.operation = "MAXIMUM"
    nt.links.new(sorties[0], mx.inputs[0])
    nt.links.new(sorties[1], mx.inputs[1])
    nt.links.new(mx.outputs["Value"], p.inputs["Alpha"])
    return m


def materiaux(reglages=None):
    """Materiaux, reglables depuis la scene pour pouvoir les CALER sur la charte.

    Un verre parfaitement lisse et plan devient un miroir en incidence rasante :
    Cycles le calcule justement, et les modules sortent blancs. Le verre solaire
    reel porte un traitement antireflet, il est sale, et une nappe reelle n'est
    jamais parfaitement coplanaire. D'ou une rugosite plus forte que la physique
    du verre nu, calee sur les references.
    """
    # CALAGE, pas physique. Mesure modules isoles : rapport au ciel 0,265 pour
    # 0,266 vise, teinte 1,028/1,127/0,845 pour 1,01/1,09/0,87.
    #
    # A LIRE AVANT DE REUTILISER : une base grise chaude a 84/74/44 avec une
    # rugosite de 0,80 ne decrit PAS un module photovoltaique, qui est bleu
    # sombre et lisse. Elle compense la reflexion du ciel dans la geometrie de
    # CETTE vue, prise a 78 degres d'incidence. Un verre nu y donnerait 0,64
    # fois la luminance du ciel, soit deux fois et demie la reference. Le
    # calage est donc valable pour cette geometrie ; une vue plus de face
    # demanderait de le refaire. Le bon modele serait une reflectance fonction
    # de l'angle d'incidence, calee sur des references dont on connaitrait la
    # geometrie de prise de vue — ce que le references.csv ne donne pas.
    #
    # LE DOS, lui, n'est pas du verre : film polymere clair dans un cadre
    # d'aluminium. Voir `_module_deux_faces` — c'est ce qui manquait, et non un
    # reglage a pousser.
    r = dict(module_rugosite=0.80, module_specular=0.06,
             # ⚠️ LE DOS D'UN MODULE DE CENTRALE EST BLANC. C'est un film
             # polymere clair — Tedlar ou PET — et non un gris moyen : les
             # modules « tout noir » a dos noir sont un produit de toiture
             # residentielle, pas de centrale au sol. Mesure : a 146 les tables
             # de Saint-Cyr restaient a 0,167 du ciel pour une mediane de
             # reference a 0,266.
             # ⚠️ ET LA FACE AVANT EST BLEUTEE, PAS KAKI. (84, 74, 44) porte
             # quarante points de plus dans le rouge que dans le bleu : rendue
             # sous un ciel d'octobre, la nappe sortait a (64, 66, 48) et le
             # chef de projet l'a lue comme du kaki trois fois de suite. Un
             # module de centrale est du verre sur cellules bleu nuit ; ce qui
             # le rechauffe au rendu, c'est le soleil rasant, pas sa couleur
             # propre.
             #
             # ⚠️ ET LA BASE DOIT ALLER PLUS LOIN QUE LA CIBLE. Premier essai a
             # (72, 74, 78), soit un ecart rouge-bleu de -6 : la nappe rendue
             # est ressortie a (52, 60, 42), donc ENCORE +11. L'eclairage n'est
             # pas neutre — mesure du 09/10 sur cette vue, le rapport rendu sur
             # base vaut (0,72 ; 0,81 ; 0,54) par canal, le bleu etant mange par
             # un soleil bas et par le vert du pre qui rebondit. Il faut donc
             # viser la couleur RENDUE et non une couleur de nuancier.
             #
             # ⚠️ ET LA PENTE EST FAIBLE : LA COULEUR PROPRE PESE PEU. Deux
             # mesures sur cette vue — base (72, 74, 78) rend (52, 60, 42),
             # base (66, 70, 95) rend (51, 59, 45) — donnent 0,17 a 0,25 de
             # variation rendue par point de base, le reste etant un terme
             # ADDITIF : le ciel reflechi et la lumiere d'air. Dix-sept points
             # de bleu en plus n'en ont rendu que trois. Pour ramener l'ecart
             # rouge-bleu rendu de +16 a zero il faut donc environ 35 points
             # d'ecart en plus dans la base, d'ou (58, 68, 125).
             #
             # C'est la meme logique que `CHROMA_PEINTURE` : une base
             # sursaturee n'est pas une couleur, c'est la COMPENSATION de ce
             # que l'eclairage retire. La clarte, elle, ne bouge pas (71,5 en
             # luminance Rec.601 contre 73,5).
             #
             # ⚠️ ET ON EST REVENU DE QUARANTE POINTS. A (58, 68, 125) la nappe
             # sortait au montage a (69, 81, 94), soit une saturation de 0,27
             # pour une teinte a 211 deg — plus saturee que le bois lointain
             # (0,12) et presque autant que l'herbe (0,37). « Le bleu des
             # panneaux tranche un peu trop », le chef de projet le 09/10/2026.
             # ⚠️ ET LA PENTE N'EST PAS CELLE DU RENDU NU. Sur le rendu, un
             # point de base vaut 0,19 point rendu ; AU MONTAGE, ou la nappe est
             # a 75-300 m et passe par la brume, elle vaut 0,475. Quarante
             # points retires ont donc fait tomber le bleu de dix-neuf et non de
             # huit : la nappe est passee de (69, 81, 94) a (69, 81, 75), soit
             # de 211 deg a 153 deg — du VERT, c'est-a-dire le defaut qu'on
             # venait de corriger. On s'arrete a mi-chemin.
             module_base=(58, 68, 102), module_dos=(206, 206, 201),
             acier_rugosite=0.58)
    r.update(reglages or {})

    # ⚠️ LA SURCHROMA DES PEINTURES EST UNE COMPENSATION, PAS UNE COULEUR.
    # `CHROMA_PEINTURE` vaut 1,85 : le RAL 6003 du portail, de saturation 0,33
    # au nuancier, part a 0,58. La compensation doit rendre AU nuancier ce que
    # le ciel diffus desature ; mesure du 05/10/2026 sur Auzainvilliers n°6,
    # elle le DEPASSE — portail rendu a 0,47 de saturation, soit 1,4 fois le
    # RAL, et un vert plus marque que la vegetation voisine. Le chef de projet
    # l'a vu : « les panneaux sont tres verts, ce qui fait bizarre dans cet
    # environnement qui est deja tres vert ».
    #
    # La constante reste a 1,85 : elle est calibree sur Saint-Cyr et sur des
    # vues rapprochees ou l'ouvrage remplit le cadre. On ouvre seulement un
    # reglage par pose, pour les vues ou la mesure dit autre chose.
    _chroma = r.get("chroma_peinture", MP.CHROMA_PEINTURE)
    _peint = lambda c: MP.peinture(c, chroma=_chroma)

    #: Teinte du feuillage, RELEVEE SUR LE CLICHE et donc non compensee.
    #: Voir le bloc « haie » plus bas pour la mesure.
    _vert = tuple(float(v) for v in r.get("haie_rgb", (96, 85, 52)))
    if r.get("chroma_haie"):
        _vert = MP.saturer(_vert, float(r["chroma_haie"]))

    return {
        # verre de module : tres lisse, donc il reflechit le ciel pour de vrai
        "module": _module_deux_faces(tuple(r["module_base"]),
                                     r["module_rugosite"], r["module_specular"],
                                     tuple(r["module_dos"])),
        # ⚠️ LA STRUCTURE EST GALVANISEE, PAS POLIE. Le 0,70 de metallique en
        # faisait un miroir : sous un ciel diffus, vu en incidence rasante, un
        # miroir ne renvoie rien et sort NOIR. C'est le defaut deja constate
        # sur les ferrures de citerne ci-dessous, et jamais reporte ici.
        # Mesure du 05/10/2026, Auzainvilliers n°6 : la bande de structure sous
        # les tables sortait a RGB (5, 6, 5) sur 285 px — le chef de projet a
        # demande « a quoi correspond cette bande noire au sol ». Un acier
        # galvanise porte une couche d'oxyde mate : il diffuse.
        "acier": _mat("acier", (104, 106, 104), r["acier_rugosite"],
                      r.get("acier_metallique", 0.25)),
        # ⚠️ LA SURSATURATION A ETE RETIREE. La base etait poussee dans le chaud
        # « parce que sous un ciel bleute diffus un bois chaud se desature
        # fortement au rendu » : vrai du monde d'alors, une voute uniforme sans
        # soleil. Depuis que le soleil existe et porte 58 % de la lumiere, elle
        # ne compense plus rien — elle ECRETE. Voir `materiaux_proc.bois_poteau`.
        "bois": MP.bois_poteau("bois", usure=r.get("usure_bois", 1.0)),
        "grillage": _grillage(r.get("maille", (0.20, 0.05)), r.get("fil", 0.0045),
                              r.get("grillage_metallique", 0.25),
                              tuple(r.get("grillage_rgb", (112, 116, 110)))),
        "cadre": _mat("cadre", (176, 178, 180), 0.34, 0.90),
        # Le poste n'est PAS du beton clair : les PC5 des 19 dossiers HOCH le
        # donnent peint, RAL 6003 vert olive dans plus d'un cas sur deux. Le
        # materiau est procedural (joints de banche, coulures, boue) parce que
        # l'aplat precedent se lisait comme un aplat.
        "beton": MP.beton_peint("beton", _peint(MP.RAL[r.get("ral_poste", "6003")]),
                                hauteur=r.get("hauteur_poste", 3.0),
                                usure=r.get("usure", 1.0)),
        # ⚠️ LA LONGRINE EST DU BETON BRUT, ET ELLE N'EST PAS METALLIQUE. Elle
        # ne se dessine pas : a 100 m une section de 30 cm fait six pixels,
        # donc elle se MOYENNE, et du beton clair sur une prairie rase
        # ECLAIRCIT le pied de chaque rangee. C'est la grandeur a surveiller —
        # le sens du voile, pas la finesse de l'arete. Le `beton` ci-dessus est
        # PEINT au RAL du poste : l'employer ici donnerait des longrines vert
        # olive. Teinte par defaut : un prefabrique deja sali de chantier.
        "longrine": _mat("longrine", tuple(r.get("longrine_rgb", (158, 156, 148))),
                         r.get("longrine_rugosite", 0.86), 0.0, 0.0, 0.32),
        "couvertine": _mat("couvertine", MP.COUVERTINE, 0.72, 0.0),
        # fond des creux : ce qu'on voit entre deux lamelles
        "creux": _mat("creux", (26, 27, 24), 0.96, 0.0, 0.0, 0.02),
        # portes et lamelles : peintes du meme RAL que le corps, un ton plus
        # sombre. Les PC5 ne montrent nulle part d'acier nu sur un poste ; une
        # menuiserie metallique rendue en metal sort noire sous un ciel diffus.
        "menuiserie": _mat("menuiserie",
                           _peint(MP._teinte(MP.RAL["6003"], 0.78)), 0.48,
                           0.10, 0.0, 0.40),
        "grave": MP.grave("grave", r.get("grave_taille", 0.032)),
        # bache souple : soudures de les, fronçage de pied, satine du PVC,
        # releves sur des photos de citernes en service (cf. materiaux_proc).
        #
        # ⚠️ LE RAL DE LA BACHE SE DECLARE. Il valait 6011 en dur — le vert
        # reseda du commerce — et c'est le bon defaut. Mais une notice peut en
        # imposer un autre : celle de Lihons ecrit « les postes, les conteneurs,
        # LES CITERNES, la clôture et les portails seront tous de teinte RAL
        # 6003 ». Entre 6011 (104, 130, 91) et 6003 (61, 69, 46) il y a deux
        # tons, et sur une bache de 11 m vue a 28 m cela ne passe pas inapercu.
        "pvc": MP.bache_pvc("pvc", _peint(MP.RAL[r.get("ral_bache", "6011")]),
                            r.get("laize", 1.50), r.get("usure", 1.0)),
        # raccord pompier : RAL 3000 rouge feu, laque. Seul element
        # franchement colore de l'ouvrage, et le plus reconnaissable.
        "pompier": _mat("pompier", (168, 38, 30), 0.38, 0.0, 0.0, 0.55),
        # ferrures de citerne : acier galvanise, donc CLAIR. Avec le 0,70 de
        # metallique du materiau "acier", le col de cygne et la trappe
        # rendaient presque noirs : un metal eclaire par le seul ciel, vu en
        # incidence rasante, ne renvoie rien.
        "ferrure": _mat("ferrure", (172, 176, 178), 0.44, 0.22, 0.0, 0.50),
        # plaques signaletiques : PVC blanc imprime, mat
        "plaque": _mat("plaque", (240, 239, 234), 0.62, 0.0, 0.0, 0.40),
        # bardage de conteneur : l'ondulation est de la GEOMETRIE, le
        # materiau ne porte que la patine.
        "tole": MP.tole_peinte("tole", _peint(MP.RAL[r.get("ral_conteneur", "6003")]),
                               r.get("usure", 1.0)),
        "coin": _mat("coin", (58, 60, 58), 0.52, 0.45, 0.0, 0.45),
        # haie : teinte prise sur la vegetation de la photo
        #
        # ⚠️⚠️ ON NE SURSATURE PAS UNE COULEUR MESUREE DANS LA PHOTO. `saturer`
        # vaut `CHROMA_PEINTURE` = 1,85, et c'est une COMPENSATION : elle rend
        # au nuancier ce que le ciel diffus retire a une peinture dont on
        # connait la reference. Une teinte de feuillage, elle, n'est pas lue sur
        # un nuancier — `couleur_vegetation` la releve SUR LE CLICHE, donc elle
        # porte deja l'effet du ciel. La compenser, c'est le compter deux fois.
        #
        # Mesure du 09/10/2026, Boisne vue 9 : haie_rgb releve a (92, 102, 49),
        # soit 0,52 de saturation ; sursaturee elle part a (91, 110, 12), soit
        # 0,89, parce que le bleu tombe a douze. La haie du projet sortait au
        # montage a 0,80 quand la haie REELLE du bord de route, dans le meme
        # cliche, est a 0,46 et les arbres a 0,38 — presque deux fois trop, et
        # le chef de projet l'a vu tout de suite.
        #
        # La teinte part donc telle quelle. `chroma_haie` reste ouvert dans la
        # pose pour le jour ou un cliche delave demanderait le contraire.
        # coeur de la haie : il ne sert plus qu'a boucher la vue au travers
        # MEME gain que les cartes : le coeur transparait entre elles, et
        # au gain par defaut il rendait un mur ocre sous un semis vert.
        "haie": MP.feuillage("haie", _vert,
                             r.get("trouee_haie", 0.30), 0.0,
                             r.get("gain_haie", MP.GAIN_FEUILLAGE)),
        # cartes de feuillage : c'est elles qui font la silhouette
        "feuillage": MP.feuillage_carte(
            "feuillage", _vert,
            r.get("translucide", 0.30),
            r.get("gain_haie", MP.GAIN_FEUILLAGE),
            bool(r.get("atlas_feuilles", False))),
        # ecorce de haie champetre : gris-brun sombre et MAT. Le materiau
        # "bois" existant est un acacia miel, juste pour un poteau de
        # cloture, faux pour un tronc de charme ou de noisetier.
        "branche": _mat("branche", (126, 114, 98), 0.90, 0.0, 0.0, 0.20),
        # ⚠️ LE SOL DU SITE AUSSI SE DESATURE, et c'est ce qui a ete pris pour
        # une ombre le long de la piste. Mesure sur Saint-Cyr : l'herbe rendue
        # sort a (70, 75, 66) pour un sol reel photographie a (79, 80, 46).
        # La LUMINANCE est juste — 70 contre 68 — mais le bleu monte de vingt
        # points, et un vert-jaune sec devient un gris-vert. Pose sur la photo,
        # cela se lit comme une bande d'ombre, alors que rien n'est assombri.
        "herbe": _mat_herbe(MP.saturer(r.get("herbe_rgb", (104, 120, 74)))),
        # ⚠️ UNE TOISON N'EST PAS BLANCHE. Sale, grise et mate : un blanc
        # pur ferait une tache plus claire que le ciel a l'horizon.
        # ⚠️ UNE TOISON DE PRE EST SALE. A (176,170,158) les betes rendaient a
        # 192 de clarte contre 86 pour le chaume voisin : des moutons de creche,
        # les objets les plus clairs de l'image. Une brebis au pre est entre 150
        # et 185 une fois rendue ; son albedo est celui d'une laine grasse et
        # poussiereuse, pas d'un pull lave.
        "laine": _mat("laine", (155, 148, 134), 0.93, 0.0),
        # ⚠️ FACE ET PATTES CLAIRES, PAS SOMBRES. Elles ont d'abord ete faites
        # brun fonce, au motif qu'un contraste tete/corps est le signe le plus
        # fort a quinze pixels. C'est vrai des races a tete noire ; ce n'est pas
        # la race du projet. La photo de reference du chef de projet, le
        # 03/10/2026, montre une brebis ENTIEREMENT CREME, face et pattes
        # blanches, un peu plus propres que la toison. On garde donc un ecart,
        # mais dans l'autre sens : le poil ras est plus clair et plus lisse que
        # la laine, qui est grasse et poussiereuse.
        "tete_mouton": _mat("tete_mouton", (182, 174, 158), 0.72, 0.0),
        "sol_ombre": _mat("sol_ombre", (120, 130, 95), 0.95, 0.0),
    }


#: Materiaux dont la surface est COURBE dans la realite : on y interpole les
#: normales. Partout ailleurs, les aretes du maillage sont de vraies aretes.
LISSES = {"laine", "tete_mouton"}


def monter(scene, data, mats):
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    objets = []
    # `seulement` sert au calage : on isole un materiau pour le mesurer sans que
    # la cloture ou la structure viennent polluer le masque.
    seulement = data.get("seulement")
    br = data.get("brume") or {}
    portee = float(br.get("portee_m") or 0.0)
    air = tuple(br.get("couleur") or (200, 205, 212))
    oeil = Vector(data.get("camera", {}).get("position") or (0.0, 0.0, 0.0))
    if portee > 0:
        faits = [n for n, m in mats.items() if _brumer_materiau(m, air)]
        print(f"  brume : portee {portee:.0f} m, air {air}, "
              f"{len(faits)}/{len(mats)} materiaux brumes")
    for bloc in data["objets"]:
        if not bloc["f"]:
            continue
        if seulement and bloc["materiau"] not in seulement and bloc["materiau"] != "sol_ombre":
            continue
        me = bpy.data.meshes.new(bloc["materiau"])
        me.from_pydata([Vector(v) for v in bloc["v"]], [], bloc["f"])
        # ⚠️ L'ATTRIBUT DE BORD VOYAGE AVEC LE MAILLAGE, PAS AVEC LE MATERIAU.
        # C'est une propriete de chaque sommet — sa distance au bord de la
        # surface — et le materiau s'en sert pour eteindre la grave au contact
        # de l'herbe. Pose AVANT `validate()`, qui peut reordonner.
        fondu = bloc.get("fondu")
        if fondu and len(fondu) == len(bloc["v"]):
            at = me.attributes.new(name="fondu", type="FLOAT", domain="POINT")
            at.data.foreach_set("value", [float(x) for x in fondu])
        me.validate()
        # ⚠️ UN ANIMAL N'A PAS DE FACETTES, UN MODULE SI. L'ombrage lisse
        # interpole les normales entre faces : indispensable sur une peau
        # polygonisee par marching cubes, qui serait sinon un tas d'eclats, et
        # a proscrire sur un panneau ou une tole, dont les aretes sont vraies.
        if bloc["materiau"] in LISSES:
            for po in me.polygons:
                po.use_smooth = True
        me.update()
        if portee > 0 and bloc["materiau"] != "sol_ombre":
            # ⚠️ LA BRUME SE CALCULE PAR SOMMET, pas par objet : une nappe de
            # tables s'etire ici de 56 a 254 m, et une valeur unique par objet
            # ferait une marche au lieu d'un fondu.
            couleur = me.color_attributes.new("brume", "FLOAT_COLOR", "POINT")
            for i, v in enumerate(me.vertices):
                d = (Vector(v.co) - oeil).length
                f = 1.0 - math.exp(-d / portee)
                couleur.data[i].color = (f, f, f, 1.0)
        if bloc.get("uv"):
            couche = me.uv_layers.new(name="metres")
            for i, boucle in enumerate(me.loops):
                couche.data[i].uv = bloc["uv"][boucle.vertex_index]
        ob = bpy.data.objects.new(bloc["materiau"], me)
        ob.data.materials.append(mats[bloc["materiau"]])
        scene.collection.objects.link(ob)
        if bloc["materiau"] == "sol_ombre":
            ob.is_shadow_catcher = True          # invisible, mais recoit les ombres
        elif bloc["materiau"] in ("herbe", "grave"):
            # ⚠️ ET LA GRAVE EST DANS LE MEME CAS QUE L'HERBE. Une piste est
            # POSEE SUR LE TERRAIN : elle ne peut pas porter d'ombre dessus.
            # Depuis que le capteur est enfonce de `JEU_CAPTEUR`, elle le
            # surplombe de 24 cm, et sous un soleil a 21,7 deg cela projette un
            # LISERE SOMBRE de 0,6 m le long de tout son bord — une quinzaine
            # de pixels a huit metres, que le chef de projet a vus comme un
            # trait noir entre la piste et l'herbe. C'est un artefact du jeu,
            # pas une ombre : on le retire a la source.
            #
            # ⚠️ LE SOL DU SITE NE DOIT PAS SE FAIRE DE L'OMBRE A LUI-MEME.
            # `herbe` est une nappe posee juste au-dessus du capteur d'ombre,
            # pour remplacer la couverture du sol a l'interieur de l'enceinte.
            # Laissee opaque aux rayons d'ombre, elle OCCULTE le ciel vu par le
            # capteur, qui lit alors une ombre large et franche la ou il n'y a
            # que du sol. Mesure sur Saint-Cyr, sans soleil declare : 35 a 47 %
            # d'assombrissement sur toute la bande au pied des tables — le chef
            # de projet l'a vu et a dit « si c'est une ombre, alors pas adapte ».
            ob.visible_shadow = False
        objets.append(ob)
    return objets


def eclairer(scene, data):
    """Environnement a DEUX HEMISPHERES, plus un soleil si la date est connue.

    Un ciel uniforme est le piege du premier rendu : il eclaire aussi par en
    dessous, donc un module, qui est presque un miroir, renvoie du clair quelle
    que soit son orientation et sort blanc. Dans la realite la moitie basse du
    monde est le sol, sombre. D'ou le degrade : couleur du ciel au-dessus de
    l'horizon, couleur du sol en dessous, transition courte.
    """
    monde = bpy.data.worlds.new("environnement")
    monde.use_nodes = True
    nt = monde.node_tree
    for n in list(nt.nodes):
        if n.type != "OUTPUT_WORLD":
            nt.nodes.remove(n)
    sortie = next(n for n in nt.nodes if n.type == "OUTPUT_WORLD")
    # `Geometry > Incoming` donne la direction du rayon en coordonnees monde,
    # dans -1..1. `Texture Coordinate > Generated` ne la donne PAS : verifie au
    # rendu, il sort une valeur qui ne s'annule pas a l'horizon.
    coord = nt.nodes.new("ShaderNodeNewGeometry")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    rampe = nt.nodes.new("ShaderNodeValToRGB")
    fond = nt.nodes.new("ShaderNodeBackground")
    nt.links.new(coord.outputs["Incoming"], sep.inputs["Vector"])
    # Fac = (Z + 1) / 2 : le zenith tombe a 0, l'horizon a 0,5, le nadir a 1.
    # La rampe peut alors decrire le CIEL ENTIER, et non le seul passage
    # ciel/sol — voir la distribution ci-dessous.
    demi = nt.nodes.new("ShaderNodeMath"); demi.operation = "MULTIPLY_ADD"
    demi.inputs[1].default_value = 0.5
    demi.inputs[2].default_value = 0.5
    nt.links.new(sep.outputs["Z"], demi.inputs[0])
    nt.links.new(demi.outputs["Value"], rampe.inputs["Fac"])
    nt.links.new(rampe.outputs["Color"], fond.inputs["Color"])
    nt.links.new(fond.outputs["Background"], sortie.inputs["Surface"])
    # Les couleurs echantillonnees sur la photo sont en sRGB ; Cycles travaille en
    # LINEAIRE. Les passer telles quelles rend le monde environ deux fois trop
    # lumineux, et les modules, presque des miroirs, sortent blancs.
    def lin(c):
        c = c / 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    ciel = [lin(v) for v in data.get("ciel", [135, 156, 173])]
    sol = [lin(v) for v in data.get("sol_rgb", [86, 92, 62])]
    r = rampe.color_ramp
    r.interpolation = "LINEAR"
    # ATTENTION au sens : `Incoming` pointe de la surface VERS l'observateur,
    # donc son Z est POSITIF quand le rayon descend, c'est-a-dire quand on
    # regarde le sol. Verifie au rendu : sans cette inversion les deux
    # hemispheres sont echanges et les modules renvoient du ciel par en dessous.
    # Le Fac d'une rampe etant borne a [0, 1], tout le haut du monde tombe sur
    # l'element 0 ; la transition se place juste au-dessus de 0.
    # ⚠️ UN CIEL COUVERT N'EST PAS UNIFORME, ET C'EST CE QUI NOIRCISSAIT LE SOL.
    #
    # La voute etait d'une seule couleur au-dessus de l'horizon. Un ciel couvert
    # reel suit la distribution CIE : L(theta) = L_zenith (1 + 2 cos theta) / 3,
    # soit TROIS FOIS plus lumineux au zenith qu'a l'horizon. Or une rangee de
    # tables, basse et lointaine, n'occulte qu'une mince bande AU RAS DE
    # L'HORIZON — la part la plus sombre du ciel. Comptee a la valeur du zenith,
    # son occultation est surestimee d'autant.
    #
    # Mesure sur Saint-Cyr, sans soleil declare : le capteur d'ombre assombrisait
    # le sol de 35 a 47 % sur toute la bande au pied des tables. Le chef de
    # projet l'a vu et a dit « si c'est une ombre, alors pas adapte ».
    #
    # LA CORRECTION EST A IRRADIANCE CONSTANTE, pour ne rien changer d'autre :
    # l'eclairement d'une surface horizontale vaut 2.pi.L_z.7/18 pour le ciel CIE
    # et pi.L_uniforme pour l'ancien. L'egalite donne L_z = 18/14 = 1,286 fois
    # l'ancienne valeur, et L_horizon = L_z/3 = 0,429 fois. Les modules et les
    # ouvrages gardent donc leur eclairement ; seule la bande d'horizon s'eteint.
    r.elements[0].position = 0.0                      # zenith
    r.elements[0].color = (*[c * 1.286 for c in ciel], 1.0)
    for pos, k in ((0.25, 0.857), (0.40, 0.600)):     # (1 + 2 cos theta) / 3
        e = r.elements.new(pos)
        e.color = (*[c * k for c in ciel], 1.0)
    e = r.elements.new(0.50)                          # horizon
    e.color = (*[c * 0.429 for c in ciel], 1.0)
    r.elements[1].position = 0.53                     # sol, transition courte
    r.elements[1].color = (*sol, 1.0)
    fond.inputs["Strength"].default_value = float(data.get("force_ciel", 1.0))
    scene.world = monde

    s = data.get("soleil")
    if not s:
        return None                        # lumiere diffuse : pas de soleil
    d = bpy.data.lights.new("soleil", type="SUN")
    d.angle = math.radians(0.53)
    d.energy = float(s.get("puissance", 3.0))
    # ⚠️ UN SOLEIL BLANC EST UN SOLEIL AU ZENITH. Blender cree la lampe en blanc
    # pur ; a 13 deg de hauteur le faisceau direct est franchement chaud, et
    # sans cette teinte le montage sort froid sur une photo chaude. La couleur
    # est calculee a l'export par `preparer_vue.couleur_soleil` et voyage avec
    # la scene — ce script ne doit rien savoir du modele atmospherique.
    # Pas de couleur fournie : on reste blanc, comme les scenes anterieures.
    coul = s.get("couleur")
    if coul:
        d.color = tuple(float(v) for v in coul[:3])
    ob = bpy.data.objects.new("soleil", d)
    scene.collection.objects.link(ob)
    az = math.radians(s["azimut"]); el = math.radians(s["elevation"])
    vers = Vector((math.sin(az) * math.cos(el), math.cos(az) * math.cos(el), math.sin(el)))
    ob.rotation_mode = "QUATERNION"
    ob.rotation_quaternion = (-vers).to_track_quat("-Z", "Y")
    return ob


def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    data = json.load(open(argv[0], encoding="utf-8"))
    sortie = argv[1]
    ech = int(argv[2]) if len(argv) > 2 else 64
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    # AgX, le defaut de Blender 4.x, est une transformation de vue cinema : elle
    # delave les sombres et desature. Sur un photomontage elle transforme un
    # module bleu nuit en aplat beige. Pour composer sur une photo il faut que
    # les valeurs rendues arrivent telles quelles en sRGB.
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0
    scene.cycles.samples = ech
    # Nombre de rebonds diffus, reglable. Le defaut de Cycles est 4.
    # ⚠️ CE N'EST PAS LE REMEDE A UNE BANDE NOIRE AU BAS DES RANGEES, et le
    # test est ecrit ici pour qu'on ne le refasse pas. Mesure du 05/10/2026 sur
    # Auzainvilliers n°6 : le bas du DOS des modules rendait (0, 0, 0) ; peint
    # en ROUGE PUR par la couleur repere, il sortait encore (0, 0, 0), donc il
    # ne recevait RIEN. Passer de 4 a 16 rebonds n'a change aucun pixel. Une
    # surface qui ne recoit rien avec seize rebonds est SCELLEE : le defaut est
    # dans la geometrie des tables, pas dans l'eclairage.
    scene.cycles.diffuse_bounces = int(data.get("rebonds_diffus", 4))
    scene.cycles.use_denoising = True
    scene.render.film_transparent = True          # fond transparent pour la composition
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.filepath = sortie
    mats = materiaux(data.get("materiaux"))
    monter(scene, data, mats)
    eclairer(scene, data)
    poser_camera(scene, data["camera"])
    bpy.ops.render.render(write_still=True)
    print("RENDU ECRIT", sortie)


if __name__ == "__main__":
    main()
