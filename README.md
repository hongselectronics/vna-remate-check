# VNA Remate Check

Does a cable assembly meet its insertion-loss limit after you disconnect and reconnect it? VNA Remate Check compares repeated vector network analyzer (VNA) sweeps at the same frequencies. It shows where the measurements agree on a decision and where connector repeatability could change the call.

![Synthetic cable study showing four sweeps and a loss excursion at 1.2 GHz](docs/demo-preview.png)

## Try the synthetic study

From the repository root, run these commands in Windows PowerShell 5.1 with Python 3.9 or newer. The tool uses the Python standard library.

```powershell
python -m remate demo --html ".\remate-report.html"
Invoke-Item -LiteralPath ".\remate-report.html"
```

The console prints `REVIEW | 4 sweeps | 12 frequencies`. The HTML report opens in your browser and works offline. The four [example sweeps](examples/synthetic-cable) were constructed to illustrate a decision near the limit.

At **1.2 GHz**, sweeps 1 through 4 show losses of **0.63, 0.65, 0.84, and 0.66 dB**. The third remate exceeds the 0.80 dB limit. With the demo's ±0.05 dB allowance, the interval spans **0.58 to 0.89 dB**, so the verdict depends on the remate. The other 11 sampled frequencies pass. On a bench, this pattern would give the operator a specific frequency and connection to remeasure.

## Analyze bench data

1. Define the maximum permissible insertion loss and the dB allowance appropriate for your setup. Document how you chose each value. The demo values are illustrative.
2. Calibrate the VNA at the intended reference planes. Keep source power, sweep grid, bandwidth, averaging, cable routing, and the rest of the signal path fixed. Disconnect and reseat the same designated interface between acquisitions, following the connector manufacturer's mating procedure.
3. Export one forward-transmission log-magnitude trace per remate. Save each sweep as a UTF-8 CSV with a unique filename. Convert frequencies to Hz and label the two required columns as shown below. The second column is signed S21 in dB.

```csv
frequency_hz,s21_db
100000000,-0.18
250000000,-0.24
```

At least two files must cover the same set of positive frequencies. Row order may differ and extra columns are allowed. The tool rejects missing, duplicate, or mismatched frequencies so each comparison uses measurements acquired at the same point.

This PowerShell example runs the custom-data command on the supplied files. For your own measurements, change the directory passed to `Get-ChildItem` and set the limit and allowance to the values for your test.

```powershell
$sweeps = @(Get-ChildItem -LiteralPath ".\examples\synthetic-cable" -Filter "*.csv" -File | Sort-Object Name | Select-Object -ExpandProperty FullName)
python -m remate analyze @sweeps --limit-db 0.80 --allowance-db 0.05 --description "Synthetic cable remate study" --html ".\remate-report.html"
```

Expect the same verdict as the demo. Use `--description` to identify the actual DUT, reference planes, and setup for a bench run. The optional `--html` argument replaces the report at the specified path upon a successful analysis.

## How decisions work

Insertion loss in dB is the negative of the exported S21 log magnitude. At each sampled frequency, let **L** be the smallest measured insertion loss minus the supplied allowance and **U** the largest measured insertion loss plus that allowance.

| Verdict | Rule | Interpretation |
| --- | --- | --- |
| PASS | U ≤ limit | Every observed remate clears the limit, including allowance. |
| FAIL | L > limit | Every observed remate exceeds the limit, including allowance. |
| REVIEW | L ≤ limit < U | The interval crosses the decision boundary. Inspect the individual sweeps. |

A single FAIL makes the whole study FAIL. Otherwise, any REVIEW makes it REVIEW. All sampled frequencies must pass for the study to pass. An individual over-limit reading can produce REVIEW under this repeatability rule, as in the example.

The interval describes the observed remates with a fixed allowance. A statistical confidence interval, a full uncertainty budget, and a guarantee between sampled frequencies require additional evidence.

## Verify the code

```powershell
python -m unittest discover -s tests -v
```

Expect the test runner to end with `OK`. For automated acceptance checks, add `--check` to either CLI command. A completed analysis normally exits with code 0. With `--check`, REVIEW and FAIL exit with 1. Invalid input or an output error exits with 2.
