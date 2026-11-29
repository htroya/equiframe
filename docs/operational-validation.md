# Operational validation

[Handbook](index.md) · [CI acceptance](first-acceptance-0.15.8.md) ·
[Compatibility](compatibility.md) · [Detector evaluation](cientifico.md)

- **ETL execution in CI.** Verify the completed native receipt against the
  trusted reference, contract and input snapshots. Retain the exit and report
  from the acceptance command. Exercise a valid run, a divergence, unavailable
  evidence and an interrupted load followed by a retry.
- **Installed wheel compatibility.** Identify the wheel SHA-256, platform,
  Python version, resolved engines, row counts, timings and outcome of each
  measured cell.
- **Isolation Forest.** Fit and calibrate on separate normal data. Evaluate on
  held-out groups against a stated reference and simple controls. Report added
  detections, false alarms, misses and cases without an evaluable profile.

Keep comparable evidence for each run and preserve the difference between a
failed check and missing evidence. Review release and research results within
their recorded scope.

## Captured ETL acceptance on EquiFrame 0.15.8

On 21 November 2026, a local test of a two-stage CI flow used 363 delivered
orders dated 7 May 2018 from the [Olist public dataset](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce).
DuckDB 1.5.6 ran the aggregation through `equiframe.execute`. Separate Python
code calculated the expected amounts in integer cents. The acceptance command
required the native `run.json`, the captured inputs, the contract and the
binding to that reference.

| Case | Exit | State | Native evidence available | Publishable |
| --- | ---: | --- | --- | --- |
| Equivalent output | 0 | `passed` | Yes | Yes |
| One extra cent per order | 1 | `failed` | Yes | No |
| Required execution receipt absent | 3 | `not_evaluable` | No | No |

The second stage blocked missing, truncated and different-run reports. A
separate SQLite process was interrupted after writing and before committing.
It exited with code 75 and preserved the previous state. The retry and the
repeat both exited with code 0 and matched the 363 expected rows and amounts.

On 28 November 2026, the installed Windows Python 3.13.18 consumer was checked
against all 453 package files in the [published wheel](https://pypi.org/project/equiframe/0.15.8/#files)
with SHA-256 `5fefa27b8f6ba00d56d54881fab88ab2f254fd7261e0a74331d24642fc1806c1`.
`verify inspect` confirmed the integrity of the three retained verification
directories. Replaying the acceptance command through `accept_in_ci` on their
captured inputs reproduced the exit codes, operational states and publication
decisions above. This replay used the retained captures. The native extraction
and the interrupted SQLite transaction are results of the 21 November test.

The original equivalent and divergent native receipts have SHA-256 digests
`7e608fccb5b00f35de3e851ee472dcf5cfa15d1b4f892cfaa9aa0541c34352e4` and
`16669164dcceaa8a8e53df3c921b9c0d0cb7807e8be2552c8686568790f19227`, respectively.
The source files, captures and database remain in local custody.

For a standalone demonstration with generated orders and instructions for
binding a captured receipt to CI, see the [acceptance guide](first-acceptance-0.15.8.md).
See the [installed wheel measurements](compatibility-0.15.8-measurements.md)
for the separate conversion matrix and one-cent controls.
