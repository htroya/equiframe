"""Measure published and real-data-calibrated forests on disjoint temporal lots."""

from __future__ import annotations

import argparse
import heapq
import json
import math
import random
from collections import Counter, defaultdict
from decimal import Decimal
from importlib.resources import as_file, files
from pathlib import Path

import pyarrow.parquet as pq
from prepare_inputs import PHASES, sha256

import equiframe as ef
from equiframe._batch_assessment import VOLUME_SPEC, volume_profile
from equiframe.profile_types import profile_digest

LOTS = 64
MINIMUM_ROWS = 96
RESOLUTION = 1e-12
FEATURES = ef.ProfileSpec(
    family="aggregations",
    features=(
        *VOLUME_SPEC.features,
        ef.ProfileFeature(
            name="missing_value", table="output", metric="tasa_nulos", columns=("value",)
        ),
        ef.ProfileFeature(
            name="distinct_value", table="output", metric="cardinalidad_rel", columns=("value",)
        ),
        ef.ProfileFeature(
            name="missing_relation", table="output", metric="tasa_nulos", columns=("relation",)
        ),
    ),
)


def lots(rows, key, seed):
    grouped = defaultdict(list)
    for row in rows:
        grouped[row[key]].append(row)
    order = sorted(grouped)
    random.Random(seed).shuffle(order)
    batches = [[] for _ in range(LOTS)]
    sizes = [(0, index) for index in range(LOTS)]
    for identity in sorted(order, key=lambda key: -len(grouped[key])):
        _, index = sizes[0]
        batches[index].extend(grouped[identity])
        heapq.heapreplace(sizes, (len(batches[index]), index))
    if sizes[0][0] < MINIMUM_ROWS:
        raise ValueError("Fewer than 96 rows per lot after assigning whole business units")
    return batches


def expected(domain, records, dictionary):
    if domain == "procurement":
        groups = defaultdict(list)
        for row in records:
            groups[row["buyer"], row["currency"]].append(row["amount"])
        return [
            (grain, sum(values) if values else None, grain[0])
            for grain, amounts in groups.items()
            for values in ([amount for amount in amounts if amount is not None],)
        ]
    if domain == "sales":
        return [
            (row["row_id"], Decimal(row["quantity"] * row["unit_ticks"]).scaleb(-4), row["country"])
            for row in records
        ]
    return [(row["tree_id"], row["diameter"], dictionary.get(row["species"])) for row in records]


def profile(rows, size):
    values = [value for _, value, _ in rows if value is not None]
    observations = list(volume_profile(len(rows), size).observations)
    measures = (
        ("missing_value", len(rows) - len(values), len(rows)),
        ("distinct_value", len(set(values)), len(values)),
        ("missing_relation", sum(relation is None for _, _, relation in rows), len(rows)),
    )
    for name, numerator, denominator in measures:
        if denominator:
            observations.append(
                ef.FeatureObservation(
                    name=name,
                    state="available",
                    numerator=numerator,
                    denominator=denominator,
                    value=numerator / denominator,
                )
            )
        else:
            observations.append(
                ef.FeatureObservation(
                    name=name,
                    state="undefined",
                    numerator=numerator,
                    denominator=0,
                    reason="empty_denominator",
                )
            )
    return ef.ProfileVector(
        spec=FEATURES,
        spec_sha256=ef.profile_spec_fingerprint(FEATURES),
        observations=tuple(observations),
    )


def variants(rows, domain):
    by_unit = defaultdict(list)
    for index, (key, value, _) in enumerate(rows):
        if value is not None:
            by_unit[key[1] if domain == "procurement" else domain].append(index)
    debit, credit = next(indices[:2] for indices in by_unit.values() if len(indices) >= 2)
    transfer = rows.copy()
    increment = 1 if domain == "inventory" else Decimal("0.01")
    for index, sign in ((debit, -1), (credit, 1)):
        key, value, relation = transfer[index]
        transfer[index] = key, value + sign * increment, relation
    missing = rows.copy()
    key, _, relation = missing[debit]
    missing[debit] = key, None, relation
    return {
        "correct_reordered": list(reversed(rows)),
        "empty_output": [],
        "silent_loss": rows[:debit] + rows[debit + 1 :],
        "duplicate": [*rows, rows[debit]],
        "balanced_value_change": transfer,
        "erased_value": missing,
    }


def wilson(success, count):
    z = 1.959963984540054
    fraction = success / count
    denominator = 1 + z * z / count
    centre = (fraction + z * z / (2 * count)) / denominator
    radius = (
        z * math.sqrt(fraction * (1 - fraction) / count + z * z / (4 * count * count)) / denominator
    )
    return [max(0.0, centre - radius), min(1.0, centre + radius)]


