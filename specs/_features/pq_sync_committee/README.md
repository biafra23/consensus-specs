# PQ Sync Committee

*Note*: This is an experimental feature, written for review. It is not part of
any planned upgrade, and every value in it is a proposal.

## What this is

PQ Sync Committee brings back the Altair sync committee on top of the
[PQ feature](../pq/beacon-chain.md), which replaced BLS with leanXMSS and
removed the sync committee (EIP-8390). Its purpose is to keep light clients
working on a post-quantum chain.

The committee keeps its Altair shape: 512 seats per period of 256 epochs,
selected by effective balance with repetition. What changes:

- `SyncCommittee` holds XMSS public keys and has no aggregate public key.
- `SyncAggregate` carries a STARK proof of the participants' XMSS signatures,
  over one statement: the sorted, de-duplicated set of participating public keys
  and the signed message.
- The committee signs once every `SYNC_AGGREGATE_CADENCE` slots. Only a block at
  a cadence slot carries a non-empty sync aggregate, and its rewards and
  penalties stand for the slots since the previous cadence slot.
- All seats held by the same public key must carry the same participation bit.
- Light clients verify updates with the same statement and proof, and may follow
  the head between cadence slots with proposer signatures (informative).

The design follows a Rust prototype: a light-client verifier (also built for
wasm), a toy-chain simulator with real leanVM proofs, and measurements (proof
sizes, proving and verify times, phone benchmarks), in
[`rust/pq-sync`](https://github.com/biafra23/myotis-pq/tree/pq-sync-committee/rust/pq-sync)
of a Myotis fork ([draft PR](https://github.com/biafra23/myotis-pq/pull/1)). The
prototype's toy `BeaconState` has different generalized indices from this
specification, and its light client requires 2/3 participation for every update,
while this specification keeps Altair's `MIN_SYNC_COMMITTEE_PARTICIPANTS`
validation rule and 2/3 for applying an update.

## Documents

- [The beacon chain](./beacon-chain.md)
- [Fork logic](./fork.md)
- [Honest validator](./validator.md)
- [Networking](./p2p-interface.md)
- [Light client sync protocol](./light-client/sync-protocol.md)
- [Light client full node](./light-client/full-node.md)
- [Light client networking](./light-client/p2p-interface.md)
- [Design decisions and open questions](./design-decisions.md)
- [Draft EIP](../../../eip-drafts/pq-sync-committee.md), not submitted

## Building and testing

The feature is wired into `pysetup` as the fork `pq_sync_committee`, whose
previous fork is `pq`. PQ deprecated the sync committee and light client
definitions; this feature brings them back with the `reintroduce_*` hooks of the
spec builders, which apply deprecations in fork order.

Build the executable specification of this feature only:

```bash
uv run python -m pysetup.generate_specs --fork pq_sync_committee
```

or of all forks, with `make build`.

The fork is in `ALLOWED_TEST_RUNNER_FORKS` but not in `ALL_PHASES`, so a plain
`make test` does not run it. Run the tests of this feature with:

```bash
uv run pytest --fork=pq_sync_committee \
  tests/core/pyspec/eth_consensus_specs/test/pq_sync_committee
```

`make test fork=pq_sync_committee` also runs the tests of earlier forks that are
decorated to run on every later fork from `ALLOWED_TEST_RUNNER_FORKS`.

The tests use the minimal preset, where `SYNC_COMMITTEE_SIZE` is 32 and
`SYNC_AGGREGATE_CADENCE` is 8. XMSS signatures are real leanXMSS signatures,
from `py-lean-pq`. STARK proofs are the stand-in of the PQ feature, which
concatenates the signatures; `stark_merge_aggregates` has a stand-in of the same
kind.

`make lint` checks the documents and the generated specification.
