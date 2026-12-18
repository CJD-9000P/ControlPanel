import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from cjd_panel.oven_directory import DirectoryConflict, DirectoryUnavailable, OvenDirectory


class OvenDirectoryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.a = {'id': 'a' * 32, 'name': 'Casa', 'url': 'http://127.0.0.1:8080/'}
        self.b = {'id': 'b' * 32, 'name': 'Taller', 'url': 'http://127.0.0.1:8081/'}
        self.c = {'id': 'c' * 32, 'name': 'Simulador', 'url': 'http://127.0.0.1:8082/'}
        self.key = 'e' * 64
        self.primary = self.member('primary', self.a)
        self.secondary = self.member('secondary', self.b, self.a['url'])
        self.secondary.next_refresh = float('inf')

    def member(self, folder, local, coordinator=''):
        path = self.root / folder
        path.mkdir()
        (path / 'oven-directory.json').write_text(json.dumps([self.a, self.b]))
        settings = {'id': local['id'], 'local_url': local['url'], 'token': self.key, 'coordinator': coordinator}
        (path / 'oven-directory-member.json').write_text(json.dumps(settings))
        return OvenDirectory.load(path)

    def test_change_from_a_member_arrives_at_the_coordinator_and_can_be_reloaded(self):
        previous = self.primary.snapshot()['revision']

        def send(data):
            return self.primary.commit(data['entries'], data['revision'])['entries']

        with patch.object(self.secondary, 'remote', side_effect=send):
            updated = self.secondary.save_panel_view(
                {'name': 'Taller nuevo', 'url': self.b['url'], 'peers': [self.a, self.c], 'revision': previous}, {})
        self.assertEqual(updated['name'], 'Taller nuevo')
        self.assertEqual([row['name'] for row in self.primary.panel_view({})['peers']],
                         ['Taller nuevo', 'Simulador'])
        self.assertEqual(OvenDirectory.load(self.root/'primary').snapshot(), self.primary.snapshot())
        with self.assertRaises(DirectoryConflict):
            self.primary.commit([self.a, self.b], previous)
        self.primary.commit([self.a, self.c], updated['revision'])
        with patch.object(self.secondary, 'remote', return_value=self.primary.snapshot()['entries']):
            self.secondary.refresh()
        self.assertEqual(self.secondary.panel_view({'name': 'Taller original'})['peers'], [self.a, self.c])
        self.assertEqual(self.secondary.panel_view({'name': 'Taller original'})['name'], 'Taller original')

    def test_missing_coordinator_retains_cache_and_rejects_mutation(self):
        previous = self.secondary.snapshot()
        with patch.object(self.secondary, 'remote', side_effect=DirectoryUnavailable('Sin conexión')):
            self.secondary.refresh()
            self.assertFalse(self.secondary.panel_view({})['available'])
            with self.assertRaises(DirectoryUnavailable):
                self.secondary.save_panel_view(
                    {'name': 'Taller nuevo', 'url': self.b['url'], 'peers': [self.a],
                     'revision': previous['revision']}, {})
        self.assertEqual(self.secondary.snapshot(), previous)
        self.assertTrue(self.primary.accepts(self.key))
        self.assertFalse(self.primary.accepts('0' * 64))
        self.assertFalse(self.secondary.accepts(self.key))
