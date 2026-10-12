#!/usr/bin/env python3
"""La scene montee doit etre celle de la pose.

⚠️ CE QUE CE TEST PROTEGE. `exporter(num, sortie, pose=..., scn=None)` retombe
sur `lecture_dxf.lire(M.DXF)` — le DXF de SARNOIS, ou le module etait cloue a
l'origine. Le 12/10/2026, un appel sans `scn` a monte la scene de Sarnois avec
la camera de Bray-Saint-Aignan, a 207 km l'une de l'autre.

Le defaut etait MUET et ne ressemblait pas a une erreur : la chaine tournait.
`portee_scene` a rendu 207 346 m au lieu de 400, `capteur_ombre` a pris ce
rayon au pas de 2 m, soit 21,5 milliards d'iterations — une heure de calcul
pour 0,25 % du travail et 6 Go de RAM. Il a fallu lire les variables locales
du processus vivant pour comprendre.

Un repli silencieux sur un autre projet coute donc une machine bloquee sans
message. C'est ce qu'on rend bruyant ici.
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


def _parc(est, nord, cote=40.0):
    """Quatre tables autour de (est, nord)."""
    return _Scn([_Table([[est + dx, nord + dy, 100.0],
                         [est + dx + cote, nord + dy, 100.0],
                         [est + dx + cote, nord + dy + cote, 100.0],
                         [est + dx, nord + dy + cote, 100.0]])
                 for dx in (0.0, 60.0) for dy in (0.0, 60.0)])


#: Bray-Saint-Aignan et Sarnois, les deux projets de l'incident.
BRAY = (651309.2, 6749114.6)
SARNOIS = (651106.0, 6943411.0)


def test_une_camera_dans_sa_scene_passe():
    """Le cas normal : la vue 6 de Bray avec le parc de Bray, a 109 m."""
    EB.verifier_scene_et_pose(_parc(BRAY[0] - 100, BRAY[1] + 100), *BRAY)


def test_une_vue_eloignee_passe_encore():
    """⚠️ LE GARDE-FOU NE DOIT PAS MORDRE SUR UNE VUE LOINTAINE LEGITIME.

    Joux-la-Ville est prise a 470 m de la carriere, et un panorama de vallee
    peut porter a quelques kilometres. Le seuil est la pour attraper un
    MAUVAIS PROJET, pas pour juger un cadrage.
    """
    EB.verifier_scene_et_pose(_parc(BRAY[0] + 3000, BRAY[1] + 2000), *BRAY)


def test_la_scene_de_sarnois_avec_la_camera_de_bray_est_refusee():
    """L'incident lui-meme : 207 km, et la chaine partait quand meme."""
    with pytest.raises(ValueError, match="km de la table la plus proche"):
        EB.verifier_scene_et_pose(_parc(*SARNOIS), *BRAY)


def test_le_message_nomme_la_cause():
    """Un refus ne sert a rien s'il n'indique pas quoi faire.

    ⚠️ ON N'AFFIRME PAS UNE DISTANCE PRECISE. Le premier jet de ce test
    exigeait « 207 » dans le message, en recopiant le chiffre de l'incident.
    Mais 207 346 m etait la PORTEE — la table la plus LOINTAINE plus la marge
    — alors que le garde-fou mesure la plus PROCHE, et sur un parc factice.
    Le test echouait a 194,3 km sur un code juste : il mesurait mon decor, pas
    le comportement.
    """
    with pytest.raises(ValueError) as e:
        EB.verifier_scene_et_pose(_parc(*SARNOIS), *BRAY)
    msg = str(e.value)
    assert "Sarnois" in msg and "scn" in msg
    assert "km" in msg                            # la distance, en clair
    assert "651309" in msg                        # la camera, pour la situer


def test_une_scene_sans_table_ne_bloque_pas():
    """Certaines scenes n'ont pas de table : on ne peut rien conclure."""
    EB.verifier_scene_et_pose(_Scn([]), *BRAY)
    EB.verifier_scene_et_pose(object(), *BRAY)


def test_le_seuil_se_regle():
    """Un dossier a la geometrie inhabituelle doit pouvoir desserrer."""
    loin = _parc(BRAY[0] + 8000, BRAY[1])
    with pytest.raises(ValueError):
        EB.verifier_scene_et_pose(loin, *BRAY)
    EB.verifier_scene_et_pose(loin, *BRAY, limite=20000.0)


def test_la_portee_restait_raisonnable_dans_le_bon_cas():
    """Le symptome qui a coute l'heure : la portee, et ce qu'elle declenche.

    `capteur_ombre` prend `max(RAYON_SOL, portee)` pour rayon, au pas de 2 m :
    le nombre de cellules croit comme le CARRE de la portee. A 400 m il en
    fait 160 000 ; a 207 km, 21,5 milliards.
    """
    bon = EB.portee_scene(_parc(BRAY[0] - 100, BRAY[1] + 100), *BRAY)
    assert bon == pytest.approx(400.0, abs=120.0)
    mauvais = EB.portee_scene(_parc(*SARNOIS), *BRAY)
    assert mauvais > 190000.0
    cellules = (2 * int(max(EB.RAYON_SOL, mauvais) / EB.PAS_SOL)) ** 2
    assert cellules > 2e10
