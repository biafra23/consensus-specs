---
eip: <to be assigned>
title: Post-Quantum Sync Committee
description: Restore the sync committee for light clients, with leanXMSS signatures proven by one leanVM STARK per aggregate.
author: Dirk Jäckel (@biafra23)
discussions-to: <to be added>
status: Draft
type: Standards Track
category: Core
created: 2026-12-14
requires: 8390, 8530
---

## Abstract

This EIP brings back the Altair sync committee on a beacon chain that signs with
leanXMSS and aggregates signatures with leanVM STARK proofs
([EIP-8530](./eip-8530.md)). It amends [EIP-8390](./eip-8390.md), which removes
the sync committee.

The committee keeps its Altair shape: 512 seats per period of 256 epochs,
sampled by effective balance. It keeps the Altair light client protocol too.
Only what depended on BLS aggregation changes:

- `SyncCommittee` holds 512 XMSS public keys and no aggregate key.
- `SyncAggregate` carries its own STARK proof of a single statement: the sorted,
  de-duplicated participating keys and the signed message.
- All seats held by one key must carry the same participation bit.
- The committee signs once every `SYNC_AGGREGATE_CADENCE` (K) slots. Its rewards
  and penalties are scaled by K, so issuance stays at Altair's level, which is
  treated as a ceiling.

Between committee signatures, light clients MAY follow the head with proposer
signatures (informative). Slashing is out of scope.

## Motivation

The post-quantum consensus specifications remove the sync committee (EIP-8390)
and give light clients no replacement inside the protocol. Altair's sync
committee is the only cheap, in-consensus signal of the head and of finality:
about 25 KB per period hand-over and one signature check per update.

Wallets, browser and mobile clients, cross-chain bridges and embedded verifiers
rely on it. Without it, each must choose a worse option:

- trust an RPC provider;
- download and verify the attestations of a large part of the validator set;
- rely on succinct proofs of consensus produced off-chain, which nobody in the
  protocol is obliged to produce, and whose producers can stop at any time.

Two things make keeping the committee practical:

- **Small proofs.** leanVM aggregation turns any number of XMSS signatures into
  one proof. The proof's size barely depends on the number of signers, and a
  phone verifies it in tens of milliseconds (see Reference Implementation).
- **The reward budget already exists.** `SYNC_REWARD_WEIGHT = 2` out of 64 stays
  defined and unused once the committee is removed. Bringing the committee back
  adds no issuance beyond Altair's.

This EIP keeps light clients working through the post-quantum transition with
their existing protocol, data types, trust assumptions and bootstrapping.

## Specification

The key words "MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT", "SHOULD",
"SHOULD NOT", "RECOMMENDED", "NOT RECOMMENDED", "MAY", and "OPTIONAL" in this
document are to be interpreted as described in RFC 2119 and RFC 8174.

The executable specification is the `pq_sync_committee` feature of the consensus
specifications, built on the `pq` feature. It consists of the files in
`specs/_features/pq_sync_committee/`:

- `beacon-chain.md`
- `fork.md`
- `validator.md`
- `p2p-interface.md`
- `light-client/`

This section states its normative content. Where they differ, the executable
specification prevails.

### Constants and configuration

| Name                                    | Value                      | Notes             |
| --------------------------------------- | -------------------------- | ----------------- |
| `SYNC_COMMITTEE_SIZE`                   | `512`                      | Altair            |
| `SYNC_COMMITTEE_SUBNET_COUNT`           | `4`                        | Altair            |
| `EPOCHS_PER_SYNC_COMMITTEE_PERIOD`      | `256`                      | Altair            |
| `SYNC_REWARD_WEIGHT`                    | `2` (of 64)                | Altair, a ceiling |
| `DOMAIN_SYNC_COMMITTEE`                 | `DomainType('0x07000000')` | Altair            |
| `SYNC_AGGREGATE_CADENCE` (config)       | `32` mainnet, `8` minimal  | new               |
| `PQ_SYNC_COMMITTEE_FORK_EPOCH` (config) | to be decided              | new               |

`SYNC_AGGREGATE_CADENCE` MUST be one of 1, 8 and 32. It MUST divide
`SLOTS_PER_EPOCH * EPOCHS_PER_SYNC_COMMITTEE_PERIOD`. A slot `s` is a *cadence
slot* if `s % SYNC_AGGREGATE_CADENCE == 0`.

### Containers

```python
class SyncCommittee(Container):
    pubkeys: Vector[XMSSPubkey, SYNC_COMMITTEE_SIZE]
    # Removed `aggregate_pubkey`


class SyncAggregate(Container):
    sync_committee_bits: Bitvector[SYNC_COMMITTEE_SIZE]
    # Replaces `sync_committee_signature`
    sync_committee_proof: AttestationProof
```

