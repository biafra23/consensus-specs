from eth_consensus_specs.test.context import (
    expect_assertion_error,
    spec_state_test,
    with_phases,
    with_presets,
)
from eth_consensus_specs.test.helpers.block import build_empty_block_for_next_slot
from eth_consensus_specs.test.helpers.constants import MINIMAL, PQ_SYNC_COMMITTEE
from eth_consensus_specs.test.helpers.pq_sync_committee.sync_committee import (
    build_sync_aggregate,
    get_bits_for_pubkeys,
)
from eth_consensus_specs.test.helpers.state import (
    state_transition_and_sign_block,
    transition_to,
)


def get_unique_pubkeys(sync_committee):
    return list(dict.fromkeys(bytes(pubkey) for pubkey in sync_committee.pubkeys))


def setup_light_client_update(spec, state, participant_pubkeys=None):
    """
    Bootstrap a light client store from a block at slot 1, then build the
    update signed at the first cadence slot, for the block at the slot before
    it. Return the store, the update, and the states and blocks of the update.
    """
    cadence = spec.config.SYNC_AGGREGATE_CADENCE
    assert cadence > 2

    # Bootstrap
    bootstrap_block = build_empty_block_for_next_slot(spec, state)
    signed_bootstrap_block = state_transition_and_sign_block(spec, state, bootstrap_block)
    bootstrap = spec.create_light_client_bootstrap(state, signed_bootstrap_block)
    store = spec.initialize_light_client_store(spec.hash_tree_root(bootstrap_block), bootstrap)

    # The attested block, at the slot before the cadence slot
    transition_to(spec, state, cadence - 2)
    attested_block = build_empty_block_for_next_slot(spec, state)
    signed_attested_block = state_transition_and_sign_block(spec, state, attested_block)
    attested_state = state.copy()

    # The block at the cadence slot carries the sync aggregate
    block = build_empty_block_for_next_slot(spec, state)
    assert spec.is_sync_aggregate_slot(block.slot)
    block_state = state.copy()
    spec.process_slots(block_state, block.slot)
    block.body.sync_aggregate = build_sync_aggregate(
        spec, block_state, participant_pubkeys=participant_pubkeys
    )
    signed_block = state_transition_and_sign_block(spec, state, block)

    # The genesis checkpoint stands for finality
    update = spec.create_light_client_update(
        state, signed_block, attested_state, signed_attested_block, spec.SignedBeaconBlock()
    )
    return store, update, attested_state, signed_attested_block, signed_block


@with_phases([PQ_SYNC_COMMITTEE])
@with_presets([MINIMAL], reason="too slow")
@spec_state_test
def test_light_client_update_full_participation(spec, state):
    store, update, _, _, _ = setup_light_client_update(spec, state)
    assert spec.get_set_bit_count(update.sync_aggregate.sync_committee_bits) == (
        spec.SYNC_COMMITTEE_SIZE
    )
    assert spec.is_sync_committee_update(update)
    assert spec.is_finality_update(update)
    yield "store", store
    yield "update", update

    spec.validate_light_client_update(store, update, state.slot, state.genesis_validators_root)
    spec.process_light_client_update(store, update, state.slot, state.genesis_validators_root)

    # At least 2/3 of the seats: the update is applied
    assert store.next_sync_committee == update.next_sync_committee
    assert spec.is_next_sync_committee_known(store)
    assert store.optimistic_header == update.attested_header
    assert store.best_valid_update is None


@with_phases([PQ_SYNC_COMMITTEE])
@with_presets([MINIMAL], reason="too slow")
@spec_state_test
def test_light_client_update_below_two_thirds(spec, state):
    """
    An update with fewer than 2/3 of the seats is valid and moves the optimistic
    header, but is not applied.
    """
    unique_pubkeys = get_unique_pubkeys(state.current_sync_committee)
    store, update, _, _, _ = setup_light_client_update(
        spec, state, participant_pubkeys=unique_pubkeys[:1]
    )
    participants = spec.get_set_bit_count(update.sync_aggregate.sync_committee_bits)
    assert participants > 0
    assert participants * 3 < spec.SYNC_COMMITTEE_SIZE * 2
    yield "store", store
    yield "update", update

    spec.validate_light_client_update(store, update, state.slot, state.genesis_validators_root)
    spec.process_light_client_update(store, update, state.slot, state.genesis_validators_root)

    assert not spec.is_next_sync_committee_known(store)
    assert store.best_valid_update == update
    assert store.optimistic_header == update.attested_header


@with_phases([PQ_SYNC_COMMITTEE])
@with_presets([MINIMAL], reason="too slow")
@spec_state_test
def test_invalid_light_client_update_non_cadence_signature_slot(spec, state):
    store, update, _, _, _ = setup_light_client_update(spec, state)
    update.signature_slot += 1
    assert not spec.is_sync_aggregate_slot(update.signature_slot)
    yield "store", store
    yield "update", update

    expect_assertion_error(
        lambda: spec.validate_light_client_update(
            store, update, update.signature_slot, state.genesis_validators_root
        )
    )


