from scripts.verify_ecosystem_release_lock import pr_base_projection_is_locked, sha256


def test_pr_base_projection_accepts_exact_lock_pinned_base() -> None:
    base_index = b"index: base\n"
    base_contract = b'{"schema":"collection_service_identity_contract_v1"}\n'
    index_sha = sha256(base_index)
    contract_sha = sha256(base_contract)

    assert pr_base_projection_is_locked(
        "d" * 40,
        collection_commit="a" * 40,
        projection_ref="a" * 40,
        contract_ref="a" * 40,
        locked_index_sha=index_sha,
        lock_projection_sha=index_sha,
        contract_sha=contract_sha,
        lock_contract_sha=contract_sha,
        pinned_base_index_bytes=base_index,
        pinned_base_contract_bytes=base_contract,
    )


def test_pr_base_projection_rejects_changed_base_index() -> None:
    base_index = b"index: base\n"
    base_contract = b'{"schema":"collection_service_identity_contract_v1"}\n'
    index_sha = sha256(base_index)
    contract_sha = sha256(base_contract)

    assert not pr_base_projection_is_locked(
        "d" * 40,
        collection_commit="a" * 40,
        projection_ref="a" * 40,
        contract_ref="a" * 40,
        locked_index_sha=index_sha,
        lock_projection_sha=index_sha,
        contract_sha=contract_sha,
        lock_contract_sha=contract_sha,
        pinned_base_index_bytes=b"index: changed\n",
        pinned_base_contract_bytes=base_contract,
    )


def test_pr_base_projection_rejects_changed_base_contract() -> None:
    base_index = b"index: base\n"
    base_contract = b'{"schema":"collection_service_identity_contract_v1"}\n'
    index_sha = sha256(base_index)
    contract_sha = sha256(base_contract)

    assert not pr_base_projection_is_locked(
        "d" * 40,
        collection_commit="a" * 40,
        projection_ref="a" * 40,
        contract_ref="a" * 40,
        locked_index_sha=index_sha,
        lock_projection_sha=index_sha,
        contract_sha=contract_sha,
        lock_contract_sha=contract_sha,
        pinned_base_index_bytes=base_index,
        pinned_base_contract_bytes=b'{"schema":"changed"}\n',
    )


def test_pr_base_projection_requires_immutable_base_sha() -> None:
    base_index = b"index: base\n"
    base_contract = b'{"schema":"collection_service_identity_contract_v1"}\n'
    index_sha = sha256(base_index)
    contract_sha = sha256(base_contract)

    assert not pr_base_projection_is_locked(
        "main",
        collection_commit="a" * 40,
        projection_ref="a" * 40,
        contract_ref="a" * 40,
        locked_index_sha=index_sha,
        lock_projection_sha=index_sha,
        contract_sha=contract_sha,
        lock_contract_sha=contract_sha,
        pinned_base_index_bytes=base_index,
        pinned_base_contract_bytes=base_contract,
    )
