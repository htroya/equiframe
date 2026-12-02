"""Reproduce the bundled volume model with disjoint synthetic partitions."""

from __future__ import annotations

import argparse
import random
from pathlib import Path

from equiframe._batch_assessment import VOLUME_SPEC, volume_profile
from equiframe.detector_types import (
    DetectorSupport,
    IsolationForestConfig,
    NormalCalibrationProfiles,
)
from equiframe.detectors import calibrate_detectors, fit_detectors, write_detector_bundle
from equiframe.profile_types import NormalTrainingProfiles, ProfileVector, profile_digest


def simulated_workloads(seed: int, size: int) -> tuple[ProfileVector, ...]:
    rng = random.Random(seed)
    profiles = []
    for trial in range(size):
        inputs = round(10 ** rng.uniform(0, 5))
        mode = trial % 6
        if mode == 0:
            profiles.append(volume_profile(inputs, None))
        elif mode == 1:
            profiles.append(volume_profile(rng.randrange(3), 0))
        else:
            ratio = rng.uniform(0, 1) if mode < 4 else rng.uniform(1, 4)
            profiles.append(volume_profile(round(inputs * ratio), inputs))
    return tuple(profiles)


def generate(destination: Path) -> None:
    training = simulated_workloads(16001, 384)
    calibration = simulated_workloads(16002, 192)
    fit = fit_detectors(
        NormalTrainingProfiles(
            purpose="normal_training",
            selection_manifest_sha256=profile_digest(["volume-1", "train", 16001, len(training)]),
            profiles=training,
        ),
        spec=VOLUME_SPEC,
        config=IsolationForestConfig(random_state=16003, n_estimators=64, max_samples=96),
        support=DetectorSupport(
            min_training_rows=384,
            min_calibration_rows=192,
            rationale="Fixed disjoint generated workloads for a demonstrative volume model.",
        ),
    )
    bundle = calibrate_detectors(
        fit,
        NormalCalibrationProfiles(
            purpose="normal_calibration",
            selection_manifest_sha256=profile_digest(
                ["volume-1", "calibration", 16002, len(calibration)]
            ),
            profiles=calibration,
        ),
        alpha="0.10",
    )
    if bundle.m.state != "ready":
        raise RuntimeError("The generated forest did not calibrate")
    destination.mkdir(parents=True, exist_ok=True)
    digest = write_detector_bundle(bundle, destination / "detector.json")
    (destination / "detector.sha256").write_text(digest + "\n", encoding="ascii")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    generate(parser.parse_args().destination)
