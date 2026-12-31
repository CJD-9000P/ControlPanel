"""Indicadores descriptivos calculados con todas las lecturas, no con la gráfica reducida."""
from datetime import datetime
import hashlib
import json
from operator import itemgetter


CHART_POINTS = 2000
CHART_MARKS = 500
CHART_BUCKETS = CHART_POINTS // 8
MAX_CONTIGUOUS_SECONDS = 5


def curve_key(segments):
    if len(segments) != 20:
        return None
    signature = [[None if i == 0 else s['temperature'], s['minutes']] for i, s in enumerate(segments)]
    return hashlib.sha256(json.dumps(signature, separators=(',', ':')).encode()).hexdigest()


def timed_readings(rows):
    previous_stamp = previous_key = None
    latest = None
    for row in rows:
        stamp = datetime.fromisoformat(row['timestamp'])
        key = (row['memory'], row['step'])
        dt = (stamp - previous_stamp).total_seconds() if previous_stamp is not None else None
        # If the server clock moves backwards, count only the part not already visited.
        covered = (max(0, (stamp - latest).total_seconds())
                   if dt is not None and 0 < dt <= MAX_CONTIGUOUS_SECONDS else 0)
        yield row, key, dt, key == previous_key, stamp, covered
        previous_stamp, previous_key = stamp, key
        latest = stamp if latest is None else max(latest, stamp)


def segment_observed_times(rows):
    totals = {}
    for _, key, _, same_segment, _, covered in timed_readings(rows):
        totals.setdefault(key, 0)
        if same_segment:
            totals[key] += covered
    return [{'memory': memory, 'step': step, 'observed_seconds': seconds}
            for (memory, step), seconds in sorted(totals.items())]


def summarize(rows):
    result = {'samples': len(rows), 'pv_max': None, 'pv_min': None, 'sv_max': None,
              'mean_abs_deviation': None, 'mean_deviation': None, 'duration_seconds': None,
              'continuity_percent': None, 'gaps': 0, 'duplicate_or_reversed': 0, 'segments': []}
    if not rows:
        return result
    result.update(pv_max=max(r['pv'] for r in rows), pv_min=min(r['pv'] for r in rows),
                  sv_max=max(r['sv'] for r in rows),
                  mean_abs_deviation=sum(abs(r['pv'] - r['sv']) for r in rows)/len(rows),
                  mean_deviation=sum(r['pv'] - r['sv'] for r in rows)/len(rows))
    groups = {}
    coverage = 0
    earliest = latest = None
    for r, key, dt, same_segment, stamp, covered in timed_readings(rows):
        earliest = stamp if earliest is None else min(earliest, stamp)
        latest = stamp if latest is None else max(latest, stamp)
        group = groups.get(key)
        if group is None:
            group = groups[key] = {'memory': r['memory'], 'step': r['step'], 'samples': 0,
                'observed_seconds': 0, 'pv_min': r['pv'], 'pv_max': r['pv'], 'mean_abs_deviation': 0, 'mean_deviation': 0}
        group['samples'] += 1
        group['pv_min'] = min(group['pv_min'], r['pv'])
        group['pv_max'] = max(group['pv_max'], r['pv'])
        group['mean_abs_deviation'] += abs(r['pv'] - r['sv'])
        group['mean_deviation'] += r['pv'] - r['sv']
        coverage += covered
        if same_segment:
            group['observed_seconds'] += covered
        if dt is not None:
            if dt > MAX_CONTIGUOUS_SECONDS:
                result['gaps'] += 1
            elif dt <= 0:
                result['duplicate_or_reversed'] += 1
    for key in sorted(groups):
        g = groups[key]
        g['mean_abs_deviation'] /= g['samples']
        g['mean_deviation'] /= g['samples']
        result['segments'].append(g)
    span = (latest - earliest).total_seconds()
    result['duration_seconds'] = span
    result['continuity_percent'] = min(100, 100 * coverage/span) if span > 0 else None
    return result


