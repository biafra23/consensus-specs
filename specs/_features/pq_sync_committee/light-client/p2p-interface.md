# PQ Sync Committee Light Client -- Networking

*Note*: This document is a work-in-progress for researchers and implementers. It
is an experimental feature, written for review.

<!-- mdformat-toc start --slug=github --no-anchors --maxlevel=6 --minlevel=2 -->

- [Networking](#networking)
  - [The gossip domain: gossipsub](#the-gossip-domain-gossipsub)
    - [Global topics](#global-topics)
      - [Modified `light_client_finality_update`](#modified-light_client_finality_update)
      - [Modified `light_client_optimistic_update`](#modified-light_client_optimistic_update)
  - [The Req/Resp domain](#the-reqresp-domain)

<!-- mdformat-toc end -->

## Networking

The
[Gloas light client networking specification](../../../gloas/light-client/p2p-interface.md)
is used again to exchange
[PQ Sync Committee light client data](./sync-protocol.md), with the topics and
methods that PQ removed. The SSZ types of the messages are those of PQ Sync
Committee from `PQ_SYNC_COMMITTEE_FORK_VERSION` on. No light client data exists
for the PQ fork version.

### The gossip domain: gossipsub

#### Global topics

##### Modified `light_client_finality_update`

<!-- eth_consensus_specs: skip -->

| `fork_version`                             | Message SSZ type                              |
| ------------------------------------------ | --------------------------------------------- |
| `PQ_FORK_VERSION`                          | n/a                                           |
| `PQ_SYNC_COMMITTEE_FORK_VERSION` and later | `pq_sync_committee.LightClientFinalityUpdate` |

##### Modified `light_client_optimistic_update`

<!-- eth_consensus_specs: skip -->

| `fork_version`                             | Message SSZ type                                |
| ------------------------------------------ | ----------------------------------------------- |
| `PQ_FORK_VERSION`                          | n/a                                             |
| `PQ_SYNC_COMMITTEE_FORK_VERSION` and later | `pq_sync_committee.LightClientOptimisticUpdate` |

An update is only created from a block at a cadence slot, so a new update is
published at most once every `SYNC_AGGREGATE_CADENCE` slots. Each update carries
the proof of its sync aggregate, about 240 KB at full participation, instead of
a 96-byte BLS signature.

### The Req/Resp domain

The methods `GetLightClientBootstrap`, `LightClientUpdatesByRange`,
`GetLightClientFinalityUpdate` and `GetLightClientOptimisticUpdate` respond with
the PQ Sync Committee types from `PQ_SYNC_COMMITTEE_FORK_VERSION` on, and with
nothing for the PQ fork version.

*Note*: With about 240 KB per update, a `LightClientUpdatesByRange` response of
`MAX_REQUEST_LIGHT_CLIENT_UPDATES` updates is about 30 MB. Clients may want to
request fewer updates at a time.
