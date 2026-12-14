# PQ Sync Committee -- Networking

*Note*: This document is a work-in-progress for researchers and implementers. It
is an experimental feature, written for review.

<!-- mdformat-toc start --slug=github --no-anchors --maxlevel=6 --minlevel=2 -->

- [Introduction](#introduction)
- [Helpers](#helpers)
  - [Modified `compute_fork_version`](#modified-compute_fork_version)
  - [Modified `get_sync_subcommittee_pubkeys`](#modified-get_sync_subcommittee_pubkeys)
- [MetaData](#metadata)
- [The gossip domain: gossipsub](#the-gossip-domain-gossipsub)
  - [Topics and messages](#topics-and-messages)
    - [Global topics](#global-topics)
      - [New `sync_committee_contribution`](#new-sync_committee_contribution)
    - [Sync committee subnets](#sync-committee-subnets)
      - [Modified `sync_committee_{subnet_id}`](#modified-sync_committee_subnet_id)
- [The discovery domain: discv5](#the-discovery-domain-discv5)
  - [ENR structure](#enr-structure)
    - [Sync committee bitfield](#sync-committee-bitfield)

<!-- mdformat-toc end -->

## Introduction

This document contains the consensus-layer networking specifications for PQ Sync
Committee. It brings back the sync committee topics of
[Altair](../../altair/p2p-interface.md), which [PQ](../pq/p2p-interface.md)
removed, with XMSS signatures and STARK proofs. The light client networking is
described in
[the light client networking document](./light-client/p2p-interface.md).

## Helpers

### Modified `compute_fork_version`

*[Modified in PQSyncCommittee]*

```python
def compute_fork_version(epoch: Epoch) -> Version:
    """
    Return the fork version at the given ``epoch``.
    """
    if epoch >= PQ_SYNC_COMMITTEE_FORK_EPOCH:
        return PQ_SYNC_COMMITTEE_FORK_VERSION
    if epoch >= PQ_FORK_EPOCH:
        return PQ_FORK_VERSION
    if epoch >= HEZE_FORK_EPOCH:
        return HEZE_FORK_VERSION
    if epoch >= GLOAS_FORK_EPOCH:
        return GLOAS_FORK_VERSION
    if epoch >= FULU_FORK_EPOCH:
        return FULU_FORK_VERSION
    if epoch >= ELECTRA_FORK_EPOCH:
        return ELECTRA_FORK_VERSION
    if epoch >= DENEB_FORK_EPOCH:
        return DENEB_FORK_VERSION
    if epoch >= CAPELLA_FORK_EPOCH:
        return CAPELLA_FORK_VERSION
    if epoch >= BELLATRIX_FORK_EPOCH:
        return BELLATRIX_FORK_VERSION
    if epoch >= ALTAIR_FORK_EPOCH:
        return ALTAIR_FORK_VERSION
    return GENESIS_FORK_VERSION
```

### Modified `get_sync_subcommittee_pubkeys`

*[Modified in PQSyncCommittee]*

```python
def get_sync_subcommittee_pubkeys(
    state: BeaconState, slot: Slot, subcommittee_index: Uint64
) -> Sequence[XMSSPubkey]:
    # The committee assigned to `slot + 1` signs for `slot`
    # This creates the exceptional logic below when transitioning between sync committee periods
    next_slot_epoch = compute_epoch_at_slot(slot + 1)
    if compute_sync_committee_period(get_current_epoch(state)) == compute_sync_committee_period(
        next_slot_epoch
    ):
        sync_committee = state.current_sync_committee
    else:
        sync_committee = state.next_sync_committee

    # Return pubkeys for the subcommittee index
    sync_subcommittee_size = SYNC_COMMITTEE_SIZE // SYNC_COMMITTEE_SUBNET_COUNT
    i = subcommittee_index * sync_subcommittee_size
    return sync_committee.pubkeys[i : i + sync_subcommittee_size]
```

## MetaData

*[Modified in PQSyncCommittee]*

The `MetaData` stored locally by clients gets back the `syncnets` field that PQ
removed, as in [Fulu](../../fulu/p2p-interface.md):

```
(
  seq_number: Uint64
  attnets: Attnets
  syncnets: Bitvector[SYNC_COMMITTEE_SUBNET_COUNT]
  custody_group_count: Uint64 # cgc
)
```

The `GetMetaData` request/response is that of PQ, with this `MetaData`.

## The gossip domain: gossipsub

### Topics and messages

The new and modified topics are:

<!-- eth_consensus_specs: skip -->

| Name                          | Message Type                |
| ----------------------------- | --------------------------- |
| `sync_committee_{subnet_id}`  | `SyncCommitteeMessage`      |
| `sync_committee_contribution` | `SyncCommitteeContribution` |

`sync_committee_contribution_and_proof` of Altair is not used: there is no
aggregator selection, and a contribution is not signed by an aggregator.

Approximate message sizes, with `XMSS_SIGNATURE_SIZE` of 1,894 bytes and a
leanVM proof of about 240 KB for a full set of 512 signatures:

- `SyncCommitteeMessage`: about 2 KB.
- `SyncCommitteeContribution`: one STARK proof of up to 128 seats, assumed to be
  of the same order as a full aggregate proof, up to about 240 KB.
- `SyncAggregate` in a block: about 240 KB at full participation, once every
  `SYNC_AGGREGATE_CADENCE` slots.

These sizes are bounded by `MAX_STARK_PROOF_SIZE` and stay below the gossip
message size limit, but they are large. At most `SYNC_COMMITTEE_SUBNET_COUNT`
first contributions, and their supersets, are forwarded per cadence slot.

#### Global topics

##### New `sync_committee_contribution`

*[New in PQSyncCommittee]*

This topic is used to propagate the contributions of the sync committee subnets,
so that the proposer of the next slot can merge them into its sync aggregate.
Any node can publish a contribution. Verifying one takes a STARK verification,
so the rules below ignore a contribution before verifying it when a contribution
with a superset of its bits has been seen.

```python
def validate_sync_committee_contribution_gossip(
    seen: Seen,
    store: Store,
    contribution: SyncCommitteeContribution,
    current_time_ms: Uint64,
) -> None:
    """
    Validate a SyncCommitteeContribution for gossip propagation.
    Raises GossipIgnore or GossipReject on validation failure.
    """
    # [IGNORE] A valid sync committee contribution with equal slot, beacon_block_root
    # and subcommittee_index whose aggregation_bits is non-strict superset
    # has not already been seen
    contribution_key = (
        contribution.slot,
        contribution.beacon_block_root,
        contribution.subcommittee_index,
    )
    contribution_bits = tuple(bool(bit) for bit in contribution.aggregation_bits)
    seen_bits = seen.sync_contribution_data.get(contribution_key, set())
    if is_non_strict_superset(seen_bits, contribution_bits):
        raise GossipIgnore("already seen contribution for this data")

    # [IGNORE] The contribution's slot is for the current slot
    if not is_current_slot(store, contribution.slot, current_time_ms):
        raise GossipIgnore("contribution is not for the current slot")

    # [New in PQSyncCommittee]
    # [REJECT] The committee signs during the contribution's slot
    if not is_sync_committee_message_slot(contribution.slot):
        raise GossipReject("contribution is not for a slot before a cadence slot")

    # [REJECT] The subcommittee index is in the allowed range
    if contribution.subcommittee_index >= SYNC_COMMITTEE_SUBNET_COUNT:
        raise GossipReject("subcommittee index out of range")

    # [REJECT] The contribution has participants
    if not any(contribution.aggregation_bits):
        raise GossipReject("contribution has no participants")

    state = store.block_states[get_head(store).root]

    # [New in PQSyncCommittee]
    # [REJECT] All seats of a public key in the subcommittee carry the same bit
    subcommittee_pubkeys = get_sync_subcommittee_pubkeys(
        state, contribution.slot, contribution.subcommittee_index
    )
    if not is_valid_sync_committee_bits(subcommittee_pubkeys, contribution.aggregation_bits):
        raise GossipReject("seats of the same public key carry different bits")

    # [Modified in PQSyncCommittee]
    # [REJECT] The proof is valid for the participants of the subcommittee
    # and the message beacon_block_root
    statement = get_sync_contribution_statement(state, contribution)
    if not stark_verify_aggregates([statement], contribution.proof):
        raise GossipReject("invalid contribution proof")

    # Mark this contribution as seen
    if contribution_key not in seen.sync_contribution_data:
        seen.sync_contribution_data[contribution_key] = set()
    seen.sync_contribution_data[contribution_key].add(contribution_bits)
```

*Note*: As in Altair, a member holding seats in several subcommittees is in the
contributions of each of them. The proposer sets the bits of all its seats when
it merges the contributions, see the
[honest validator guide](./validator.md#constructing-the-sync-aggregate).

#### Sync committee subnets

##### Modified `sync_committee_{subnet_id}`

*[Modified in PQSyncCommittee]*

The `sync_committee_{subnet_id}` topics are used to propagate the messages of
the members of the subcommittee `subnet_id`, to be aggregated into a
contribution.

```python
def validate_sync_committee_message_gossip(
    seen: Seen,
    store: Store,
    sync_committee_message: SyncCommitteeMessage,
    current_time_ms: Uint64,
    subnet_id: SubnetID,
) -> None:
    """
    Validate a SyncCommitteeMessage for gossip propagation on a subnet.
    Raises GossipIgnore or GossipReject on validation failure.
    """
    # [IGNORE] There has been no other valid sync committee message for the declared slot
    # for the validator referenced by sync_committee_message.validator_index
    # (this validation is per topic so that for a given slot, multiple messages could be
    # forwarded with the same validator_index as long as the subnet_ids are distinct)
    message_key = (sync_committee_message.slot, sync_committee_message.validator_index, subnet_id)
    if message_key in seen.sync_message_validator_slots:
        raise GossipIgnore("already seen message from this validator for this slot and subnet")

    # [IGNORE] The message's slot is for the current slot
    if not is_current_slot(store, sync_committee_message.slot, current_time_ms):
        raise GossipIgnore("message is not for the current slot")

    # [New in PQSyncCommittee]
    # [REJECT] The committee signs during the message's slot
    if not is_sync_committee_message_slot(sync_committee_message.slot):
        raise GossipReject("message is not for a slot before a cadence slot")

    state = store.block_states[get_head(store).root]

    # [REJECT] The validator index is valid
    if sync_committee_message.validator_index >= len(state.validators):
        raise GossipReject("validator index out of range")

    # [REJECT] The subnet_id is valid for the given validator
    # (this implies the validator is part of the broader current sync committee
    # along with the correct subcommittee)
    valid_subnets = compute_subnets_for_sync_committee(
        state, sync_committee_message.slot, sync_committee_message.validator_index
    )
    if subnet_id not in valid_subnets:
        raise GossipReject("subnet_id is not valid for the validator")

    # [Modified in PQSyncCommittee]
    # [REJECT] The signature is valid
    validator = state.validators[sync_committee_message.validator_index]
    domain = get_domain(
        state, DOMAIN_SYNC_COMMITTEE, compute_epoch_at_slot(sync_committee_message.slot)
    )
    signing_root = compute_signing_root(sync_committee_message.beacon_block_root, domain)
    if not xmss_verify(validator.pubkey, signing_root, sync_committee_message.signature):
        raise GossipReject("invalid sync committee message signature")

    # Mark this message as seen
    seen.sync_message_validator_slots.add(message_key)
```

## The discovery domain: discv5

### ENR structure

#### Sync committee bitfield

*[Modified in PQSyncCommittee]*

Nodes include the `syncnets` field in their ENR again, as in Altair.