- `BeaconState` regains `current_sync_committee` and `next_sync_committee`.
- `BeaconBlockBody` regains `sync_aggregate`.

These fields are at the positions they have in Gloas, so the light client
generalized indices keep their Gloas values. The sync aggregate has its own
proof field: it is not merged into the block's attestation proof.

### Statement

For a committee, a bit vector and a block root `r`, the statement is
`XMSSAggregateStatement(pubkeys, message)`:

- `pubkeys`: the public keys of the seats whose bit is set, each key once,
  sorted by their bytes;
- `message`:
  `compute_signing_root(r, get_domain(state, DOMAIN_SYNC_COMMITTEE, epoch))`.

**Duplicate-seat rule.** All seats held by one public key MUST carry the same
bit; otherwise the aggregate is invalid. Participation is counted in seats, not
in keys.

### Block processing

`process_sync_aggregate(state, body.sync_aggregate)` MUST behave as follows:

1. If `state.slot` is not a cadence slot, the aggregate MUST be
   `SyncAggregate.empty()`: no bits set and an empty proof. Processing ends.
2. The duplicate-seat rule MUST hold for `state.current_sync_committee`.
3. If at least one bit is set,
   `stark_verify_aggregates([statement], sync_committee_proof)` MUST hold. The
   statement is the one above, for the block root at `state.slot - 1`. Otherwise
   the proof MUST be empty.
4. Each participating seat earns Altair's per-slot participant reward times
   `SYNC_AGGREGATE_CADENCE`, and each other seat loses the same amount. The
   proposer earns, for each participating seat, Altair's proposer share of that
   scaled reward. Nothing is paid or deducted at other slots.

`process_sync_committee_updates` rotates the committees at period boundaries
with Altair's `get_next_sync_committee`.

### Fork

`upgrade_to_pq_sync_committee` keeps every field of the `pq` state. As Altair
did, it computes the committee at the fork epoch and sets it as both the current
and the next committee.

### Validator duties and networking

**Committee members:**

- A member signs only during slot `s - 1` before a cadence slot `s`, over the
  root of its head block.
- It signs once, with one XMSS leaf, however many seats it holds.
- It publishes a `SyncCommitteeMessage` with an `XMSSSignature` on the
  `sync_committee_{subnet_id}` subnets of its seats.

**Aggregators:**

- Any node MAY prove the messages of a subnet and publish a
  `SyncCommitteeContribution` on the global topic `sync_committee_contribution`.
- That container carries `aggregation_bits` and a `proof`, and no signature. Its
  statement uses the subnet's participating keys, sorted and de-duplicated.
- There is no aggregator selection and no `SignedContributionAndProof`.
  Aggregation is not rewarded.
- Nodes SHOULD ignore a contribution whose bits are a subset of one already seen
  before verifying its proof.

**Proposers:** the proposer of a cadence slot merges the best contribution of
each subnet into the single statement of the whole committee with one recursion
step (`stark_merge_aggregates`), and includes the result as `sync_aggregate`.

### Light clients

`LightClientBootstrap`, `LightClientUpdate`, `LightClientFinalityUpdate` and
`LightClientOptimisticUpdate` keep their shape and carry the new `SyncCommittee`
and `SyncAggregate`. Light client data exists from
`PQ_SYNC_COMMITTEE_FORK_EPOCH` on.

`validate_light_client_update` changes as follows:

- `signature_slot` MUST be a cadence slot.
- The duplicate-seat rule MUST hold.
- `stark_verify_aggregates([statement], sync_committee_proof)` MUST hold. The
  statement is built from the committee of the signature period, the bits and
  `hash_tree_root(attested_header.beacon)`.

Otherwise the rules are Altair's:

- updates are validated with `MIN_SYNC_COMMITTEE_PARTICIPANTS`;
- they are applied when `sum(bits) * 3 >= SYNC_COMMITTEE_SIZE * 2`.

### Following the head with proposer signatures (informative)

Between cadence slots, a light client MAY accept a header signed by its
proposer. It checks the header against a committee-verified anchor block:

- the proposer index from `proposer_lookahead`, with a Merkle branch to the
  anchor's state root;
- the proposer's XMSS public key from `validators`, with a Merkle branch to the
  same state root;
- the XMSS signature over the header, under `DOMAIN_BEACON_PROPOSER`.

`is_valid_proposer_signed_header` in the light client specification performs
this check. Such heads MUST be treated as unconfirmed until a committee-signed
update covers them. Two valid headers for one slot from one proposer show an
equivocation. The client SHOULD then drop both, and their descendants.

### Out of scope

