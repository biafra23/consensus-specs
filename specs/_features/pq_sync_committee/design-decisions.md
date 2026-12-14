# PQ Sync Committee -- Design Decisions and Open Questions

*Note*: This document is informative. It lists the choices made in this feature,
why, and what is left open. It is written for review.

## Decisions

01. **Keep the Altair committee.** 512 seats, one committee per period of 256
    epochs, selected with `get_next_sync_committee_indices` of Gloas: by
    effective balance, with repetition. Light client logic built for Altair,
    such as the period handling and the 2/3 threshold, carries over unchanged.

02. **Several seats per validator.** With EIP-7251 a validator can have up to
    2,048 ETH of effective balance, and the selection is by balance with
    repetition, so one validator may hold several seats. It signs once, with one
    XMSS leaf, for all its seats.

03. **No aggregate public key.** XMSS public keys do not aggregate, so
    `SyncCommittee` loses `aggregate_pubkey`. The committee's root changes, and
    the generalized indices of the committees in `BeaconState` do not: the
    committee fields take back the field indices they had before PQ, as
    `sync_aggregate` does in `BeaconBlockBody`. The Gloas generalized index
    constants hold again, which keeps light client proofs as they were.

04. **One STARK statement per sync aggregate.** The statement is the sorted,
    de-duplicated set of participating public keys, sorted by their bytes (the
    order of leanVM), with the signing root of the previous slot's block root
    under `DOMAIN_SYNC_COMMITTEE`, 36 bytes as `compute_signing_root` of PQ
    returns. The proof is an `AttestationProof`, bounded by
    `MAX_STARK_PROOF_SIZE`. It is a separate proof from the block's attestation
    `proof`.

05. **Duplicate-seat rule.** All seats held by the same public key must carry
    the same bit, otherwise the block is invalid. The statement holds each key
    once, so bits that disagree would make the bits count seats that the proof
    does not cover, or leave out seats it does. Participation, rewards and
    penalties are counted in seats, as in Altair.

06. **Signing cadence `SYNC_AGGREGATE_CADENCE` (K).** A configuration value, 32
    on mainnet and 8 on minimal. It must be one of 1, 8 and 32, and must divide
    `SLOTS_PER_EPOCH * EPOCHS_PER_SYNC_COMMITTEE_PERIOD`. Only a block at a slot
    that is a multiple of K carries a non-empty aggregate; any other block must
    carry an aggregate with no bits set and an empty proof. The committee signs
    during slot `s - 1` for a cadence slot `s`, the root of the block at
    `s - 1`, as in Altair, and the committee is that of the period of `s`.

07. **Rewards paid for K slots.** At a cadence slot, each seat is paid Altair's
    per-slot reward times K, and penalized as much if it did not participate.
    The proposer is paid as in Altair, for each participating seat, which also
    scales with K. At full participation, issuance to the sync committee equals
    Altair's. Nothing is paid or penalized at other slots.

08. **`SYNC_REWARD_WEIGHT` stays at 2 out of 64, as a ceiling.** PQ left this
    weight unused. Keeping its Altair value is an upper bound, not a calibrated
    value: with the cadence, members sign 1/K as often, consume 1/K of the
    leaves and the network carries 1/K of the aggregates. The weight should be
    revisited.

09. **Unpaid aggregators.** There is no aggregator selection, no selection proof
    and no `ContributionAndProof`. Any node can prove the messages of a subnet
    and publish a `SyncCommitteeContribution` on the global
    `sync_committee_contribution` topic. Aggregating is not rewarded.

10. **Merging partial proofs.** The proposer merges one contribution per subnet
    into the single statement of decision 4, with `stark_merge_aggregates`. PQ's
    `stark_merge_proofs` returns a proof of the concatenation of its inputs'
    statements, which would give one statement per subnet. With leanVM both are
    the same recursion, verifying the input proofs, with a different output
    statement. The pyspec stand-in rebuilds the proof from the signatures that
    the input proofs hold.

11. **Fork.** `upgrade_to_pq_sync_committee` keeps every field of the PQ state
    and, as Altair did, computes the committee at the fork and assigns it as
    both the current and the next committee.

