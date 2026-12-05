# -*- coding: utf-8 -*-
"""Duplicate object names: the (name, index) addressing model.

Lumerical has no persistent object id. `getid` returns PATH STRINGS, and two
objects sharing a name return the SAME string, so a path cannot separate them.
The engine's addressing unit is (name, index), where index is 1-based in
object-tree order, and it only exists on the indexed forms:

    getnamednumber("name")              -> how many objects share the name
    getnamed("name", prop, i)           -> read the i-th
    setnamed("name", prop, value, i)    -> write the i-th
    get(prop, i) / set(prop, value, i)  -> i-th SELECTED object
    select("name") ; getnumber()        -> selects them ALL

The dangerous asymmetry these tests pin: an UNINDEXED read returns the smallest
value among same-named objects (not the first), while an UNINDEXED write and
delete apply to ALL of them. Before this fix the bridge did both silently, so
`model_get("mesh")` reported one object's values and `model_set("mesh", ...)`
rewrote its namesake too.
"""
import os
import sys
from pathlib import Path

import pytest

_PKG = str(Path(__file__).resolve().parents[1])
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, _PKG)
os.environ.setdefault('LUMERICAL_HOME', '.')

import fake_engine  # noqa: E402

fake_engine.install()

from fdtd_mcp.bridge import FdtdBridge  # noqa: E402


@pytest.fixture(autouse=True)
def _fake_lumapi():
    """Re-assert the fake engine before each test.

    Other modules (tests/test_sanitize.py, tests/test_bridge_protocol.py) put a
    stub lumapi into sys.modules whose FDTD() returns None, so relying on import
    order would make these tests depend on which module pytest imported last.
    """
    fake_engine.install()
    yield


@pytest.fixture()
def b():
    b = FdtdBridge()
    b._cmd_session_new({})
    return b


def _two_rects(b, name='dup', x1=1e-7, x2=9e-7):
    """Create two root-level objects that share one name.

    Properties are set on a temporary unique name BEFORE the final rename,
    mirroring what model_add does: setnamed() on an already-shared name would
    broadcast to both. The two objects end up with distinct x values whose
    index order follows the engine's tree ordering, so callers compare value
    SETS rather than assuming which index holds which.
    """
    for i, xv in enumerate((x1, x2), start=1):
        tmp = '%s_tmp%d' % (name, i)
        b._call_lsf('addrect')
        b._call_lsf('set', 'name', tmp)
        b._call_lsf('setnamed', tmp, 'x', xv)
        b._call_lsf('set', 'name', name)


def test_name_is_not_unique(b):
    """/getnamednumber is the only way to learn a name is shared."""
    _two_rects(b)
    assert b._count_named('dup') == 2
    assert b._count_named('nonexistent_xyz') == 0
    assert b._count_named('FDTD') == 1


def test_indexed_read_distinguishes_duplicates(b):
    _two_rects(b)
    v1 = b._read_named('dup', 'x', 1)
    v2 = b._read_named('dup', 'x', 2)
    # Index order follows the object tree, so assert the SET of values, then
    # that the two indexes really are different objects.
    assert sorted([v1, v2]) == [pytest.approx(1e-7), pytest.approx(9e-7)]
    assert v1 != v2


def test_unindexed_read_returns_smallest_not_first(b):
    """The engine's documented behaviour, and the reason a bare read lies."""
    _two_rects(b, x1=9e-7, x2=1e-7)   # one of them is larger
    bare = b._read_named('dup', 'x')
    assert bare == pytest.approx(1e-7), (
        'unindexed getnamed returns the smallest value, not the first object')


def test_resolve_objects_reports_ambiguity(b):
    _two_rects(b)
    res = b._resolve_objects('dup')
    assert res['count'] == 2 and res['ambiguous'] is True
    assert b._resolve_objects('FDTD')['ambiguous'] is False


def test_indexed_write_touches_one_object_only(b):
    _two_rects(b)
    before1 = b._read_named('dup', 'x', 1)
    before2 = b._read_named('dup', 'x', 2)
    b._call_lsf('setnamed', 'dup', 'x', 5e-7, 2)
    after1 = b._read_named('dup', 'x', 1)
    after2 = b._read_named('dup', 'x', 2)
    assert after2 == pytest.approx(5e-7)
    assert after1 == pytest.approx(before1), 'namesake must be untouched'
    assert before2 != after2


def test_unindexed_write_broadcasts(b):
    """Why model_set must refuse an ambiguous name: setnamed hits them all."""
    _two_rects(b)
    b._call_lsf('setnamed', 'dup', 'x', 3e-7)
    assert b._read_named('dup', 'x', 1) == pytest.approx(3e-7)
    assert b._read_named('dup', 'x', 2) == pytest.approx(3e-7)


# ---------------------------------------------------------------------------
# Tool-level behaviour
# ---------------------------------------------------------------------------

def test_model_get_returns_every_duplicate(b):
    """Previously reported ONE object and dropped the rest silently."""
    _two_rects(b)
    r = b._cmd_model_get({'name': 'dup'})
    assert r['ambiguous'] is True
    assert r['count'] == 2
    xs = sorted(o['x'] for o in r['objects'])
    assert xs == [pytest.approx(1e-7), pytest.approx(9e-7)]
    assert sorted(o['object_index'] for o in r['objects']) == [1, 2]
    assert 'hint' in r


def test_model_get_with_index_returns_flat_result(b):
    _two_rects(b)
    at2 = b._read_named('dup', 'x', 2)
    r = b._cmd_model_get({'name': 'dup', 'index': 2})
    assert 'objects' not in r
    assert r['object_index'] == 2
    assert r['x'] == pytest.approx(at2)


