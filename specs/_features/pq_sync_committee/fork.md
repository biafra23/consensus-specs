# PQ Sync Committee -- Fork Logic

*Note*: This document is a work-in-progress for researchers and implementers. It
is an experimental feature, written for review.

<!-- mdformat-toc start --slug=github --no-anchors --maxlevel=6 --minlevel=2 -->

- [Introduction](#introduction)
- [Configs](#configs)
- [Fork to PQ Sync Committee](#fork-to-pq-sync-committee)
  - [Fork trigger](#fork-trigger)
  - [Upgrading the state](#upgrading-the-state)

<!-- mdformat-toc end -->

## Introduction

This document describes the process of the PQ Sync Committee upgrade, which
brings the sync committee back on top of [PQ](../pq/fork.md).

## Configs

Warning: this configuration is not definitive.

| Name                             | Value                                 |
| -------------------------------- | ------------------------------------- |
| `PQ_SYNC_COMMITTEE_FORK_VERSION` | `Version("0xe2000000")`               |
| `PQ_SYNC_COMMITTEE_FORK_EPOCH`   | `Epoch(18446744073709551615)` **TBD** |

## Fork to PQ Sync Committee

### Fork trigger

The fork is triggered at epoch `PQ_SYNC_COMMITTEE_FORK_EPOCH`.

### Upgrading the state

*[New in PQSyncCommittee]*

If `state.slot % SLOTS_PER_EPOCH == 0` and
`compute_epoch_at_slot(state.slot) == PQ_SYNC_COMMITTEE_FORK_EPOCH`, an
irregular state change is made to upgrade to PQ Sync Committee.

As at the Altair fork, both sync committees are computed at the fork, and are
the same committee: `get_next_sync_committee` selects from the validators active
in the epoch after the fork epoch, with the seed of that epoch.

The first slot of the fork epoch is a cadence slot, so its block carries the
aggregate signed during the last slot before the fork, whose domain is computed
with the PQ fork version, as `get_domain` does for an epoch before
`state.fork.epoch`. As at the Altair fork, the members can compute the committee
from the pre-fork state and sign during that slot. An aggregate missing then is
penalized as at any other cadence slot.

```python
def upgrade_to_pq_sync_committee(pre: pq.BeaconState) -> BeaconState:
    """
    Upgrade the ``pre`` state to PQ Sync Committee.
    """
    epoch = pq.get_current_epoch(pre)
    post = BeaconState(
        genesis_time=pre.genesis_time,
        genesis_validators_root=pre.genesis_validators_root,
        slot=pre.slot,
        fork=Fork(
            previous_version=pre.fork.current_version,
            # [Modified in PQSyncCommittee]
            current_version=PQ_SYNC_COMMITTEE_FORK_VERSION,
            epoch=epoch,
        ),
        latest_block_header=pre.latest_block_header,
        block_roots=pre.block_roots,
        state_roots=pre.state_roots,
        historical_roots=pre.historical_roots,
        validators=pre.validators,
        balances=pre.balances,
        randao_mixes=pre.randao_mixes,
        slashings=pre.slashings,
        previous_epoch_participation=pre.previous_epoch_participation,
        current_epoch_participation=pre.current_epoch_participation,
        justification_bits=pre.justification_bits,
        previous_justified_checkpoint=pre.previous_justified_checkpoint,
        current_justified_checkpoint=pre.current_justified_checkpoint,
        finalized_checkpoint=pre.finalized_checkpoint,
        inactivity_scores=pre.inactivity_scores,
        # [New in PQSyncCommittee]
        current_sync_committee=SyncCommittee.empty(),
        # [New in PQSyncCommittee]
        next_sync_committee=SyncCommittee.empty(),
        latest_block_hash=pre.latest_block_hash,
        next_withdrawal_index=pre.next_withdrawal_index,
        next_withdrawal_validator_index=pre.next_withdrawal_validator_index,
        historical_summaries=pre.historical_summaries,
        deposit_balance_to_consume=pre.deposit_balance_to_consume,
        exit_balance_to_consume=pre.exit_balance_to_consume,
        earliest_exit_epoch=pre.earliest_exit_epoch,
        consolidation_balance_to_consume=pre.consolidation_balance_to_consume,
        earliest_consolidation_epoch=pre.earliest_consolidation_epoch,
        pending_deposits=pre.pending_deposits,
        pending_partial_withdrawals=pre.pending_partial_withdrawals,
        pending_consolidations=pre.pending_consolidations,
        proposer_lookahead=pre.proposer_lookahead,
        builders=pre.builders,
        next_withdrawal_builder_index=pre.next_withdrawal_builder_index,
        execution_payload_availability=pre.execution_payload_availability,
        builder_pending_payments=pre.builder_pending_payments,
        builder_pending_withdrawals=pre.builder_pending_withdrawals,
        latest_execution_payload_bid=pre.latest_execution_payload_bid,
        payload_expected_withdrawals=pre.payload_expected_withdrawals,
        ptc_window=pre.ptc_window,
        validator_preregistrations=pre.validator_preregistrations,
        builder_preregistrations=pre.builder_preregistrations,
        aggregation_committee_window=pre.aggregation_committee_window,
    )

    # [New in PQSyncCommittee]
    # Fill in sync committees
    # Note: A duplicate committee is assigned for the current and next committee at the fork boundary
    post.current_sync_committee = get_next_sync_committee(post)
    post.next_sync_committee = get_next_sync_committee(post)

    return post
```
