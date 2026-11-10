"""Investing: every Canadian account type beyond TFSA/FHSA — RRSP, RESP,
RDSP, LIRA, RRIF and non-registered accounts."""
import os
import sys
import tempfile
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

# Isolate from the real instance/ dir, same pattern as test_validation.py.
_tmp_db = tempfile.NamedTemporaryFile(suffix='.json', delete=False)
_tmp_db.close()
import firestore_db
firestore_db._store.path = _tmp_db.name
firestore_db._store._data = {}

import app as appmod  # noqa: E402
from registered import ACCOUNT_TYPES, compute_room, over_contribution  # noqa: E402
app = appmod.app
app.config['TESTING'] = True

THIS_YEAR = datetime.now(timezone.utc).year


def _client_with_user(email):
    client = app.test_client()
    assert client.post('/api/signup', json={'email': email, 'password': 'password123'}).status_code == 200
    client.put('/api/profile', json={'name': 'Test'})
    return client


def _create(client, **fields):
    payload = {'name': 'Account', 'start_year': THIS_YEAR, **fields}
    r = client.post('/api/registered', json=payload)
    assert r.status_code == 200, r.get_json()
    return r.get_json()['account']


def _tx(year, kind, amount):
    return {'date': f'{year}-03-01', 'type': kind, 'amount': amount}


# ── Rules ───────────────────────────────────────────────────────────────

def test_rrsp_carries_room_forward_and_adds_annual_room():
    acc = {'type': 'rrsp', 'start_year': 2024, 'starting_room': 10000, 'annual_room': 5000}
    rows = compute_room(acc, [_tx(2024, 'contribution', 4000), _tx(2024, 'withdrawal', 3000)], 2025)
    assert rows[0]['available'] == 6000
    assert rows[1]['room'] == 11000  # 6,000 unused + 5,000 new; the withdrawal doesn't restore room


def test_rrsp_over_contribution_only_counts_beyond_2000_cushion():
    acc = {'type': 'rrsp', 'start_year': 2025, 'starting_room': 1000, 'annual_room': 0}
    assert over_contribution(acc, [_tx(2025, 'contribution', 2500)], 2025, 2025) == 0
    assert over_contribution(acc, [_tx(2025, 'contribution', 3500)], 2025, 2025) == 500


def test_resp_lifetime_cap_and_yearly_grant():
    acc = {'type': 'resp', 'start_year': 2025, 'prior_contributions': 45000}
    rows = compute_room(acc, [_tx(2025, 'contribution', 3000), _tx(2025, 'withdrawal', 1000)], 2026)
    assert rows[0]['room'] == 5000
    assert rows[0]['grant_eligible'] == 2500
    assert rows[0]['grant_earned'] == 500
    assert rows[0]['grant_room_left'] == 0
    assert rows[1]['lifetime_contributed'] == 48000  # withdrawals don't give lifetime room back
    assert rows[1]['grant_room_left'] == 2500
    assert over_contribution(acc, [_tx(2025, 'contribution', 6000)], 2025, 2026) == 1000


def test_rdsp_lifetime_cap():
    acc = {'type': 'rdsp', 'start_year': 2025, 'prior_contributions': 0}
    rows = compute_room(acc, [_tx(2025, 'contribution', 10000)], 2025)
    assert rows[0]['lifetime_remaining'] == 190000


def test_uncapped_accounts_track_net_and_never_warn():
    for acc_type in ('lira', 'rrif', 'non_registered'):
        acc = {'type': acc_type, 'start_year': 2025}
        txs = [_tx(2025, 'contribution', 900000), _tx(2025, 'withdrawal', 100), _tx(2026, 'contribution', 50)]
        rows = compute_room(acc, txs, 2026)
        assert rows[0]['net'] == 899900
        assert rows[1]['total_net'] == 899950
        assert 'available' not in rows[0]
        assert over_contribution(acc, txs, 2025, 2026) == 0


