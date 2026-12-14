from eth_consensus_specs.test.context import (
    spec_state_test,
    with_phases,
    with_presets,
)
from eth_consensus_specs.test.helpers.constants import MINIMAL, PQ_SYNC_COMMITTEE
from eth_consensus_specs.test.helpers.pq_sync_committee.sync_committee import (
    build_sync_aggregate,
    get_bits_for_pubkeys,
    get_committee_indices,
    get_expected_balances,
    get_participant_reward,
    get_sync_committee_message_root,
    run_sync_aggregate_processing,
    sign_sync_aggregate,
)
from eth_consensus_specs.test.helpers.state import transition_to


def transition_to_cadence_slot(spec, state, cadence_index=1):
    """
    Transition ``state`` to the ``cadence_index``-th cadence slot.
    """
    transition_to(spec, state, spec.Slot(cadence_index * spec.config.SYNC_AGGREGATE_CADENCE))
    assert spec.is_sync_aggregate_slot(state.slot)


def set_duplicate_seats(spec, state):
    """
    Give the first two seats of the current sync committee to the same public
    key, and return that key.
    """
    pubkeys = list(state.current_sync_committee.pubkeys)
    if pubkeys[1] != pubkeys[0]:
        pubkeys[1] = pubkeys[0]
        state.current_sync_committee = spec.SyncCommittee(
            pubkeys=spec.SyncCommitteePubkeys(data=pubkeys)
        )
    return pubkeys[0]


def get_unique_pubkeys(state):
    return list(dict.fromkeys(bytes(pubkey) for pubkey in state.current_sync_committee.pubkeys))


@with_phases([PQ_SYNC_COMMITTEE])
@with_presets([MINIMAL], reason="too slow")
@spec_state_test
def test_sync_aggregate_full_participation(spec, state):
    transition_to_cadence_slot(spec, state)
    sync_aggregate = build_sync_aggregate(spec, state)
    assert all(sync_aggregate.sync_committee_bits)
    expected = get_expected_balances(spec, state, sync_aggregate.sync_committee_bits)

    yield from run_sync_aggregate_processing(spec, state, sync_aggregate)

    assert [int(balance) for balance in state.balances] == expected


