# Modèle de référentiel BRVM

`modele_referentiel_brvm.csv` est un modèle **vide**. ACPO ne contient aucune liste de
sociétés saisie de mémoire : le référentiel doit être chargé depuis la liste officielle
publiée par la BRVM (ou une source autorisée), dont l'origine et la date sont enregistrées.

| Colonne | Obligatoire | Format |
|---|---|---|
| symbole | oui | Symbole boursier BRVM (majuscules) |
| nom | oui | Raison sociale |
| pays | oui | Code ISO (CI, SN, BF, BJ, ML, NE, TG, GW) ou libellé |
| secteur | non | CB, CD, EN, IN, SF, SP, TEL ou libellé BRVM |
| isin | non | Code ISIN (clé de contrôle vérifiée) |
| date_introduction | non | AAAA-MM-JJ ou JJ/MM/AAAA |
| date_radiation | non | idem — à renseigner pour les titres radiés (biais de survivance) |

Séparateur « ; » ou « , ». Encodage UTF-8 ou Windows-1252.
