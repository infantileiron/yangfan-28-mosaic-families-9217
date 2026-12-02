from itertools import groupby


def fixture_board(rows, approved, held_rows=None):
    authorized = set(approved)
    ordered = sorted(rows, key=lambda row: (row["family"], row["sample_id"]))
    fixtures = []
    for family, group in groupby(ordered, key=lambda row: row["family"]):
        members = list(group)
        representative = next(row for row in members if row["is_representative"])
        border = [row["sample_id"] for row in members if row["decision"] == "返台对照"]
        approved_group = [row["sample_id"] for row in members if row["sample_id"] in authorized]
        # A shared fixture may be issued only when its representative is trusted and signed.
        can_release = representative["sample_id"] in authorized and representative["sample_id"] not in border
        fixtures.append({
            "fixture": f"JP-{representative['side_mm']}-{family}",
            "family": family,
            "representative_id": representative["sample_id"],
            "source_trays": sorted({row["source_tray"] for row in members}),
            "instruments": sorted({row.get("instrument_code") for row in members if row.get("instrument_code")}),
            "sample_count": len(members),
            "boundary_sample_ids": border,
            "approved_sample_ids": approved_group,
            "fixture_release_ready": can_release,
            "ready_sample_ids": [sample for sample in approved_group if sample not in border] if can_release else [],
        })
    held = held_rows or []
    return {
        "rows": ordered,
        "fixtures": fixtures,
        "held_sample_ids": [row["sample_id"] for row in held],
    }
