"""Offline integrity/contract checks for the #51 public research snapshot."""
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPORT = ROOT.parent.parent / 'TWAP_FEASIBILITY.md'

def verify():
    rows = []
    for name in ('manifest.json', 'manifest-extra.json'):
        for item in json.loads((ROOT / name).read_text())['sources']:
            raw = (ROOT / item['file']).read_bytes()
            assert item['status'] == 200, item['file']
            assert len(raw) == item['bytes'], item['file']
            assert hashlib.sha256(raw).hexdigest() == item['sha256'], item['file']
            assert item['authenticated'] is False and item['method'] == 'GET'
            rows.append(item['file'])
    schema = json.loads((ROOT / 'polybolt-asyncapi.json').read_text())['components']['schemas']
    point = schema['TwapPoint']['properties']
    assert point['window_seconds']['const'] == 60
    assert point['source']['enum'] == ['chainlink']
    assert point['full_accuracy_value']['type'] == 'string'
    assert 'milliseconds' in point['timestamp']['description']
    overview = (ROOT / 'polybolt-overview.md').read_text()
    symbol_line = next(line for line in overview.splitlines() if line.startswith('| `price.crypto.twap`') and 'xrpusd' in line)
    assert all(symbol in symbol_line for symbol in ('btcusd', 'ethusd', 'solusd', 'xrpusd'))
    assert 'at no cost' in (ROOT / 'polybolt-key-request.txt').read_text()
    signup = (ROOT / 'chainlink-sign-up.md').read_text()
    assert 'No free tier' in signup and '$150/month' in signup
    feeds = json.loads((ROOT / 'chainlink-public-discovery.json').read_text())['feeds']
    assert len(feeds) == 8
    assert {x['baseAsset'] for x in feeds} == {'BTC', 'ETH', 'SOL', 'XRP'}
    assert all(x['schemaVersion'] == 'V3' and x['attributeType'] == 'CexPrice' for x in feeds)
    text = REPORT.read_text()
    for target in re.findall(r'\]\(([^)]+)\)', text):
        if '://' not in target and not target.startswith('#'):
            assert (REPORT.parent / target.split('#')[0]).exists(), target
    assert all(x in text for x in ('GO', 'BLOCKED', 'NO-GO', '0752c404ea14e2cc633994f7cb37595a6dc19d26'))
    return {
        'result': 'PASS',
        'scope': 'Offline source integrity, local links and documented contract only; no runtime subscription or independent review',
        'source_files_verified': len(rows),
        'public_discovery': {'feed_count': len(feeds), 'twap_ids_verified': 0},
        'contract_checks': ['four documented symbols', '60s Chainlink-only TwapPoint', 'decimal string and milliseconds', 'free key application', 'paid direct self-service'],
    }

if __name__ == '__main__':
    result = verify()
    expected = json.loads((ROOT / 'validation.json').read_text())
    assert result == expected
    print(json.dumps(result, ensure_ascii=False, indent=2))
