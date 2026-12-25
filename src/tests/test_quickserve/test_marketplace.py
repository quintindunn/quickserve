"""
Tests the QuickServe marketplace.

Author: Quintin Dunn
Date: 12/25/2026
"""

import hashlib
import unittest

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, MagicMock, patch

from QuickServe.FileSystem.path_resolver import Workspace
from QuickServe.Marketplace.exceptions import (
    HashMisMatchException,
    InvalidManifestException,
    InvalidQuickserveModule,
    ModuleHasSymLink,
)
from QuickServe.Marketplace.marketplace import Manifest, Marketplace


class TestManifest(unittest.IsolatedAsyncioTestCase):
    """
    Tests the marketplace manifest.
    """

    async def test_load_manifest(self):
        """
        Tests loading a manifest from its URL.
        """

        response = MagicMock()
        response.json.return_value = {"test-module": {"meta": {"version": "1.0"}}}

        with patch(
            "QuickServe.Marketplace.marketplace.requests.get", return_value=response
        ) as get:
            manifest = Manifest("https://example.test/manifest.json")
            result = await manifest.get_manifest()

        self.assertEqual(result, {"test-module": {"meta": {"version": "1.0"}}})
        get.assert_called_once_with("https://example.test/manifest.json")
        response.raise_for_status.assert_called_once_with()

    async def test_get_manifest_only_loads_once(self):
        """
        Tests that the manifest is cached after the first request.
        """

        response = MagicMock()
        response.json.return_value = {"test-module": {}}

        with patch(
            "QuickServe.Marketplace.marketplace.requests.get", return_value=response
        ) as get:
            manifest = Manifest("https://example.test/manifest.json")
            first = await manifest.get_manifest()
            second = await manifest.get_manifest()

        self.assertIs(first, second)
        get.assert_called_once_with("https://example.test/manifest.json")

    async def test_get_module_manifest_requires_module(self):
        """
        Tests that an unknown module cannot be read from the manifest.
        """

        manifest = Manifest("https://example.test/manifest.json")
        manifest._manifest = {"known-module": {}}

        with self.assertRaises(KeyError):
            await manifest.get_module_manifest("unknown-module")

    async def test_get_module_meta_requires_meta_section(self):
        """
        Tests that a module listing must have a meta section.
        """

        manifest = Manifest("https://example.test/manifest.json")
        manifest._manifest = {"test-module": {}}

        with self.assertRaises(InvalidManifestException):
            await manifest.get_module_meta("test-module")


