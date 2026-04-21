"""
File writer for generated code.

Writes generated Java files to the output directory with proper structure.
"""

from pathlib import Path
from typing import Optional

from utils.path_utils import safe_write_text


class FileWriter:
    """Writes generated code to the filesystem."""

    def __init__(self, output_dir: str, module_mapping: Optional[dict] = None):
        """
        Initialize file writer.

        Args:
            output_dir: Root output directory for generated project.
            module_mapping: Optional map e.g. {'util-module': 'datecalc-module',
                'main-module': 'datecalc-module'} for consolidated single-repo
                output.
        """
        self.output_dir = Path(output_dir)
        self.files_written = []
        self.module_mapping = module_mapping or {}

    def write_file(self, relative_path: str, content: str):
        """
        Write file to output directory.

        Args:
            relative_path: Path relative to output_dir
                (e.g. 'src/main/java/...').
            content: File content.
        """
        full_path = self.output_dir / relative_path
        safe_write_text(full_path, content)

        self.files_written.append(str(relative_path))
        # Keep console output ASCII-safe so generation works on Windows
        # consoles using cp1252 or similar legacy encodings.
        print(f"Generated: {relative_path}")

    def write_java_class(
        self,
        package: str,
        class_name: str,
        content: str,
        module: str = "main-module",
    ):
        """
        Write Java class file.

        Args:
            package: Java package (e.g., 'com.company.cobol.service').
            class_name: Class name (e.g., 'CustomerService').
            content: Java class content.
            module: Module name (e.g., 'main-module', 'shared-module').
        """
        effective_module = self.module_mapping.get(module, module)
        package_path = package.replace(".", "/")
        relative_path = (
            f"{effective_module}/src/main/java/{package_path}/{class_name}.java"
        )
        self.write_file(relative_path, content)

    def write_resource(
        self,
        resource_name: str,
        content: str,
        module: str = "main-module",
    ):
        """
        Write resource file.

        Args:
            resource_name: Resource file name (e.g., 'application.yml').
            content: Resource content.
            module: Module name.
        """
        effective_module = self.module_mapping.get(module, module)
        relative_path = f"{effective_module}/src/main/resources/{resource_name}"
        self.write_file(relative_path, content)

    def get_summary(self) -> dict:
        """Get generation summary."""
        return {
            "files_written": len(self.files_written),
            "output_dir": str(self.output_dir),
            "files": self.files_written,
        }

    def find_written_class(self, class_name: str) -> Optional[str]:
        """Look up the actual class name from previously written files.

        Handles cases where a DTO was renamed or deduplicated in an earlier
        phase. Returns the class name if found, else ``None``.
        """
        suffix = f"/{class_name}.java"
        for path in self.files_written:
            if path.endswith(suffix):
                return class_name
        lower = class_name.lower()
        for path in self.files_written:
            fname = path.rsplit("/", 1)[-1] if "/" in path else path
            if fname.lower() == f"{lower}.java":
                return fname[:-5]
        return None