Slashing. As in Altair, sync committee messages are not slashable. This EIP adds
no slashing condition, neither for messages nor for reused XMSS leaves. A
companion EIP may add one.

## Rationale

### Options considered

- **Do nothing; leave light clients to off-chain proofs.** This needs no
  consensus change. But light clients then depend on provers that the protocol
  neither requires nor pays, that can stop at any time, and that bring a trust
  model other than Altair's.
- **Ship the raw signatures.** 512 XMSS signatures of 1,894 bytes take about 970
  KB per aggregate, and the light client must verify each one. One proof is
  about 240 KB and one verification.
- **Merge the sync aggregate into the block's attestation proof.** Blocks would
  then carry one STARK instead of two. But
  `stark_verify_aggregates(statements, proof)` takes every statement of the
  proof as public input. To check the committee's signature, a light client
  would also need every attestation statement of the block: lists of attester
  keys from across the validator set. A separate proof keeps an update checkable
  from the committee alone. This remains an open question.
- **One finality proof over the full validator set each epoch.** Its public
  input would be the keys of most validators. A light client would need that
  set, or a commitment to it plus a further proof tying the keys to it. Proving
  it would also cost far more than one aggregate per cadence slot. A committee
  of 512 keeps the input small, and it rotates only once per period.

### Choices

- **512 seats.** This keeps Altair's committee size and sampling argument, its
  subnet layout, the 18 KB committee, and every light client data type. A
  smaller committee would prove faster but weaken the 2/3 sampling bound.
- **A proof field of its own.** Light client updates stay independent of the
  attestation proof, and the sync aggregate is built and checked separately.
- **One sorted, de-duplicated statement.** Since [EIP-7251](./eip-7251.md), a
  validator may hold several seats. It signs once, so its key appears once.
  Sorting removes any dependence on seat order. The public input is then as
  small as the number of distinct signers, and verifier and prover agree on it
  without extra data.
- **The duplicate-seat rule.** With duplicates collapsed, the proof cannot tell
  which seats of a key took part. Requiring the bits to agree stops anyone from
  counting seats the proof does not cover, or leaving out seats it does.
- **The cadence K.** Against 96 bytes for BLS, a proof costs about 240 KB and
  seconds of proving, and every XMSS signature uses a one-time leaf. A cadence
  divides all three costs by K:
  - At K = 32, a member uses as many leaves per period as for its attestations,
    and blocks carry one proof per epoch.
  - Light clients get a committee-signed head once per epoch. In between, they
    can follow proposer-signed headers of about 3 KB each.
  - K = 8 and K = 1 trade bandwidth and leaves for latency.
- **Rewards times K, with 2/64 as a ceiling.** Scaling by K keeps issuance to
  the committee at Altair's level at full participation. Since members sign 1/K
  as often, the weight is an upper bound and should be revisited.

### Open questions

These are listed with the executable specification in
`specs/_features/pq_sync_committee/design-decisions.md`:

- the value of K;
- what happens when the block at a cadence slot is missed;
- penalty variance;
- the reward weight;
- aggregator incentives and gossip spam;
- proof size and bandwidth;
- the proving time budget;
- merging with the attestation proof;
- per-subnet statements;
- 2/3 as a validation rule;
- XMSS leaf usage.

## Backwards Compatibility

This is a consensus change and requires a fork.

**EIP-8390.** This EIP amends EIP-8390 within the same post-quantum upgrade:
EIP-8390 removes the sync committee, and this EIP restores it in a changed form.

**Altair light clients.** The protocol and the data types keep their shape, and
the generalized indices of the committees and the finalized root keep their
Gloas values. Light clients must still change three things:

- replace the BLS check with the STARK statement check and the duplicate-seat
  rule;
- accept `signature_slot` only at cadence slots;
- handle updates of about 260 KB instead of about 25 KB.

They must also bootstrap again from a checkpoint after this fork.

**PQ Orbit.** This draft was written against the `pq` specification and has not
been checked against the PQ Orbit variant ([EIP-8558](./eip-8558.md)). If that
variant is chosen, this EIP needs to be adapted to it.

## Test Cases

The pyspec tests are in
`tests/core/pyspec/eth_consensus_specs/test/pq_sync_committee/` and run with
`--fork=pq_sync_committee`. All 34 pass. They cover:

- block processing, 16 tests: cadence, the duplicate-seat rule, proof and
  statement checks, rewards and penalties;
- committee updates, 4 tests;
- the fork, 4 tests;
- sanity blocks, 4 tests;
- light client update validation, 6 tests.

The pyspec STARK functions of `pq` are a stand-in that concatenates signatures.
These tests therefore check the logic, not real proofs. The reference
implementation tests real proofs.

## Reference Implementation

