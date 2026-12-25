"""
Tests parsing QuickServe module TOML files.

Author: Quintin Dunn
Date: 12/25/2026
"""

import os
import unittest

from pathlib import Path
from tempfile import TemporaryDirectory

from QuickServe.Marketplace.exceptions import (
    InvalidQuickserveModule,
    NotLoadedException,
)
from QuickServe.Marketplace.quickservemodule_parser import QuickServeModuleTOML


class TestQuickServeModuleTOML(unittest.TestCase):
    """
    Tests parsing and validating quickservemodule.toml files.
    """

    def setUp(self):
        self.cwd = TemporaryDirectory()
        self.root = Path(self.cwd.name)

    def tearDown(self):
        self.cwd.cleanup()

    def _write_toml(self, content: str, file_name: str = "quickservemodule.toml"):
        file_path = self.root / file_name
        file_path.write_text(content)
        return file_path

    def _valid_toml(self, module_root: str = "module", requirements: str = ""):
        return (
            "[module]\n"
            'name = "test-module"\n'
            f'root = "{module_root}"\n'
            'version = "1.0.0"\n'
            f"{requirements}"
        )

    def test_load_accepts_string_path(self):
        """
        Tests loading a TOML file from a string path.
        """

        file_path = self._write_toml(self._valid_toml())
        toml = QuickServeModuleTOML(str(file_path))

        result = toml.load()

        self.assertEqual(result["module"]["name"], "test-module")
        self.assertEqual(toml.raw, result)

    def test_load_requires_existing_regular_file(self):
        """
        Tests that a missing TOML file is rejected.
        """

        toml = QuickServeModuleTOML(self.root / "missing.toml")

        with self.assertRaises(FileNotFoundError):
            toml.load()

    @unittest.skipUnless(hasattr(os, "symlink"), "symbolic links are not supported")
    def test_load_rejects_symlink(self):
        """
        Tests that TOML files cannot be loaded through a symlink.
        """

        target = self._write_toml(self._valid_toml(), "target.toml")
        link = self.root / "quickservemodule.toml"
        link.symlink_to(target)
        toml = QuickServeModuleTOML(link)

        with self.assertRaises(FileNotFoundError):
            toml.load()

    def test_properties_require_loaded_toml(self):
        """
        Tests that properties cannot be read before loading the TOML file.
        """

        toml = QuickServeModuleTOML(self.root / "quickservemodule.toml")

        with self.assertRaises(NotLoadedException):
            toml.module
        with self.assertRaises(NotLoadedException):
            toml.module_name
        with self.assertRaises(NotLoadedException):
            toml.module_root
        with self.assertRaises(NotLoadedException):
            toml.version
        with self.assertRaises(NotLoadedException):
            toml.requirements

    def test_validate_accepts_valid_toml_without_requirements(self):
        """
        Tests validating a module without requirements.
        """

        file_path = self._write_toml(self._valid_toml())
        toml = QuickServeModuleTOML(file_path)
        toml.load()

        toml.validate()

        self.assertEqual(toml.requirements, [])

    def test_validate_accepts_valid_requirements(self):
        """
        Tests validating a module with a list of string requirements.
        """

        file_path = self._write_toml(
            self._valid_toml(
                requirements=(
                    "\n[requirements]\n"
                    'requirements = ["requests==2.32.0", "tomli"]\n'
                )
            )
        )
        toml = QuickServeModuleTOML(file_path)
        toml.load()

        toml.validate()

        self.assertEqual(toml.requirements, ["requests==2.32.0", "tomli"])

    def test_validate_requires_module_section(self):
        """
        Tests that the module section is required.
        """

        file_path = self._write_toml("[requirements]\nrequirements = []\n")
        toml = QuickServeModuleTOML(file_path)
        toml.load()

        with self.assertRaises(InvalidQuickserveModule):
            toml.validate()

    def test_validate_requires_module_name(self):
        """
        Tests that module.name is required.
        """

        content = '[module]\nroot = "module"\nversion = "1.0.0"\n'
        toml = QuickServeModuleTOML(self._write_toml(content))
        toml.load()

        with self.assertRaises(InvalidQuickserveModule):
            toml.validate()

    def test_validate_requires_module_root(self):
        """
        Tests that module.root is required.
        """

        content = '[module]\nname = "test-module"\nversion = "1.0.0"\n'
        toml = QuickServeModuleTOML(self._write_toml(content))
        toml.load()

        with self.assertRaises(InvalidQuickserveModule):
            toml.validate()

    def test_validate_requires_module_version(self):
        """
        Tests that module.version is required.
        """

        content = '[module]\nname = "test-module"\nroot = "module"\n'
        toml = QuickServeModuleTOML(self._write_toml(content))
        toml.load()

        with self.assertRaises(InvalidQuickserveModule):
            toml.validate()

    def test_validate_rejects_empty_required_values(self):
        """
        Tests that required string values cannot be empty.
        """

        for field in ("name", "root", "version"):
            content = self._valid_toml()
            content = content.replace(
                f'{field} = "{'test-module' if field == 'name' else 'module' if field == 'root' else '1.0.0'}"',
                f'{field} = ""',
            )
            toml = QuickServeModuleTOML(self._write_toml(content, f"{field}.toml"))
            toml.load()

            with self.assertRaises(InvalidQuickserveModule):
                toml.validate()

    def test_validate_rejects_invalid_required_types(self):
        """
        Tests that required fields must be strings.
        """

        invalid_values = {
            "name": "5",
            "root": "5",
            "version": "5",
        }

        for field, value in invalid_values.items():
            content = self._valid_toml()
            content = content.replace(
                f'{field} = "{'test-module' if field == 'name' else 'module' if field == 'root' else '1.0.0'}"',
                f"{field} = {value}",
            )
            toml = QuickServeModuleTOML(self._write_toml(content, f"{field}-type.toml"))
            toml.load()

            with self.assertRaises(InvalidQuickserveModule):
                toml.validate()

    def test_validate_rejects_module_root_outside_current_directory(self):
        """
        Tests that module.root cannot escape the allowed root directory.
        """

        outside_root = str(Path.cwd().parent)
        file_path = self._write_toml(self._valid_toml(module_root=outside_root))
        toml = QuickServeModuleTOML(file_path)
        toml.load()

        with self.assertRaises(InvalidQuickserveModule):
            toml.validate()

    def test_validate_rejects_module_root_path_traversal(self):
        """
        Tests that module.root cannot use parent traversal to escape the root.
        """

        file_path = self._write_toml(self._valid_toml(module_root="../outside"))
        toml = QuickServeModuleTOML(file_path)
        toml.load()

        with self.assertRaises(InvalidQuickserveModule):
            toml.validate()

    def test_validate_rejects_non_list_requirements(self):
        """
        Tests that requirements must be a list.
        """

        file_path = self._write_toml(
            self._valid_toml(
                requirements=("\n[requirements]\n" 'requirements = "requests"\n')
            )
        )
        toml = QuickServeModuleTOML(file_path)
        toml.load()

        with self.assertRaises(InvalidQuickserveModule):
            toml.validate()

    def test_validate_rejects_non_string_requirement(self):
        """
        Tests that every requirement must be a string.
        """

        file_path = self._write_toml(
            self._valid_toml(
                requirements=("\n[requirements]\n" 'requirements = ["requests", 5]\n')
            )
        )
        toml = QuickServeModuleTOML(file_path)
        toml.load()

        with self.assertRaises(InvalidQuickserveModule):
            toml.validate()

    def test_validate_rejects_pip_option_requirements(self):
        """
        Tests that requirements cannot inject pip command-line options.
        """

        file_path = self._write_toml(
            self._valid_toml(
                requirements=(
                    "\n[requirements]\n"
                    'requirements = ["--index-url", "https://example.test/simple"]\n'
                )
            )
        )
        toml = QuickServeModuleTOML(file_path)
        toml.load()

        with self.assertRaises(InvalidQuickserveModule):
            toml.validate()

    def test_load_and_validate_loads_and_validates(self):
        """
        Tests the combined load and validate operation.
        """

        toml = QuickServeModuleTOML(self._write_toml(self._valid_toml()))

        result = toml.load_and_validate()

        self.assertIsNone(result)
        self.assertEqual(toml.module_name, "test-module")

    def test_properties_and_string_representation(self):
        """
        Tests the parsed module properties and string representation.
        """

        toml = QuickServeModuleTOML(
            self._write_toml(
                self._valid_toml(
                    requirements=("\n[requirements]\n" 'requirements = ["tomli"]\n')
                )
            )
        )
        toml.load()

        self.assertEqual(toml.module_name, "test-module")
        self.assertEqual(toml.module_root, "module")
        self.assertEqual(toml.version, "1.0.0")
        self.assertEqual(toml.requirements, ["tomli"])
        self.assertEqual(
            str(toml),
            '<quickservemodule.toml, name="test-module", version="1.0.0">',
        )
