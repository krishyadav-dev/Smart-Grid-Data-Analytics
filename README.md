# Smart Grid Analytics & Telemetry Platform

A final-year engineering project: a simulated Indian 11 kV distribution feeder and a four-layer platform that ingests its
meter data and finds **faults, outages, electricity theft and transformer overheating**. The central question was how far
consumer smart meters, using only features Indian smart meters already have (IS 15959 Part 2, IS 16444), can serve as the
main source for those tasks.

Everything runs on simulated data. The results below say what the methods do **on this simulation**; nothing here is a claim
about a real feeder. The full report, with every number traced to a result file, is
[`results/final/final_report.md`](results/final/final_report.md).

## Dashboard

The Layer 4 dashboard shows the operations view and the final dataset v2 results, live at
[smart-grid-data-analytics.vercel.app](https://smart-grid-data-analytics.vercel.app/).

![Results overview of the dashboard](results/final/dashboard_v2/results_overview.png)

## The four layers

| Layer | What it is | Where |
|---|---|---|
| 1. Data source | IEEE 13-node test feeder re-based to 11 kV with 13 distribution transformers (DTs); unbalanced power flow for 2024 at 15-minute steps with Delhi weather and calendar; 5,824 households built from 56 real Pune households; theft attacks (Jokar 2016, h1–h6); 200 HV fault events; a Modbus TCP server for the 14 feeder and DT meters; an AMI field process for 5,824 consumer smart meters | `src/data_source/` |
| 2. Ingestion | Modbus gateway and a smart-meter head-end system → Mosquitto MQTT → FastAPI listener with validation, dead-letter queue, REST API and a live event stream; values are never altered | `src/ingestion/` |
| 3. Analytics | Fault engine, LV outage-location engine, theft engine (energy balances and two per-customer detectors) and transformer thermal engine; each tuned once and tested once on held-out data by a separate evaluator, the only code allowed to read labels | `src/analytics/` |
| 4. Dashboard | A read-only **stub** (one FastAPI app, one static page) until the team's full dashboard replaces it; the contract is [`src/dashboard_stub/INTERFACE.md`](src/dashboard_stub/INTERFACE.md) | `src/dashboard_stub/` |

## Headline results (with their caveats)

| Task | Result | Caveat |
|---|---|---|
| LV outage location from consumer meters | Operated fuse and phase named in **93.3 %** [91.5, 94.8] of LV outages on the test half; the DT meter alone cannot name it, customer calls name the phase in 7.9 % | 128 of 1,137 predicted operations were false at the nominal setting (more under message loss); the LV fuse network is a protection overlay on the simulation; outages are given, not simulated in the energy data |
| Theft, per customer | Ranking improved: average precision **+0.166** [+0.062, +0.383] over the previous detector | **No gain** at a 1 % monthly inspection budget (precision 0.299 against 0.302), and half as many distinct thieves found (105 against 210); attacks are simulated |
| Theft, energy balance | Year's stolen energy estimated within 1.2 % (171.9 against 169.8 MWh) | LV technical loss can only be swept, not modelled |
| HV fault | Fault zone right in **91/100** against 67/100 for the simplest rule; type right in 90/100 | Detection (100/100) is saturated: one breaker clears every fault on this feeder |
| Transformer hot spot | Day-ahead forecast **0.10 K** better than persistence (on a 1.53 K error) | Changes no decision: no transformer overheats in the simulated year; the temperature input adds nothing |
| Platform | One simulated week replayed at 900× through every real process: all ~190,000 validated messages accounted for (0 rejected, 0 dead-lettered); every scripted fault and LV outage raised an alert | One Windows host, all processes local; the fault alert took up to 2.3 s (median 0.86 s), above the 1 s target, because each fault's 5,824-meter Last Gasp storm queues in the listener |

Every result carries more limits than fit here (twin households from 56 sources, Pune load shapes standing in for Delhi,
no LV wires in the power flow, unsourced smart-meter settings swept); they are listed in section 6 of the report.

## Setup (Windows, PowerShell)

1. Python 3.14 and a virtual environment in the repository root:
   ```powershell
   python -m venv venv
   venv\Scripts\python -m pip install -r requirements.txt
   ```
2. Mosquitto (MQTT broker), installed at `C:\Program Files\mosquitto\mosquitto.exe`, or set `SG_MOSQUITTO_BIN` to its path. The
   tests and scripts start their own broker on a free port.
3. Data that is not in the repository (see Licences): eMARC files under `data/emarc/`, SGCC under `data/fallback/`, ERA5 under
   `data/era5/`. The simulated year and fault caches are regenerated from the master seed (dataset v2:
   `scripts/run_year_v2.py`, then `scripts/run_faults.py --dataset v2`).

## Run

```powershell
venv\Scripts\python -m pytest                      # the test suite (live tests start real processes)
venv\Scripts\python scripts\run_demo.py            # one day end to end, dashboard stub at http://127.0.0.1:8080
venv\Scripts\python scripts\run_week_phase6.py     # one week end to end with per-hop latency measurement
```

Main scripts: `scripts/run_layer3_fault.py`, `run_layer3_ntl.py`, `run_layer3_thermal.py`, `run_lv_overlay.py`,
`run_phase4b.py` (engines and their evaluations); `bench_ingestion.py`, `bench_ami.py` (throughput).

## Licences

**Code:** MIT, see [`LICENSE`](LICENSE) (copyright 2026 Krish Yadav).

**Data used.** None of the data below is redistributed in this repository, except the two small Delhi SLDC tables.

| Data | Source | Licence / terms |
|---|---|---|
| Household load shapes | Prayas (Energy Group) eMARC, Harvard Dataverse, doi:10.7910/DVN/YJ5SP1 | CC0 1.0 |
| Daily consumption and theft labels | SGCC data set (Zheng et al., IEEE TII 2018) | No licence stated by the publishers; released for research with a request to cite Zheng et al. (2018). Not redistributed here. |
| Temperature | ERA5 (Hersbach et al. 2020), Copernicus Climate Change Service | CC BY 4.0 (Copernicus Climate Change Service). Cite the CDS entry, doi:10.24381/cds.adbb2d47, and attribute C3S. Not redistributed here. |
| Feeder | IEEE PES "IEEE 13 Node Test Feeder" | Published openly by the IEEE PES Test Feeder Working Group for research use; no separate licence stated. Line data transcribed in `src/data_source/ieee13_data.py` with citation (Kersting 1991/2001). |
| Delhi demand | Delhi SLDC Annual Report 2024-25 | Public annual report; no licence stated. Figures transcribed in `data/delhi_sldc_*.csv` with citation. |

The standards and regulations used (IS, CEA, DERC, BSES) are cited by clause and page in the code and reports; their
texts are not distributed with this repository.
