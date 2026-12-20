# -*- coding: utf-8 -*-
"""Monitor result discovery and extraction.

Split out of bridge.py; runs on Lumerical's bundled Python 3.6.8, so keep the
syntax 3.6-compatible (no f-strings, no type hints).
"""
from __future__ import print_function
import os
import re
import json
import time

from ..engine.constants import (ERR_MSG as _ERR_MSG,
                               TRUNC as _TRUNC,
                               LSF_PROP_TYPES as _LSF_PROP_TYPES,
                               RUN_COMMAND as _RUN_COMMAND)
from ..engine.base import BridgeBase
from ..engine.errors import BridgeError
from ..engine.lsf import lsf_quote


_INTERACTIVE_RESULTS = frozenset(['farfield'])

_INTERACTIVE_NOTE = (
    'Interactive far-field result (not stored data). Listed but not probed or '
    'fetched: use farfield3d(monitor, f_index, na, nb) in analysis mode; '
    'f_index is the 1-based frequency index, not a wavelength or frequency value.')


def _is_interactive_result(data):
    """True for dataset names that only exist as interactive GUI analyses."""
    return bool(data) and str(data).strip().lower() in _INTERACTIVE_RESULTS


def _interactive_result_message(monitor, data):
    return (
        '"%s" is the interactive far-field result, not stored data. '
        'getresult(monitor, "farfield") opens the far-field frequency-selection '
        'path (the Select frequency window on a visible engine) and can block '
        'this hidden engine. Compute the far field in script instead: '
        'E2 = farfield3d(%s, f_index, na, nb); f_index is the 1-based frequency '
        'index (not a wavelength or frequency value). See '
        'reference_lookup(name="farfield3d").'
        % (data, lsf_quote(monitor)))


