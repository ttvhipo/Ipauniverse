#!/usr/bin/env python3
"""Convert explicitly authorized IPAUniverse catalog entries for Feather."""
import argparse
import datetime as dt
import json
import logging
import math
import re
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, unquote
from urllib.request import Request, urlopen

BASE = 'https://ipauniverse.com/split_groups/group_{}.json'
LOG = logging.getLogger('catalog')


def https_url(value):
    if not isinstance(value, str) or any(c.isspace() or ord(c) < 32 for c in value):
        return False
    try:
        u = urlsplit(value)
        return u.scheme == 'https' and bool(u.hostname) and not u.username and not u.password and not u.fragment
    except ValueError:
        return False


def direct_approved(url, prefixes):
    if not https_url(url):
        return False
    u = urlsplit(url)
    path = unquote(u.path)
    if not path.lower().endswith('.ipa') or any(part in ('.', '..') for part in path.split('/')) or '\\' in path:
        return False
    for prefix in prefixes:
        if not https_url(prefix):
            continue
        p = urlsplit(prefix)
        if (u.netloc.lower() == p.netloc.lower() and not p.query and p.path.endswith('/')
                and path.startswith(unquote(p.path))):
            return True
    return False


def version_key(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d+(?:\.\d+){0,7}', value):
        return None
    parts = [int(x) for x in value.split('.')]
    return tuple(parts + [0] * (8 - len(parts)))


def date_key(value):
    try:
        return dt.date.fromisoformat(str(value)[:10]).isoformat()
    except ValueError:
        return None


def bytes_size(value):
    # IPAUniverse reports MB; AltStore requires bytes.
    try:
        n = float(value)
        return round(n * 1_000_000) if math.isfinite(n) and n > 0 else None
    except (ValueError, TypeError, OverflowError):
        return None


def text(value, default=''):
    return value.strip() if isinstance(value, str) and value.strip() else default


def read_json_url(url):
    for attempt in range(3):
        try:
            with urlopen(Request(url, headers={'User-Agent': 'AuthorizedFeatherCatalog/1.0', 'Accept': 'application/json'}), timeout=30) as r:
                return json.load(r)
        except HTTPError as e:
            if e.code == 404:
                raise
            if e.code != 429 and e.code < 500:
                raise
            if attempt == 2:
                raise
        except (URLError, TimeoutError):
            if attempt == 2:
                raise
        time.sleep(2 ** attempt)
    raise RuntimeError('unreachable')


def fetch_groups(max_groups):
    for i in range(1, max_groups + 1):
        try:
            rows = read_json_url(BASE.format(i))
        except HTTPError as e:
            if e.code == 404 and i > 1:
                LOG.info('Reached end of catalog at group %d', i)
                break
            raise
        if not isinstance(rows, list):
            raise ValueError(f'Group {i} is not an array')
        if not rows:
            if i == 1:
                raise ValueError('First catalog group is empty')
            break
        LOG.info('Group %d: %d entries', i, len(rows))
        yield from rows
        time.sleep(0.35)
    else:
        LOG.warning('Reached configured max_groups=%d; older apps may be outside scanned groups', max_groups)


def check_download(url):
    """Check that the approved URL responds like a file; never download the IPA."""
    try:
        req = Request(url, method='HEAD', headers={'User-Agent': 'AuthorizedFeatherCatalog/1.0'})
        with urlopen(req, timeout=20) as r:
            mime = r.headers.get_content_type()
            if r.status not in (200, 206) or mime in ('text/html', 'application/json', 'text/plain'):
                return False
            length = r.headers.get('Content-Length')
            return int(length) if length and length.isdigit() and int(length) > 0 else True
    except HTTPError as e:
        if e.code in (404, 410):
            return False
        # A rate limit, blocked HEAD or outage should not silently replace a feed.
        raise RuntimeError(f'Cannot verify download (HTTP {e.code}); leaving previous feed deployed') from e


def convert(rows, config, source_url, probe=None):
    approved = config['approved_apps']
    if not isinstance(approved, dict) or not approved:
        raise ValueError('Configure approved_apps with authorized bundle IDs and publisher URL prefixes first.')
    keep = config['keep_versions']
    if type(keep) is not int or not 1 <= keep <= 50:
        raise ValueError('keep_versions must be an integer from 1 to 50')
    for bid, settings in approved.items():
        if not isinstance(bid, str) or not isinstance(settings, dict) or not settings.get('download_prefixes') or not all(https_url(p) and urlsplit(p).path.endswith('/') and not urlsplit(p).query for p in settings['download_prefixes']):
            raise ValueError(f'Invalid approved_apps configuration for {bid}')
    grouped = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        bid = row.get('bundleID')
        if not isinstance(bid, str) or bid not in approved:
            continue
        rules = approved[bid]
        if not isinstance(row.get('versions'), list):
            continue
        for version in row['versions']:
            if not isinstance(version, dict):
                continue
            number = version.get('version')
            key = version_key(number)
            date = date_key(version.get('versionDate'))
            size = bytes_size(version.get('size'))
            url = version.get('downloadURL')
            if key is None or date is None or not size or not direct_approved(url, rules['download_prefixes']):
                continue
            icon = rules.get('iconURL') or row.get('icon')
            if not https_url(icon):
                continue
            v = {'version': number, 'date': date, 'size': size, 'downloadURL': url,
                 'localizedDescription': text(rules.get('description'), 'Authorized publisher release.')}
            if text(version.get('buildVersion')):
                v['buildVersion'] = version['buildVersion']
            if version_key(version.get('minOSVersion')) is not None:
                v['minOSVersion'] = version['minOSVersion']
            app = {'name': text(rules.get('name'), text(row.get('name'), bid)),
                   'bundleIdentifier': bid, 'developerName': text(rules.get('developerName'), 'Approved publisher'),
                   'localizedDescription': v['localizedDescription'], 'iconURL': icon}
            # Select the newest listing of each numeric version; tie-break deterministically.
            priority = (date, version_key(v.get('buildVersion')) or (), url)
            versions = grouped.setdefault(bid, {})
            versions.setdefault(key, []).append((priority, v, app))
    apps = []
    for bid, entries in grouped.items():
        chosen = []
        for key in sorted(entries, reverse=True):
            checked = set()
            for candidate in sorted(entries[key], key=lambda c: c[0], reverse=True):
                _, v, _ = candidate
                url = v['downloadURL']
                if url in checked:
                    continue
                checked.add(url)
                result = probe(url) if probe else True
                if result is False:
                    continue
                if type(result) is int:
                    v['size'] = result
                chosen.append(candidate)
                break
            if len(chosen) == keep:
                break
        if not chosen:
            continue
        app = dict(chosen[0][2])
        app['versions'] = [entry[1] for entry in chosen]
        latest = app['versions'][0]
        # Legacy Feather/AltStore fields mirror latest version.
        app.update(version=latest['version'], versionDate=latest['date'], size=latest['size'], downloadURL=latest['downloadURL'], versionDescription=latest['localizedDescription'])
        apps.append(app)
    apps.sort(key=lambda a: (a['name'].casefold(), a['bundleIdentifier']))
    missing = sorted(set(approved) - {app['bundleIdentifier'] for app in apps})
    if missing:
        # Do not publish a silently incomplete feed (e.g. due to a truncated scan).
        raise ValueError('No eligible direct release found for: ' + ', '.join(missing) + '. Check prefixes or raise max_groups.')
    if not apps:
        raise ValueError('No eligible apps; refusing to publish an empty feed.')
    return {'name': config['name'], 'identifier': config['identifier'], 'sourceURL': source_url, 'nsfw': False, 'apps': apps, 'news': []}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', default='config.json')
    parser.add_argument('--input', type=Path, help='Use a local catalog JSON array instead of fetching website groups.')
    parser.add_argument('--source-url', required=True)
    parser.add_argument('--output', type=Path, default=Path('public/source.json'))
    parser.add_argument('--skip-link-check', action='store_true', help='Skip HTTP HEAD checks (offline testing only).')
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')
    if not https_url(args.source_url):
        parser.error('--source-url must be a public HTTPS URL')
    config = json.loads(Path(args.config).read_text(encoding='utf-8'))
    if not config.get('approved_apps'):
        parser.error('Add authorized apps to approved_apps in config.json first.')
    limit = config.get('max_groups', 100)
    if type(limit) is not int or not 1 <= limit <= 2000:
        parser.error('max_groups must be 1–2000')
    rows = json.loads(args.input.read_text(encoding='utf-8')) if args.input else fetch_groups(limit)
    if args.input and not isinstance(rows, list):
        parser.error('--input must contain a catalog array')
    source = convert(rows, config, args.source_url, probe=None if args.skip_link_check else check_download)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temp = args.output.with_suffix('.tmp')
    temp.write_text(json.dumps(source, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    temp.replace(args.output)
    LOG.info('Generated %d unique apps and %d versions', len(source['apps']), sum(len(a['versions']) for a in source['apps']))


if __name__ == '__main__':
    main()
