# Compute pools

- **Status:** implemented
- **Verified against code:** `main` at `d16891d`; read `ResourceManager` and `_load_compute_pools` in
  `server/supervisor.py` and `services/resource_lock.py`, and checked against
  `tests/unit/server/test_supervisor_resources.py` and `tests/unit/services/test_resource_lock.py`. No real GPU or
  model server was involved.

## Goal

Stop several slow language-model or embedding jobs from overwhelming one machine, such as indexing, streams and a
live chat all wanting the same GPU, while letting a person's chat go first. The server does not know what hardware
a pool is; it only counts how many callers hold a slot.

## Requirements

**Pools**

- **R1.** Pools are declared as `[[compute_pools]]` tables with a `name`, a `max_concurrent` (default 1), an optional
  `type` (`gpu` or `cloud`), an optional `provider` (`ollama` by default, or `llama_cpp`), an optional
  `vram_budget_mb`, and optional `[[compute_pools.models]]` tables with a `name` and optional `max_concurrent`,
  `background_max_concurrent` and `vram_mb`. With no pools declared, or a section that cannot be parsed, there is one
  pool named `default` with one slot, type `gpu` and no budget.
- **R2.** A `gpu` pool holds one model at a time unless it has a `vram_budget_mb`. A `cloud` pool has no such
  limit. A pool with no `type` behaves as `gpu` unless it sets `model_affinity = false`; `type` wins when both are
  set.

**Leases**

- **R3.** A caller asks the supervisor for a lease with its worker name, its process id, and optionally a pool, a
  model, a timeout and a priority (`interactive` or `background`, default `background`). The answer is 200 with the
  pool and a request id, or 409 when nothing is free. A request with no holder or no pid is 400.
- **R4.** With no pool named, the request goes to the pools that declare the model; failing that, to the pools that
  declare no models; failing that, to every pool in order. The first that admits it wins. A request that names a
  pool goes to that pool only.
- **R5.** A request is admitted when the pool has fewer leases than its limit: the model's own `max_concurrent` if
  it has one, else the pool's.
- **R6.** On a `gpu` pool without a budget, a request for a model other than the one currently in use is refused
  until every lease on the pool has been released; then the next request's model becomes the one in use.
- **R7.** On a `gpu` pool with a budget and the `ollama` provider, the supervisor asks Ollama which models are
  resident and what they use. A model already resident is admitted; another is admitted only when the resident
  total plus the model's `vram_mb` estimate fits the budget. When Ollama cannot be reached, the pool falls back to
  R6 for that request. With the `llama_cpp` provider the total comes from the active leases' `vram_mb` instead. A
  request with no model is refused on a budgeted pool.
- **R8.** A `background` request is capped at the model's `background_max_concurrent` when one is set, so an
  `interactive` request, which may use the full limit, never has to wait behind background work alone. Interactive
  leases do not count against the background cap.
- **R9.** A lease is released by its holder, when its process is no longer alive, when its timeout has passed, and
  when its holder's worker is restarted. The supervisor checks for dead and timed-out leases every 2 seconds.
- **R10.** Lowering a pool's limit does not cancel leases above it; they drain and new requests wait. A pool removed
  from the configuration keeps its leases releasable and takes no new ones.
- **R11.** `POST /supervisor/resources/reload` re-reads the pools from the configuration into the running manager
  without losing leases. `GET /supervisor/status` reports, per pool, its capacity, type, leases held, the models
  resident and the budget, per-model effective capacity, and counts of grants and of refusals by reason (capacity,
  model busy, VRAM budget).

**Startup**

- **R12.** At startup the supervisor warns about a pool whose models' `vram_mb` estimates sum past its budget, and a
  background task measures the VRAM of models that have no estimate by loading them, saving each result in
  `~/.config/prismarium/model_vram_profiles.json` and using it at once.

**The caller's side**

- **R13.** `resource_lock.lease(...)` wraps acquire and release. A refused request is retried with backoff for up to
  `max_wait` seconds (default 10) and then yields `False`; the caller must then skip its work. The lease is released
  even when the body raises.
- **R14.** When the supervisor cannot be reached, the caller proceeds without a lease. This is deliberate, so the
  API can run on its own in development.
- **R15.** The supervisor's port is read from `PRISMARIUM_SUPERVISOR_PORT`, default 8760, also when that variable is
  not a number.

## Non-goals

Scheduling work in order of arrival, preempting a running call, and knowing which actual hardware a pool is.