- **Executable specification:** the `pq_sync_committee` feature, draft pull
  request 1 of the fork `biafra23/consensus-specs`, based on its `pq` branch.
- **Prototype:** `rust/pq-sync` in draft pull request 1 of the fork
  `biafra23/myotis-pq`. It contains:
  - a Rust light client and a chain simulator with real leanVM proofs;
  - 18 fixture tests, run natively and in wasm, covering K = 1, 8 and 32 and a
    13-period catch-up;
  - rejection tests:
    - participation: 341 of 512 seats is rejected, 342 is accepted;
    - tampered proofs, wrong messages and wrong committees;
    - inconsistent duplicate seats, bad branches and period errors;
    - malformed SSZ and proposer equivocation.
- **Benchmark:** a browser page that verifies proofs, at
  `biafra23.github.io/myotis-pq/pq-bench/`.

The measurements below use leanVM at commit `59d879e6`, with code rate 1/4
unless stated. Native times are from a shared server with 4 vCPUs (AMD EPYC),
with roughly ±15 % noise. The leanXMSS and leanVM parameters are not final.

| Measure                                                | Result                                                             |
| ------------------------------------------------------ | ------------------------------------------------------------------ |
| Proof for 512 seats, by code rate                      | 330 KiB (1/2), 238 KiB (1/4), 202 KiB (1/8), 182 KiB (1/16)        |
| Full light client update                               | about 261 KB, of which 93 % is the proof                           |
| Proposer-signed header with its branches               | 3,130 bytes                                                        |
| Catch-up over 13 periods                               | 3.9 MB                                                             |
| Proving 512 seats (about 390 distinct signers)         | 3–4 s mean, 1.26 GiB peak memory                                   |
| Four 128-signer subnet proofs, merged by one recursion | 6.5–6.7 s wall time, against `pq`'s 2.4 s aggregation window       |
| Verify in wasm, with JIT                               | iPhone 16e 14–17 ms, Pixel 10 Pro Fold 19–26 ms, Pixel 7a 35–43 ms |
| Verify in wasm, without JIT (interpreted)              | 0.7–0.85 s                                                         |
| One-time verifier setup                                | 1.9–4.5 s with JIT, about 80 s without; 222 MiB of wasm memory     |
| Block processing of one aggregate, native              | 38–43 ms                                                           |

## Security Considerations

- **Committee sampling.** As in Altair, a light client trusts that 2/3 of the
  512 seats sign honestly. Seats are sampled by effective balance with
  repetition, so each validator's weight follows its stake. The committee is
  known one period ahead and rotates every period.
- **Weak subjectivity and long-range attacks.** Unchanged from Altair: a light
  client needs a trusted checkpoint within the weak subjectivity period.
- **XMSS leaves.** Each message consumes a one-time leaf, so this EIP adds a
  signing duty that consumes leaves: 8,192 / K messages per period for a member,
  256 at K = 32. Validator clients MUST track leaf use for this duty together
  with attestations and proposals. Signing two messages with one leaf can let
  others forge signatures.
- **No slashing.** Committee members are not slashed for signing conflicting
  roots, as in Altair. Light clients detect proposer equivocation, but this EIP
  does not punish it.
- **Proposer-signed heads.** These rest on a single proposer's signature.
  Clients MUST show them as unconfirmed, and MUST NOT treat them as
  committee-signed or final.
- **Prover timing (open problem).** On a 4-vCPU server, one 512-seat proof took
  3–4 s, and the subnet-and-merge path took 6.5 s. That does not fit the 2.4 s
  aggregator window. Until timely proving is shown on realistic hardware with
  final parameters, cadence blocks may carry partial or empty aggregates. That
  lowers rewards and delays light clients.
- **Proof system parameters.** Soundness rests on leanVM and leanXMSS, whose
  parameters are not final. The sizes and times above will change. Verifiers
  MUST rebuild the statement from the committee, the bits and the block root,
  and never read it from the proof.
- **Denial of service.** Contributions and aggregates are about 240 KB each,
  bounded by `MAX_STARK_PROOF_SIZE`, and take tens of milliseconds to verify.
  Contributions are unsigned. Gossip MUST enforce the size bound, and SHOULD
  drop redundant contributions before verifying them. Serving light clients
  costs more too: `LightClientUpdatesByRange` returns about 30 MB for 128
  updates.

<!-- Draft kept in this fork for review, outside `specs/` so that the spec builder does not read its code blocks and tables. It has not been
submitted to ethereum/EIPs. Before submission, the references to specification
files must become links to a fixed commit of the consensus specifications, as
EIP-1 restricts external links. -->

## Copyright

Copyright and related rights waived via [CC0](../LICENSE.md).