def decision_counts(bundle, profiles, media):
    decisions = ef.detect_component(bundle, tuple(profiles), method="isolation_forest").decisions
    absolute = defaultdict(Counter)
    paired = defaultdict(Counter)
    for index, label in enumerate(media):
        measured = decisions[index * 2]
        reference = decisions[index * 2 + 1]
        absolute[label][measured.result.decision] += 1
        if measured.score is None or reference.score is None:
            paired[label]["not_evaluable"] += 1
        else:
            paired[label][
                "alert" if abs(measured.score - reference.score) > RESOLUTION else "no_alert"
            ] += 1

    def summary(counts):
        correct = counts["correct_reordered"]
        defects = sum(
            (result for name, result in counts.items() if name != "correct_reordered"), Counter()
        )
        false_alarms = correct["alert"]
        detected = defects["alert"]
        normal_n = correct.total()
        faults_n = defects.total()
        return {
            "by_scenario": {
                label: {state: result[state] for state in ("alert", "no_alert", "not_evaluable")}
                for label, result in counts.items()
            },
            "false_alarms": false_alarms,
            "correct_cases": normal_n,
            "false_alarm_rate": false_alarms / normal_n,
            "false_alarm_wilson95": wilson(false_alarms, normal_n),
            "detections": detected,
            "fault_cases": faults_n,
            "sensitivity": detected / faults_n,
            "sensitivity_wilson95": wilson(detected, faults_n),
            "coverage": 1
            - (correct["not_evaluable"] + defects["not_evaluable"]) / (normal_n + faults_n),
        }

    return {"absolute": summary(absolute), "paired": summary(paired)}


def study(domain, parts, keys, published, output, manifest_digest):
    dictionary = (
        {
            label: index
            for index, label in enumerate(
                sorted({row["species"] for row in parts["train"] if row["species"] is not None}), 1
            )
        }
        if domain == "inventory"
        else {}
    )
    profiles = defaultdict(list)
    volume_pairs = []
    candidate_pairs = []
    labels = []
    oracle = Counter()
    for index, part in enumerate(PHASES):
        for sample in lots(parts[part], keys, 56189 + index):
            rows = expected(domain, sample, dictionary)
            if part != "holdout":
                profiles[part].append(profile(rows, len(sample)))
                continue
            known = Counter(rows)
            for label, variant in variants(rows, domain).items():
                if (Counter(variant) != known) != (label != "correct_reordered"):
                    raise ValueError(f"Reference and declared label differ for {domain}/{label}")
                oracle[label] += 1
                labels.append(label)
                volume_pairs.extend(
                    (
                        volume_profile(len(variant), len(sample)),
                        volume_profile(len(rows), len(sample)),
                    )
                )
                candidate_pairs.extend((profile(variant, len(sample)), profile(rows, len(sample))))
    fit = ef.fit_detectors(
        ef.NormalTrainingProfiles(
            purpose="normal_training",
            profiles=tuple(profiles["train"]),
            selection_manifest_sha256=profile_digest([manifest_digest, domain, "train"]),
        ),
        spec=FEATURES,
        config=ef.IsolationForestConfig(n_estimators=128, max_samples=64, random_state=56193),
        support=ef.DetectorSupport(
            min_training_rows=LOTS,
            min_calibration_rows=LOTS,
            rationale="Temporal partitioning and fixed holdout size for the maturity audit.",
        ),
    )
    candidate = ef.calibrate_detectors(
        fit,
        ef.NormalCalibrationProfiles(
            purpose="normal_calibration",
            profiles=tuple(profiles["calibration"]),
            selection_manifest_sha256=profile_digest([manifest_digest, domain, "calibration"]),
        ),
        alpha="0.05",
    )
    path = output / f"{domain}-model.json"
    digest = ef.write_detector_bundle(candidate, path)
    candidate = ef.read_detector_bundle(path, expected_sha256=digest)
    return {
        "lot_size_minimum": MINIMUM_ROWS,
        "training_lots": LOTS,
        "calibration_lots": LOTS,
        "holdout_lots": LOTS,
        "oracle_cases": dict(oracle),
        "candidate_sha256": digest,
        "published_volume": decision_counts(published, volume_pairs, labels),
        "real_data_candidate": decision_counts(candidate, candidate_pairs, labels),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    args.output.mkdir(exist_ok=False)
    manifests = args.fixtures / "manifest.json"
    manifest_digest = sha256(manifests)
    manifest = json.loads(manifests.read_bytes())
    catalogue = files("equiframe").joinpath("_batch_assets")
    identity = catalogue.joinpath("detector.sha256").read_text().strip()
    with as_file(catalogue.joinpath("detector.json")) as path:
        baseline = ef.read_detector_bundle(path, expected_sha256=identity)
    report = {"manifest_sha256": manifest_digest, "published_model_sha256": identity, "domains": {}}
    for domain, entry in manifest["fixtures"].items():
        partitions = {}
        ids = set()
        for part in PHASES:
            path = args.fixtures / f"{domain}_{part}.parquet"
            if sha256(path) != entry[part]["sha256"]:
                raise ValueError(f"Source digest mismatch for {domain}/{part}")
            records = pq.read_table(path).to_pylist()
            keys = {row[entry["partition_unit"]] for row in records}
            if ids & keys:
                raise ValueError(f"Business units overlap the held-out partition for {domain}")
            ids.update(keys)
            partitions[part] = records
        study_result = study(
            domain, partitions, entry["partition_unit"], baseline, args.output, manifest_digest
        )
        report["domains"][domain] = study_result
        print(
            domain,
            json.dumps(
                {
                    method: {mode: values["detections"] for mode, values in results.items()}
                    for method, results in study_result.items()
                    if method in ("published_volume", "real_data_candidate")
                }
            ),
            flush=True,
        )
    with (args.output / "detector-summary.json").open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)


if __name__ == "__main__":
    main()
