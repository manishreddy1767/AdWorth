"""Lossless, readable prompt compaction for repetitive evidence records."""
import json
import os
import re
from collections import defaultdict

# These templates describe strings produced by PlanBuilder.build_source_index.
# Unrecognized strings (including extra financial annotations) stay untouched.
TEMPLATES = {
    "delivery": ("Delivery for {ad_id} in {scope_id} on {date}; spend=${spend}; impressions={impressions}; clicks={clicks}", ()),
    "outcome": ("Outcome report for {delivery_id}; event={event}; stage={stage}; count={count}; reported={reported}; settles={settles}", ("event",)),
    "secondary": ("Secondary report for {delivery_id}; metric={metric}; numerator={numerator}; denominator={denominator}; window days={window_days}; reported={reported}; settles={settles}", ("metric",)),
}
FIELD = re.compile(r"\{([a-z_]+)\}")


def _pattern(template):
    parts = FIELD.split(template)
    return re.compile("".join(re.escape(part) if i % 2 == 0 else f"(?P<{part}>.+?)"
                              for i, part in enumerate(parts)), re.DOTALL)


PATTERNS = {name: _pattern(template) for name, (template, _) in TEMPLATES.items()}
EXPLANATION = (
    "Evidence encoding: a tables_v1 object has groups of rows. "
    "For each group, match each row element to its column by position and add "
    "the group's shared fields to every row. _position is original row order only. Source tables also contain type and "
    "template; the row's source_id is the exact original evidence identifier. "
    "Source descriptions are the template filled with the row and shared values. "
    "The other mapping holds unchanged source descriptions. "
    "Preserve all original source IDs in citations. null, zero, dates, and strings "
    "have their original meanings. This is only a compact representation, not "
    "a change to the evidence or an instruction to omit any records."
)


def compact_json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str, allow_nan=False)


def _groups(rows, grouped_fields, group_type=None):
    buckets = defaultdict(list)
    for row in rows:
        # Group only rows with exactly the same field set and grouping values.
        keys = tuple(row)
        grouping = tuple(compact_json(row.get(key)) for key in grouped_fields)
        buckets[(keys, grouping)].append(row)
    groups = []
    for (keys, _), records in buckets.items():
        shared = {key: records[0][key] for key in keys
                  if key != "source_id" and key != "report_id" and key != "delivery_id"
                  and key != "_position"
                  and all(compact_json(row[key]) == compact_json(records[0][key]) for row in records)
                  and len(records) > 1}
        columns = [key for key in keys if key not in shared]
        group = {"shared": shared, "columns": columns,
                 "rows": [[row[key] for key in columns] for row in records]}
        if group_type is not None:
            group["type"] = group_type
        groups.append(group)
    return groups


def unpack_rows(packed):
    if isinstance(packed, list):
        return packed
    rows = [{**group["shared"], **dict(zip(group["columns"], row))}
            for group in packed["groups"] for row in group["rows"]]
    if packed.get("ordered"):
        rows.sort(key=lambda row: row["_position"])
        for row in rows:
            row.pop("_position")
    return rows


def pack_rows(rows):
    if not rows or not all(isinstance(row, dict) and "_position" not in row for row in rows):
        return rows
    indexed = [{"_position": index, **row} for index, row in enumerate(rows)]
    grouped_fields = ("event", "definition", "measurement_definition")
    options = [
        rows,
        {"format": "tables_v1", "ordered": True, "groups": _groups(indexed, ())},
        {"format": "tables_v1", "ordered": True, "groups": _groups(indexed, grouped_fields)},
    ]
    return min(options, key=lambda item: len(compact_json(item)))


def unpack_sources(packed):
    if not isinstance(packed, dict) or packed.get("format") != "tables_v1":
        return packed
    result = dict(packed["other"])
    for group in packed["groups"]:
        for values in group["rows"]:
            row = {**group["shared"], **dict(zip(group["columns"], values))}
            result[row.pop("source_id")] = packed["templates"][group["type"]].format(**row)
    return result


def pack_sources(sources):
    if not isinstance(sources, dict):
        return sources
    matched = defaultdict(list)
    other = {}
    for source_id, detail in sources.items():
        if not isinstance(detail, str):
            other[source_id] = detail
            continue
        for name, pattern in PATTERNS.items():
            result = pattern.fullmatch(detail)
            # Source strings with appended annotations or ambiguous semicolon fields
            # remain untouched; no attempt to infer their meaning.
            if result and not any(";" in value for value in result.groupdict().values()):
                record = result.groupdict()
                if TEMPLATES[name][0].format(**record) == detail:
                    matched[name].append({"source_id": source_id, **record})
                    break
        else:
            other[source_id] = detail
    groups = []
    for name, rows in matched.items():
        groups.extend(min((_groups(rows, TEMPLATES[name][1], name), _groups(rows, (), name)), key=lambda item: len(compact_json(item))))
    packed = {"format": "tables_v1", "templates": {name: TEMPLATES[name][0] for name in matched},
              "groups": groups, "other": other}
    return packed if len(compact_json(packed)) < len(compact_json(sources)) else sources


def compact_payload(payload):
    if os.getenv("ADWORTH_COMPACT_CONTEXT", "1").lower() in {"0", "false", "no"}:
        return payload
    # Do not mutate source evidence, case contexts, traces, or final CSV data.
    cases = []
    changed = False
    for case in payload["cases"]:
        compact = dict(case)
        for field in ("outcome_reports", "measurement_definitions", "advertisements", "scopes", "client_ads", "peer_ads", "client_scopes", "peer_scopes", "ad_limits", "video_segments"):
            if field in case:
                compact[field] = pack_rows(case[field])
                changed |= compact[field] is not case[field]
        if "source_index" in case:
            compact["source_index"] = pack_sources(case["source_index"])
            changed |= compact["source_index"] is not case["source_index"]
        cases.append(compact)
    result = {**payload, "cases": cases, "evidence_encoding": EXPLANATION}
    return result if changed and len(compact_json(result)) < len(compact_json(payload)) else payload
