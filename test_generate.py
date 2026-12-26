import copy
import unittest
from generate import convert, direct_approved, version_key

SOURCE = 'https://example.org/repo/source.json'
PREFIX = 'https://example.org/authorized/releases/'
CFG = {'name': 'Test Repository', 'identifier': 'org.example.repo', 'keep_versions': 1,
       'approved_apps': {'org.example.app': {'download_prefixes': [PREFIX]}}}

def release(number, date='2026-01-01', url=None):
    return {'version': number, 'versionDate': date, 'size': 1.25, 'downloadURL': url or PREFIX + number + '.ipa'}

def row(versions, bid='org.example.app', name='Example'):
    return {'bundleID': bid, 'name': name, 'icon': 'https://example.org/icon.png', 'versions': versions}

class CatalogTests(unittest.TestCase):
    def test_numeric_version_beats_upload_date(self):
        apps = convert([row([release('2.9','2026-12-01'), release('2.10','2026-02-01')])], CFG, SOURCE)['apps']
        self.assertEqual(len(apps), 1)
        self.assertEqual(apps[0]['version'], '2.10')
        self.assertEqual(apps[0]['size'], 1250000)

    def test_merge_duplicates_and_history(self):
        cfg = copy.deepcopy(CFG)
        cfg['keep_versions'] = 3
        apps = convert([row([release('1.0'), release('2.0')]), row([release('2.0'), release('3.0'), release('2.0.0')])], cfg, SOURCE)['apps']
        self.assertEqual(len(apps), 1)
        self.assertEqual([version_key(v['version']) for v in apps[0]['versions']], [version_key(v) for v in ['3.0','2.0','1.0']])
        self.assertEqual(apps[0]['downloadURL'], apps[0]['versions'][0]['downloadURL'])

    def test_other_bundle_ids_filtered(self):
        apps = convert([row([release('1.0')]), row([release('3.0')], 'org.other.app')], CFG, SOURCE)['apps']
        self.assertEqual(len(apps), 1)

    def test_invalid_urls(self):
        for url in ['https://gofile.io/d/abc', 'not a URL', 'https://example.org/authorized/releases/file.html', 'https://example.org.evil/authorized/releases/f.ipa', PREFIX+'../f.ipa', PREFIX+'%2e%2e/f.ipa']:
            self.assertFalse(direct_approved(url, [PREFIX]))
        self.assertTrue(direct_approved(PREFIX+'test.ipa', [PREFIX]))

    def test_404_latest_falls_back(self):
        apps = convert([row([release('2.0'), release('1.0')])], CFG, SOURCE, probe=lambda u: False if '2.0' in u else 6281)['apps']
        self.assertEqual(apps[0]['version'], '1.0')
        self.assertEqual(apps[0]['size'], 6281)

    def test_missing_approved_app_fails(self):
        with self.assertRaises(ValueError):
            convert([row([release('1.0')], 'org.other.app')], CFG, SOURCE)

    def test_malformed_row_ignored(self):
        data = [None, {}, row([None, {}, release('4.0','bad-date'), release('1.0')])]
        self.assertEqual(convert(data, CFG, SOURCE)['apps'][0]['version'], '1.0')

    def test_empty_allowlist_fails(self):
        with self.assertRaises(ValueError):
            convert([], dict(CFG, approved_apps={}), SOURCE)

if __name__ == '__main__':
    unittest.main()
