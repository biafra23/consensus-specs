# PQ Sync Committee Light Client -- Full Node

*Note*: This document is a work-in-progress for researchers and implementers. It
is an experimental feature, written for review.

<!-- mdformat-toc start --slug=github --no-anchors --maxlevel=6 --minlevel=2 -->

- [Introduction](#introduction)
- [Light client updates](#light-client-updates)
- [Proposer-signed headers](#proposer-signed-headers)

<!-- mdformat-toc end -->

## Introduction

A full node serves light client data as in
[Gloas](../../../gloas/light-client/full-node.md), with the functions
`block_to_light_client_header`, `create_light_client_bootstrap`,
`create_light_client_update`, `create_light_client_finality_update` and
`create_light_client_optimistic_update` unchanged. It serves data only for
blocks at or after `PQ_SYNC_COMMITTEE_FORK_EPOCH`.

## Light client updates

`create_light_client_update` requires the block that carries the sync aggregate
to have at least `MIN_SYNC_COMMITTEE_PARTICIPANTS` participants, so only a block
at a cadence slot yields an update. Its `signature_slot` is that cadence slot
and its `attested_header` is the parent block, at or before the previous slot.
The best update of a period, and the latest finality and optimistic updates,
change at most once every `SYNC_AGGREGATE_CADENCE` slots.

## Proposer-signed headers

*Note*: This section is informative.

To let light clients follow the head between cadence slots, see
[Following the head with proposer signatures](./sync-protocol.md#following-the-head-with-proposer-signatures),
a full node may serve, for a `SignedBeaconBlockHeader` and an anchor block
verified by the sync committee:

- the 32-byte chunk of `proposer_lookahead` in the anchor's state that holds the
  index of the header's proposer, and its branch,
  `compute_merkle_proof(anchor_state, get_generalized_index(BeaconState, "proposer_lookahead", offset))`,
  where `offset` is the slot of the header minus the first slot of the anchor's
  epoch;
- the proposer's XMSS public key and its branch,
  `compute_merkle_proof(anchor_state, get_generalized_index(BeaconState, "validators", proposer_index, "pubkey"))`.

The transport of this data, for example through the beacon API, is not specified
here.