# ── API ─────────────────────────────────────────────────────────────────

def test_every_type_can_be_created_and_listed_with_metadata():
    client = _client_with_user('investing.all@example.com')
    for acc_type in ACCOUNT_TYPES:
        _create(client, type=acc_type, name=acc_type)
    data = client.get('/api/registered').get_json()
    assert [a['type'] for a in data['accounts']] == list(ACCOUNT_TYPES)
    assert {t['type'] for t in data['types']} == set(ACCOUNT_TYPES)
    resp = next(a for a in data['accounts'] if a['type'] == 'resp')
    assert resp['kind'] == 'lifetime' and resp['lifetime_limit'] == 50000 and resp['label'] == 'RESP'


def test_irrelevant_numbers_are_dropped_for_the_type():
    client = _client_with_user('investing.fields@example.com')
    acc = _create(client, type='non_registered', starting_room=999, prior_contributions=5, annual_room=7)
    assert (acc['starting_room'], acc['prior_contributions'], acc['annual_room']) == (0, 0, 0)
    rrsp = _create(client, type='rrsp', starting_room=20000, annual_room=6000)
    assert (rrsp['starting_room'], rrsp['annual_room']) == (20000, 6000)


def test_lifetime_prior_contributions_validated_against_cap():
    client = _client_with_user('investing.cap@example.com')
    r = client.post('/api/registered', json={'name': 'Kids', 'type': 'resp', 'start_year': THIS_YEAR,
                                             'prior_contributions': 50001})
    assert r.status_code == 400 and '50,000' in r.get_json()['error']


def test_rrsp_contribution_past_cushion_needs_confirmation():
    client = _client_with_user('investing.rrsp@example.com')
    acc = _create(client, type='rrsp', starting_room=1000)
    url = f"/api/registered/{acc['_id']}/transactions"
    date = f'{THIS_YEAR}-01-01'
    assert client.post(url, json={'type': 'contribution', 'date': date, 'amount': 2500}).status_code == 200
    r = client.post(url, json={'type': 'contribution', 'date': date, 'amount': 1000})
    assert r.status_code == 409 and r.get_json()['over_by'] == 500
    assert '$2,000 cushion' in r.get_json()['error']


def test_non_registered_never_asks_for_confirmation():
    client = _client_with_user('investing.nonreg@example.com')
    acc = _create(client, type='non_registered')
    url = f"/api/registered/{acc['_id']}/transactions"
    r = client.post(url, json={'type': 'contribution', 'date': f'{THIS_YEAR}-01-01', 'amount': 1000000})
    assert r.status_code == 200


def test_investing_pages_and_old_links_redirect():
    client = _client_with_user('investing.pages@example.com')
    acc = _create(client, type='tfsa', starting_room=1000)
    assert client.get('/investing').status_code == 200
    assert client.get(f"/investing/{acc['_id']}").status_code == 200
    r = client.get('/registered')
    assert r.status_code == 301 and r.headers['Location'].endswith('/investing')
    r = client.get(f"/registered/{acc['_id']}")
    assert r.status_code == 301 and r.headers['Location'].endswith(f"/investing/{acc['_id']}")
    assert client.get('/investing/missing').headers['Location'].endswith('/investing')


# ── RESP grant carry-forward ─────────────────────────────────────────────

def test_resp_unused_grant_carries_forward_up_to_1000_a_year():
    acc = {'type': 'resp', 'start_year': 2024, 'prior_contributions': 0, 'unused_grant': 0}
    rows = compute_room(acc, [_tx(2025, 'contribution', 6000), _tx(2026, 'contribution', 2500)], 2026)
    assert rows[0]['grant_earned'] == 0 and rows[0]['grant_carry_forward'] == 500  # nothing in 2024
    assert rows[1]['grant_carried_in'] == 500 and rows[1]['grant_max'] == 1000
    assert rows[1]['grant_eligible'] == 5000 and rows[1]['grant_earned'] == 1000  # $1,000 cap, not 20% of $6,000
    assert rows[1]['grant_carry_forward'] == 0
    assert rows[2]['grant_max'] == 500 and rows[2]['grant_earned'] == 500


