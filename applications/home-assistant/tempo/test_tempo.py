"""Tests hors cluster : python -m unittest discover -s applications/home-assistant/tempo."""
import importlib.util
import json
from datetime import datetime, timedelta
from pathlib import Path
import unittest
from zoneinfo import ZoneInfo
import yaml
from jinja2 import Environment, StrictUndefined

HERE = Path(__file__).parent
spec = importlib.util.spec_from_file_location('install', HERE / 'install-package.py')
install = importlib.util.module_from_spec(spec)
spec.loader.exec_module(install)


class Migration(unittest.TestCase):
    def test_base_preserved_and_idempotent(self):
        base = '# commentaire\ndefault_config:\nhttp:\n  trusted_proxies: [10.42.0.0/16]\nautomation: !include automations.yaml\n'
        changed = install.migrate(base)
        self.assertTrue(changed.startswith(base))
        self.assertEqual(changed, install.migrate(changed))
        yaml.compose(changed)

    def test_existing_homeassistant(self):
        base = 'homeassistant:\n  name: Maison\n  time_zone: Europe/Paris\ninput_text:\n  autre:\n    max: 100\n'
        changed = install.migrate(base)
        root = yaml.compose(changed)
        ha = install.mapping(install.mapping(root)['homeassistant'])
        self.assertEqual(ha['name'].value, 'Maison')
        self.assertIn('packages', ha)
        self.assertIn('input_text:\n  autre:\n    max: 100', changed)
        self.assertEqual(changed, install.migrate(changed))

    def test_ambiguous_configs_rejected(self):
        for text in [
            'homeassistant: !include core.yaml\n',
            'homeassistant:\n  packages: !include_dir_named packages\n',
            'homeassistant:\n  packages:\n    other: !include other.yaml\n',
            'input_text: !include helpers.yaml\n',
            'input_text:\n  tempo_calendrier:\n    max: 255\n',
            'homeassistant: {name: Maison}\n',
            'default_config:\ndefault_config:\n',
        ]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                install.migrate(text)


class Templates(unittest.TestCase):
    def render(self, data, now):
        env = Environment(undefined=StrictUndefined)
        env.filters['from_json'] = lambda value, default: json.loads(value) if value not in ('unknown', 'unavailable') else default
        def as_datetime(value, default=None):
            try:
                return datetime.fromisoformat(value.replace('Z', '+00:00'))
            except (ValueError, TypeError, AttributeError):
                return default
        env.globals.update(
            states=lambda _: json.dumps(data) if data is not None else 'unknown',
            now=lambda: now, timedelta=timedelta,
            as_timestamp=lambda value, default=0: (value if isinstance(value, datetime) else as_datetime(value)).timestamp() if isinstance(value, datetime) or as_datetime(value) is not None else default,
            as_datetime=as_datetime,
            as_local=lambda value: value.astimezone(ZoneInfo('Europe/Paris')),
        )
        package = yaml.safe_load((HERE / 'tempo-package.yaml').read_text())
        sensor = package['template'][0]['sensor'][0]['state']
        cards = yaml.safe_load((HERE / 'tempo-dashboard.yaml').read_text())['views'][0]['cards']
        return env.from_string(sensor).render().strip(), [env.from_string(c['content']).render() for c in cards[:2]]

    def test_indicator_colors_and_unknown(self):
        now = datetime(2026, 12, 10, 7, 30, tzinfo=ZoneInfo('Europe/Paris'))
        for color, hex_color in [('BLEU', '#2196f3'), ('BLANC', '#ffffff'), ('ROUGE', '#e53935')]:
            data = {'v': 1, 'maj': now.isoformat(), 'jours': [
                ['2026-12-10', color, 'CONFIRME'], ['2026-12-11', color, 'CONFIRME']]}
            _, cards = self.render(data, now)
            for card in cards:
                self.assertIn(f'<font color="{hex_color}"><ha-icon icon="mdi:circle"></ha-icon></font>', card)
                self.assertIn(f'**{color}**', card)
                self.assertNotIn('style=', card)
        for data in [None, {}, {'v': 1, 'maj': now.isoformat(), 'jours': []},
                     {'v': 1, 'maj': now.isoformat(), 'jours': [['2026-12-10', 'INCONNU', 'ABSENT']]},
                     {'v': 1, 'maj': (now - timedelta(hours=27)).isoformat(), 'jours': [['2026-12-10', 'BLEU', 'CONFIRME']]}]:
            _, cards = self.render(data, now)
            for card in cards:
                self.assertIn('**Couleur inconnue**', card)
                self.assertNotIn('<ha-icon', card)

    def test_dates_freshness_and_status(self):
        now = datetime(2026, 12, 6, 23, 59, tzinfo=ZoneInfo('Europe/Paris'))
        data = {'v': 1, 'maj': now.isoformat(), 'jours': [['2026-12-06', 'BLEU', 'CONFIRME'], ['2026-12-07', 'ROUGE', 'CONFIRME']]}
        sensor, cards = self.render(data, now)
        self.assertEqual(sensor, 'BLEU')
        self.assertIn('**BLEU**', cards[0])
        self.assertIn('**ROUGE**', cards[1])
        self.assertEqual(self.render(data, now + timedelta(minutes=2))[0], 'ROUGE')
        for delta in (timedelta(hours=27), timedelta(minutes=-1)):
            state, cards = self.render(data, now + delta)
            self.assertEqual(state, 'INCONNU')
            self.assertNotIn('**BLEU**', cards[0])
        data['jours'][0][2] = 'DEGRADE'
        state, cards = self.render(data, now)
        self.assertEqual(state, 'INCONNU')
        self.assertNotIn('**BLEU**', cards[0])
        self.assertEqual(self.render(None, now)[0], 'INCONNU')
        data['maj'] = 'invalide'
        self.assertEqual(self.render(data, now)[0], 'INCONNU')


if __name__ == '__main__':
    unittest.main()
