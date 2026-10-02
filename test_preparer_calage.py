#!/usr/bin/env python3
"""Tests du generateur de page de calage.

Ils ne touchent ni le reseau ni un plan reel : ils verrouillent le CONTRAT
entre le gabarit et le generateur. C'est la seule chose qui puisse casser en
silence — une page qui garde l'en-tete du projet precedent s'ouvre tres bien
et affiche les mauvaises coordonnees.
"""
import re

import pytest

import preparer_calage as PC

#: Ce que le generateur sait remplir. Toute autre marque dans le gabarit
#: ressortirait telle quelle dans la page livree.
MARQUES = {"__TITRE__", "__SOUS_TITRE__", "__FICHIER__", "__DONNEES__",
           "__PHOTO__", "__ORTHO__"}


@pytest.fixture(scope="module")
def gabarit():
    assert PC.GABARIT.exists(), f"gabarit absent : {PC.GABARIT}"
    return PC.GABARIT.read_text(encoding="utf-8")


def test_le_gabarit_porte_toutes_les_marques(gabarit):
    for m in MARQUES:
        assert m in gabarit, f"{m} manque au gabarit"


def test_le_gabarit_ne_porte_aucune_marque_inconnue(gabarit):
    trouvees = set(re.findall(r"__[A-Z_]+__", gabarit))
    assert trouvees <= MARQUES, f"marques non remplies : {trouvees - MARQUES}"


def test_le_gabarit_ne_garde_aucune_donnee_du_projet_precedent(gabarit):
    """Le defaut constate : l'en-tete annoncait Saint-Cyr sur une page Sarnois.

    Les coordonnees, l'appareil et la date etaient ceux de la vue precedente,
    et rien ne le signalait — la page s'ouvrait parfaitement.
    """
    for interdit in ("Saint-Cyr", "Galaxy A55", "47.852154", "1.968753",
                     "PM (3).jpg"):
        assert interdit not in gabarit, f"{interdit!r} est reste en dur"


def test_le_gabarit_lit_ses_donnees_dans_le_bloc_json(gabarit):
    assert 'id="donnees"' in gabarit
    assert "JSON.parse(document.getElementById('donnees')" in gabarit


def test_les_marques_sont_uniques(gabarit):
    """Un `replace` remplit toutes les occurrences : deux marques identiques
    a des endroits differents donneraient deux fois la meme valeur."""
    for m in MARQUES - {"__TITRE__"}:          # __TITRE__ sert au <title> ET au <h1>
        assert gabarit.count(m) == 1, f"{m} apparait {gabarit.count(m)} fois"


# --------------------------------------- la pose de depart vient du rapport
def _carte(points):
    """Une carte `photos-geoloc` reduite a ce que le generateur y lit."""
    import json
    return ('<html><body><script id="donnees-carte" type="application/json">'
            + json.dumps({"version": 6, "points": points})
            + "</script></body></html>")


def test_le_point_replace_du_rapport_est_lu(tmp_path):
    """⚠️ LE POINT DU RAPPORT VAUT MIEUX QUE L'EXIF, et c'est pour cela qu'on
    le lit.

    Le chef de projet replace le point sur le fond satellite et calibre le
    cone de visee. L'EXIF, lui, porte la position brute du telephone — 5 a
    10 m — et un cap compas mesure faux de 28 a 47 degres sur les vingt-cinq
    cliches de Sarnois.
    """
    f = tmp_path / "carte.html"
    f.write_text(_carte([
        {"nom": "IMG_0001.jpg", "lat": 46.7, "lon": 3.6, "cap": 314.0,
         "source_position": "Saisie"},
        {"nom": "IMG_0002.jpg", "lat": 46.8, "lon": 3.7, "cap": 8.0,
         "source_position": "EXIF"}]), encoding="utf-8")
    p = PC.point_du_rapport(f, "IMG_0002.jpg")
    assert p == {"lat": 46.8, "lon": 3.7, "cap": 8.0, "source": "EXIF"}