def test_resp_unused_grant_entered_at_setup_and_yearly_cap():
    acc = {'type': 'resp', 'start_year': 2026, 'prior_contributions': 0, 'unused_grant': 2000}
    row = compute_room(acc, [_tx(2026, 'contribution', 1000)], 2026)[0]
    assert row['grant_max'] == 1000 and row['grant_max_eligible'] == 5000
    assert row['grant_earned'] == 200 and row['grant_room_left'] == 4000
    assert row['grant_carry_forward'] == 2300  # 2,000 + 500 - 200


def test_resp_grant_stops_at_7200_lifetime():
    acc = {'type': 'resp', 'start_year': 2019, 'prior_contributions': 0, 'unused_grant': 7000}
    txs = [_tx(y, 'contribution', 5000) for y in range(2019, 2027)]
    rows = compute_room(acc, txs, 2027)
    assert rows[-2]['grant_max'] == 200  # $1,000 a year for 7 years, then the last $200
    assert rows[-1]['grant_lifetime_earned'] == 7200
    assert sum(r['grant_earned'] for r in rows) == 7200
    assert rows[-1]['grant_max'] == 0 and rows[-1]['grant_carry_forward'] == 0


def test_unused_grant_only_kept_for_resp_and_validated():
    client = _client_with_user('resp.grant@example.com')
    assert _create(client, type='tfsa', starting_room=1000, unused_grant=500)['unused_grant'] == 0
    assert _create(client, type='resp', unused_grant=1500)['unused_grant'] == 1500
    r = client.post('/api/registered', json={'name': 'X', 'type': 'resp', 'start_year': THIS_YEAR, 'unused_grant': 8000})
    assert r.status_code == 400


# ── Market value ─────────────────────────────────────────────────────────

def test_market_value_is_optional_and_compared_to_net_invested():
    client = _client_with_user('market.value@example.com')
    acc = _create(client, type='tfsa', starting_room=10000)
    assert acc['market_value'] is None and acc['gain'] is None
    client.post(f"/api/registered/{acc['_id']}/transactions", json={'type': 'contribution', 'date': f'{THIS_YEAR}-01-02', 'amount': 5000})
    client.post(f"/api/registered/{acc['_id']}/transactions", json={'type': 'withdrawal', 'date': f'{THIS_YEAR}-01-03', 'amount': 1000})

    r = client.put(f"/api/registered/{acc['_id']}", json={'market_value': '4500.50'})
    updated = r.get_json()['account']
    assert updated['market_value'] == 4500.5
    assert updated['net_invested'] == 4000 and updated['gain'] == 500.5
    assert updated['market_value_date'] == datetime.now(timezone.utc).date().isoformat()

    # Editing other fields keeps the value and its date; clearing it stops tracking.
    appmod.sub(_uid(client), 'registered_accounts').document(acc['_id']).update({'market_value_date': '2026-01-01'})
    kept = client.put(f"/api/registered/{acc['_id']}", json={'name': 'Renamed'}).get_json()['account']
    assert kept['market_value'] == 4500.5 and kept['market_value_date'] == '2026-01-01'
    cleared = client.put(f"/api/registered/{acc['_id']}", json={'market_value': None}).get_json()['account']
    assert cleared['market_value'] is None and cleared['market_value_date'] is None


def test_market_value_must_be_a_non_negative_number():
    client = _client_with_user('market.bad@example.com')
    acc = _create(client, type='non_registered')
    assert client.put(f"/api/registered/{acc['_id']}", json={'market_value': -5}).status_code == 400
    assert client.put(f"/api/registered/{acc['_id']}", json={'market_value': 'lots'}).status_code == 400


def _uid(client):
    with client.session_transaction() as s:
        return s['user_id']
