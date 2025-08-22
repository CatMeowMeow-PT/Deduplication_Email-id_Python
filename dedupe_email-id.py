#!/usr/bin/env python2
# -*- coding: utf-8 -*-

import argparse
import json
from datetime import datetime

def parse_iso8601(dt_str):
    """Parse ISO8601 date string into datetime; fallback to min if bad."""
    try:
        return datetime.strptime(dt_str.replace("Z", "+00:00"), "%Y-%m-%dT%H:%M:%S+00:00")
    except Exception:
        try:
            return datetime.strptime(dt_str, "%Y-%m-%dT%H:%M:%S")
        except Exception:
            return datetime.min

def normalize_input(data):
    if isinstance(data, dict) and "leads" in data and isinstance(data["leads"], list):
        return data["leads"]
    if isinstance(data, list):
        return data
    raise ValueError("Input JSON must be object with 'leads' key or a list")

def tiebreak(indices, records):
    """Choose newest entryDate; if tie, later index wins."""
    best = indices[0]
    best_dt = parse_iso8601(records[best].get("entryDate", ""))
    for i in indices[1:]:
        dt = parse_iso8601(records[i].get("entryDate", ""))
        if dt > best_dt or (dt == best_dt and i > best):
            best = i
            best_dt = dt
    return best

def compute_reason(src, dst):
    if src.get("_id") == dst.get("_id"):
        return "duplicate_id"
    if src.get("email") == dst.get("email"):
        return "duplicate_email"
    # fallback: just decide based on which field differs
    return "duplicate_email" if src.get("email") == dst.get("email") else "duplicate_id"

def diff_fields(src, dst):
    changed = []
    keys = set(src.keys()) | set(dst.keys())
    for k in sorted(keys):
        v_from = src.get(k)
        v_to = dst.get(k)
        if v_from != v_to:
            changed.append({"field": k, "from": v_from, "to": v_to})
    return changed

def dedupe(records):
    n = len(records)

    groups = []
    index_to_group = {}

    for i, rec in enumerate(records):
        rid = rec.get("_id")
        em = rec.get("email")

        group_id = None
        if rid in index_to_group:
            group_id = index_to_group[rid]
        if em in index_to_group:
            if group_id is None:
                group_id = index_to_group[em]
            else:
                other = index_to_group[em]
                if other != group_id:
                    groups[group_id].extend(groups[other])
                    for idx in groups[other]:
                        index_to_group[idx] = group_id
                        index_to_group[records[idx].get("_id")] = group_id
                        index_to_group[records[idx].get("email")] = group_id
                    groups[other] = []
        if group_id is None:
            group_id = len(groups)
            groups.append([])
        groups[group_id].append(i)
        index_to_group[i] = group_id
        if rid:
            index_to_group[rid] = group_id
        if em:
            index_to_group[em] = group_id

    winners = []
    winner_index_by_member = {}
    for members in groups:
        if not members:
            continue
        w = tiebreak(members, records)
        winners.append(w)
        for m in members:
            winner_index_by_member[m] = w

    winners_sorted = sorted(set(winners))
    output_records = [records[i] for i in winners_sorted]

    change_log = []
    for i in range(n):
        w = winner_index_by_member[i]
        if i == w:
            continue
        src = records[i]
        dst = records[w]
        changes = diff_fields(src, dst)
        change_log.append({
            "source_index": i,
            "source_record": src,
            "winner_index": w,
            "winner_record": dst,
            "duplicate_by": compute_reason(src, dst),
            "field_changes": changes
        })

    seen_ids = set()
    seen_emails = set()
    for rec in output_records:
        rid = rec.get("_id")
        em = rec.get("email")
        if rid in seen_ids:
            raise Exception("Duplicate _id in output: %s" % rid)
        if em in seen_emails:
            raise Exception("Duplicate email in output: %s" % em)
        if rid:
            seen_ids.add(rid)
        if em:
            seen_emails.add(em)

    return output_records, change_log

def main():
    parser = argparse.ArgumentParser(description="Deduplicate leads by _id and email.")
    parser.add_argument("input", help="Path to leads.json (object with 'leads' or a list).")
    parser.add_argument("--out", default="deduped_leads.json", help="Output JSON path.")
    parser.add_argument("--log", default="changes_log.json", help="Change log JSON path.")
    args = parser.parse_args()

    with open(args.input, "r") as f:
        data = json.load(f)

    records = normalize_input(data)
    output_records, change_log = dedupe(records)

    with open(args.out, "w") as f:
        json.dump({"leads": output_records}, f, indent=2)

    with open(args.log, "w") as f:
        json.dump({"changes": change_log}, f, indent=2)

    print("Wrote deduped data to %s" % args.out)
    print("Wrote change log to %s" % args.log)
    print("Kept %d of %d records." % (len(output_records), len(records)))

if __name__ == "__main__":
    main()