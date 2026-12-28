"""Layer 3 leakage-guard list (plan §0 rule 1 and §4; Stage 1 run sheet rules 1-2;
Stage 2 run sheet §0 leakage guard).

Ground truth that only ``src/analytics/evaluate.py`` may read.  The guard
tests (``tests/analytics/test_leakage.py``) fail if any engine module
references one of these names.
"""

# Label files (by file name, wherever they live)
LABEL_FILES = (
    "state.parquet",                    # results/year_2024: power-flow state, true losses, loading
    "meter_frame_true.parquet",         # results/year_2024: meter frame before meter error
    "households.parquet",               # results/year_2024: thief, attack, onset, severity
    "household_daily_labels.parquet",   # results/year_2024: would-have-reported, theft, offline (P3, N5)
    "fault_events.parquet",             # results/faults_2024: fault type, bus, Rf, clearing
    "meter_classes.parquet",            # results/faults_2024: CP4 classification per event and meter
    "summary.json",                     # results/faults_2024 etc.: the engine reads config/relay.yaml instead
    "event_records.npz",                # results/faults_2024: meter-side records; the engine reads telemetry
    "unbalance_labels.parquet",         # results/unbalance_scenarios: V_N / V_P per step and meter (P2)
    "unbalance_weekly_labels.parquet",  # results/unbalance_scenarios: weekly IS 17036 flags (P2)
    "baseline_true_frame.parquet",      # results/unbalance_scenarios: s = 0 true frame (P2)
    "states.parquet",                   # results/unbalance_scenarios: power-flow states (P2)
    "reinject_info.json",               # results/year_2024_inj2: thieves per attack (Stage 4, D1)
    "run_info.json",                    # results/year_2024*: thieves per attack, meter gains
    "selection_v2.parquet",             # results/year_2024_v2: each household's eMARC source (F4: evaluator only, as the cluster-bootstrap unit)
    "lv_topology_truth.parquet",        # results/final/phase3: household -> circuit and LV phase (Phase 3 truth)
    "lv_events.parquet",                # results/final/phase3: LV-overlay event draws (Phase 3 truth)
    "lv_outages_test_nominal.parquet",  # results/final/phase3: realised true outages (Phase 3 truth)
    "test_scores_nominal_engine.parquet",  # results/final/phase3: scored predictions (contain the truth)
    "test_scores_nominal_calls.parquet",
    "family_params.parquet",            # results/year_2024_v2_inj4/sealed: theft families drawn per thief (revision E3)
)

# Label columns (by column name)
LABEL_COLUMNS = (
    "true_kwh",                         # household_daily / households
    "reported_kwh",                     # household_daily / households (before meter error)
    "would_have_reported_kwh",          # P3 (N5) offline-day label
    "theft_kwh",                        # P3 (N5) theft truth
    "offline_kwh",                      # P3 (N5) offline category
    "attack_active",                    # household_daily
    "fault_time",                       # fault_events: inception (run sheet rule 2)
    "t_clear_s",                        # fault_events: clearing time (rule 2)
    "offset_s",                         # fault_events: offset inside the step (rule 2)
    "rf_ohm",                           # fault_events: fault resistance
    "rf_model",                         # fault_events: fixed / arc
    "vu_true_pct",                      # P2 labels: true V_N / V_P
    "exceeds_limit",                    # P2 labels: weekly IS 17036 flag
    "meter_gain",                       # dts / households: each meter's own error (N6), unknown to the utility
)

# Layer 1 modules that read the true frame or rebuild the labelled population
# (Stage 2 run sheet §0: scenario generators live in Layer 1 and write
# metered-format inputs).  Engines read their outputs, never import them.
LABEL_MODULES = ("simulation", "metering", "ntl_inputs", "households", "theft_reinjection",
                 "simulation_v2", "offline_sweep",        # Stage 5: the v2 population and the V-b sweep inputs
                 "consumer_meters", "ami_field",          # Phase 2: the consumer-meter fleet reads households.parquet
                                                          # (placement) and the fault table (outages); engines read only
                                                          # what the head-end publishes (schema 2.1)
                 "lv_overlay",                            # Phase 3: the LV-overlay truth (topology, events, calls)
                 "theft_families",                        # revision E3: theft families N1-N4 (draws the labels)
                 "theft_families_f3")                     # revision F3: injection 5 families (draws the labels)