def test_le_nom_se_compare_sans_extension_ni_casse(tmp_path):
    """Le rapport garde le nom d'origine, `.HEIC` la ou le fichier est `.jpg`."""
    f = tmp_path / "carte.html"
    f.write_text(_carte([{"nom": "IMG_0420.HEIC", "lat": 46.7, "lon": 3.6,
                          "cap": 12.0, "source_position": "EXIF"}]),
                 encoding="utf-8")
    assert PC.point_du_rapport(f, "img_0420.jpg")["cap"] == 12.0


def test_une_photo_absente_du_rapport_rend_none(tmp_path):
    """L'EXIF doit alors reprendre la main, pas planter."""
    f = tmp_path / "carte.html"
    f.write_text(_carte([{"nom": "IMG_0001.jpg", "lat": 46.7, "lon": 3.6,
                          "cap": 1.0, "source_position": "EXIF"}]),
                 encoding="utf-8")
    assert PC.point_du_rapport(f, "IMG_9999.jpg") is None


def test_un_point_sans_position_rend_none(tmp_path):
    """Une photo non geolocalisee figure dans la carte, sans lat ni lon."""
    f = tmp_path / "carte.html"
    f.write_text(_carte([{"nom": "IMG_0001.jpg", "lat": None, "lon": None,
                          "cap": None, "source_position": None}]),
                 encoding="utf-8")
    assert PC.point_du_rapport(f, "IMG_0001.jpg") is None


def test_un_fichier_qui_n_est_pas_une_carte_rend_none(tmp_path):
    f = tmp_path / "pas_une_carte.html"
    f.write_text("<html><body>rien du tout</body></html>", encoding="utf-8")
    assert PC.point_du_rapport(f, "IMG_0001.jpg") is None


# ------------------------------------- le plan est un DXF ou un contrat
def test_le_plan_se_lit_indifferemment_en_dxf_ou_en_contrat(tmp_path, monkeypatch):
    """Aucun appelant en aval n'a besoin de savoir laquelle des deux sources
    il a : un contrat est un DOSSIER, un plan du BE un FICHIER."""
    import lecture_contrat as LC

    vus = []
    monkeypatch.setattr(LC, "lire", lambda d, verbose=True: vus.append(("contrat", d)))
    monkeypatch.setattr(LC.lecture_dxf, "lire", lambda f: vus.append(("dxf", f)))
    dossier = tmp_path / "PV-xxx"
    dossier.mkdir()
    fichier = tmp_path / "plan.dxf"
    fichier.write_text("", encoding="utf-8")
    LC.lire_plan(dossier, verbose=False)
    LC.lire_plan(fichier)
    assert [k for k, _ in vus] == ["contrat", "dxf"]


# ------------------- nommer l'entree de la carte quand le fichier differe
def test_on_peut_nommer_l_entree_de_la_carte(tmp_path):
    """⚠️ LE DOSSIER DU CHEF DE PROJET NE RANGE PAS SOUS LE NOM DE LA CARTE.

    Mesure sur Gannay : la vue de cap 314 figure a la carte sous
    `20260821_110154AMByGPSMapCamera.jpg` et se trouve au dossier sous
    `Photo 2 - PHOM.jpeg` et `image00012.jpeg` — deux noms, un seul fichier,
    empreintes MD5 identiques.
    """
    f = tmp_path / "carte.html"
    f.write_text(_carte([{"nom": "20260821_110154AMByGPSMapCamera.jpg",
                          "lat": 46.7294, "lon": 3.6021, "cap": 314.0,
                          "source_position": "Saisie"}]), encoding="utf-8")
    p = PC.point_du_rapport(f, "20260821_110154AMByGPSMapCamera.jpg",
                            exiger=True)
    assert p["cap"] == 314.0


