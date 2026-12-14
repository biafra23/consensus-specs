from collections import Counter

from eth_consensus_specs.test.context import expect_assertion_error
from eth_consensus_specs.test.helpers.keys import pubkey_to_privkey
from eth_consensus_specs.test.helpers.signatures import XMSS_TEST_LEAF_INDEX


def get_sync_committee_message_root(spec, state, slot=None, block_root=None):
    """
    The signing root that the sync committee signs for a block at ``slot``, by
    default the current slot of ``state``: the block root of the previous slot.
    """
    if slot is None:
        slot = state.slot
    previous_slot = spec.saturating_sub(slot, 1)
    if block_root is None:
        block_root = spec.get_block_root_at_slot(state, previous_slot)
    domain = spec.get_domain(
        state, spec.DOMAIN_SYNC_COMMITTEE, spec.compute_epoch_at_slot(previous_slot)
    )
    return spec.compute_signing_root(block_root, domain)


def get_bits_for_pubkeys(spec, sync_committee, participant_pubkeys):
    """
    The bits of ``sync_committee`` where every seat of a participating public key
    is set.
    """
    participants = {bytes(pubkey) for pubkey in participant_pubkeys}
    return spec.SyncCommitteeBits(
        data=[bytes(pubkey) in participants for pubkey in sync_committee.pubkeys]
    )


def sign_sync_aggregate(spec, sync_committee, bits, message, signers=None):
    """
    The proof of the signatures of ``message`` by the public keys of the set
    ``bits``. If ``signers`` is given, only those public keys sign, and the
    others are left out of the proof.
    """
    statement = spec.get_sync_aggregate_statement(sync_committee, bits, message)
    if len(statement.pubkeys) == 0:
        return spec.AttestationProof()
    pubkeys = statement.pubkeys
    if signers is not None:
        signers = {bytes(pubkey) for pubkey in signers}
        pubkeys = [pubkey for pubkey in pubkeys if bytes(pubkey) in signers]
        statement = spec.XMSSAggregateStatement(pubkeys=pubkeys, message=message)
    signatures = [
        spec.xmss_sign(pubkey_to_privkey[bytes(pubkey)], XMSS_TEST_LEAF_INDEX, message)
        for pubkey in pubkeys
    ]
    return spec.stark_prove_aggregates([statement], [signatures])


def build_sync_aggregate(spec, state, participant_pubkeys=None, sync_committee=None, message=None):
    """
    A valid sync aggregate for a block at the current slot of ``state``, with
    the seats of ``participant_pubkeys`` set, by default all seats.
    """
    if sync_committee is None:
        sync_committee = state.current_sync_committee
    if participant_pubkeys is None:
        participant_pubkeys = list(sync_committee.pubkeys)
    if message is None:
        message = get_sync_committee_message_root(spec, state)
    bits = get_bits_for_pubkeys(spec, sync_committee, participant_pubkeys)
    return spec.SyncAggregate(
        sync_committee_bits=bits,
        sync_committee_proof=sign_sync_aggregate(spec, sync_committee, bits, message),
    )


def get_committee_indices(spec, state):
    """
    The validator index of each seat of the current sync committee.
    """
    index_of = {bytes(validator.pubkey): index for index, validator in enumerate(state.validators)}
    return [index_of[bytes(pubkey)] for pubkey in state.current_sync_committee.pubkeys]


def get_participant_reward(spec, state):
    """
    The reward of one participating seat at a cadence slot: Altair's reward for
    one slot, multiplied by ``SYNC_AGGREGATE_CADENCE``.
    """
    total_active_increments = (
        spec.get_total_active_balance(state) // spec.EFFECTIVE_BALANCE_INCREMENT
    )
    total_base_rewards = spec.get_base_reward_per_increment(state) * total_active_increments
    max_participant_rewards = (
        total_base_rewards
        * spec.SYNC_REWARD_WEIGHT
        // spec.WEIGHT_DENOMINATOR
        // spec.Uint64(spec.SLOTS_PER_EPOCH)
    )
    altair_reward = max_participant_rewards // spec.SYNC_COMMITTEE_SIZE
    return altair_reward * spec.config.SYNC_AGGREGATE_CADENCE


def get_expected_balances(spec, state, bits):
    """
    The balances after ``process_sync_aggregate`` with ``bits`` at a cadence
    slot, computed seat by seat.
    """
    participant_reward = get_participant_reward(spec, state)
    proposer_reward = (
        participant_reward
        * spec.PROPOSER_WEIGHT
        // (spec.WEIGHT_DENOMINATOR - spec.PROPOSER_WEIGHT)
    )
    committee_indices = get_committee_indices(spec, state)
    rewarded = Counter(index for index, bit in zip(committee_indices, bits, strict=True) if bit)
    penalized = Counter(
        index for index, bit in zip(committee_indices, bits, strict=True) if not bit
    )
    proposer_index = spec.get_beacon_proposer_index(state)
    balances = [int(balance) for balance in state.balances]
    for index in range(len(balances)):
        balances[index] += participant_reward * rewarded[index]
        balances[index] = max(0, balances[index] - participant_reward * penalized[index])
    balances[proposer_index] += proposer_reward * sum(rewarded.values())
    return balances


def run_sync_aggregate_processing(spec, state, sync_aggregate, valid=True):
    """
    Run ``process_sync_aggregate``, yielding:
      - pre-state ('pre')
      - sync_aggregate ('sync_aggregate')
      - post-state ('post').
    If ``valid == False``, run expecting ``AssertionError``.
    """
    yield "pre", state
    yield "sync_aggregate", sync_aggregate

    if not valid:
        expect_assertion_error(lambda: spec.process_sync_aggregate(state, sync_aggregate))
        yield "post", None
        return

    spec.process_sync_aggregate(state, sync_aggregate)
    yield "post", state