class TestMarketplace(unittest.IsolatedAsyncioTestCase):
    """
    Tests marketplace module management.
    """

    def setUp(self):
        self.cwd = TemporaryDirectory()
        self.workspace = Workspace(Path(self.cwd.name) / "workspace")
        self.marketplace = Marketplace(
            workspace=self.workspace,
            manifest_default_url="https://example.test/default.json",
            manifest_dev_url="https://example.test/dev.json",
        )

    def tearDown(self):
        self.cwd.cleanup()

    def _write_module(self, root: Path):
        module_root = root / "module"
        module_root.mkdir(parents=True)
        (root / "quickservemodule.toml").write_text(
            '[module]\nname = "test-module"\nroot = "module"\nversion = "1.0.0"\n'
        )
        (module_root / "module.py").write_text("VALUE = 'test'\n")
        return module_root

    def _get_hash(self, root: Path):
        toml_path = root / "quickservemodule.toml"
        module_root = root / "module"
        hasher = hashlib.sha256()

        with toml_path.open("rb") as file:
            content = hashlib.file_digest(file, "sha256").digest()
            hasher.update(b"F")
            hasher.update(len(content).to_bytes(8, "big"))
            hasher.update(content)

        for path in sorted(module_root.rglob("*")):
            relative = path.relative_to(module_root).as_posix().encode("utf-8")

            if path.is_file():
                entry_type = b"F"
                with path.open("rb") as file:
                    content = hashlib.file_digest(file, "sha256").digest()
            else:
                entry_type = b"D"
                content = b""

            hasher.update(entry_type)
            hasher.update(len(relative).to_bytes(8, "big"))
            hasher.update(relative)
            hasher.update(len(content).to_bytes(8, "big"))
            hasher.update(content)

        return hasher.hexdigest()

    async def test_marketplace_uses_manifest_url_for_default_and_dev_modes(self):
        """
        Tests selecting the correct manifest URL for each marketplace mode.
        """

        default = Marketplace(
            workspace=self.workspace,
            mode="default",
            manifest_default_url="https://example.test/default.json",
            manifest_dev_url="https://example.test/dev.json",
        )
        dev = Marketplace(
            workspace=self.workspace,
            mode="dev",
            manifest_default_url="https://example.test/default.json",
            manifest_dev_url="https://example.test/dev.json",
        )

        self.assertEqual(
            default.manifest.manifest_url, "https://example.test/default.json"
        )
        self.assertEqual(dev.manifest.manifest_url, "https://example.test/dev.json")

    async def test_module_context_helpers_read_manifest_metadata(self):
        """
        Tests reading repository, commit, hash, and module context values.
        """

        self.marketplace.manifest._manifest = {
            "test-module": {
                "meta": {
                    "repository_url": "https://example.test/repository.git",
                    "commit": "abc123",
                    "sha256": "expected-hash",
                },
                "marketplace": {"description": "A test module"},
            },
            "test-module2": {
                "meta": {
                    "repository_url": "https://example.test/repository2.git",
                    "commit": "abc1234",
                    "sha256": "expected-hash2",
                },
                "marketplace": {"description": "A test module2"},
            },
        }

        self.assertEqual(
            await self.marketplace._get_module_repo_from_name("test-module"),
            "https://example.test/repository.git",
        )
        self.assertEqual(
            await self.marketplace._get_module_commit_from_name("test-module"),
            "abc123",
        )
        self.assertEqual(
            await self.marketplace._get_module_expected_hash("test-module"),
            "expected-hash",
        )
        self.assertEqual(
            await self.marketplace.get_module_page_context("test-module"),
            {"description": "A test module"},
        )

    async def test_exists_and_get_marketplace_listings_context(self):
        """
        Tests checking module existence and building listing context.
        """

        self.marketplace.manifest._manifest = {
            "first-module": {"marketplace": {"description": "First"}},
            "second-module": {"marketplace": {"description": "Second"}},
        }

        self.assertTrue(await self.marketplace.exists("first-module"))
        self.assertFalse(await self.marketplace.exists("missing-module"))
        self.assertEqual(
            await self.marketplace.get_marketplace_listings_context(),
            [
                {"name": "first-module", "marketplace": {"description": "First"}},
                {"name": "second-module", "marketplace": {"description": "Second"}},
            ],
        )

    async def test_get_module_page_context_requires_marketplace_section(self):
        """
        Tests that a module listing must have marketplace context.
        """

        self.marketplace.manifest._manifest = {"test-module": {}}

        with self.assertRaises(InvalidManifestException):
            await self.marketplace.get_module_page_context("test-module")

    async def test_get_marketplace_listings_context_requires_marketplace_section(self):
        """
        Tests that every marketplace listing has marketplace context.
        """

        self.marketplace.manifest._manifest = {
            "test-module": {},
        }

        with self.assertRaises(InvalidManifestException):
            await self.marketplace.get_marketplace_listings_context()

    async def test_clone_module_returns_cloned_repository(self):
        """
        Tests cloning a module into the workspace temporary directory.
        """

        clone_folder = Path(self.cwd.name) / "clone-temp"
        clone_folder.mkdir()

        with (
            patch("QuickServe.Marketplace.marketplace.GitContext") as git_context,
            patch("QuickServe.Marketplace.marketplace.uuid.uuid4") as uuid4,
        ):
            uuid4.return_value.hex = "clone-name"

            async def clone(repository_url, output_name):
                (clone_folder / output_name).mkdir()

            git_context.return_value.clone = AsyncMock(side_effect=clone)
            with patch.object(
                self.workspace, "get_temp_folder", return_value=clone_folder
            ):
                result = await self.marketplace._clone_module(
                    "https://example.test/repository.git"
                )

        self.assertEqual(result, clone_folder / "clone-name")
        git_context.assert_called_once_with(cwd=clone_folder)
        git_context.return_value.clone.assert_awaited_once_with(
            repository_url="https://example.test/repository.git",
            output_name="clone-name",
        )

    async def test_clone_module_requires_clone_output(self):
        """
        Tests that a missing clone output raises an error.
        """

        with (
            patch("QuickServe.Marketplace.marketplace.GitContext") as git_context,
            patch("QuickServe.Marketplace.marketplace.uuid.uuid4") as uuid4,
        ):
            uuid4.return_value.hex = "missing-clone"
            git_context.return_value.clone = AsyncMock()

            with patch.object(
                self.workspace,
                "get_temp_folder",
                return_value=Path(self.cwd.name) / "clone-temp",
            ):
                with self.assertRaises(FileNotFoundError):
                    await self.marketplace._clone_module(
                        "https://example.test/repository.git"
                    )

    async def test_check_hash_accepts_expected_module_hash(self):
        """
        Tests that a module with the expected hash is accepted.
        """

        root = Path(self.cwd.name) / "module-repository"
        self._write_module(root)
        expected_hash = self._get_hash(root)
        self.marketplace._get_module_expected_hash = AsyncMock(
            return_value=expected_hash
        )

        await self.marketplace._check_hash(root, "test-module")

        self.marketplace._get_module_expected_hash.assert_awaited_once_with(
            module_name="test-module"
        )

    async def test_check_hash_rejects_missing_toml(self):
        """
        Tests that a repository without a quickservemodule.toml is rejected.
        """

        root = Path(self.cwd.name) / "module-repository"
        root.mkdir()

        with self.assertRaises(InvalidQuickserveModule):
            await self.marketplace._check_hash(root, "test-module")

    async def test_check_hash_rejects_missing_module_root(self):
        """
        Tests that a repository with a missing module root is rejected.
        """

        root = Path(self.cwd.name) / "module-repository"
        root.mkdir()
        (root / "quickservemodule.toml").write_text(
            '[module]\nname = "test-module"\nroot = "missing"\nversion = "1.0.0"\n'
        )

        with self.assertRaises(InvalidQuickserveModule):
            await self.marketplace._check_hash(root, "test-module")

    async def test_check_hash_rejects_symlink(self):
        """
        Tests that module symlinks are rejected before installation.
        """

        root = Path(self.cwd.name) / "module-repository"
        module_root = self._write_module(root)
        (module_root / "link").symlink_to(module_root / "module.py")

        with self.assertRaises(ModuleHasSymLink):
            await self.marketplace._check_hash(root, "test-module")

    async def test_check_hash_rejects_hash_mismatch(self):
        """
        Tests that a repository with an unexpected hash is rejected.
        """

        root = Path(self.cwd.name) / "module-repository"
        self._write_module(root)
        self.marketplace._get_module_expected_hash = AsyncMock(
            return_value="wrong-hash"
        )

        with self.assertRaises(HashMisMatchException):
            await self.marketplace._check_hash(root, "test-module")

    async def test_move_to_requirements_moves_module_into_workspace(self):
        """
        Tests moving a vendored module into the workspace module directory.
        """

        source = Path(self.cwd.name) / "source-module"
        source.mkdir()
        (source / "module.py").write_text("VALUE = 'test'\n")

        await self.marketplace._move_to_requirements(source, "test-module")

        destination = self.workspace.get_path("modules") / "test-module"
        self.assertFalse(source.exists())
        self.assertEqual((destination / "module.py").read_text(), "VALUE = 'test'\n")

    async def test_move_to_requirements_rejects_existing_module_without_overwrite(self):
        """
        Tests that an existing module is protected unless overwrite is enabled.
        """

        source = Path(self.cwd.name) / "source-module"
        source.mkdir()
        destination = self.workspace.get_path("modules") / "test-module"
        destination.mkdir(parents=True)

        with self.assertRaises(FileExistsError):
            await self.marketplace._move_to_requirements(source, "test-module")

        self.assertTrue(source.exists())

    async def test_move_to_requirements_overwrites_existing_module(self):
        """
        Tests replacing an existing module when overwrite is enabled.
        """

        source = Path(self.cwd.name) / "source-module"
        source.mkdir()
        (source / "new.py").write_text("VALUE = 'new'\n")
        destination = self.workspace.get_path("modules") / "test-module"
        destination.mkdir(parents=True)
        (destination / "old.py").write_text("VALUE = 'old'\n")

        await self.marketplace._move_to_requirements(
            source, "test-module", overwrite=True
        )

        self.assertFalse((destination / "old.py").exists())
        self.assertEqual((destination / "new.py").read_text(), "VALUE = 'new'\n")

    async def test_move_to_requirements_rejects_destination_path_traversal(self):
        """
        Tests that module names cannot move files outside the modules directory.
        """

        for module_name in ("../outside", str(Path(self.cwd.name) / "absolute")):
            source = Path(self.cwd.name) / f"source-{len(module_name)}"
            source.mkdir()

            with self.assertRaises((ValueError, InvalidQuickserveModule)):
                await self.marketplace._move_to_requirements(source, module_name)

            self.assertTrue(source.exists())

    async def test_install_module_cleans_working_directory_after_failure(self):
        """
        Tests that a failed installation does not leave its cloned repository behind.
        """

        working_dir = Path(self.cwd.name) / "working-module"
        working_dir.mkdir()
        self.marketplace._get_context_from_name = AsyncMock(
            return_value=("https://example.test/repository.git", "abc123")
        )
        self.marketplace._clone_module = AsyncMock(return_value=working_dir)
        self.marketplace._check_hash = AsyncMock(
            side_effect=HashMisMatchException("bad hash")
        )

        with self.assertRaises(HashMisMatchException):
            await self.marketplace.install_module("test-module")

        self.assertFalse(working_dir.exists())

    async def test_install_module_runs_installation_steps_in_order(self):
        """
        Tests the complete marketplace installation sequence.
        """

        working_dir = Path(self.cwd.name) / "working-module"
        module_root = working_dir / "module"
        calls = []

        self.marketplace._get_context_from_name = AsyncMock(
            side_effect=lambda module_name: calls.append(("context", module_name))
            or ("https://example.test/repository.git", "abc123")
        )
        self.marketplace._clone_module = AsyncMock(
            side_effect=lambda url: calls.append(("clone", url)) or working_dir
        )
        self.marketplace._check_hash = AsyncMock(
            side_effect=lambda root, module_name: calls.append(
                ("hash", root, module_name)
            )
        )
        self.marketplace._move_to_requirements = AsyncMock(
            side_effect=lambda module_root, module_name, overwrite: calls.append(
                ("move", module_root, module_name, overwrite)
            )
        )
        self.marketplace.get_module_page_context = AsyncMock(
            side_effect=lambda module_name: calls.append(("page", module_name))
        )

        git = MagicMock()
        git.checkout = AsyncMock(
            side_effect=lambda commit: calls.append(("checkout", commit))
        )

        with (
            patch("QuickServe.Marketplace.marketplace.GitContext", return_value=git),
            patch(
                "QuickServe.Marketplace.marketplace.vendor_module",
                new_callable=AsyncMock,
                return_value=module_root,
            ) as vendor,
        ):
            await self.marketplace.install_module(
                "test-module", overwrite_existing=True
            )

        self.assertEqual(
            calls,
            [
                ("context", "test-module"),
                ("clone", "https://example.test/repository.git"),
                ("checkout", "abc123"),
                ("hash", working_dir, "test-module"),
                ("move", module_root, "test-module", True),
                ("page", "test-module"),
            ],
        )
        vendor.assert_awaited_once_with(
            working_dir=working_dir, module_name="test-module"
        )