def test_une_entree_nommee_a_tort_refuse_au_lieu_de_retomber_sur_l_exif(tmp_path):
    """⚠️ RETOMBER EN SILENCE SERAIT LE PIRE DES DEUX.

    Les fichiers iPhone de Gannay n'ont AUCUNE position EXIF : un repli
    silencieux donnerait « pas de geolocalisation » la ou le vrai defaut est
    une faute de frappe dans le nom de l'entree. Le message doit donc lister
    les points de la carte.
    """
    f = tmp_path / "carte.html"
    f.write_text(_carte([{"nom": "IMG_0001.jpg", "lat": 46.7, "lon": 3.6,
                          "cap": 12.0, "source_position": "Saisie"},
                         {"nom": "IMG_0002.jpg", "lat": 46.8, "lon": 3.7,
                          "cap": 13.0, "source_position": "Saisie"}]),
                 encoding="utf-8")
    with pytest.raises(ValueError) as e:
        PC.point_du_rapport(f, "faute_de_frappe.jpg", exiger=True)
    assert "IMG_0001.jpg" in str(e.value) and "IMG_0002.jpg" in str(e.value)


def test_sans_exiger_un_nom_inconnu_rend_toujours_none(tmp_path):
    """Le repli reste la regle quand on n'a PAS nomme l'entree a la main."""
    f = tmp_path / "carte.html"
    f.write_text(_carte([{"nom": "IMG_0001.jpg", "lat": 46.7, "lon": 3.6,
                          "cap": 12.0, "source_position": "Saisie"}]),
                 encoding="utf-8")
    assert PC.point_du_rapport(f, "autre.jpg") is None


def test_un_fichier_qui_n_est_pas_une_carte_refuse_si_on_exige(tmp_path):
    f = tmp_path / "pas_une_carte.html"
    f.write_text("<html>rien</html>", encoding="utf-8")
    with pytest.raises(ValueError, match="donnees-carte"):
        PC.point_du_rapport(f, "IMG_0001.jpg", exiger=True)


def test_la_page_convertit_la_focale_sur_la_diagonale(gabarit):
    """L'equivalent 35 mm affiche se lit sur la DIAGONALE, pas sur un cote.

    ⚠️ CE CHIFFRE EST LU PAR LE CHEF DE PROJET pendant le calage, et c'est le
    seul repere qu'il ait pour juger si la focale trouvee est plausible face a
    la fiche de son telephone. Par le grand cote, un 4:3 sort 4 % trop long —
    27,0 mm pour un 26 mm sur 2048 x 1536 — et un ecart de 4 % sur la focale
    vaut 70 m de recul au calage. Un faux repere coute l'aller-retour que la
    page est faite pour eviter.

    Le depot porte la regle juste dans `camera.focale_px_depuis_exif` depuis le
    23/09/2026 ; elle n'avait pas ete propagee ici.
    """
    m = re.search(r"\$\{\(P\.f_px\s*\*\s*([0-9.]+)\s*/\s*(.+?)\)"
                  r"\.toFixed\(1\)\} mm eq\. 35", gabarit)
    assert m, "la conversion f_px -> mm eq. 35 a disparu du gabarit"
    facteur, diviseur = m.group(1), m.group(2).strip()
    assert facteur == "43.267", (
        f"la page multiplie par {facteur} : seule la diagonale du 24 x 36 "
        f"(43,267 mm) convient.")
    assert diviseur == "Math.hypot(D.photo.largeur, D.photo.hauteur)", (
        f"la page divise par {diviseur!r} : c'est une convention par COTE. "
        f"Il faut la diagonale en pixels.")


# ------------------------------------------------- d'ou vient la position de depart
def test_une_position_donnee_prime_sur_le_rapport_et_sur_l_exif():
    """⚠️ UN POINT SAISI A LA MAIN PEUT ETRE FAUX DE PLUS DE CENT METRES.

    Mesure du 02/10/2026 sur Joux-la-Ville, vue `Lointain.jpg` : le point du
    rapport placait la camera a 444 m du parc, alors que la largeur apparente
    de la carriere en demandait pres de 600. Sans moyen de poser le depart
    ailleurs, la page s'ouvrait a cent metres de la verite et les curseurs,
    bornes a 40 m, ne pouvaient pas l'y amener.
    """
    lon, lat, src = PC._depart_position(
        (47.5, 3.8), {"lat": 1.0, "lon": 2.0, "cap": 10.0, "source": "Saisie"},
        {"lat": 9.0, "lon": 9.0}, "x.jpg")
    assert (lat, lon) == (47.5, 3.8)
    assert "donnee" in src