class ResultHandlers(BridgeBase):
    """Monitor result discovery and extraction."""

    @staticmethod
    def _result_name_candidates(monitor):
        """Try the given name, then its short name for a scoped path.

        v202 accepts "::model::FDTD" for some result calls but not others; a
        short-name fallback keeps the two consistent instead of making the
        caller guess which spelling a particular API wants.
        """
        names = [monitor]
        if '::' in monitor:
            short = monitor.rsplit('::', 1)[-1]
            if short and short not in names:
                names.append(short)
        return names

    _COMMON_RESULT_FIELDS = [
        'f', 'lambda', 'x', 'y', 'z',
        'Ex', 'Ey', 'Ez', 'Hx', 'Hy', 'Hz',
        'T', 'R', 'P', 'power', 'T_total',
        'index', 'index_x', 'index_y', 'index_z',
        'intensity', 'E', 'H',
        'Px', 'Py', 'Pz', 'sigma', 'S', 'Sx', 'Sy', 'Sz',
        'n', 'k', 'epsilon', 'temp', 'heat',
        'T_forward', 'T_backward', 'R_forward', 'R_backward',
    ]

    def _cmd_result_list(self, p):
        """List result datasets AND probe field names in one call.

        With no monitor given this reports the FDTD object's own datasets; with
        `all=true` it first walks the object tree and reports every object that
        currently has results (haveresult), which is what "list all monitors
        with results" needs.
        """
        self._require_project()
        name = p.get('monitor') or p.get('name')

        if not name and p.get('all'):
            monitors = self._monitors_with_results()
            if monitors:
                return {'monitors': monitors, 'monitor_count': len(monitors),
                        'orphan_count': sum(1 for m in monitors
                                            if m.get('orphan')),
                        'note': 'Pass monitor="<name>" to list its datasets. '
                                'orphan=true marks a result whose object is no '
                                'longer in the model tree (best-effort: only '
                                'names this bridge has traversed are known).'}
            return {'monitors': [], 'monitor_count': 0,
                    'note': 'No object currently returns results — run the '
                            'simulation first. (v202 haveresult is true for '
                            'objects that merely could hold results, so it is '
                            'confirmed with getresult here.)'}

        name = name or 'FDTD'

        # Get result datasets (scoped name first, short-name fallback)
        requested = name
        r = None
        last_err = None
        for candidate in self._result_name_candidates(name):
            try:
                r = self._call_lsf('getresult', candidate)
                name = candidate
                break
            except Exception as e:
                last_err = e
        if r is None:
            return {'name': requested, 'datasets': [],
                    'error': str(last_err)[:_ERR_MSG]}
        datasets = str(r).split('\n') if r else []

        # Probe fields for each dataset
        datasets_with_fields = []
        for dataset in datasets:
            dataset = dataset.strip()
            if not dataset:
                continue
            if _is_interactive_result(dataset):
                datasets_with_fields.append({
                    'data': dataset, 'fields': [], 'field_count': 0,
                    'interactive': True, 'note': _INTERACTIVE_NOTE})
                continue
            try:
                with self._temp_var('brrl') as var:
                    self._fsp.eval('%s = getresult(%s,%s);'
                                   % (var, lsf_quote(name), lsf_quote(dataset)))
                    fields = []
                    for cf in self._COMMON_RESULT_FIELDS:
                        try:
                            v = self._fsp.getv(var + '.' + cf)
                            if v is not None:
                                fields.append(cf)
                        except Exception:
                            pass
                datasets_with_fields.append({'data': dataset, 'fields': fields,
                                             'field_count': len(fields)})
            except Exception as e:
                datasets_with_fields.append({'data': dataset,
                                             'error': str(e)[:_ERR_MSG]})

        return {'monitor': name, 'monitor_requested': requested,
                'datasets': datasets_with_fields,
                'dataset_count': len(datasets_with_fields),
                'interactive_datasets': [
                    d['data'] for d in datasets_with_fields
                    if d.get('interactive')]}

    def _monitors_with_results(self):
        """[{monitor, type, datasets}] for objects that actually have results.

        Verified live on v202: `haveresult` returns true for any object that
        *can* hold results (sources and monitors included) even before a solve,
        so it is only a cheap pre-filter here — every candidate is confirmed
        with getresult before being reported.
        """
        objects = []
        self._traverse('::model', ['type'], True, objects, set())
        monitors = []
        for obj in objects:
            obj_name = obj.get('name')
            if not obj_name:
                continue
            try:
                if not self._call_lsf('haveresult', obj_name):
                    continue
            except Exception:
                continue
            try:
                datasets = self._call_lsf('getresult', obj_name)
            except Exception:
                continue
            entry = {'monitor': obj_name, 'type': obj.get('type')}
            if datasets:
                ds = [d.strip() for d in str(datasets).split('\n') if d.strip()]
                entry['datasets'] = ds
                interactive = [d for d in ds if _is_interactive_result(d)]
                if interactive:
                    entry['interactive_datasets'] = interactive
            monitors.append(entry)

        # Best-effort orphan detection: objects seen by an earlier traversal
        # that are no longer in the tree but still return results. v202 has no
        # API to enumerate result holders, so this can only catch names this
        # bridge has actually seen (documented in the reply).
        current = set(m['monitor'] for m in monitors)
        for name in sorted(getattr(self, '_seen_objects', set()) - current):
            datasets = None
            for candidate in self._result_name_candidates(name):
                try:
                    datasets = self._call_lsf('getresult', candidate)
                    break
                except Exception:
                    continue
            if not datasets:
                continue
            entry = {'monitor': name, 'type': '?', 'orphan': True}
            try:
                entry['datasets'] = [d.strip() for d in str(datasets).split('\n')
                                     if d.strip()]
                interactive = [d for d in entry['datasets']
                               if _is_interactive_result(d)]
                if interactive:
                    entry['interactive_datasets'] = interactive
            except Exception:
                pass
            monitors.append(entry)
        return monitors

    def _cmd_result_get(self, p):
        """Fetch result data for specific fields from a monitor.

        Args:
            monitor: monitor name
            data: optional result data name (e.g. 'T', 'R')
            fields: list of field names to retrieve (REQUIRED)
            cap: max elements per field (default 2000)
        """
        self._require_project()
        monitor = p['monitor']
        data = p.get('data', '')
        fields = p.get('fields', None)
        if not fields:
            raise BridgeError('fields parameter is required. '
                              'Use result_list first to discover available fields.')
        cap = int(p.get('cap', 2000))
        if data and _is_interactive_result(data):
            raise BridgeError(_interactive_result_message(monitor, data))

        # The scratch variable is per-call and always cleared (an engine-global
        # name like the old 'brd' clobbered user variables and leaked on error).
        values = {}
        truncated = {}
        actual_monitor = None
        last_err = None
        with self._temp_var('brd') as var:
            for candidate in self._result_name_candidates(monitor):
                try:
                    if data:
                        self._fsp.eval('%s = getresult(%s,%s);'
                                       % (var, lsf_quote(candidate),
                                          lsf_quote(data)))
                    else:
                        self._fsp.eval('%s = getresult(%s);'
                                       % (var, lsf_quote(candidate)))
                    actual_monitor = candidate
                    break
                except Exception as e:
                    last_err = e
            if actual_monitor is None:
                raise BridgeError('could not load results from %s: %s'
                                  % (monitor, str(last_err)[:_ERR_MSG]))

            for field in fields:
                try:
                    sanitized = self._sanitize(self._fsp.getv(var + '.' + field), cap)
                    values[field] = sanitized
                    if isinstance(sanitized, dict) and sanitized.get('truncated'):
                        truncated[field] = sanitized.get('length')
                except Exception as e:
                    values[field] = {'error': str(e)[:_ERR_MSG]}

        result = {'monitor': actual_monitor, 'monitor_requested': monitor,
                  'data': data, 'values': values,
                  'fields_requested': fields, 'truncated': truncated}
        missing = [f for f in fields
                   if isinstance(values.get(f), dict) and 'error' in values[f]]
        if missing:
            result['fields_failed'] = missing
            result['status'] = 'partial'
        else:
            result['status'] = 'ok'
        return result

    def _cmd_result_save(self, p):
        self._require_project()
        monitor, data = p['monitor'], p.get('data', '')
        if data and _is_interactive_result(data):
            raise BridgeError(_interactive_result_message(monitor, data))
        out = p.get('output')
        if not out:
            safe_mon = re.sub(r'[^\w.-]+', '_', monitor).strip('_') or 'monitor'
            safe_data = re.sub(r'[^\w.-]+', '_', data or 'result').strip('_') or 'result'
            out = os.path.join(self._tmp_dir,
                               'result_%s_%s.mat' % (safe_mon, safe_data))
        actual_monitor = None
        last_err = None
        with self._temp_var('brd') as var:
            for candidate in self._result_name_candidates(monitor):
                try:
                    if data:
                        self._fsp.eval('%s = getresult(%s,%s);'
                                       % (var, lsf_quote(candidate),
                                          lsf_quote(data)))
                    else:
                        self._fsp.eval('%s = getresult(%s);'
                                       % (var, lsf_quote(candidate)))
                    actual_monitor = candidate
                    break
                except Exception as e:
                    last_err = e
            if actual_monitor is None:
                raise BridgeError('result_save failed: %s'
                                  % str(last_err)[:_ERR_MSG])
            try:
                self._fsp.eval('matlabsave(%s, %s);' % (lsf_quote(out), var))
            except Exception as e:
                raise BridgeError('result_save failed: %s' % str(e)[:_ERR_MSG])
        return {'file': out, 'status': 'ok', 'monitor': actual_monitor}

    def _cmd_result_has(self, p):
        """Check whether a monitor/element has results without throwing.

        Only 'haveresult' exists on v202 — findresult/hasresult/listresults do
        not exist there (verified live), so they are not probed. Note that on
        v202 haveresult is true for objects that *can* hold results even before
        a solve, so `exists: true` means "worth calling result_get", not
        "data is present".
        """
        self._require_project()
        name = p.get('monitor') or p.get('name')
        for candidate in self._result_name_candidates(name):
            try:
                r = self._call_lsf('haveresult', candidate)
                if r is not None:
                    return {'name': candidate,
                            'requested': name,
                            'exists': bool(r),
                            'check_method': 'haveresult',
                            'note': 'exists=true means the object can hold '
                                    'results; confirm with result_get/result_list '
                                    'after a run.'}
            except Exception:
                pass
        # Fallback: try getresult and see if it succeeds
        for candidate in self._result_name_candidates(name):
            try:
                r = self._call_lsf('getresult', candidate)
                return {'name': candidate, 'requested': name,
                        'exists': r is not None and str(r).strip() != '',
                        'check_method': 'getresult_attempt'}
            except Exception:
                pass
        return {'name': name, 'exists': False,
                'check_method': 'exception_caught'}
