# PQ Sync Committee -- Honest Validator

*Note*: This document is a work-in-progress for researchers and implementers. It
is an experimental feature, written for review.

<!-- mdformat-toc start --slug=github --no-anchors --maxlevel=6 --minlevel=2 -->

- [Introduction](#introduction)
- [Containers](#containers)
  - [Modified `SyncCommitteeMessage`](#modified-synccommitteemessage)
  - [Modified `SyncCommitteeContribution`](#modified-synccommitteecontribution)
- [Helpers](#helpers)
  - [New `is_sync_committee_message_slot`](#new-is_sync_committee_message_slot)
  - [New `get_sync_contribution_statement`](#new-get_sync_contribution_statement)
- [Beacon chain responsibilities](#beacon-chain-responsibilities)
  - [Sync committee assignments](#sync-committee-assignments)
  - [Sync committee messages](#sync-committee-messages)
    - [XMSS leaf usage](#xmss-leaf-usage)
  - [Sync committee contributions](#sync-committee-contributions)
    - [Proving time budget](#proving-time-budget)
  - [Block proposal](#block-proposal)
    - [Constructing the sync aggregate](#constructing-the-sync-aggregate)

<!-- mdformat-toc end -->

## Introduction

This document represents the changes to be made in the code of an "honest
validator" to implement PQ Sync Committee. It brings back the sync committee
duties of the [Altair honest validator](../../altair/validator.md), on top of
the [PQ honest validator](../pq/validator.md).

The differences with Altair are:

- A member signs only during the slot before a cadence slot, once every
  `SYNC_AGGREGATE_CADENCE` slots, and with XMSS at a new leaf.
- A member holding several seats signs once for all of them.
- There is no aggregator selection and no `ContributionAndProof`. Any node can
  aggregate the messages of a subnet into a contribution that carries a STARK
  proof of their signatures. Aggregating is not rewarded.
- The proposer of a cadence slot merges the proofs of the contributions into the
  proof of its sync aggregate.

## Containers

### Modified `SyncCommitteeMessage`

*[Modified in PQSyncCommittee]*

```python
class SyncCommitteeMessage(Container):
    slot: Slot
    beacon_block_root: Root
    validator_index: ValidatorIndex
    # [Modified in PQSyncCommittee]
    signature: XMSSSignature
```

### Modified `SyncCommitteeContribution`

*[Modified in PQSyncCommittee]*

```python
class SyncCommitteeContribution(Container):
    slot: Slot
    beacon_block_root: Root
    subcommittee_index: Uint64
    aggregation_bits: SyncSubcommitteeBits
    # [Modified in PQSyncCommittee]
    # Removed `signature`
    # [New in PQSyncCommittee]
    proof: AttestationProof
```

*Note*: `SyncSubcommitteeBits` is the type of Altair, unchanged.
`ContributionAndProof`, `SignedContributionAndProof` and
`SyncAggregatorSelectionData` are not used.

## Helpers

### New `is_sync_committee_message_slot`

*[New in PQSyncCommittee]*

```python
def is_sync_committee_message_slot(slot: Slot) -> bool:
    """
    Return whether the sync committee signs during ``slot``, which is the case
    when the next slot is a cadence slot.
    """
    return is_sync_aggregate_slot(Slot(slot + 1))
```

### New `get_sync_contribution_statement`

*[New in PQSyncCommittee]*

```python
def get_sync_contribution_statement(
    state: BeaconState,
    contribution: SyncCommitteeContribution,
) -> XMSSAggregateStatement:
    """
    Return the statement that the proof of ``contribution`` proves: the
    signatures of the block root by the participating public keys of the
    subcommittee, each once, sorted by their bytes.
    """
    subcommittee_pubkeys = get_sync_subcommittee_pubkeys(
        state, contribution.slot, contribution.subcommittee_index
    )
    domain = get_domain(state, DOMAIN_SYNC_COMMITTEE, compute_epoch_at_slot(contribution.slot))
    return XMSSAggregateStatement(
        pubkeys=get_participant_pubkeys(subcommittee_pubkeys, contribution.aggregation_bits),
        message=compute_signing_root(contribution.beacon_block_root, domain),
    )
```

## Beacon chain responsibilities

### Sync committee assignments

Assignments are determined as in Altair, with
`is_assigned_to_sync_committee(state, epoch, validator_index)`, and
`compute_sync_committee_period` is unchanged.

A validator may hold several seats of the committee: the committee is selected
by effective balance with repetition, and with EIP-7251 a validator can have up
to `MAX_EFFECTIVE_BALANCE_ELECTRA`. It still signs once per cadence slot, and
its signature counts for all its seats.

As in Altair, the committee of the period of slot `slot` signs during
`slot - 1`. With the cadence, a member of the committee of an epoch signs only
during the slots `slot` of the range
`[compute_start_slot_at_epoch(epoch) - 1, compute_start_slot_at_epoch(epoch) + SLOTS_PER_EPOCH - 1)`
for which `is_sync_committee_message_slot(slot)` returns `True`.

### Sync committee messages

*[Modified in PQSyncCommittee]*

During a slot `slot` for which `is_sync_committee_message_slot(slot)` returns
`True`, a member of the committee of the period of `slot + 1` signs the root of
the head block, as in Altair, at a new leaf, and broadcasts the message
`get_sync_message_due_ms()` milliseconds into the slot to the subnets of its
seats. During any other slot, it does not sign.

```python
def get_sync_committee_message(
    state: BeaconState,
    block_root: Root,
    validator_index: ValidatorIndex,
    # [Modified in PQSyncCommittee]
    privkey: Bytes32,
    # [New in PQSyncCommittee]
    leaf_index: Uint64,
) -> SyncCommitteeMessage:
    # [New in PQSyncCommittee]
    assert is_sync_committee_message_slot(state.slot)
    epoch = get_current_epoch(state)
    domain = get_domain(state, DOMAIN_SYNC_COMMITTEE, epoch)
    signing_root = compute_signing_root(block_root, domain)
    # [Modified in PQSyncCommittee]
    signature = xmss_sign(privkey, leaf_index, signing_root)

    return SyncCommitteeMessage(
        slot=state.slot,
        beacon_block_root=block_root,
        validator_index=validator_index,
        signature=signature,
    )
```

The subnets of a member are given by `compute_subnets_for_sync_committee`, as in
Altair. A member with several seats in one subnet sends one message to it.

#### XMSS leaf usage

Each message consumes one XMSS leaf, whatever the number of seats of the member.
A member signs
`SLOTS_PER_EPOCH * EPOCHS_PER_SYNC_COMMITTEE_PERIOD // SYNC_AGGREGATE_CADENCE`
messages per period it serves, about one every `SYNC_AGGREGATE_CADENCE` slots.
With the mainnet values, that is 256 leaves per period of about 27 hours, as
many as its attestations take in the same period. Without the cadence it would
be 8,192 leaves per period, 32 times as many. Validator clients manage leaves as
described in the [PQ honest validator](../pq/validator.md), and must never sign
two messages at the same leaf.

### Sync committee contributions

*[Modified in PQSyncCommittee]*

There is no aggregator selection. Any node that follows a sync committee subnet,
for example a node with a member in the subcommittee, may aggregate the messages
it receives on the subnet into a `SyncCommitteeContribution`. It proves their
signatures with a STARK, and broadcasts the contribution on the global
`sync_committee_contribution` topic `get_contribution_due_ms()` milliseconds
into the slot. Aggregating costs proving time and is not rewarded; nodes that
aggregate do so to keep light clients working.

```python
def get_sync_committee_contribution(
    state: BeaconState,
    subcommittee_index: Uint64,
    messages: Sequence[SyncCommitteeMessage],
) -> SyncCommitteeContribution:
    """
    Return the contribution of the subcommittee ``subcommittee_index`` built
    from ``messages``, valid messages from its members for one slot and block
    root.
    """
    assert len(messages) > 0
    slot = messages[0].slot
    block_root = messages[0].beacon_block_root
    subcommittee_pubkeys = get_sync_subcommittee_pubkeys(state, slot, subcommittee_index)
    signatures: dict[XMSSPubkey, XMSSSignature] = {}
    for message in messages:
        assert message.slot == slot
        assert message.beacon_block_root == block_root
        pubkey = state.validators[message.validator_index].pubkey
        assert pubkey in subcommittee_pubkeys
        signatures[pubkey] = message.signature
    # Every seat of a signing public key participates
    aggregation_bits = SyncSubcommitteeBits(
        data=[pubkey in signatures for pubkey in subcommittee_pubkeys]
    )
    contribution = SyncCommitteeContribution(
        slot=slot,
        beacon_block_root=block_root,
        subcommittee_index=subcommittee_index,
        aggregation_bits=aggregation_bits,
        proof=AttestationProof(),
    )
    statement = get_sync_contribution_statement(state, contribution)
    contribution.proof = stark_prove_aggregates(
        [statement], [[signatures[pubkey] for pubkey in statement.pubkeys]]
    )
    return contribution
```

An aggregator may also merge contributions of the same subcommittee with
`stark_merge_aggregates`, to send one with more participants.

#### Proving time budget

Messages are due `get_sync_message_due_ms()` milliseconds into the slot, and
contributions `get_contribution_due_ms()` milliseconds into it. With the mainnet
values and 12 second slots, an aggregator has about 3 seconds to prove the
signatures of up to `SYNC_COMMITTEE_SIZE // SYNC_COMMITTEE_SUBNET_COUNT` = 128
seats, and the next proposer has the remaining 6 seconds of the slot to merge
the proofs of the `SYNC_COMMITTEE_SUBNET_COUNT` subnets. These budgets are
assumptions to be checked against leanVM proving times.

### Block proposal

#### Constructing the sync aggregate

*[Modified in PQSyncCommittee]*

The proposer of a block at a cadence slot builds the sync aggregate from the
best contribution it received for each subcommittee, for the slot before the
block and the block's parent root, by merging their proofs. A seat participates
when its public key signed in any of the contributions, so all seats of a public
key carry the same bit, as `process_sync_aggregate` requires. A block at any
other slot, or with no contribution, carries the empty sync aggregate,
`SyncAggregate.empty()`.

`state` is the state at the slot of `block`, after `process_slots`.

```python
def process_sync_committee_contributions(
    state: BeaconState,
    block: BeaconBlock,
    contributions: Sequence[SyncCommitteeContribution],
) -> None:
    if not is_sync_aggregate_slot(block.slot) or len(contributions) == 0:
        block.body.sync_aggregate = SyncAggregate.empty()
        return

    statements = []
    for contribution in contributions:
        assert contribution.slot + 1 == block.slot
        assert contribution.beacon_block_root == block.parent_root
        statements.append(get_sync_contribution_statement(state, contribution))
    participants = {pubkey for statement in statements for pubkey in statement.pubkeys}
    block.body.sync_aggregate = SyncAggregate(
        sync_committee_bits=SyncCommitteeBits(
            data=[pubkey in participants for pubkey in state.current_sync_committee.pubkeys]
        ),
        sync_committee_proof=stark_merge_aggregates(
            statements, [contribution.proof for contribution in contributions]
        ),
    )
```

*Note*: The proof of a full sync aggregate is expected to be about 240 KB with
leanVM, carried by one block every `SYNC_AGGREGATE_CADENCE` slots. Blocks at
other slots do not grow.