def test_sans_position_donnee_le_rapport_prime_sur_l_exif():
    lon, lat, src = PC._depart_position(
        None, {"lat": 1.0, "lon": 2.0, "cap": None, "source": "Saisie"},
        {"lat": 9.0, "lon": 9.0}, "x.jpg")
    assert (lat, lon) == (1.0, 2.0)
    assert "Saisie" in src


def test_sans_rapport_on_retombe_sur_l_exif():
    lon, lat, src = PC._depart_position(None, None, {"lat": 9.0, "lon": 8.0},
                                        "x.jpg")
    assert (lat, lon) == (9.0, 8.0)
    assert "EXIF" in src


def test_sans_aucune_position_c_est_une_erreur():
    with pytest.raises(ValueError, match="x.jpg"):
        PC._depart_position(None, None, {"lat": None, "lon": None}, "x.jpg")


def test_les_curseurs_est_nord_couvrent_l_erreur_d_un_point_saisi(gabarit):
    """40 m ne suffisent pas : un point saisi rate de plus de 100 m.

    Le curseur sert a RATTRAPER la position de depart. Le borner a moins que
    l'erreur courante de cette position rend la page inutilisable sans
    retoucher le depart — ce qui est arrive sur Joux-la-Ville.
    """
    for axe in ("est", "nord"):
        m = re.search(rf'id="{axe}" min="(-?[\d.]+)" max="(-?[\d.]+)"', gabarit)
        assert m, f"curseur {axe} introuvable"
        assert float(m.group(1)) <= -150 and float(m.group(2)) >= 150, (
            f"curseur {axe} borne a [{m.group(1)}, {m.group(2)}] m : trop "
            f"etroit pour rattraper un point saisi a la main")


def test_la_focale_s_ouvre_aussi_sur_l_etalement_en_distance(gabarit):
    """⚠️ EXIGER DEUX POINTS EN HAUTEUR BLOQUE LES SITES PLATS.

    La focale etait ajustable seulement avec deux points a plus de 0,50 m du
    sol. Or sur une carriere il n'y a rien d'identifiable en hauteur : les
    seuls reperes sont les cretes de talus, et le MNT les porte deja, donc
    elles se saisissent a h = 0. La case restait grisee et la focale
    indeterminable — constat du 02/10/2026 sur Joux-la-Ville.

    L'etalement en DISTANCE separe tout aussi bien. Mesure sur cette vue : une
    pose rivale a f_px 2400 au lieu de 2894, reculee de 77 m, reproduit la
    carriere a 8 px pres — mais s'en ecarte de 235 px a 200 m et de 1 716 px a
    100 m, contre 2 a 3 px de precision de clic. Un rapport de distances de 3
    suffit donc largement.
    """
    m = re.search(r"l\.disabled = ([^;]+);", gabarit)
    assert m, "la regle d'ouverture de la focale a disparu du gabarit"
    regle = m.group(1)
    assert "varies < 2" in regle, "la regle sur la hauteur doit rester"
    assert "&&" in regle, (
        f"la regle est {regle!r} : elle ne connait que la hauteur. Il faut "
        f"ouvrir AUSSI sur l'etalement en distance.")
    assert "RAPPORT_DISTANCES" in gabarit, (
        "le seuil d'etalement en distance doit etre nomme et commente")


def test_la_hauteur_d_oeil_n_est_pas_libre_par_defaut(gabarit):
    """⚠️ C'EST LE PARAMETRE LE MIEUX CONNU, ET IL ABSORBAIT TOUT.

    `hauteur` etait dans les inconnues a chaque resolution. Avec des points
    tous au sol et tous a la meme distance — le cas d'une carriere vue de
    loin — le solveur l'echange contre le tangage et la distance. Mesure du
    02/10/2026 sur Joux-la-Ville : il a rendu 6,29 m puis 2,95 m pour un
    photographe debout, soit un oeil a hauteur de premier etage.

    Or un adulte qui tient un telephone a l'oeil est a 1,60 m a 20 cm pres.
    Liberer ce parametre ne gagne rien et masque les erreurs des autres.
    """
    m = re.search(r"const libres = \[([^\]]*)\]", gabarit)
    assert m, "la liste des inconnues a disparu"
    assert "'hauteur'" not in m.group(1), (
        f"la liste est [{m.group(1)}] : la hauteur d'oeil y est d'office")
    assert 'id="libreHauteur"' in gabarit, (
        "il faut une case pour la liberer quand on le veut vraiment")