def test_model_get_unique_name_keeps_old_shape(b):
    r = b._cmd_model_get({'name': 'FDTD'})
    assert 'objects' not in r
    assert r['type'] == 'FDTD'


def test_model_get_rejects_out_of_range_index(b):
    _two_rects(b)
    with pytest.raises(Exception) as ei:
        b._cmd_model_get({'name': 'dup', 'index': 3})
    assert 'index must be 1..2' in str(ei.value)


def test_model_set_refuses_ambiguous_name(b):
    """The worst old failure mode: silently rewriting a namesake."""
    _two_rects(b)
    before1 = b._read_named('dup', 'x', 1)
    before2 = b._read_named('dup', 'x', 2)
    with pytest.raises(Exception) as ei:
        b._cmd_model_set({'name': 'dup', 'properties': {'x': 4e-7}})
    msg = str(ei.value)
    assert '2 objects are named' in msg
    assert 'index=N' in msg
    # nothing was written
    assert b._read_named('dup', 'x', 1) == pytest.approx(before1)
    assert b._read_named('dup', 'x', 2) == pytest.approx(before2)


def test_model_set_with_index_writes_one(b):
    _two_rects(b)
    other_before = b._read_named('dup', 'x', 1)
    r = b._cmd_model_set({'name': 'dup', 'index': 2,
                          'properties': {'x': 4e-7}})
    assert r['status'] == 'ok'
    assert r['index'] == 2
    assert b._read_named('dup', 'x', 2) == pytest.approx(4e-7)
    assert b._read_named('dup', 'x', 1) == pytest.approx(other_before)


def test_model_set_all_true_still_broadcasts(b):
    """Capability is preserved, it just has to be asked for."""
    _two_rects(b)
    r = b._cmd_model_set({'name': 'dup', 'all': True,
                          'properties': {'x': 6e-7}})
    assert r['status'] == 'ok'
    assert r['applied_to_all'] is True
    assert b._read_named('dup', 'x', 1) == pytest.approx(6e-7)
    assert b._read_named('dup', 'x', 2) == pytest.approx(6e-7)


def test_model_delete_refuses_ambiguous_name(b):
    _two_rects(b)
    with pytest.raises(Exception) as ei:
        b._cmd_model_delete({'name': 'dup'})
    assert 'deleting by name would remove all' in str(ei.value)
    assert b._count_named('dup') == 2


def test_model_delete_with_index_removes_exactly_one(b):
    """Deleting one of several needs the rename-separate-delete path."""
    _two_rects(b)
    survivor_x = b._read_named('dup', 'x', 1)
    r = b._cmd_model_delete({'name': 'dup', 'index': 2})
    assert r['status'] == 'ok'
    assert r['remaining_with_name'] == 1
    assert b._count_named('dup') == 1
    # the survivor is the object that was NOT addressed, and kept its name
    assert b._read_named('dup', 'x', 1) == pytest.approx(survivor_x)
    # no scratch name was left behind
    assert b._count_named('mcp_tmp_dup') == 0


def test_model_delete_all_true_removes_every_duplicate(b):
    _two_rects(b)
    r = b._cmd_model_delete({'name': 'dup', 'all': True})
    assert r['deleted_count'] == 2
    assert b._count_named('dup') == 0


def test_model_delete_unique_name_unchanged(b):
    b._call_lsf('addrect')
    b._call_lsf('set', 'name', 'solo')
    r = b._cmd_model_delete({'name': 'solo'})
    assert r['status'] == 'ok'
    assert b._count_named('solo') == 0


def test_model_info_lists_every_duplicate(b):
    """The old traversal de-duplicated by path string and lost namesakes."""
    _two_rects(b)
    r = b._cmd_model_info({})
    dups = [o for o in r['objects'] if o['short_name'] == 'dup']
    assert len(dups) == 2, 'both same-named objects must be listed'
    assert sorted(o['index'] for o in dups) == [1, 2]
    assert any(o.get('duplicate_name') for o in dups)


def test_model_add_does_not_broadcast_to_a_namesake(b):
    """add* auto-names are NOT unique: addmesh twice yields two 'mesh'.

    The properties of the second add must land on the NEW object only. Writing
    them with setnamed() rewrote the first mesh instead (verified live on v202:
    both ended up with the second one's dx), because a name-based write hits
    every namesake.
    """
    r1 = b._cmd_model_add({'type': 'mesh', 'name': 'mesh',
                           'properties': {'dx': 1e-9}})
    assert r1['status'] == 'ok'
    r2 = b._cmd_model_add({'type': 'mesh', 'name': 'mesh',
                           'properties': {'dx': 5e-9}})
    assert r2['status'] == 'ok'

    got = b._cmd_model_get({'name': 'mesh'})
    assert got['count'] == 2
    dxs = sorted(o['dx'] for o in got['objects'])
    assert dxs == [pytest.approx(1e-9), pytest.approx(5e-9)], (
        'each mesh must keep the dx it was created with; a shared value means '
        'the second add broadcast onto the first')


def test_model_add_unique_name_still_reports_failures(b):
    """The selection-based write must not swallow a bad property."""
    r = b._cmd_model_add({'type': 'rectangle', 'name': 'r_bad',
                          'properties': {'x span': 2e-6, 'nope': 1}})
    assert r['properties_failed'] == ['nope']


def test_model_info_keeps_unique_objects_unique(b):
    r = b._cmd_model_info({})
    fdtd = [o for o in r['objects'] if o['short_name'] == 'FDTD']
    assert len(fdtd) == 1
    assert not fdtd[0].get('duplicate_name')
