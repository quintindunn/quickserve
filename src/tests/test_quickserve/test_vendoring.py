"""
Tests vendoring marketplace modules.

Author: Quintin Dunn
Date: 12/25/2026
"""

import builtins
import hashlib
import importlib
import importlib.metadata
import sys
import unittest

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, patch

from QuickServe.FileSystem.path_resolver import Workspace
from QuickServe.Marketplace.exceptions import (
    InvalidQuickserveModule,
    VendoringFailedException,
)
from QuickServe.Marketplace.vendoring import (
    QuickServeDistributionFinder,
    download_requirements,
    initialize_quickserve_importer,
    vendor_module,
)


class TestVendoring(unittest.IsolatedAsyncioTestCase):
    """
    Tests vendoring marketplace modules.
    """

    def setUp(self):
        self.cwd = TemporaryDirectory()
        self.workspace = Workspace(Path(self.cwd.name) / "workspace")
        self.original_import = builtins.__import__
        self.original_meta_path = sys.meta_path[:]
        self.original_modules = set(sys.modules)

    def tearDown(self):
        builtins.__import__ = self.original_import
        sys.meta_path[:] = self.original_meta_path

        for name in set(sys.modules) - self.original_modules:
            sys.modules.pop(name, None)

        self.cwd.cleanup()

    async def test_vendor_module_requires_quickservemodule_toml(self):
        """
        Tests that a module without a quickservemodule.toml is rejected.
        """

        with self.assertRaises(InvalidQuickserveModule):
            await vendor_module(self.workspace.root, "test-module")

    async def test_vendor_module_loads_toml_and_downloads_requirements(self):
        """
        Tests loading a module TOML and downloading its requirements.
        """

        module_dir = self.workspace.root / "module"
        module_dir.mkdir()
        (module_dir / "src").mkdir()
        (module_dir / "quickservemodule.toml").write_text(
            '[module]\nname = "test-module"\nroot = "src"\nversion = "1.0.0"\n\n'
            '[requirements]\nrequirements = ["example-package==1.2.3"]\n'
        )

        with patch(
            "QuickServe.Marketplace.vendoring.download_requirements",
            new_callable=AsyncMock,
        ) as download:
            result = await vendor_module(str(module_dir), "test-module")

        self.assertEqual(result, module_dir / "src")
        download.assert_awaited_once_with(
            working_dir=module_dir / "src",
            requirements=["example-package==1.2.3"],
            module_name="test-module",
        )

    async def test_vendor_module_rejects_module_root_outside_working_directory(self):
        """
        Tests that vendoring cannot install requirements outside the module directory.
        """

        module_dir = self.workspace.root / "module"
        module_dir.mkdir()
        (module_dir / "quickservemodule.toml").write_text(
            '[module]\nname = "test-module"\nroot = "../outside"\nversion = "1.0.0"\n'
        )

        with patch(
            "QuickServe.Marketplace.vendoring.download_requirements",
            new_callable=AsyncMock,
        ) as download:
            with self.assertRaises(InvalidQuickserveModule):
                await vendor_module(module_dir, "test-module")

        download.assert_not_awaited()

    async def test_download_requirements_builds_pip_command(self):
        """
        Tests that requirements are installed into the module vendor directory.
        """

        with patch(
            "QuickServe.Marketplace.vendoring.async_run_command",
            new_callable=AsyncMock,
            return_value=("output", "", 0),
        ) as run_command:
            await download_requirements(
                working_dir=Path("module/src"),
                requirements=["requests==2.32.0", "tomli"],
                module_name="test-module",
            )

        run_command.assert_awaited_once_with(
            cwd=Path("module/src"),
            command=[
                sys.executable,
                "-m",
                "pip",
                "install",
                "requests==2.32.0",
                "tomli",
                "--target",
                "QS_VENDORING",
                "--ignore-installed",
                "--no-compile",
            ],
        )

    async def test_download_requirements_raises_when_pip_fails(self):
        """
        Tests that a failed pip command raises VendoringFailedException.
        """

        with patch(
            "QuickServe.Marketplace.vendoring.async_run_command",
            new_callable=AsyncMock,
            return_value=("", "pip failed", 1),
        ):
            with self.assertRaises(VendoringFailedException):
                await download_requirements(
                    working_dir=self.workspace.root,
                    requirements=["not-a-real-package"],
                    module_name="test-module",
                )

    def test_distribution_finder_uses_caller_module_vendor_directory(self):
        """
        Tests that metadata lookup only searches the caller's vendor directory.
        """

        modules_dir = self.workspace.ensure_directory("modules")
        vendor_dir = modules_dir / "test-module" / "QS_VENDORING"
        distribution_dir = vendor_dir / "example_package-1.0.dist-info"
        distribution_dir.mkdir(parents=True)
        (distribution_dir / "METADATA").write_text(
            "Metadata-Version: 2.1\nName: example-package\nVersion: 1.0\n"
        )

        finder = QuickServeDistributionFinder(modules_dir)
        caller = modules_dir / "test-module" / "main.py"
        code = compile(
            "result = list(finder.find_distributions(importlib.metadata.DistributionFinder.Context(name='example-package')))\n",
            caller,
            "exec",
        )
        namespace = {"finder": finder, "importlib": importlib}
        exec(code, namespace)

        self.assertEqual(len(namespace["result"]), 1)
        self.assertEqual(namespace["result"][0].metadata["Name"], "example-package")

    def test_distribution_finder_ignores_callers_outside_modules(self):
        """
        Tests that metadata lookup does not inspect a global vendor directory.
        """

        finder = QuickServeDistributionFinder(
            self.workspace.ensure_directory("modules")
        )
        result = list(
            finder.find_distributions(
                importlib.metadata.DistributionFinder.Context(name="example-package")
            )
        )

        self.assertEqual(result, [])

    def test_initialize_importer_loads_vendored_package_in_isolation(self):
        """
        Tests that a vendored package is loaded under a unique QuickServe name.
        """

        modules_dir = self.workspace.ensure_directory("modules")
        package_dir = modules_dir / "test-module" / "QS_VENDORING" / "private_package"
        package_dir.mkdir(parents=True)
        (package_dir / "__init__.py").write_text("VALUE = 'vendored'\n")

        initialize_quickserve_importer(self.workspace)

        caller = modules_dir / "test-module" / "main.py"
        code = compile(
            "import private_package\nresult = private_package.VALUE\n",
            caller,
            "exec",
        )
        namespace = {}
        exec(code, namespace)

        package_identifier = hashlib.sha256(
            str(package_dir.resolve()).encode()
        ).hexdigest()[:16]
        unique_name = f"_quickserve_{package_identifier}_private_package"

        self.assertEqual(namespace["result"], "vendored")
        self.assertIn(unique_name, sys.modules)

    def test_initialize_importer_isolates_conflicting_requirement_versions(self):
        """
        Tests that modules can use different versions of the same requirement.
        """

        modules_dir = self.workspace.ensure_directory("modules")
        first_package = (
            modules_dir / "first-module" / "QS_VENDORING" / "shared_dependency"
        )
        second_package = (
            modules_dir / "second-module" / "QS_VENDORING" / "shared_dependency"
        )

        first_package.mkdir(parents=True)
        second_package.mkdir(parents=True)
        (first_package / "__init__.py").write_text("VERSION = '1.0.0'\n")
        (second_package / "__init__.py").write_text("VERSION = '2.0.0'\n")

        initialize_quickserve_importer(self.workspace)

        first_caller = modules_dir / "first-module" / "main.py"
        first_code = compile(
            "import shared_dependency\nresult = shared_dependency.VERSION\n",
            first_caller,
            "exec",
        )
        first_namespace = {}
        exec(first_code, first_namespace)

        second_caller = modules_dir / "second-module" / "main.py"
        second_code = compile(
            "import shared_dependency\nresult = shared_dependency.VERSION\n",
            second_caller,
            "exec",
        )
        second_namespace = {}
        exec(second_code, second_namespace)

        self.assertEqual(first_namespace["result"], "1.0.0")
        self.assertEqual(second_namespace["result"], "2.0.0")

    def test_initialize_importer_does_not_redirect_outside_modules(self):
        """
        Tests that imports from outside the module directory use Python's importer.
        """

        modules_dir = self.workspace.ensure_directory("modules")
        package_dir = modules_dir / "test-module" / "QS_VENDORING" / "private_package"
        package_dir.mkdir(parents=True)
        (package_dir / "__init__.py").write_text("VALUE = 'vendored'\n")

        initialize_quickserve_importer(self.workspace)

        caller = Path(self.cwd.name) / "outside.py"
        code = compile("import private_package\n", caller, "exec")

        with self.assertRaises(ModuleNotFoundError):
            exec(code, {})

    def test_initialize_importer_removes_failed_package_from_cache(self):
        """
        Tests that a package which fails during import is removed from sys.modules.
        """

        modules_dir = self.workspace.ensure_directory("modules")
        package_dir = modules_dir / "test-module" / "QS_VENDORING" / "broken_package"
        package_dir.mkdir(parents=True)
        (package_dir / "__init__.py").write_text(
            "raise RuntimeError('broken package')\n"
        )

        initialize_quickserve_importer(self.workspace)

        caller = modules_dir / "test-module" / "main.py"
        code = compile("import broken_package\n", caller, "exec")
        package_identifier = hashlib.sha256(
            str(package_dir.resolve()).encode()
        ).hexdigest()[:16]
        unique_name = f"_quickserve_{package_identifier}_broken_package"

        with self.assertRaises(RuntimeError):
            exec(code, {})

        self.assertNotIn(unique_name, sys.modules)

    def test_initialize_importer_rejects_vendored_package_symlink(self):
        """
        Tests that a vendored package cannot resolve outside QS_VENDORING.
        """

        modules_dir = self.workspace.ensure_directory("modules")
        vendor_dir = modules_dir / "test-module" / "QS_VENDORING"
        vendor_dir.mkdir(parents=True)
        outside_package = Path(self.cwd.name) / "outside_package"
        outside_package.mkdir()
        (outside_package / "__init__.py").write_text("VALUE = 'outside'\n")
        (vendor_dir / "private_package").symlink_to(
            outside_package, target_is_directory=True
        )

        initialize_quickserve_importer(self.workspace)

        caller = modules_dir / "test-module" / "main.py"
        code = compile("import private_package\n", caller, "exec")

        with self.assertRaises(ImportError):
            exec(code, {})