## Interfaces

- Configuration: `[[compute_pools]]`; see [Configuration](../../wiki/reference/configuration.md).
- Control API (loopback): `POST /supervisor/resources/acquire`, `/release`, `/reload`; `GET /supervisor/status`.
- Python: `resource_lock.lease`, `acquire`, `release`, `status`, `reload_resources`.
- Callers: the knowledge-graph indexer, the semantic indexer, chat and the stream runner.

## Acceptance

| Requirement | Test in `test_supervisor_resources.py` unless noted |
|---|---|
| R1 | `test_load_compute_pools_*` (type, model overrides, VRAM, background), `test_load_compute_pools_defaults_when_config_missing`; a malformed section is **untested** |
| R2 | `test_load_compute_pools_type_field_is_authoritative_over_model_affinity`, `test_load_compute_pools_model_affinity_defaults_true_unless_disabled`, `test_pools_without_model_affinity_ignore_model_identity` |
| R3 | `test_acquire_respects_pool_capacity`; the 409 and 400 answers are **untested** |
| R4 | `test_acquire_auto_routes_by_declared_model`, `test_acquire_cloud_model_never_lands_in_gpu_pool_even_when_gpu_pool_idle`, `test_acquire_falls_back_to_untyped_pool_when_model_not_declared_anywhere`, `test_acquire_falls_back_to_any_pool_when_no_pool_models_configured_at_all`, `test_acquire_explicit_pool_overrides_model_based_auto_routing`, `test_acquire_specific_pool_and_first_free` |
| R5 | `test_per_model_concurrency_override_*`, `test_model_without_override_falls_back_to_pool_default` |
| R6 | `test_model_affinity_grants_concurrent_leases_for_same_model`, `_denies_a_different_model_while_busy`, `_allows_switch_once_pool_drains` |
| R7 | `test_acquire_admits_second_model_when_ollama_reports_room`, `_denies_second_model_when_over_vram_budget`, `_grants_already_resident_model_regardless_of_new_model_cost`, `_falls_back_to_strict_affinity_when_ollama_unreachable`, `_denies_vram_aware_pool_when_model_missing`, `_per_model_concurrency_still_enforced_on_vram_budget_pool` |
| R8 | `test_background_capped_below_full_concurrency_reserves_room_for_interactive`, `test_interactive_still_granted_when_background_fills_its_own_cap`, `test_active_interactive_lease_does_not_shrink_backgrounds_own_quota`, `test_background_denied_when_interactive_alone_fills_the_pool_to_full_capacity`, `test_interactive_defaults_to_background_priority_when_unspecified`, `test_no_background_limit_configured_uses_full_concurrency_for_both_tiers` |
| R9 | `test_release_frees_capacity`, `test_release_all_held_by_clears_only_that_holder`, `test_reap_*` (three), `test_model_affinity_reaper_clears_active_model_when_lease_dies` |
| R10 | **untested** |
| R11 | `test_status_reports_*`, `test_stats_*`; the reload route is **untested** |
| R12 | `test_check_pool_vram_fit_*`, `test_profile_missing_models_skips_configured_and_saved_probes_only_the_rest`, `test_probe_model_vram_*`, `test_save_and_load_vram_profiles_roundtrip`, `test_note_model_vram_updates_live_resource_manager` |
| R13 | `tests/unit/services/test_resource_lock.py`: `test_lease_yields_true_and_releases_on_success`, `_yields_false_when_denied_and_releases_noop`, `_retries_a_denied_acquire_before_giving_up`, `_gives_up_after_max_wait_elapses`, `_releases_even_if_body_raises`, `_passes_model_through_to_acquire`, `_passes_explicit_pool_through_to_acquire` |
| R14 | `test_acquire_fails_open_when_supervisor_unreachable` |
| R15 | `test_default_port_reads_env_var`, `_falls_back_when_unset`, `_falls_back_on_invalid_value` |

## Known gaps

- A malformed `[[compute_pools]]` falls back silently to the default pool; see
  [suspected bugs](../suspected-bugs.md#a-malformed-compute_pools-is-silently-replaced-by-the-default-pool).
- The control API has no authentication of its own; it relies on binding to the loopback address.

## Related

[Process supervision and reload](supervision-and-reload.md), [Search](search.md),
[Knowledge-graph indexer](knowledge-graph-indexer.md), [ADR-012](../adr/ADR-012-process-supervision.md).