@with_phases([PQ_SYNC_COMMITTEE])
@with_presets([MINIMAL], reason="too slow")
@spec_state_test
def test_invalid_light_client_update_proof_does_not_match_bits(spec, state):
    store, update, _, _, _ = setup_light_client_update(spec, state)
    sync_committee = store.current_sync_committee
    unique_pubkeys = get_unique_pubkeys(sync_committee)
    update.sync_aggregate.sync_committee_bits = get_bits_for_pubkeys(
        spec, sync_committee, unique_pubkeys[1:]
    )
    yield "store", store
    yield "update", update

    expect_assertion_error(
        lambda: spec.validate_light_client_update(
            store, update, state.slot, state.genesis_validators_root
        )
    )


@with_phases([PQ_SYNC_COMMITTEE])
@with_presets([MINIMAL], reason="too slow")
@spec_state_test
def test_invalid_light_client_update_duplicate_seats_inconsistent(spec, state):
    store, update, _, _, _ = setup_light_client_update(spec, state)
    pubkeys = list(store.current_sync_committee.pubkeys)
    pubkeys[1] = pubkeys[0]
    store.current_sync_committee = spec.SyncCommittee(
        pubkeys=spec.SyncCommitteePubkeys(data=pubkeys)
    )
    update.sync_aggregate.sync_committee_bits[1] = False
    yield "store", store
    yield "update", update

    expect_assertion_error(
        lambda: spec.validate_light_client_update(
            store, update, state.slot, state.genesis_validators_root
        )
    )


def get_proposer_header_proofs(spec, anchor_state, signed_block):
    """
    The data that a full node serves for following ``signed_block`` from an
    anchor block whose post-state is ``anchor_state``.
    """
    block = signed_block.message
    signed_header = spec.SignedBeaconBlockHeader(
        message=spec.BeaconBlockHeader(
            slot=block.slot,
            proposer_index=block.proposer_index,
            parent_root=block.parent_root,
            state_root=block.state_root,
            body_root=spec.hash_tree_root(block.body),
        ),
        signature=signed_block.signature,
    )
    anchor_epoch = spec.compute_epoch_at_slot(anchor_state.slot)
    offset = block.slot - spec.compute_start_slot_at_epoch(anchor_epoch)
    lookahead_gindex = spec.get_generalized_index(spec.BeaconState, "proposer_lookahead", offset)
    first = offset - offset % 4
    chunk = b"".join(
        spec.uint_to_bytes(anchor_state.proposer_lookahead[i]) for i in range(first, first + 4)
    )
    pubkey_gindex = spec.get_generalized_index(
        spec.BeaconState, "validators", block.proposer_index, "pubkey"
    )
    return (
        signed_header,
        spec.Bytes32(chunk),
        spec.compute_merkle_proof(anchor_state, lookahead_gindex),
        anchor_state.validators[block.proposer_index].pubkey,
        spec.compute_merkle_proof(anchor_state, pubkey_gindex),
    )


@with_phases([PQ_SYNC_COMMITTEE])
@with_presets([MINIMAL], reason="too slow")
@spec_state_test
def test_proposer_signed_header(spec, state):
    _, update, attested_state, _, signed_block = setup_light_client_update(spec, state)
    anchor = update.attested_header
    signed_header, chunk, chunk_branch, pubkey, pubkey_branch = get_proposer_header_proofs(
        spec, attested_state, signed_block
    )
    yield "anchor", anchor
    yield "signed_header", signed_header

    assert spec.is_valid_proposer_signed_header(
        anchor,
        signed_header,
        chunk,
        chunk_branch,
        pubkey,
        pubkey_branch,
        state.genesis_validators_root,
    )

    # A header that the proposer did not sign
    tampered = signed_header.copy()
    tampered.message.state_root = spec.Root(b"\x12" * 32)
    assert not spec.is_valid_proposer_signed_header(
        anchor, tampered, chunk, chunk_branch, pubkey, pubkey_branch, state.genesis_validators_root
    )

    # A header claiming another proposer
    wrong_proposer = signed_header.copy()
    wrong_proposer.message.proposer_index = (signed_header.message.proposer_index + 1) % len(
        state.validators
    )
    assert not spec.is_valid_proposer_signed_header(
        anchor,
        wrong_proposer,
        chunk,
        chunk_branch,
        pubkey,
        pubkey_branch,
        state.genesis_validators_root,
    )

    # The public key of another validator
    other_index = (signed_header.message.proposer_index + 1) % len(state.validators)
    assert not spec.is_valid_proposer_signed_header(
        anchor,
        signed_header,
        chunk,
        chunk_branch,
        attested_state.validators[other_index].pubkey,
        pubkey_branch,
        state.genesis_validators_root,
    )