def chart_items(items, reduced):
    if not reduced or len(items) <= CHART_MARKS:
        return items
    last = len(items) - 1
    return [items[i * last // (CHART_MARKS - 1)] for i in range(CHART_MARKS)]


def grouped_chart_indices(rows, offsets):
    """Keep original samples at the edges and extrema of each time bucket."""
    if len(rows) <= CHART_POINTS:
        return set(range(len(rows)))
    first, last = min(offsets), max(offsets)
    span = last - first
    buckets = [[] for _ in range(CHART_BUCKETS)]
    for i, (row, offset) in enumerate(zip(rows, offsets)):
        bucket = min(CHART_BUCKETS - 1, int((offset - first) * CHART_BUCKETS / span)) if span else 0
        pv, sv = row['pv'], row['sv']
        buckets[bucket].append((i, pv, sv, pv - sv))
    indices = set()
    extrema = itemgetter(1), itemgetter(2), itemgetter(3)
    for bucket in buckets:
        if not bucket:
            continue
        indices.update((bucket[0][0], bucket[-1][0]))
        for value in extrema:
            indices.add(min(bucket, key=value)[0])
            indices.add(max(bucket, key=value)[0])
    return indices


def chart_data(rows, reduced=False, *, origin=None):
    """Timeline from all readings. With an origin, group points and return relative seconds."""
    marks, gaps, pauses, groups = [], [], [], []
    offsets = []
    previous = None
    previous_segment = None
    group = 0
    paused_at = None
    for i, row in enumerate(rows):
        stamp = datetime.fromisoformat(row['timestamp'])
        if origin is not None:
            offsets.append((stamp - origin).total_seconds())
        key = (row['memory'], row['step'])
        if row['state'] in (1, 2) and 1 <= row['step'] <= 19 and key != previous_segment:
            marks.append(i)
            previous_segment = key
        if previous is not None:
            dt = (stamp - previous).total_seconds()
            if dt <= 0 or dt > MAX_CONTIGUOUS_SECONDS:
                group += 1
                gaps.append((i, dt))
        groups.append(group)
        # PAUSA explícita en el estado registrado; nunca deducida de SV estable.
        if row['state'] == 2 and paused_at is None:
            paused_at = row['timestamp']
        elif row['state'] != 2 and paused_at is not None:
            pauses.append({'start': paused_at, 'end': row['timestamp'], 'open': False})
            paused_at = None
        previous = stamp
    if paused_at is not None:
        pauses.append({'start': paused_at, 'end': rows[-1]['timestamp'], 'open': True})
    # Keep both ends of visible gaps. Group numbers still break paths at omitted gaps.
    if reduced and len(gaps) > CHART_MARKS:
        communication_gaps = [gap for gap in gaps if gap[1] > MAX_CONTIGUOUS_SECONDS]
        gaps = chart_items(communication_gaps or gaps, reduced)
    if origin is not None:
        indices = grouped_chart_indices(rows, offsets)
    else:
        stride = max(1, (len(rows) + CHART_POINTS - 1) // CHART_POINTS) if reduced else 1
        indices = set(range(0, len(rows), stride))
    for i, _ in gaps:
        indices.update((i-1, i))
    if rows:
        indices.add(len(rows)-1)
    if origin is not None:
        # Keep the last active sample. A stopped controller can reset SV to its idle value.
        idle_start = len(rows)
        while idle_start and rows[idle_start - 1]['state'] == 0:
            idle_start -= 1
        if not idle_start or rows[idle_start - 1]['state'] not in (1, 2):
            idle_start = len(rows)
        elif idle_start < len(rows):
            indices.add(idle_start - 1)
    indices = sorted(indices)
    if origin is not None:
        readings = [
            [offsets[i], rows[i]['pv'], rows[i]['sv'] if i < idle_start else None, groups[i], rows[i]['minutes']]
            for i in indices
        ]
    else:
        readings = [{**rows[i], 'plot_group': groups[i]} for i in indices]
    return readings, {
        'segments': [{k: rows[i][k] for k in ('timestamp', 'memory', 'step')}
                     for i in chart_items(marks, reduced)],
        'gaps': [{'start': rows[i-1]['timestamp'], 'end': rows[i]['timestamp'], 'seconds': dt}
                 for i, dt in gaps],
        'pauses': chart_items(pauses, reduced),
    }
