from eth_consensus_specs.test.altair.epoch_processing.test_process_sync_committee_updates import (
    run_sync_committees_progress_test,
)
from eth_consensus_specs.test.context import (
    spec_state_test,
    with_phases,
    with_presets,
)
from eth_consensus_specs.test.helpers.constants import MINIMAL, PQ_SYNC_COMMITTEE
from eth_consensus_specs.test.helpers.epoch_processing import run_epoch_processing_with
from eth_consensus_specs.test.helpers.state import transition_to


@with_phases([PQ_SYNC_COMMITTEE])
@with_presets([MINIMAL], reason="too slow")
@spec_state_test
def test_sync_committees_progress_genesis(spec, state):
    # Genesis epoch period has an exceptional case
    assert spec.get_current_epoch(state) == spec.GENESIS_EPOCH

    yield from run_sync_committees_progress_test(spec, state)


@with_phases([PQ_SYNC_COMMITTEE])
@with_presets([MINIMAL], reason="too slow")
@spec_state_test
def test_sync_committees_progress_not_genesis(spec, state):
    # Transition out of the genesis epoch period to test non-exceptional case
    slot_in_next_period = (
        state.slot + spec.Uint64(spec.EPOCHS_PER_SYNC_COMMITTEE_PERIOD) * spec.SLOTS_PER_EPOCH
    )
    transition_to(spec, state, slot_in_next_period)

    yield from run_sync_committees_progress_test(spec, state)


@with_phases([PQ_SYNC_COMMITTEE])
@spec_state_test
def test_sync_committees_no_progress_not_at_period_boundary(spec, state):
    assert spec.EPOCHS_PER_SYNC_COMMITTEE_PERIOD > 1
    first_sync_committee = state.current_sync_committee.copy()
    second_sync_committee = state.next_sync_committee.copy()

    yield from run_epoch_processing_with(spec, state, "process_sync_committee_updates")

    assert state.current_sync_committee == first_sync_committee
    assert state.next_sync_committee == second_sync_committee


@with_phases([PQ_SYNC_COMMITTEE])
@spec_state_test
def test_sync_committee_has_no_aggregate_pubkey(spec, state):
    """
    The committee holds the XMSS public keys of its members, and nothing else.
    """
    yield "state", state
    assert list(spec.SyncCommittee.model_fields.keys()) == ["pubkeys"]
    pubkeys = {bytes(validator.pubkey) for validator in state.validators}
    for pubkey in state.current_sync_committee.pubkeys:
        assert len(pubkey) == 36
        assert bytes(pubkey) in pubkeys
