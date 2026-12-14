from pysetup.constants import PQ_SYNC_COMMITTEE

from .base import BaseSpecBuilder


class PQSyncCommitteeSpecBuilder(BaseSpecBuilder):
    fork: str = PQ_SYNC_COMMITTEE

    @classmethod
    def imports(cls, preset_name: str):
        return f"""
from eth_consensus_specs.pq import {preset_name} as pq
"""

    @classmethod
    def deprecate_functions(cls) -> set[str]:
        return {
            "compute_builder_pending_payments",
            "compute_builder_pending_withdrawals",
            "compute_builders",
            "compute_pending_deposits",
            "compute_validators",
            "get_builder_pq_registrations",
            "get_validator_pq_registrations",
            "upgrade_to_pq",
        }

    @classmethod
    def reintroduce_constants(cls) -> set[str]:
        return {
            "CURRENT_SYNC_COMMITTEE_GINDEX_GLOAS",
            "DOMAIN_SYNC_COMMITTEE",
            "MAX_REQUEST_LIGHT_CLIENT_UPDATES",
            "NEXT_SYNC_COMMITTEE_GINDEX_GLOAS",
            "SYNC_COMMITTEE_SUBNET_COUNT",
        }

    @classmethod
    def reintroduce_presets(cls) -> set[str]:
        return {
            "EPOCHS_PER_SYNC_COMMITTEE_PERIOD",
            "MIN_SYNC_COMMITTEE_PARTICIPANTS",
            "SYNC_COMMITTEE_SIZE",
            "UPDATE_TIMEOUT",
        }

    @classmethod
    def reintroduce_config_vars(cls) -> set[str]:
        return {
            "CONTRIBUTION_DUE_BPS_GLOAS",
            "SYNC_MESSAGE_DUE_BPS_GLOAS",
        }

    @classmethod
    def reintroduce_containers(cls) -> set[str]:
        return {
            "CurrentSyncCommitteeBranch",
            "ExecutionBranch",
            "FinalityBranch",
            "LightClientBootstrap",
            "LightClientFinalityUpdate",
            "LightClientHeader",
            "LightClientOptimisticUpdate",
            "LightClientStore",
            "LightClientUpdate",
            "LightClientUpdates",
            "NextSyncCommitteeBranch",
            "SyncAggregate",
            "SyncCommittee",
            "SyncCommitteeBits",
            "SyncCommitteeContribution",
            "SyncCommitteeMessage",
            "SyncCommitteePubkeys",
            "SyncSubcommitteeBits",
        }

    @classmethod
    def reintroduce_functions(cls) -> set[str]:
        return {
            "apply_light_client_update",
            "block_to_light_client_header",
            "compute_subnets_for_sync_committee",
            "compute_sync_committee_period",
            "compute_sync_committee_period_at_slot",
            "create_light_client_bootstrap",
            "create_light_client_finality_update",
            "create_light_client_optimistic_update",
            "create_light_client_update",
            "current_sync_committee_gindex_at_slot",
            "finalized_root_gindex_at_slot",
            "get_contribution_due_ms",
            "get_next_sync_committee",
            "get_next_sync_committee_indices",
            "get_safety_threshold",
            "get_sync_committee_message",
            "get_sync_message_due_ms",
            "get_sync_subcommittee_pubkeys",
            "initialize_light_client_store",
            "is_assigned_to_sync_committee",
            "is_better_update",
            "is_finality_update",
            "is_next_sync_committee_known",
            "is_sync_committee_update",
            "is_valid_light_client_header",
            "next_sync_committee_gindex_at_slot",
            "process_light_client_finality_update",
            "process_light_client_optimistic_update",
            "process_light_client_store_force_update",
            "process_light_client_update",
            "process_sync_aggregate",
            "process_sync_committee_contributions",
            "process_sync_committee_updates",
            "validate_light_client_update",
            "validate_sync_committee_message_gossip",
        }
