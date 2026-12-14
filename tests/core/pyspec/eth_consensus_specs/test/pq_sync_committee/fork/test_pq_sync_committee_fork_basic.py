from eth_consensus_specs.test.context import (
    spec_test,
    with_phases,
    with_presets,
    with_state,
)
from eth_consensus_specs.test.helpers.constants import MINIMAL, PQ, PQ_SYNC_COMMITTEE
from eth_consensus_specs.test.helpers.state import next_epoch, next_epoch_via_block
from eth_consensus_specs.test.utils import with_meta_tags

PQ_SYNC_COMMITTEE_FORK_TEST_META_TAGS = {
    "fork": PQ_SYNC_COMMITTEE,
}


def run_fork_test(post_spec, pre_state):
    yield "pre", pre_state

    post_state = post_spec.upgrade_to_pq_sync_committee(pre_state.copy())

    # Every field of the PQ state is kept
    for field in pre_state.__class__.model_fields.keys() - {"fork"}:
        assert getattr(pre_state, field) == getattr(post_state, field), field

    assert post_state.fork.previous_version == pre_state.fork.current_version
    assert post_state.fork.current_version == post_spec.config.PQ_SYNC_COMMITTEE_FORK_VERSION
    assert post_state.fork.epoch == post_spec.get_current_epoch(post_state)

    # Both committees are computed at the fork, and are the same committee
    expected = post_spec.get_next_sync_committee(post_state)
    assert post_state.current_sync_committee == expected
    assert post_state.next_sync_committee == expected
    validator_pubkeys = {bytes(validator.pubkey) for validator in post_state.validators}
    for pubkey in post_state.current_sync_committee.pubkeys:
        assert bytes(pubkey) in validator_pubkeys

    yield "post", post_state
    return post_state


@with_phases(phases=[PQ], other_phases=[PQ_SYNC_COMMITTEE])
@spec_test
@with_state
@with_meta_tags(PQ_SYNC_COMMITTEE_FORK_TEST_META_TAGS)
def test_fork_base_state(spec, phases, state):
    yield from run_fork_test(phases[PQ_SYNC_COMMITTEE], state)


@with_phases(phases=[PQ], other_phases=[PQ_SYNC_COMMITTEE])
@spec_test
@with_state
@with_meta_tags(PQ_SYNC_COMMITTEE_FORK_TEST_META_TAGS)
def test_fork_next_epoch(spec, phases, state):
    next_epoch(spec, state)
    yield from run_fork_test(phases[PQ_SYNC_COMMITTEE], state)


@with_phases(phases=[PQ], other_phases=[PQ_SYNC_COMMITTEE])
@with_presets([MINIMAL], reason="too slow")
@spec_test
@with_state
@with_meta_tags(PQ_SYNC_COMMITTEE_FORK_TEST_META_TAGS)
def test_fork_next_epoch_with_block(spec, phases, state):
    next_epoch_via_block(spec, state)
    yield from run_fork_test(phases[PQ_SYNC_COMMITTEE], state)


@with_phases(phases=[PQ], other_phases=[PQ_SYNC_COMMITTEE])
@spec_test
@with_state
@with_meta_tags(PQ_SYNC_COMMITTEE_FORK_TEST_META_TAGS)
def test_fork_then_process_epoch(spec, phases, state):
    """
    The upgraded state goes through an epoch transition with its committees.
    """
    post_spec = phases[PQ_SYNC_COMMITTEE]
    post_state = yield from run_fork_test(post_spec, state)
    next_epoch(post_spec, post_state)
    assert post_state.current_sync_committee == post_state.next_sync_committee
