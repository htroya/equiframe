"""Reproduce the bundled volume model with disjoint synthetic partitions."""

from __future__ import annotations

import argparse
import random
from pathlib import Path

from equiframe._batch_assessment import MODEL_ID, VOLUME_SPEC, volume_profile
from equiframe.detector_types import (
    DetectorSupport,
    IsolationForestConfig,
    NormalCalibrationProfiles,
)
from equiframe.detectors import calibrate_detectors, fit_detectors, write_detector_bundle
from equiframe.profile_types import NormalTrainingProfiles, ProfileVector, profile_digest

TRAINING_SIZE = 24_576
CALIBRATION_SIZE = 8_192


def simulated_workloads(seed: int, size: int) -> tuple[ProfileVector, ...]:
    rng = random.Random(seed)
    profiles = []
    for trial in range(size):
        inputs = round(10 ** rng.uniform(0, 6))
        mode = trial % 8
        if mode == 0:
            profiles.append(volume_profile(inputs, None))
        elif mode == 1:
            profiles.append(volume_profile(rng.randrange(3), 0))
        elif mode == 2:
            profiles.append(volume_profile(inputs, inputs))
        elif mode < 5:
            profiles.append(volume_profile(round(inputs * rng.uniform(0, 1)), inputs))
        elif mode == 5:
            profiles.append(volume_profile(round(inputs * rng.uniform(0.001, 0.1)), inputs))
        else:
            profiles.append(volume_profile(round(inputs * rng.uniform(1, 4)), inputs))
    return tuple(profiles)


def generate(destination: Path) -> None:
    destination.mkdir(parents=True)
    training = simulated_workloads(16001, TRAINING_SIZE)
    calibration = simulated_workloads(16002, CALIBRATION_SIZE)
    fit = fit_detectors(
        NormalTrainingProfiles(
            purpose="normal_training",
            selection_manifest_sha256=profile_digest([MODEL_ID, "train", 16001, len(training)]),
            profiles=training,
        ),
        spec=VOLUME_SPEC,
        config=IsolationForestConfig(random_state=16003, n_estimators=128, max_samples=512),
        support=DetectorSupport(
            min_training_rows=TRAINING_SIZE,
            min_calibration_rows=CALIBRATION_SIZE,
            rationale="Independent generated volumes for copies, filters, aggregations and joins.",
        ),
    )
    bundle = calibrate_detectors(
        fit,
        NormalCalibrationProfiles(
            purpose="normal_calibration",
            selection_manifest_sha256=profile_digest(
                [MODEL_ID, "calibration", 16002, len(calibration)]
            ),
            profiles=calibration,
        ),
        alpha="0.10",
    )
    if bundle.m.state != "ready":
        raise RuntimeError("The generated forest did not calibrate")
    digest = write_detector_bundle(bundle, destination / "detector.json")
    (destination / "detector.sha256").write_text(digest + "\n", encoding="ascii", newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    generate(parser.parse_args().destination)
