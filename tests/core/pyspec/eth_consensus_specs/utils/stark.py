"""
A reference stand-in for STARK proofs of XMSS signatures.
"""

from eth_consensus_specs.utils import xmss

STUB_PROOF = b""


def ProveAggregates(statements, signatures):
    """
    Prove ``signatures``, for each of ``statements`` the signatures of its
    public keys in order, by concatenation, a stand-in for a STARK. When XMSS is
    inactive, a stub proof is returned.
    """
    if not xmss.xmss_active:
        return STUB_PROOF
    assert len(statements) == len(signatures)
    for statement, statement_signatures in zip(statements, signatures, strict=True):
        assert len(statement.pubkeys) == len(statement_signatures)
    return b"".join(
        bytes(signature)
        for statement_signatures in signatures
        for signature in statement_signatures
    )


def MergeProofs(proofs):
    """
    Merge ``proofs`` of lists of statements into one proof of their
    concatenation, by concatenation. When XMSS is inactive, a stub proof is
    returned.
    """
    if not xmss.xmss_active:
        return STUB_PROOF
    return b"".join(bytes(proof) for proof in proofs)


def MergeAggregates(statements, proofs):
    """
    Merge ``proofs``, each a proof of the statement at the same position in
    ``statements``, into one proof of the statement whose message is their
    shared message and whose public keys are the union of theirs, sorted by
    their bytes. Each signature is taken from the proof that holds it, a
    stand-in for a recursive STARK. When XMSS is inactive, a stub proof is
    returned.
    """
    if not xmss.xmss_active:
        return STUB_PROOF
    assert len(statements) == len(proofs)
    assert len({bytes(statement.message) for statement in statements}) <= 1
    signatures = {}
    for statement, proof in zip(statements, proofs, strict=True):
        proof = bytes(proof)
        assert len(proof) == len(statement.pubkeys) * xmss.SIGNATURE_SIZE
        for index, pubkey in enumerate(statement.pubkeys):
            offset = index * xmss.SIGNATURE_SIZE
            signatures[bytes(pubkey)] = proof[offset : offset + xmss.SIGNATURE_SIZE]
    return b"".join(signatures[pubkey] for pubkey in sorted(signatures))


def VerifyAggregates(statements, proof):
    """
    Check that ``proof`` holds, for each of ``statements`` in turn and each of
    its public keys in order, a signature that ``xmss.Verify`` accepts. When
    XMSS is inactive, every proof is accepted.
    """
    if not xmss.xmss_active:
        return True
    proof = bytes(proof)
    offset = 0
    for statement in statements:
        for pubkey in statement.pubkeys:
            signature = proof[offset : offset + xmss.SIGNATURE_SIZE]
            if len(signature) != xmss.SIGNATURE_SIZE:
                return False
            if not xmss.Verify(pubkey, statement.message, signature):
                return False
            offset += xmss.SIGNATURE_SIZE
    return offset == len(proof)
