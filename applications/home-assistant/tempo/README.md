# Tempo : dashboard et historique Home Assistant

## Contenu et intégration GitOps

Le Deployment conserve le PVC `home-assistant-config` sur `/config`, sa stratégie `Recreate`, le réseau et les autres intégrations. Aucun secret ni fichier `.storage` n'est ajouté au dépôt.

Kustomize génère une ConfigMap contenant :
- `tempo-package.yaml` : helper `input_text.tempo_calendrier`, capteur `sensor.tempo_couleur_aujourd_hui`, déclaration du dashboard ;
- `tempo-dashboard.yaml` : aujourd'hui, demain, date cible, fraîcheur et graphe d'états sur sept jours ;
- `install-package.py` : ajout ciblé d'un lien package dans la configuration persistante.

Les deux YAML sont montés en lecture seule sous `/config/tempo-package.yaml` et `/config/tempo-dashboard.yaml`. Les autres fichiers du PVC ne sont pas masqués. Les montages `subPath` ne reçoivent pas les mises à jour à chaud : le suffixe de hash Kustomize change la référence dans le Deployment et provoque un nouveau pod. La ConfigMap n'a pas besoin de droits d'écriture. L'initContainer utilise la même image HA que le conteneur principal, pour disposer de Python/PyYAML sans téléchargement à l'exécution.

## Vérifications impératives avant fusion

La configuration actuelle du PVC n'a pas été lue. La fusion déclenchera le déploiement ArgoCD habituel, pas la création de cette PR. **Avec `Recreate`, un refus de migration empêchera le nouveau pod de démarrer et rendra HA indisponible jusqu'à correction.** Vérifier les points ci-dessous avant fusion, et sauvegarder le PVC/base de données selon la procédure habituelle.

1. Vérifier qu'aucun helper, capteur ou dashboard Tempo n'est déjà déclaré, y compris dans les fichiers inclus et packages. Les anciens YAML livrés séparément ne doivent pas rester chargés en parallèle. Ne pas supprimer le helper/restauration de valeur à l'aveugle.
2. Cas simple : `homeassistant:` absent ou mapping YAML développé sans packages. Le script ajoute seulement `homeassistant.packages.tempo_gitops: !include tempo-package.yaml`. Il conserve les octets des autres réglages/commentaires et sauvegarde `configuration.yaml.before-tempo` avant remplacement atomique. Un lien identique est accepté sans écriture au redémarrage.
3. Cas personnalisé : `homeassistant: !include ...`, packages préexistants, blocs compacts, includes/tags dans `input_text`, `template` ou `lovelace`, ou configuration Tempo déjà présente. Le script refuse sans modifier le fichier. Intégrer manuellement le lien ci-dessous dans le mapping `homeassistant.packages`, en conservant toutes les autres entrées. Si `homeassistant` est inclus, modifier son fichier cible. Pour une organisation `!include_dir_named`, ne pas ajouter un second bloc `packages` : adapter l'organisation et l'initContainer dans la PR avant fusion. Les includes externes ne sont volontairement pas ouverts par le script.
4. Vérifier les éventuels filtres Recorder/History et les collisions dans le registre d'entités. Si HA a déjà un identifiant différent pour ce capteur, adapter le graphe. Le script ne lit pas `.storage`.

```yaml
homeassistant:
  packages:
    tempo_gitops: !include tempo-package.yaml
```

Cette déclaration s'ajoute à la configuration existante, elle ne la remplace pas. Si d'autres packages existent, leur présence ne pose pas problème à HA ; le contrôle automatique est simplement conservateur. Un lien `tempo_gitops` identique permet au script de continuer, après vérification humaine des collisions. Ne pas laisser un ancien bloc Tempo actif simultanément.

## Après fusion et synchronisation habituelle

- Vérifier les logs de l'initContainer `install-tempo` et la configuration HA dans Outils de développement → YAML. L'init ne lance pas une validation complète Home Assistant.
- Contrôler les deux identifiants d'entité et la présence du dashboard **Tempo**. Sans synchronisation, `INCONNU` est normal.
- Vérifier le fuseau HA lui-même (dates civiles locales ; le Deployment utilise déjà `Europe/Paris`, mêmes changements d'heure que Luxembourg).
- L'écriture n8n est une étape séparée : cette PR ne modifie ni n8n ni l'alerte Telegram. Une fois les entités installées, vérifier puis activer l'écriture dans une demande distincte.

## Historique et limites

Le capteur ne conserve une couleur que si la date correspond à aujourd'hui, la version du calendrier vaut 1, le statut vaut `CONFIRME` et la lecture a moins de 26 heures, sans horodatage futur. `now()` provoque le recalcul temporel, notamment au changement de date locale. Demain devenu aujourd'hui est sélectionné par sa date, jamais par la position dans le tableau. Les cartes masquent aussi une couleur non confirmée. Un arrêt de HA peut laisser des trous.

Aucun réglage Recorder n'est changé. Sans configuration personnalisée, sa rétention est de 10 jours. Les couleurs sont des états non numériques : pas de statistiques longue durée. Le graphe représente l'historique effectivement enregistré, sans reconstituer le passé et sans garantir les bandes aux trois teintes exactes.

Une rétention `purge_keep_days: 400` serait une décision séparée : elle s'appliquerait globalement et demanderait une évaluation de l'espace disque, de la sauvegarde et des filtres existants. Elle n'est pas activée ici.

## Tests hors cluster

```sh
python -m pip install PyYAML Jinja2
python -m unittest discover -s applications/home-assistant/tempo -v
```

Les tests utilisent des données synthétiques : ajout/idempotence/préservation du YAML, refus de configurations ambiguës, aujourd'hui/demain, passage de minuit, données périmées, futures, absentes, horodatage invalide et statut dégradé. Les fonctions HA de templating sont simulées dans Jinja2 : ce n'est pas un test du moteur HA réel.

Le rendu Kustomize a été vérifié sur une copie de cette application sans le générateur KSOPS (vide), sans déchiffrement de secrets. Contrôles : référence ConfigMap hashée, volumes, six ressources, stratégie Recreate. Aucun test runtime HA, contrôle du PVC réel, rendu navigateur ou déploiement n'a été exécuté. La CI existante ne couvre que l'image sd-cpp, pas cette application.

## Retour arrière

Ne pas réinitialiser ni supprimer le PVC. Un revert Git enlève les montages, mais **ne supprime pas le lien package ajouté au PVC** : avant le redémarrage sans montages, retirer uniquement `tempo_gitops` de la configuration persistante, ou restaurer `configuration.yaml.before-tempo` seulement si aucun changement ultérieur ne serait perdu. Conserver l'historique et `.storage`. Une sauvegarde `before-tempo` préexistante bloque une nouvelle migration pour éviter son écrasement.

## Références

- [Packages et règles de fusion](https://www.home-assistant.io/docs/configuration/packages/)
- [Capteurs Template](https://www.home-assistant.io/integrations/template/)
- [Dashboards YAML](https://www.home-assistant.io/dashboards/dashboards/)
- [Recorder](https://www.home-assistant.io/integrations/recorder/)
- [History graph](https://www.home-assistant.io/dashboards/history-graph/)