12. **Light client protocol from the fork on.** PQ removed light client data, so
    it exists again only from `PQ_SYNC_COMMITTEE_FORK_EPOCH`. An update must
    have its `signature_slot` at a cadence slot, its proof is checked against
    the statement of decision 4 with `stark_verify_aggregates`, and the
    duplicate-seat rule applies. The 2/3 threshold is counted in seats:
    `sum(bits) * 3 >= SYNC_COMMITTEE_SIZE * 2`, as in Altair, in
    `process_light_client_update`. Validation itself only requires
    `MIN_SYNC_COMMITTEE_PARTICIPANTS`.

13. **Following the head with proposer signatures (informative).** Between
    cadence slots, a light client can check headers signed by their proposers:
    the proposer index from `proposer_lookahead` in the state of a
    committee-verified anchor, the proposer's XMSS public key from `validators`
    in the same state, both with Merkle branches, and the XMSS signature over
    the header with `DOMAIN_BEACON_PROPOSER`. These heads are unconfirmed until
    a committee update. Two such headers for the same slot and proposer show an
    equivocation. This adds no slashing condition.

14. **Slashing is out of scope.** As in Altair, sync committee messages are not
    slashable, and this feature adds no slashing condition, for messages or for
    reused XMSS leaves.

15. **Tooling.** `pysetup` gains `reintroduce_*` hooks, so that a fork can bring
    back definitions that an earlier fork deprecated, and types that the
    previous fork deprecated are declared again rather than aliased to its
    module. The fork runs in pytest only when selected with
    `--fork=pq_sync_committee`.

## Open questions

01. **The value of K.** 32 keeps a member's leaf usage at that of its
    attestations, and carries one proof per mainnet epoch; 8 gives light clients
    a committee-signed head every 8 slots at 4 times the cost; 1 is Altair's
    latency at 32 times the leaves and proofs. The right value depends on leanVM
    proving and verification times, and on how much light clients rely on
    proposer-following between updates.

02. **Missed cadence blocks.** If the block at a cadence slot is missed, its K
    slots of rewards and penalties are not applied, and light clients get no
    committee-signed head for 2K slots. Should the next block be allowed to
    carry the aggregate, or should rewards carry over?

03. **Penalty concentration.** A member who misses one cadence slot loses K
    slots of rewards at once. Over a period this is the same expected value as
    Altair, but with more variance.

04. **Reward weight.** See decision 8: 2/64 is a ceiling. A lower weight would
    free issuance; a higher one is hard to justify for one signature per K
    slots.

05. **Aggregator incentives and spam.** Aggregators are unpaid. Contributions
    are unsigned, so gossip relies on the superset rule to ignore redundant ones
    before an expensive STARK verification. Is a cheap admission check needed,
    such as requiring the aggregator to be a member of the subcommittee and to
    sign the contribution?

06. **Proof size and bandwidth.** A full aggregate proof is expected to be about
    240 KB. On mainnet with K = 32 that is about 7.5 KB per slot on average, in
    bursts of 240 KB per block at cadence slots, plus up to
    `SYNC_COMMITTEE_SUBNET_COUNT` contributions of similar size per cadence
    slot. Light client updates carry the same proof, so a
    `LightClientUpdatesByRange` response of 128 updates is about 30 MB.

07. **Proving time budget.** Messages are due at 25% of the slot before the
    cadence slot and contributions at 50%, leaving about 3 seconds to prove a
    subnet of 128 seats, and the rest of the slot for the proposer to merge four
    proofs. These budgets need to be checked against leanVM.

08. **One proof per block.** The sync aggregate could be merged into the block's
    attestation `proof`, with one more statement, to verify one STARK per block
    instead of two. That would tie light client updates to the attestation
    proof.

09. **Per-subnet statements.** Using one statement per subnet would let the
    proposer use `stark_merge_proofs` as is, at the cost of a longer statement
    list and of proving a key with seats in several subnets once per subnet.

10. **2/3 as a validation rule.** Light clients only apply updates with 2/3 of
    the seats, as in Altair. Should an update below 2/3 be rejected outright,
    given that updates are rarer and larger?

11. **XMSS leaf usage.** With K = 32 a member signs 256 messages per period, as
    many as its attestations. Whether this matters depends on the leaf budget
    and key management of validator clients.