def test_le_presse_papier_ne_ment_pas(gabarit):
    """⚠️ LA PAGE S'OUVRE EN file://, OU L'API PRESSE-PAPIER N'EXISTE PAS.

    `navigator.clipboard` n'est defini qu'en contexte securise — https ou
    localhost. Ouverte depuis le disque, la page n'avait pas l'objet, ne
    copiait rien, et affichait quand meme « Calage copié ». Constat du
    02/10/2026 : le chef de projet collait l'ancien contenu du presse-papier.
    """
    assert "execCommand" in gabarit, (
        "il faut une solution de repli quand navigator.clipboard est absent")
    assert "Copie impossible" in gabarit, (
        "la page doit pouvoir DIRE que la copie a echoue, et montrer le texte "
        "a selectionner. Annoncer « copié » dans tous les cas fait coller au "
        "chef de projet l'ancien contenu de son presse-papier.")


def test_les_points_d_appui_survivent_a_une_regeneration(gabarit):
    """⚠️ LES POINTS NE VIVENT QUE DANS LA PAGE OUVERTE.

    Ils ne sont nulle part sur le disque : regenerer la page les perdait tous.
    Le 02/10/2026 sur Joux-la-Ville, dix points places a la main allaient etre
    jetes pour corriger trois lignes de JavaScript. Le gabarit les relit donc
    du bloc de donnees, et `preparer` sait les y ecrire.
    """
    assert re.search(r"let points = .*D\.points", gabarit), (
        "le gabarit doit relire ses points d'appui dans le bloc de donnees")


def test_preparer_ecrit_les_points_dans_le_bloc_de_donnees():
    d = PC._bloc_points([{"u": 1.0, "v": 2.0, "X": 7.0, "Y": 8.0},
                         {"u": 3, "v": 4, "X": 9, "Y": 10, "hauteur": 2.5}])
    assert len(d) == 2
    assert d[0] == {"u": 1.0, "v": 2.0, "X": 7.0, "Y": 8.0, "hauteur": 0.0}
    assert d[1]["hauteur"] == 2.5


def test_un_point_incomplet_est_refuse():
    """Un point sans sa correspondance carte ne sert a rien et fausse le compte."""
    with pytest.raises(ValueError, match="X"):
        PC._bloc_points([{"u": 1.0, "v": 2.0}])


def test_le_curseur_de_focale_descend_jusqu_a_l_ultra_grand_angle(gabarit):
    """⚠️ UN TELEPHONE A TROIS FOCALES, ET LA PLUS COURTE SORTAIT DU CURSEUR.

    Le curseur allait de 1200 a 5000 px. Or l'ultra grand-angle — le « 0,5x »,
    present sur tout telephone recent — donne 707 px sur un cliche 2048 x 1536,
    soit 11,9 mm equivalents et 110 degres de champ. Mesure du 02/10/2026 sur
    Joux-la-Ville, vue PDV 6 : le solveur a trouve 707 par les points cliques,
    mais le chef de projet ne pouvait plus la retoucher a la main — la valeur
    etait sous le plancher du curseur.

    La borne basse doit donc couvrir l'ultra grand-angle, et la haute rester
    au-dela du x3 (environ 4600 px pour 78 mm).
    """
    m = re.search(r'id="f_px" min="([\d.]+)" max="([\d.]+)"', gabarit)
    assert m, "curseur de focale introuvable"
    bas, haut = float(m.group(1)), float(m.group(2))
    assert bas <= 600, (
        f"curseur borne a {bas:.0f} px : l'ultra grand-angle d'un telephone "
        f"(707 px sur 2048 x 1536) n'y entre pas")
    assert haut >= 4500, f"borne haute {haut:.0f} px : trop basse pour un x3"