# Stage 4 run sheet §0: the input directories added for injection 2.  Every
# Parquet file an engine reads there must carry no label column; the label
# files in them (households.parquet, household_daily_labels.parquet,
# reinject_info.json) are listed above by name.
STAGE4_INPUT_DIRS = (
    "results/year_2024_inj2",              # households' metered kWh and AMI export, injection 2
    "results/layer3/ntl_inj2/ideal_meter",  # ideal-meter household inputs, injection 2
)
# engine-facing files there, with the only columns the engine may read
STAGE4_ENGINE_FILES = {
    "results/year_2024_inj2/household_daily.parquet": ("household", "date", "metered_kwh"),
    "results/layer3/ntl_inj2/ideal_meter/household_daily.parquet": ("household", "date", "metered_kwh"),
}

# Phase 4a: the consumer data the theft engine reads from the Phase 2 head-end path
# (scripts/build_hes_archive.py).  Only engine columns; the AMI files are timestamps x household ids.
PHASE4A_INPUT_DIR = "results/layer3_v2/ntl/hes_archive"
PHASE4A_ENGINE_FILES = {
    "results/layer3_v2/ntl/hes_archive/household_daily.parquet": ("household", "date", "metered_kwh"),
}

# Phase 4b blind test: injection 3 (scripts/reinject_theft.py --dataset v2 --tag v2_inj3).  Its label files
# are in the sealed directory; only the evaluator reads them, and only after the improved method is frozen.
INJ3_DIR = "results/year_2024_v2_inj3"
INJ3_SEALED_DIR = "results/year_2024_v2_inj3/sealed"
INJ3_RECORD = "results/layer3_v2/ntl_inj3/sealed.json"
INJ3_ENGINE_FILES = {
    "results/year_2024_v2_inj3/household_daily.parquet": ("household", "date", "metered_kwh"),
}
# Phase 4b: injection 3 through the Phase 2 head-end path (scripts/build_hes_archive.py --injection inj3), the
# blind test's consumer data; engine columns only, as the Phase 4a archive.
INJ3_ARCHIVE_DIR = "results/layer3_v2/ntl_inj3/hes_archive"

# Phase 4b, owner decision D3 (twin rule): household -> integer source group, construction metadata.  Engines may
# read it only in SOURCE_GROUPS_READER, which returns a boolean same-source exclusion mask and nothing else.
SOURCE_GROUPS_FILE = "results/layer3_v2/ntl/source_groups_v2.parquet"
SOURCE_GROUPS_COLUMNS = ("household", "source_group")
SOURCE_GROUPS_READER = ("ntl_step.py", "same_source_mask")

# The consumer index the theft engine reads (step A; user decision 27 Oct:
# consumer-to-DT indexing only, no LV phase)
CONSUMER_INDEX_COLUMNS = ("household", "dt", "bus")

# The event record's event_id is a label (run sheet rule 1): engines must not
# use it to group, merge or match bursts; only evaluate.py matches on it.
EVENT_ID_FIELD = "event_id"

# Paper revision E3: injection 4 (theft families N1-N4 outside Jokar h1-h6; scripts/revision_e3_inject.py).  Its label
# files are in the sealed directory; only the E3 evaluator step (scripts/revision_e3_score.py open) reads them, once,
# after the E3 design and scoring code are committed.  The injection 3 entries above are unchanged.
INJ4_DIR = "results/year_2024_v2_inj4"
INJ4_SEALED_DIR = "results/year_2024_v2_inj4/sealed"
INJ4_RECORD = "results/layer3_v2/ntl_inj4/sealed.json"
INJ4_ENGINE_FILES = {
    "results/year_2024_v2_inj4/household_daily.parquet": ("household", "date", "metered_kwh"),
}
INJ4_ARCHIVE_DIR = "results/layer3_v2/ntl_inj4/hes_archive"

# Paper revision F3: injection 5 (the sealed test of the F3 detectors; N1-N4 re-drawn, N5 offset, N6 peak-to-off-peak
# shift; scripts/revision_f3_engines.py inject, drawn only after the F3 pre-registration tag).  Its label files are in
# the sealed directory; only the F3 evaluator step (scripts/revision_f3_score.py open) reads them, once.  The
# injection 3 and injection 4 entries above are unchanged.
INJ5_DIR = "results/year_2024_v2_inj5"
INJ5_SEALED_DIR = "results/year_2024_v2_inj5/sealed"
INJ5_RECORD = "results/layer3_v2/ntl_inj5/sealed.json"
INJ5_ENGINE_FILES = {
    "results/year_2024_v2_inj5/household_daily.parquet": ("household", "date", "metered_kwh"),
}
INJ5_ARCHIVE_DIR = "results/layer3_v2/ntl_inj5/hes_archive"
