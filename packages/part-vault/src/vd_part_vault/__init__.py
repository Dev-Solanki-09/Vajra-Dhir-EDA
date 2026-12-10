"""Canonical Verified Part Vault (DuckDB 256 MB read-only + atomic builder)."""

from .store import PartVault, PartVaultBuilder

__all__ = ["PartVault", "PartVaultBuilder"]