@with_phases([PQ_SYNC_COMMITTEE])
@with_presets([MINIMAL], reason="too slow")
@spec_state_test
def test_sync_aggregate_partial_participation(spec, state):
    transition_to_cadence_slot(spec, state)
    unique_pubkeys = get_unique_pubkeys(state)
    participants = unique_pubkeys[: len(unique_pubkeys) // 2]
    sync_aggregate = build_sync_aggregate(spec, state, participant_pubkeys=participants)
    assert 0 < spec.get_set_bit_count(sync_aggregate.sync_committee_bits) < spec.SYNC_COMMITTEE_SIZE
    expected = get_expected_balances(spec, state, sync_aggregate.sync_committee_bits)

    yield from run_sync_aggregate_processing(spec, state, sync_aggregate)

    assert [int(balance) for balance in state.balances] == expected


@with_phases([PQ_SYNC_COMMITTEE])
@with_presets([MINIMAL], reason="too slow")
@spec_state_test
def test_sync_aggregate_below_two_thirds_participation(spec, state):
    """
    A sync aggregate with fewer than 2/3 of the seats is valid in a block. The
    2/3 threshold only applies to light clients.
    """
    transition_to_cadence_slot(spec, state)
    unique_pubkeys = get_unique_pubkeys(state)
    sync_aggregate = build_sync_aggregate(spec, state, participant_pubkeys=unique_pubkeys[:1])
    assert (
        spec.get_set_bit_count(sync_aggregate.sync_committee_bits) * 3
        < spec.SYNC_COMMITTEE_SIZE * 2
    )

    yield from run_sync_aggregate_processing(spec, state, sync_aggregate)


@with_phases([PQ_SYNC_COMMITTEE])
@spec_state_test
def test_sync_aggregate_empty_at_cadence_slot(spec, state):
    """
    An empty sync aggregate at a cadence slot is valid, and every seat is
    penalized.
    """
    transition_to_cadence_slot(spec, state)
    sync_aggregate = spec.SyncAggregate()
    expected = get_expected_balances(spec, state, sync_aggregate.sync_committee_bits)
    pre_balances = list(state.balances)

    yield from run_sync_aggregate_processing(spec, state, sync_aggregate)

    assert [int(balance) for balance in state.balances] == expected
    for index in set(get_committee_indices(spec, state)):
        assert state.balances[index] < pre_balances[index]


@with_phases([PQ_SYNC_COMMITTEE])
@spec_state_test
def test_invalid_sync_aggregate_empty_bits_with_proof(spec, state):
    transition_to_cadence_slot(spec, state)
    sync_aggregate = build_sync_aggregate(spec, state)
    sync_aggregate.sync_committee_bits = spec.SyncCommitteeBits()

    yield from run_sync_aggregate_processing(spec, state, sync_aggregate, valid=False)


@with_phases([PQ_SYNC_COMMITTEE])
@spec_state_test
def test_sync_aggregate_empty_at_non_cadence_slot(spec, state):
    """
    A block at a slot that is not a cadence slot carries the empty sync
    aggregate, which has no rewards or penalties.
    """
    transition_to(spec, state, spec.Slot(spec.config.SYNC_AGGREGATE_CADENCE + 1))
    assert not spec.is_sync_aggregate_slot(state.slot)
    pre_balances = list(state.balances)

    yield from run_sync_aggregate_processing(spec, state, spec.SyncAggregate())

    assert list(state.balances) == pre_balances


@with_phases([PQ_SYNC_COMMITTEE])
@spec_state_test
def test_invalid_sync_aggregate_bits_at_non_cadence_slot(spec, state):
    transition_to(spec, state, spec.Slot(spec.config.SYNC_AGGREGATE_CADENCE + 1))
    assert not spec.is_sync_aggregate_slot(state.slot)
    sync_aggregate = build_sync_aggregate(spec, state)

    yield from run_sync_aggregate_processing(spec, state, sync_aggregate, valid=False)


@with_phases([PQ_SYNC_COMMITTEE])
@spec_state_test
def test_invalid_sync_aggregate_proof_at_non_cadence_slot(spec, state):
    transition_to(spec, state, spec.Slot(spec.config.SYNC_AGGREGATE_CADENCE - 1))
    assert not spec.is_sync_aggregate_slot(state.slot)
    sync_aggregate = spec.SyncAggregate(sync_committee_proof=spec.AttestationProof(data=b"\x01"))

    yield from run_sync_aggregate_processing(spec, state, sync_aggregate, valid=False)


@with_phases([PQ_SYNC_COMMITTEE])
@spec_state_test
def test_sync_aggregate_duplicate_seats_consistent(spec, state):
    """
    A public key with two seats that signs gets both seats set, and is paid for
    both.
    """
    transition_to_cadence_slot(spec, state)
    duplicate = set_duplicate_seats(spec, state)
    sync_aggregate = build_sync_aggregate(spec, state, participant_pubkeys=[duplicate])
    assert sync_aggregate.sync_committee_bits[0]
    assert sync_aggregate.sync_committee_bits[1]
    expected = get_expected_balances(spec, state, sync_aggregate.sync_committee_bits)

    yield from run_sync_aggregate_processing(spec, state, sync_aggregate)

    assert [int(balance) for balance in state.balances] == expected


@with_phases([PQ_SYNC_COMMITTEE])
@spec_state_test
def test_invalid_sync_aggregate_duplicate_seats_inconsistent(spec, state):
    """
    A public key with two seats must carry the same bit in both.
    """
    transition_to_cadence_slot(spec, state)
    duplicate = set_duplicate_seats(spec, state)
    sync_committee = state.current_sync_committee
    bits = get_bits_for_pubkeys(spec, sync_committee, [duplicate])
    bits[1] = False
    message = get_sync_committee_message_root(spec, state)
    # The proof is valid for the statement, which holds the public key once
    sync_aggregate = spec.SyncAggregate(
        sync_committee_bits=bits,
        sync_committee_proof=sign_sync_aggregate(spec, sync_committee, bits, message),
    )
    assert spec.stark_verify_aggregates(
        [spec.get_sync_aggregate_statement(sync_committee, bits, message)],
        sync_aggregate.sync_committee_proof,
    )

    yield from run_sync_aggregate_processing(spec, state, sync_aggregate, valid=False)


@with_phases([PQ_SYNC_COMMITTEE])
@spec_state_test
def test_invalid_sync_aggregate_wrong_block_root(spec, state):
    transition_to_cadence_slot(spec, state)
    message = get_sync_committee_message_root(spec, state, block_root=spec.Root(b"\x12" * 32))
    sync_aggregate = build_sync_aggregate(spec, state, message=message)

    yield from run_sync_aggregate_processing(spec, state, sync_aggregate, valid=False)


@with_phases([PQ_SYNC_COMMITTEE])
@spec_state_test
def test_invalid_sync_aggregate_wrong_domain(spec, state):
    transition_to_cadence_slot(spec, state)
    previous_slot = state.slot - 1
    domain = spec.get_domain(
        state, spec.DOMAIN_BEACON_ATTESTER, spec.compute_epoch_at_slot(previous_slot)
    )
    message = spec.compute_signing_root(spec.get_block_root_at_slot(state, previous_slot), domain)
    sync_aggregate = build_sync_aggregate(spec, state, message=message)

    yield from run_sync_aggregate_processing(spec, state, sync_aggregate, valid=False)


@with_phases([PQ_SYNC_COMMITTEE])
@spec_state_test
def test_invalid_sync_aggregate_missing_signature(spec, state):
    """
    The bits claim a public key whose signature is not in the proof.
    """
    transition_to_cadence_slot(spec, state)
    sync_committee = state.current_sync_committee
    unique_pubkeys = get_unique_pubkeys(state)
    bits = get_bits_for_pubkeys(spec, sync_committee, unique_pubkeys)
    message = get_sync_committee_message_root(spec, state)
    sync_aggregate = spec.SyncAggregate(
        sync_committee_bits=bits,
        sync_committee_proof=sign_sync_aggregate(
            spec, sync_committee, bits, message, signers=unique_pubkeys[1:]
        ),
    )

    yield from run_sync_aggregate_processing(spec, state, sync_aggregate, valid=False)


@with_phases([PQ_SYNC_COMMITTEE])
@spec_state_test
def test_invalid_sync_aggregate_previous_committee(spec, state):
    """
    The aggregate must be proven for the committee of the current period.
    """
    transition_to_cadence_slot(spec, state)
    other_pubkeys = [
        validator.pubkey
        for validator in state.validators
        if validator.pubkey not in state.current_sync_committee.pubkeys
    ]
    assert len(other_pubkeys) > 0
    pubkeys = list(state.current_sync_committee.pubkeys)
    pubkeys = [other_pubkeys[0]] + pubkeys[1:]
    other_committee = spec.SyncCommittee(pubkeys=spec.SyncCommitteePubkeys(data=pubkeys))
    message = get_sync_committee_message_root(spec, state)
    bits = spec.SyncCommitteeBits(data=[True] * spec.SYNC_COMMITTEE_SIZE)
    if not spec.is_valid_sync_committee_bits(other_committee.pubkeys, bits):
        bits = get_bits_for_pubkeys(spec, other_committee, [other_pubkeys[0]])
    sync_aggregate = spec.SyncAggregate(
        sync_committee_bits=bits,
        sync_committee_proof=sign_sync_aggregate(spec, other_committee, bits, message),
    )

    yield from run_sync_aggregate_processing(spec, state, sync_aggregate, valid=False)


@with_phases([PQ_SYNC_COMMITTEE])
@spec_state_test
def test_sync_aggregate_rewards_scale_with_cadence(spec, state):
    """
    Each seat is paid for the ``SYNC_AGGREGATE_CADENCE`` slots that the
    aggregate stands for, so the reward per cadence slot is Altair's reward per
    slot times the cadence.
    """
    transition_to_cadence_slot(spec, state)
    participant_reward = get_participant_reward(spec, state)
    assert spec.config.SYNC_AGGREGATE_CADENCE > 1
    assert participant_reward > 0
    assert participant_reward % spec.config.SYNC_AGGREGATE_CADENCE == 0

    committee_indices = get_committee_indices(spec, state)
    proposer_index = spec.get_beacon_proposer_index(state)
    # A member with a single seat that is not the proposer
    single = next(
        index
        for index in committee_indices
        if committee_indices.count(index) == 1 and index != proposer_index
    )
    pre_balance = state.balances[single]
    sync_aggregate = build_sync_aggregate(spec, state)

    yield from run_sync_aggregate_processing(spec, state, sync_aggregate)

    assert state.balances[single] == pre_balance + participant_reward


@with_phases([PQ_SYNC_COMMITTEE])
@spec_state_test
def test_sync_aggregate_proposer_reward(spec, state):
    transition_to_cadence_slot(spec, state)
    committee_indices = get_committee_indices(spec, state)
    proposer_index = spec.get_beacon_proposer_index(state)
    participant_reward = get_participant_reward(spec, state)
    proposer_reward = (
        participant_reward
        * spec.PROPOSER_WEIGHT
        // (spec.WEIGHT_DENOMINATOR - spec.PROPOSER_WEIGHT)
    )
    pre_balance = state.balances[proposer_index]
    sync_aggregate = build_sync_aggregate(spec, state)

    yield from run_sync_aggregate_processing(spec, state, sync_aggregate)

    proposer_seats = committee_indices.count(proposer_index)
    assert state.balances[proposer_index] == (
        pre_balance
        + proposer_reward * spec.SYNC_COMMITTEE_SIZE
        + participant_reward * proposer_seats
    )
