# Numeric observation provider contracts

The first provider boundary covers **numeric observations** such as weather readings and river levels. It does not claim to model assets, geometry, commands or arbitrary provider payloads. Later record types can have distinct contracts while retaining the same source and capability boundaries.

`ObservationProvider` declares a descriptor and `read()` operation. A descriptor binds one adapter instance to a city, source and capability and records its adapter version. `validate_provider_descriptor()` checks this binding against the city registry, including configured capability and verified source status. An observation carries the same binding, a complete [entity reference](entities-and-relationships.md), a quantity identifier, a decimal value and unit, plus separate observation and receipt times. The entity and observation must belong to the same city. Adapter implementations translate external schemas before returning `ProviderResult`. `validate_provider_result()` checks each observation against the adapter descriptor. Both validators are intended for adapter contract tests and the runtime boundary.

## Availability and freshness

Availability describes the **outcome of a read**; freshness describes the returned observations under the product's own documented cadence policy. They are independent: an available result can contain stale observations. The core does not assume a universal timeout or freshness threshold.

| Availability | Required result |
|---|---|
| `available` | At least one observation, no error |
| `degraded` | At least one observation and a typed error explaining partial failure |
| `unavailable` | No observations, a typed error, freshness `unknown` |

Errors have stable categories (`timeout`, `unauthorized`, `invalid_response`, `upstream`, `unknown`) and a diagnostic message. Callers must not infer a healthy live provider from static `configured` support in the [city registry](capabilities.md).

## Last known good

This contract returns only the current read outcome. A future state store may retain a last known good observation set with its original timestamps and provenance. If a subsequent read fails, the runtime must expose the failed read and cached state separately. It must not relabel cached observations as fresh or use them to turn an unavailable read into an available one.

## Contract test pattern

Each adapter supplies three deterministic, fixture-backed instances to `ProviderContractCases`: one successful read, one partial/degraded read and one unavailable read. Its tests call `assert_provider_contract()` from `tests.contracts.provider`. The shared suite verifies that all cases use one descriptor, checks the binding against city configuration, requires the expected explicit outcome and rejects cross-city, cross-source and cross-capability observations.

Provider-specific tests must additionally verify schema mapping, units, entity identity, freshness policy and upstream error mapping. External-network smoke tests remain separate from deterministic CI. A minimal adapter test has this shape:

```python
def test_provider_contract() -> None:
    assert_provider_contract(
        ProviderContractCases(
            city=city,
            available=provider_with_fixture("success.json"),
            degraded=provider_with_fixture("partial.json"),
            unavailable=provider_with_timeout(),
        )
    )
```

## Problems behind a degraded read

A `ProviderError` keeps its plain `message` and may list `problems`: one `SourceProblem` per reason, each with a stable `kind`, the counts it is about (`count`, `total`), what they count (`subject`, such as `river_gauge` or `rejected_by_quality_control`) and further `figures`. The message is the problems' messages joined with "; ", so logs and older clients read the same text as before.

| Kind | Meaning |
|---|---|
| `entities_silent` | `count` of `total` discovered entities returned nothing in this read |
| `entities_unreadable` | `count` entities (e.g. warn cells) could not be read at all |
| `invalid_values` | `count` values or records were unusable and skipped |
| `values_dropped` | `count` values the source itself marked as missing, faulty or failing its quality control |
| `references_unresolved` | `count` of `total` identifiers named by the source are not in its reference data |
| `receipt_time_used` | the feed had no time stamp; the receipt time stands in |
| `no_published_delay` | the feed answered but published no delay in the window (`figures` say what it did carry) |
| `source_note` | anything else, in the source's words |

Snapshot layers carry the problems of their read (`TwinLayer.problems`), and the Twin Explorer explains them by kind. A test checks that every kind an adapter emits has an explanation.
