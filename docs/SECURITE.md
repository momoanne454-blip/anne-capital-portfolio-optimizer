# Audit de sécurité ACPO (v1.0.1)

Chaque faille corrigée est rejouée par un test dans `tests/integration/test_security.py`.

| # | Faille | Gravité | Correctif |
|---|---|---|---|
| 1 | **Injection de formules Excel** : un nom de société, de portefeuille ou de rapport commençant par `=`, `+`, `-` ou `@` (fichier importé, site BRVM, saisie) devenait une formule active dans le rapport Excel (`HYPERLINK` vers un site piégé, DDE). | Élevée | Toute cellule texte de ce type est stockée comme texte ; seules les formules `SUM` écrites par ACPO restent actives. |
| 2 | **Sauvegarde piégée** : un fichier `.sqlite` restauré pouvait apporter un déclencheur caché, qui aurait ensuite modifié des cours en silence ou neutralisé le journal d'audit. | Élevée | À la restauration, déclencheurs, vues et index doivent être identiques à ceux d'ACPO, sinon le fichier est refusé. `PRAGMA trusted_schema = OFF`. |
| 3 | **Rétrogradation HTTP** : une redirection depuis brvm.org pouvait mener vers une adresse HTTP ou un autre site, dont les données auraient été acceptées. | Moyenne | Seules les adresses HTTPS sont acceptées, et la page finale doit rester sur le même site. |
| 4 | **Analyse XML des classeurs** : openpyxl utilisait l'analyseur XML standard. | Faible | `defusedxml` ajouté et embarqué dans l'exécutable. |
| 5 | **Chaîne de construction** : actions GitHub référencées par étiquette modifiable, droit d'écriture sur le dépôt pour toute la construction. | Moyenne | Actions figées par empreinte (SHA) ; lecture seule par défaut, écriture réservée au job de publication. |

## Points vérifiés sans faille
- **Injection SQL** : toutes les requêtes sont paramétrées, et le seul nom de colonne variable passe par une liste blanche.
- **Rapports PDF** : les textes sont échappés avant leur mise en forme.
- **Fichiers importés** : zip bomb, macros (jamais exécutées), fichiers corrompus et 20 fichiers aléatoires sont rejetés sans plantage.
- **Exécution de commandes** : aucun `eval`, `exec`, `pickle` ni appel au shell.

## Risques résiduels (hors code)
- L'exécutable n'est pas signé : seul un certificat de signature de code (payant) permet de garantir à l'utilisateur qu'il n'a pas été modifié.
- La base et les paramètres ne sont pas chiffrés. Ils sont protégés par la session Windows, qu'il faut verrouiller ; chiffrer le disque avec BitLocker est recommandé.
