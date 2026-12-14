from eth_consensus_specs.test.context import (
    spec_state_test,
    with_phases,
    with_presets,
)
from eth_consensus_specs.test.helpers.block import build_empty_block_for_next_slot
from eth_consensus_specs.test.helpers.constants import MINIMAL, PQ_SYNC_COMMITTEE
from eth_consensus_specs.test.helpers.keys import pubkey_to_privkey
from eth_consensus_specs.test.helpers.pq_sync_committee.sync_committee import (
    build_sync_aggregate,
)
from eth_consensus_specs.test.helpers.signatures import XMSS_TEST_LEAF_INDEX
from eth_consensus_specs.test.helpers.state import (
    state_transition_and_sign_block,
    transition_to,
)


def build_block_with_sync_aggregate(spec, state, participant_pubkeys=None):
    """
    Build a block for the next slot, a cadence slot, with a sync aggregate.
    """
    block = build_empty_block_for_next_slot(spec, state)
    block_state = state.copy()
    spec.process_slots(block_state, block.slot)
    block.body.sync_aggregate = build_sync_aggregate(
        spec, block_state, participant_pubkeys=participant_pubkeys
    )
    return block, block_state


@with_phases([PQ_SYNC_COMMITTEE])
@with_presets([MINIMAL], reason="too slow")
@spec_state_test
def test_full_sync_aggregate_at_cadence_slot(spec, state):
    cadence = spec.config.SYNC_AGGREGATE_CADENCE
    # A block before the cadence slot, whose root the committee signs
    transition_to(spec, state, cadence - 2)
    yield "pre", state
    pre_block = build_empty_block_for_next_slot(spec, state)
    signed_pre_block = state_transition_and_sign_block(spec, state, pre_block)

    block, _ = build_block_with_sync_aggregate(spec, state)
    assert spec.is_sync_aggregate_slot(block.slot)
    assert all(block.body.sync_aggregate.sync_committee_bits)
    signed_block = state_transition_and_sign_block(spec, state, block)

    yield "blocks", [signed_pre_block, signed_block]
    yield "post", state


@with_phases([PQ_SYNC_COMMITTEE])
@spec_state_test
def test_empty_sync_aggregates_between_cadence_slots(spec, state):
    yield "pre", state
    blocks = []
    for _ in range(spec.config.SYNC_AGGREGATE_CADENCE + 1):
        block = build_empty_block_for_next_slot(spec, state)
        blocks.append(state_transition_and_sign_block(spec, state, block))
    yield "blocks", blocks
    yield "post", state


@with_phases([PQ_SYNC_COMMITTEE])
@spec_state_test
def test_invalid_sync_aggregate_at_non_cadence_slot(spec, state):
    cadence = spec.config.SYNC_AGGREGATE_CADENCE
    transition_to(spec, state, cadence)
    yield "pre", state

    # Valid signatures over the right root, at a slot that is not a cadence slot
    block, _ = build_block_with_sync_aggregate(spec, state)
    assert not spec.is_sync_aggregate_slot(block.slot)
    signed_block = state_transition_and_sign_block(spec, state, block, expect_fail=True)

    yield "blocks", [signed_block]
    yield "post", None


@with_phases([PQ_SYNC_COMMITTEE])
@with_presets([MINIMAL], reason="too slow")
@spec_state_test
def test_sync_aggregate_from_contributions(spec, state):
    """
    Members sign during the slot before a cadence slot, aggregators prove each
    subnet's messages, and the proposer merges the contributions.
    """
    cadence = spec.config.SYNC_AGGREGATE_CADENCE
    transition_to(spec, state, cadence - 1)
    assert spec.is_sync_committee_message_slot(state.slot)
    yield "pre", state

    # The members sign the head block root, once per public key
    block = build_empty_block_for_next_slot(spec, state)
    block_root = block.parent_root
    index_of = {bytes(validator.pubkey): index for index, validator in enumerate(state.validators)}
    members = sorted({index_of[bytes(pubkey)] for pubkey in state.current_sync_committee.pubkeys})
    messages = {
        index: spec.get_sync_committee_message(
            state,
            block_root,
            index,
            pubkey_to_privkey[bytes(state.validators[index].pubkey)],
            XMSS_TEST_LEAF_INDEX,
        )
        for index in members
    }

    # One contribution per subnet, leaving out the first member everywhere
    absent = next(index for index in members if index != block.proposer_index)
    contributions = []
    for subcommittee_index in range(spec.SYNC_COMMITTEE_SUBNET_COUNT):
        subnet_messages = [
            message
            for index, message in messages.items()
            if index != absent
            and subcommittee_index
            in spec.compute_subnets_for_sync_committee(state, state.slot, index)
        ]
        if len(subnet_messages) == 0:
            continue
        contribution = spec.get_sync_committee_contribution(
            state, spec.Uint64(subcommittee_index), subnet_messages
        )
        statement = spec.get_sync_contribution_statement(state, contribution)
        assert spec.stark_verify_aggregates([statement], contribution.proof)
        contributions.append(contribution)

    # The proposer merges the contributions
    block_state = state.copy()
    spec.process_slots(block_state, block.slot)
    spec.process_sync_committee_contributions(block_state, block, contributions)
    bits = block.body.sync_aggregate.sync_committee_bits
    absent_pubkey = state.validators[absent].pubkey
    for pubkey, bit in zip(state.current_sync_committee.pubkeys, bits, strict=True):
        assert bool(bit) == (pubkey != absent_pubkey)

    signed_block = state_transition_and_sign_block(spec, state, block)
    # The member that did not sign is penalized
    assert state.balances[absent] < block_state.balances[absent]

    yield "blocks", [signed_block]
    yield "post", state
