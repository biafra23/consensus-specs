# PQ Sync Committee Light Client -- Sync Protocol

*Note*: This document is a work-in-progress for researchers and implementers. It
is an experimental feature, written for review.

<!-- mdformat-toc start --slug=github --no-anchors --maxlevel=6 --minlevel=2 -->

- [Introduction](#introduction)
- [Types, constants and containers](#types-constants-and-containers)
- [Helpers](#helpers)
  - [Modified `finalized_root_gindex_at_slot`](#modified-finalized_root_gindex_at_slot)
  - [Modified `current_sync_committee_gindex_at_slot`](#modified-current_sync_committee_gindex_at_slot)
  - [Modified `next_sync_committee_gindex_at_slot`](#modified-next_sync_committee_gindex_at_slot)
  - [Modified `is_valid_light_client_header`](#modified-is_valid_light_client_header)
- [Light client state updates](#light-client-state-updates)
  - [Modified `validate_light_client_update`](#modified-validate_light_client_update)
  - [`process_light_client_update`](#process_light_client_update)
- [Following the head with proposer signatures](#following-the-head-with-proposer-signatures)

<!-- mdformat-toc end -->

## Introduction

This document brings back the light client sync protocol of
[Altair](../../../altair/light-client/sync-protocol.md), in its
[Gloas](../../../gloas/light-client/sync-protocol.md) form, for the sync
committee of [PQ Sync Committee](../beacon-chain.md).

PQ removed the sync committee and the light client protocol, so light client
data exists again only from `PQ_SYNC_COMMITTEE_FORK_EPOCH` on. A light client is
bootstrapped from a block at or after the fork, and the helpers below only
handle headers and states of PQ Sync Committee.

The differences with Gloas are:

- `SyncCommittee` has no `aggregate_pubkey`, and the sync aggregate of an update
  carries a STARK proof in place of an aggregate signature. An update is
  verified by checking the proof against the statement of
  `get_sync_aggregate_statement`, as in `process_sync_aggregate`.
- An update is signed only at a cadence slot: its `signature_slot` must be a
  slot for which `is_sync_aggregate_slot` returns `True`. A light client thus
  gets a new signed header once every `SYNC_AGGREGATE_CADENCE` slots. Between
  them, it may follow the head with proposer signatures, see
  [Following the head with proposer signatures](#following-the-head-with-proposer-signatures).
- Participation is counted in seats. The 2/3 threshold under which
  `process_light_client_update` does not apply an update is
  `get_set_bit_count(sync_committee_bits) * 3 >= SYNC_COMMITTEE_SIZE * 2`, as in
  Altair.

Additional documents describe the impact of the upgrade on certain roles:

- [Full node](./full-node.md)
- [Networking](./p2p-interface.md)

## Types, constants and containers

The branch types `CurrentSyncCommitteeBranch`, `NextSyncCommitteeBranch`,
`FinalityBranch` and `ExecutionBranch`, the generalized indices
`CURRENT_SYNC_COMMITTEE_GINDEX_GLOAS`, `NEXT_SYNC_COMMITTEE_GINDEX_GLOAS`,
`FINALIZED_ROOT_GINDEX_GLOAS` and `EXECUTION_BLOCK_HASH_GINDEX_GLOAS`, and the
containers `LightClientHeader`, `LightClientBootstrap`, `LightClientUpdate`,
`LightClientFinalityUpdate`, `LightClientOptimisticUpdate` and
`LightClientStore` are those of Gloas. The fields of `BeaconState` and
`BeaconBlockBody` keep their Gloas generalized indices in PQ Sync Committee, so
the Gloas constants hold. The containers carry the `SyncCommittee` and
`SyncAggregate` of [PQ Sync Committee](../beacon-chain.md#containers).

## Helpers

### Modified `finalized_root_gindex_at_slot`

*[Modified in PQSyncCommittee]*

```python
def finalized_root_gindex_at_slot(slot: Slot) -> GeneralizedIndex:
    # [Modified in PQSyncCommittee]
    # Light client data only exists from PQ_SYNC_COMMITTEE_FORK_EPOCH
    assert compute_epoch_at_slot(slot) >= PQ_SYNC_COMMITTEE_FORK_EPOCH
    return FINALIZED_ROOT_GINDEX_GLOAS
```

### Modified `current_sync_committee_gindex_at_slot`

*[Modified in PQSyncCommittee]*

```python
def current_sync_committee_gindex_at_slot(slot: Slot) -> GeneralizedIndex:
    # [Modified in PQSyncCommittee]
    # Light client data only exists from PQ_SYNC_COMMITTEE_FORK_EPOCH
    assert compute_epoch_at_slot(slot) >= PQ_SYNC_COMMITTEE_FORK_EPOCH
    return CURRENT_SYNC_COMMITTEE_GINDEX_GLOAS
```

### Modified `next_sync_committee_gindex_at_slot`

*[Modified in PQSyncCommittee]*

```python
def next_sync_committee_gindex_at_slot(slot: Slot) -> GeneralizedIndex:
    # [Modified in PQSyncCommittee]
    # Light client data only exists from PQ_SYNC_COMMITTEE_FORK_EPOCH
    assert compute_epoch_at_slot(slot) >= PQ_SYNC_COMMITTEE_FORK_EPOCH
    return NEXT_SYNC_COMMITTEE_GINDEX_GLOAS
```

### Modified `is_valid_light_client_header`

*[Modified in PQSyncCommittee]*

```python
def is_valid_light_client_header(header: LightClientHeader) -> bool:
    # [Modified in PQSyncCommittee]
    # Light client data only exists from PQ_SYNC_COMMITTEE_FORK_EPOCH
    return is_valid_normalized_merkle_branch(
        leaf=Bytes32(header.execution_block_hash),
        branch=header.execution_branch,
        gindex=EXECUTION_BLOCK_HASH_GINDEX_GLOAS,
        root=header.beacon.body_root,
    )
```

## Light client state updates

### Modified `validate_light_client_update`

*[Modified in PQSyncCommittee]*

```python
def validate_light_client_update(
    store: LightClientStore,
    update: LightClientUpdate,
    current_slot: Slot,
    genesis_validators_root: Root,
) -> None:
    # Verify sync committee has sufficient participants
    sync_aggregate = update.sync_aggregate
    assert get_set_bit_count(sync_aggregate.sync_committee_bits) >= MIN_SYNC_COMMITTEE_PARTICIPANTS
    # [New in PQSyncCommittee]
    # Verify the update is signed at a cadence slot
    assert is_sync_aggregate_slot(update.signature_slot)
    # Verify update does not skip a sync committee period
    assert is_valid_light_client_header(update.attested_header)
    update_attested_slot = update.attested_header.beacon.slot
    update_finalized_slot = update.finalized_header.beacon.slot
    assert current_slot >= update.signature_slot > update_attested_slot >= update_finalized_slot
    store_period = compute_sync_committee_period_at_slot(store.finalized_header.beacon.slot)
    update_signature_period = compute_sync_committee_period_at_slot(update.signature_slot)
    if is_next_sync_committee_known(store):
        assert update_signature_period in (store_period, store_period + 1)
    else:
        assert update_signature_period == store_period
    # Verify update is relevant
    update_attested_period = compute_sync_committee_period_at_slot(update_attested_slot)
    update_has_next_sync_committee = not is_next_sync_committee_known(store) and (
        is_sync_committee_update(update) and update_attested_period == store_period
    )
    assert (
        update_attested_slot > store.finalized_header.beacon.slot or update_has_next_sync_committee
    )
    # Verify that the `finality_branch`, if present, confirms `finalized_header`
    # to match the finalized checkpoint root saved in the state of `attested_header`.
    # Note that the genesis finalized checkpoint root is represented as a zero hash.
    if not is_finality_update(update):
        assert update.finalized_header == LightClientHeader.empty()
    else:
        if update.finalized_header == LightClientHeader.empty():
            finalized_root = Bytes32()
        else:
            assert is_valid_light_client_header(update.finalized_header)
            finalized_root = hash_tree_root(update.finalized_header.beacon)
        assert is_valid_normalized_merkle_branch(
            leaf=finalized_root,
            branch=update.finality_branch,
            gindex=finalized_root_gindex_at_slot(update.attested_header.beacon.slot),
            root=update.attested_header.beacon.state_root,
        )
    # Verify that the `next_sync_committee`, if present, actually is the next sync committee saved in the
    # state of the `attested_header`
    if not is_sync_committee_update(update):
        assert update.next_sync_committee == SyncCommittee.empty()
    else:
        if update_attested_period == store_period and is_next_sync_committee_known(store):
            assert update.next_sync_committee == store.next_sync_committee
        assert is_valid_normalized_merkle_branch(
            leaf=hash_tree_root(update.next_sync_committee),
            branch=update.next_sync_committee_branch,
            gindex=next_sync_committee_gindex_at_slot(update.attested_header.beacon.slot),
            root=update.attested_header.beacon.state_root,
        )
    # [Modified in PQSyncCommittee]
    # Verify the proof of the sync committee signatures
    if update_signature_period == store_period:
        sync_committee = store.current_sync_committee
    else:
        sync_committee = store.next_sync_committee
    assert is_valid_sync_committee_bits(sync_committee.pubkeys, sync_aggregate.sync_committee_bits)
    fork_version_slot = saturating_sub(update.signature_slot, 1)
    fork_version = compute_fork_version(compute_epoch_at_slot(fork_version_slot))
    domain = compute_domain(DOMAIN_SYNC_COMMITTEE, fork_version, genesis_validators_root)
    signing_root = compute_signing_root(update.attested_header.beacon, domain)
    statement = get_sync_aggregate_statement(
        sync_committee, sync_aggregate.sync_committee_bits, signing_root
    )
    assert stark_verify_aggregates([statement], sync_aggregate.sync_committee_proof)
```

### `process_light_client_update`

`process_light_client_update` is that of Altair, unchanged. An update with fewer
than 2/3 of the seats participating is valid: it may advance
`optimistic_header`, and may become `best_valid_update`, but is not applied
until `process_light_client_store_force_update` forces it.

## Following the head with proposer signatures

*Note*: This section is informative. It does not change the sync protocol.

With a cadence of `SYNC_AGGREGATE_CADENCE` slots, the sync committee signs a new
header once every `SYNC_AGGREGATE_CADENCE` slots, once per epoch with the
mainnet values. A light client that wants the head between two committee updates
may follow the headers signed by their proposers.

The light client takes as anchor a header verified by the sync committee, for
example `store.optimistic_header`. The state of the anchor commits to
`proposer_lookahead`, the proposers of the slots of its epoch and of the next
`MIN_SEED_LOOKAHEAD` epochs, and to the XMSS public keys of the validators. For
a `SignedBeaconBlockHeader` after the anchor within that window, a full node
serves the 32-byte chunk of `proposer_lookahead` that holds the proposer's index
with its Merkle branch, and the proposer's public key with its Merkle branch,
both against the anchor's `state_root`. The light client checks them and the
proposer's XMSS signature of the header, with `DOMAIN_BEACON_PROPOSER`:

```python
def is_valid_proposer_signed_header(
    anchor: LightClientHeader,
    signed_header: SignedBeaconBlockHeader,
    proposer_lookahead_chunk: Bytes32,
    proposer_lookahead_branch: Sequence[Bytes32],
    proposer_pubkey: XMSSPubkey,
    proposer_pubkey_branch: Sequence[Bytes32],
    genesis_validators_root: Root,
) -> bool:
    """
    Return whether ``signed_header`` is signed by the proposer that the state of
    the committee-verified ``anchor`` assigns to its slot.
    """
    header = signed_header.message
    # The header is after the anchor, within the lookahead of the anchor's state
    if header.slot <= anchor.beacon.slot:
        return False
    anchor_epoch = compute_epoch_at_slot(anchor.beacon.slot)
    offset = header.slot - compute_start_slot_at_epoch(anchor_epoch)
    if offset >= Uint64(MIN_SEED_LOOKAHEAD + 1) * SLOTS_PER_EPOCH:
        return False

    # The proposer of the header is the one in the lookahead of the anchor's state.
    # A 32-byte chunk holds four validator indices.
    lookahead_gindex = get_generalized_index(BeaconState, "proposer_lookahead", offset)
    if not is_valid_merkle_branch(
        leaf=proposer_lookahead_chunk,
        branch=proposer_lookahead_branch,
        depth=floorlog2(lookahead_gindex),
        index=get_subtree_index(lookahead_gindex),
        root=anchor.beacon.state_root,
    ):
        return False
    position = offset % 4 * 8
    proposer_index = bytes_to_uint64(proposer_lookahead_chunk[position : position + 8])
    if header.proposer_index != proposer_index:
        return False

    # The public key is that of the proposer in the anchor's state
    pubkey_gindex = get_generalized_index(BeaconState, "validators", proposer_index, "pubkey")
    if not is_valid_merkle_branch(
        leaf=hash_tree_root(proposer_pubkey),
        branch=proposer_pubkey_branch,
        depth=floorlog2(pubkey_gindex),
        index=get_subtree_index(pubkey_gindex),
        root=anchor.beacon.state_root,
    ):
        return False

    # The proposer signed the header
    fork_version = compute_fork_version(compute_epoch_at_slot(header.slot))
    domain = compute_domain(DOMAIN_BEACON_PROPOSER, fork_version, genesis_validators_root)
    signing_root = compute_signing_root(header, domain)
    return xmss_verify(proposer_pubkey, signing_root, signed_header.signature)
```

A header that passes these checks is **unconfirmed**. A proposer can sign a
header for a block that is invalid, that the network never sees, or that does
not become canonical. The light client keeps such headers apart from the headers
verified by the sync committee, and drops them when a committee update confirms
another chain, or when it does not confirm them within a few cadence slots.
Applications should treat them as a hint of the head, not as finality or even as
a committee-level confirmation.

Two headers that pass these checks for the same slot and the same proposer, but
differ, show that the proposer equivocated. The light client then trusts
neither, and may report the pair to a full node, which can turn it into a
`ProposerSlashing`. This feature adds no slashing condition and no slashing path
for light clients.
