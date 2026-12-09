"""Ajoute uniquement le lien vers le package, sans réécrire le YAML utilisateur."""
from pathlib import Path
import os
import shutil
import sys
import yaml
from yaml.nodes import MappingNode, ScalarNode

INCLUDE = 'tempo-package.yaml'


def mapping(node):
    if not isinstance(node, MappingNode) or node.flow_style:
        raise ValueError('Bloc YAML externe/compact non pris en charge : intégrer le package Tempo manuellement (README).')
    pairs = {}
    for key, value in node.value:
        if key.value in pairs:
            raise ValueError('Clé YAML dupliquée : corriger la configuration avant installation.')
        pairs[key.value] = value
    return pairs


def walk(node):
    yield node
    if isinstance(node, MappingNode):
        for key, value in node.value:
            yield from walk(key)
            yield from walk(value)
    elif isinstance(node, yaml.nodes.SequenceNode):
        for child in node.value:
            yield from walk(child)


def migrate(text):
    root = yaml.compose(text)
    top = mapping(root)
    # Refus conservateur si les anciens fichiers Tempo ont déjà été installés.
    if 'tempo_calendrier' in text or 'tempo_couleur_aujourd_hui' in text or 'tempo-famille' in text:
        raise ValueError('Configuration Tempo préexistante : migrer manuellement, sans créer de doublons (README).')
    for integration in ('input_text', 'template', 'lovelace'):
        node = top.get(integration)
        if node is not None and any(child.tag.startswith('!') for child in walk(node)):
            raise ValueError('Include/tag externe dans ' + integration + ' : vérifier les collisions et intégrer manuellement (README).')
    ha = top.get('homeassistant')
    if ha is None:
        return text.rstrip() + '\n\nhomeassistant:\n  packages:\n    tempo_gitops: !include tempo-package.yaml\n'
    entries = mapping(ha)
    packages = entries.get('packages')
    if packages is None:
        pos = ha.start_mark.index
        indent = ha.start_mark.column
        return text[:pos] + 'packages:\n' + ' ' * (indent + 2) + 'tempo_gitops: !include tempo-package.yaml\n' + ' ' * indent + text[pos:]
    entries = mapping(packages)
    existing = entries.get('tempo_gitops')
    if existing is not None:
        if isinstance(existing, ScalarNode) and existing.tag == '!include' and existing.value == INCLUDE:
            return text
        raise ValueError('Le package tempo_gitops existe avec une autre valeur : aucune modification.')
    if entries:
        raise ValueError('Packages préexistants : vérifier les collisions et ajouter tempo_gitops manuellement (README).')
    pos = packages.start_mark.index
    indent = packages.start_mark.column
    return text[:pos] + 'tempo_gitops: !include tempo-package.yaml\n' + ' ' * indent + text[pos:]


def main():
    path = Path(sys.argv[1] if len(sys.argv) > 1 else '/config/configuration.yaml')
    old = path.read_text()
    new = migrate(old)
    # Compose accepte les tags HA sans les résoudre ni ouvrir les secrets/includes.
    yaml.compose(new)
    if old == new:
        print('Package Tempo déjà référencé, aucun changement.')
        return
    backup = path.with_name('configuration.yaml.before-tempo')
    if backup.exists():
        raise ValueError('Sauvegarde before-tempo existante : vérifier manuellement avant une nouvelle migration.')
    shutil.copy2(path, backup)
    temp = path.with_name('.configuration.yaml.tempo-tmp')
    try:
        temp.write_text(new)
        shutil.copymode(path, temp)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
    print('Lien package Tempo ajouté ; sauvegarde configuration.yaml.before-tempo conservée.')


if __name__ == '__main__':
    main()
