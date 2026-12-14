# PQ Sync Committee -- The Beacon Chain

*Note*: This document is a work-in-progress for researchers and implementers. It
is an experimental feature, written for review.

<!-- mdformat-toc start --slug=github --no-anchors --maxlevel=6 --minlevel=2 -->

- [Introduction](#introduction)
- [Types](#types)
  - [Modified `SyncCommitteePubkeys`](#modified-synccommitteepubkeys)
- [Constants](#constants)
- [Presets](#presets)
- [Configs](#configs)
  - [Sync aggregate cadence](#sync-aggregate-cadence)
- [Containers](#containers)
  - [Modified containers](#modified-containers)
    - [`SyncCommittee`](#synccommittee)
    - [`SyncAggregate`](#syncaggregate)
    - [`BeaconBlockBody`](#beaconblockbody)
    - [`BeaconState`](#beaconstate)
- [Helpers](#helpers)
  - [Crypto](#crypto)
    - [New `stark_merge_aggregates`](#new-stark_merge_aggregates)
  - [Predicates](#predicates)
    - [New `is_sync_aggregate_slot`](#new-is_sync_aggregate_slot)
    - [New `is_valid_sync_committee_bits`](#new-is_valid_sync_committee_bits)
  - [Beacon state accessors](#beacon-state-accessors)
    - [Modified `get_next_sync_committee`](#modified-get_next_sync_committee)
    - [New `get_participant_pubkeys`](#new-get_participant_pubkeys)
    - [New `get_sync_aggregate_statement`](#new-get_sync_aggregate_statement)
- [Beacon chain state transition function](#beacon-chain-state-transition-function)
  - [Epoch processing](#epoch-processing)
    - [Modified `process_epoch`](#modified-process_epoch)
    - [Sync committee updates](#sync-committee-updates)
  - [Block processing](#block-processing)
    - [Modified `process_block`](#modified-process_block)
    - [Sync aggregate processing](#sync-aggregate-processing)
      - [Modified `process_sync_aggregate`](#modified-process_sync_aggregate)

<!-- mdformat-toc end -->

## Introduction

PQ Sync Committee brings back the sync committee of
[Altair](../../altair/beacon-chain.md) on top of [PQ](../pq/beacon-chain.md),
which removed it (EIP-8390), so that light clients keep working on a chain
signed with leanXMSS.

The committee is kept as in Altair: `SYNC_COMMITTEE_SIZE` seats, selected for
each period of `EPOCHS_PER_SYNC_COMMITTEE_PERIOD` epochs with probability
proportional to effective balance, with repetition. What changes is how its
signatures are carried and checked:

- XMSS public keys cannot be aggregated, so `SyncCommittee` no longer has an
  `aggregate_pubkey`.
- The signatures of the participants are proven by a STARK, like those of
  attestations in PQ. `SyncAggregate` carries the proof in place of an aggregate
  signature.
- An XMSS key has a limited number of leaves, and each signature consumes one,
  so the committee signs only once every `SYNC_AGGREGATE_CADENCE` slots. Only a
  block whose slot is a multiple of `SYNC_AGGREGATE_CADENCE` carries a non-empty
  sync aggregate. The rewards of such a block pay for the
  `SYNC_AGGREGATE_CADENCE` slots that it stands for.
- One validator can hold several seats. The STARK statement holds each
  participating public key once, so all seats held by the same public key must
  carry the same participation bit.

*Note*: This specification is built upon [PQ](../pq/beacon-chain.md).

## Types

### Modified `SyncCommitteePubkeys`

*[Modified in PQSyncCommittee]*

```python
class SyncCommitteePubkeys(Vector[XMSSPubkey]):
    """
    The XMSS public keys of the sync committee members, in committee order.
    """

    LENGTH = SYNC_COMMITTEE_SIZE
```

## Constants

The Altair constants `DOMAIN_SYNC_COMMITTEE` (`DomainType("0x07000000")`) and
`SYNC_REWARD_WEIGHT` (`Uint64(2)`) are used again, with their Altair values.

*Note*: `SYNC_REWARD_WEIGHT` is kept at its Altair value, `2` out of
`WEIGHT_DENOMINATOR`, which PQ left unused. This is a ceiling, not a calibrated
value: the sync committee now signs once every `SYNC_AGGREGATE_CADENCE` slots
and costs each member fewer XMSS leaves, and the weight should be revisited.

## Presets

The Altair presets `SYNC_COMMITTEE_SIZE` (512 seats on mainnet) and
`EPOCHS_PER_SYNC_COMMITTEE_PERIOD` (256 epochs, about 27 hours, on mainnet) are
used again, with their Altair values.

## Configs

### Sync aggregate cadence

*[New in PQSyncCommittee]*

| Name                     | Value                 | Unit  |
| ------------------------ | --------------------- | ----- |
| `SYNC_AGGREGATE_CADENCE` | `Uint64(2**5)` (= 32) | Slots |

`SYNC_AGGREGATE_CADENCE` MUST be one of `1`, `8` and `32`, and MUST divide
`SLOTS_PER_EPOCH * EPOCHS_PER_SYNC_COMMITTEE_PERIOD`, so that every sync
committee period has the same number of cadence slots and the last slot of a
period is followed by a cadence slot. The minimal configuration uses `8`.

With a cadence of `32` slots, each member signs about 256 messages per period
instead of 8,192, and an aggregate is carried once per mainnet epoch.

## Containers

### Modified containers

#### `SyncCommittee`

*[Modified in PQSyncCommittee]*

```python
class SyncCommittee(Container):
    pubkeys: SyncCommitteePubkeys
    # [Modified in PQSyncCommittee]
    # Removed `aggregate_pubkey`
```

#### `SyncAggregate`

*[Modified in PQSyncCommittee]*

```python
class SyncAggregate(Container):
    sync_committee_bits: SyncCommitteeBits
    # [Modified in PQSyncCommittee]
    # Removed `sync_committee_signature`
    # [New in PQSyncCommittee]
    sync_committee_proof: AttestationProof
```

#### `BeaconBlockBody`

*[Modified in PQSyncCommittee]*

*Note*: `sync_aggregate` takes back the field index it had before PQ, so the
generalized indices of the other fields do not change.

```python
class BeaconBlockBody(ProgressiveContainer):
    # [Modified in PQSyncCommittee]
    ACTIVE_FIELDS = active_fields(width=14, gaps=(1, 6, 7, 9, 11))

    randao_reveal: VRFProof
    graffiti: Bytes32
    proposer_slashings: ProposerSlashings
    attester_slashings: AttesterSlashings
    attestations: Attestations
    # [New in PQSyncCommittee]
    sync_aggregate: SyncAggregate
    signed_execution_payload_bid: SignedExecutionPayloadBid
    parent_execution_requests: ExecutionRequests
    proof: AttestationProof
```

#### `BeaconState`

*[Modified in PQSyncCommittee]*

*Note*: `current_sync_committee` and `next_sync_committee` take back the field
indices they had before PQ, so the generalized indices of the other fields do
not change and those of the committees are those of Gloas.

```python
class BeaconState(ProgressiveContainer):
    # [Modified in PQSyncCommittee]
    ACTIVE_FIELDS = active_fields(width=51, gaps=(8, 9, 10, 28, 46, 47))

    genesis_time: Uint64
    genesis_validators_root: Root
    slot: Slot
    fork: Fork
    latest_block_header: BeaconBlockHeader
    block_roots: BlockRoots
    state_roots: StateRoots
    historical_roots: HistoricalRoots
    validators: Validators
    balances: Balances
    randao_mixes: RandaoMixes
    slashings: Slashings
    previous_epoch_participation: EpochParticipation
    current_epoch_participation: EpochParticipation
    justification_bits: JustificationBits
    previous_justified_checkpoint: Checkpoint
    current_justified_checkpoint: Checkpoint
    finalized_checkpoint: Checkpoint
    inactivity_scores: InactivityScores
    # [New in PQSyncCommittee]
    current_sync_committee: SyncCommittee
    # [New in PQSyncCommittee]
    next_sync_committee: SyncCommittee
    latest_block_hash: Hash32
    next_withdrawal_index: WithdrawalIndex
    next_withdrawal_validator_index: ValidatorIndex
    historical_summaries: HistoricalSummaries
    deposit_balance_to_consume: Gwei
    exit_balance_to_consume: Gwei
    earliest_exit_epoch: Epoch
    consolidation_balance_to_consume: Gwei
    earliest_consolidation_epoch: Epoch
    pending_deposits: PendingDeposits
    pending_partial_withdrawals: PendingPartialWithdrawals
    pending_consolidations: PendingConsolidations
    proposer_lookahead: ProposerLookahead
    builders: Builders
    next_withdrawal_builder_index: BuilderIndex
    execution_payload_availability: ExecutionPayloadAvailability
    builder_pending_payments: BuilderPendingPayments
    builder_pending_withdrawals: BuilderPendingWithdrawals
    latest_execution_payload_bid: ExecutionPayloadBid
    payload_expected_withdrawals: Withdrawals
    ptc_window: PayloadTimelinessCommitteeWindow
    validator_preregistrations: ValidatorPreregistrations
    builder_preregistrations: BuilderPreregistrations
    aggregation_committee_window: AggregationCommitteeWindow
```

## Helpers

### Crypto

#### New `stark_merge_aggregates`

*[New in PQSyncCommittee]*

*Note*: `stark_merge_proofs` of PQ returns a proof of the concatenation of the
statements of its inputs. Merging the partial proofs of the sync committee
subnets needs a different output: one statement, over the union of the public
keys of statements that share a message. With leanVM both are a recursive proof
that verifies the input proofs; only the statement that the output proves
differs.

```python
def stark_merge_aggregates(
    statements: Sequence[XMSSAggregateStatement],
    proofs: Sequence[AttestationProof],
) -> AttestationProof:
    """
    Return a proof of the statement whose message is the message shared by
    ``statements`` and whose public keys are the union of their public keys,
    sorted by their bytes, given for each of ``statements`` the proof at the
    same position in ``proofs``.
    """
    return AttestationProof(data=stark.MergeAggregates(statements, proofs))
```

### Predicates

#### New `is_sync_aggregate_slot`

*[New in PQSyncCommittee]*

```python
def is_sync_aggregate_slot(slot: Slot) -> bool:
    """
    Return whether a block at ``slot`` may carry a non-empty sync aggregate.
    """
    return slot % SYNC_AGGREGATE_CADENCE == 0
```

#### New `is_valid_sync_committee_bits`

*[New in PQSyncCommittee]*

*Note*: One public key may hold several seats of a committee. It signs once, and
the STARK statement holds it once, so either all its seats participate or none
does. Bits that disagree would count seats that the proof does not cover.

```python
def is_valid_sync_committee_bits(
    pubkeys: Sequence[XMSSPubkey],
    bits: Sequence[Boolean],
) -> bool:
    """
    Return whether all seats held by the same public key in ``pubkeys`` carry
    the same bit in ``bits``.
    """
    seen: dict[XMSSPubkey, bool] = {}
    for pubkey, bit in zip(pubkeys, bits, strict=True):
        if pubkey in seen and seen[pubkey] != bool(bit):
            return False
        seen[pubkey] = bool(bit)
    return True
```

### Beacon state accessors

#### Modified `get_next_sync_committee`

*[Modified in PQSyncCommittee]*

*Note*: The function `get_next_sync_committee` should only be called at sync
committee period boundaries and when
[upgrading the state to PQ Sync Committee](./fork.md#upgrading-the-state). The
committee is selected by `get_next_sync_committee_indices` as in Gloas, by
effective balance and with repetition, so a validator with a large effective
balance can hold several seats.

```python
def get_next_sync_committee(state: BeaconState) -> SyncCommittee:
    """
    Return the next sync committee, with possible pubkey duplicates.
    """
    indices = get_next_sync_committee_indices(state)
    pubkeys = SyncCommitteePubkeys(data=[state.validators[index].pubkey for index in indices])
    # [Modified in PQSyncCommittee]
    return SyncCommittee(pubkeys=pubkeys)
```

#### New `get_participant_pubkeys`

*[New in PQSyncCommittee]*

```python
def get_participant_pubkeys(
    pubkeys: Sequence[XMSSPubkey],
    bits: Sequence[Boolean],
) -> Sequence[XMSSPubkey]:
    """
    Return the public keys of the seats whose bit is set, each once, sorted by
    their bytes.
    """
    return sorted({pubkey for pubkey, bit in zip(pubkeys, bits, strict=True) if bit})
```

#### New `get_sync_aggregate_statement`

*[New in PQSyncCommittee]*

*Note*: The public keys are sorted by their bytes, the order of leanVM, so that
the statement does not depend on the order of the seats.

```python
def get_sync_aggregate_statement(
    sync_committee: SyncCommittee,
    sync_committee_bits: SyncCommitteeBits,
    message: Bytes36,
) -> XMSSAggregateStatement:
    """
    Return the statement that a sync aggregate with ``sync_committee_bits``
    proves: the signatures of ``message`` by the participating public keys of
    ``sync_committee``.
    """
    return XMSSAggregateStatement(
        pubkeys=get_participant_pubkeys(sync_committee.pubkeys, sync_committee_bits),
        message=message,
    )
```

## Beacon chain state transition function

### Epoch processing

#### Modified `process_epoch`

*[Modified in PQSyncCommittee]*

```python
def process_epoch(state: BeaconState) -> None:
    process_justification_and_finalization(state)
    process_inactivity_updates(state)
    process_rewards_and_penalties(state)
    process_registry_updates(state)
    process_slashings(state)
    process_pending_deposits(state)
    process_pending_consolidations(state)
    process_builder_pending_payments(state)
    process_effective_balance_updates(state)
    process_slashings_reset(state)
    process_randao_mixes_reset(state)
    process_historical_summaries_update(state)
    process_participation_flag_updates(state)
    # [New in PQSyncCommittee]
    process_sync_committee_updates(state)
    process_proposer_lookahead(state)
    process_ptc_window(state)
    process_aggregation_committee_window(state)
    process_preregistration_expiry(state)
```

#### Sync committee updates

*Note*: `process_sync_committee_updates` is the function of Altair, unchanged:

```python
def process_sync_committee_updates(state: BeaconState) -> None:
    next_epoch = get_current_epoch(state) + 1
    if next_epoch % EPOCHS_PER_SYNC_COMMITTEE_PERIOD == 0:
        state.current_sync_committee = state.next_sync_committee
        state.next_sync_committee = get_next_sync_committee(state)
```

### Block processing

#### Modified `process_block`

*[Modified in PQSyncCommittee]*

```python
def process_block(state: BeaconState, block: BeaconBlock) -> None:
    parent_slot = state.latest_block_header.slot
    process_parent_execution_payload(state, block)
    process_block_header(state, block)
    process_withdrawals(state)
    process_execution_payload_bid(state, block.body.signed_execution_payload_bid)
    process_randao(state, block.body)
    process_operations(state, block.body, parent_slot)
    # [New in PQSyncCommittee]
    process_sync_aggregate(state, block.body.sync_aggregate)
```

#### Sync aggregate processing

##### Modified `process_sync_aggregate`

*[Modified in PQSyncCommittee]*

As in Altair, the sync committee of the period of the block's slot signs, during
the previous slot, the root of the block at the previous slot. The signatures
are proven by `sync_aggregate.sync_committee_proof` over the statement of
`get_sync_aggregate_statement`.

Only a block at a cadence slot, a slot for which `is_sync_aggregate_slot`
returns `True`, carries a sync aggregate. Any other block carries the empty sync
aggregate, `SyncAggregate.empty()`, which has no rewards or penalties.

The rewards and penalties are those of Altair, multiplied by
`SYNC_AGGREGATE_CADENCE`: each seat is paid, or penalized, for the
`SYNC_AGGREGATE_CADENCE` slots that the aggregate stands for, so that the
issuance to the sync committee at full participation is that of Altair.
Participation is counted in seats, not in public keys. The proposer is paid as
in Altair, for each participating seat. If no block is proposed at a cadence
slot, its rewards and penalties are not applied.

```python
def process_sync_aggregate(state: BeaconState, sync_aggregate: SyncAggregate) -> None:
    # [New in PQSyncCommittee]
    # Only a block at a cadence slot carries a sync aggregate
    if not is_sync_aggregate_slot(state.slot):
        assert sync_aggregate == SyncAggregate.empty()
        return

    committee_bits = sync_aggregate.sync_committee_bits
    # [New in PQSyncCommittee]
    # All seats held by the same public key carry the same bit
    assert is_valid_sync_committee_bits(state.current_sync_committee.pubkeys, committee_bits)

    # Verify the proof of the signatures of the participants
    # over the block root of the previous slot
    previous_slot = saturating_sub(state.slot, 1)
    domain = get_domain(state, DOMAIN_SYNC_COMMITTEE, compute_epoch_at_slot(previous_slot))
    signing_root = compute_signing_root(get_block_root_at_slot(state, previous_slot), domain)
    # [Modified in PQSyncCommittee]
    if get_set_bit_count(committee_bits) > 0:
        statement = get_sync_aggregate_statement(
            state.current_sync_committee, committee_bits, signing_root
        )
        assert stark_verify_aggregates([statement], sync_aggregate.sync_committee_proof)
    else:
        # A STARK cannot prove an empty set of claims
        assert sync_aggregate.sync_committee_proof == AttestationProof()

    # Compute participant and proposer rewards
    total_active_increments = get_total_active_balance(state) // EFFECTIVE_BALANCE_INCREMENT
    total_base_rewards = get_base_reward_per_increment(state) * total_active_increments
    max_participant_rewards = (
        total_base_rewards * SYNC_REWARD_WEIGHT // WEIGHT_DENOMINATOR // Uint64(SLOTS_PER_EPOCH)
    )
    # [Modified in PQSyncCommittee]
    # Each seat is paid for the slots that the aggregate stands for
    participant_reward = Gwei(
        max_participant_rewards // SYNC_COMMITTEE_SIZE * SYNC_AGGREGATE_CADENCE
    )
    proposer_reward = participant_reward * PROPOSER_WEIGHT // (WEIGHT_DENOMINATOR - PROPOSER_WEIGHT)

    # Apply participant and proposer rewards
    all_pubkeys = [validator.pubkey for validator in state.validators]
    committee_indices = [
        ValidatorIndex(all_pubkeys.index(pubkey)) for pubkey in state.current_sync_committee.pubkeys
    ]
    for participant_index, participation_bit in zip(
        committee_indices, committee_bits, strict=True
    ):
        if participation_bit:
            increase_balance(state, participant_index, participant_reward)
            increase_balance(state, get_beacon_proposer_index(state), proposer_reward)
        else:
            decrease_balance(state, participant_index, participant_reward)
```
